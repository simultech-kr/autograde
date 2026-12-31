"""Shared immutable assignment registration and validation operations.

CLI and instructor web call this service boundary without invoking one another.
"""
from __future__ import annotations

import argparse
import hashlib
import math
import os
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from .platform_auth import new_public_id
from .platform_bundle import BundleStore, BundleError
from .platform_events import emit_operator_event
from .platform_grader import Grader, ContainerGrader, PilotLocalGrader, PILOT_LOCAL_RUNNER
from .platform_runner_image import RunnerImageAvailability, RunnerImageAvailabilityChecker, normalize_runner_image
from .platform_state import BundleAssignmentRelease, PlatformStateStore, PlatformNotFound, ResultPolicy
from .settings import AppPaths
from .workspace import WorkspaceBuilder, WorkspaceError

DEFAULT_MAX_BUNDLE_COMPRESSED_BYTES = 25 * 1024 * 1024
DEFAULT_MAX_BUNDLE_EXPANDED_BYTES = 100 * 1024 * 1024
DEFAULT_MAX_BUNDLE_FILES = 5000

def _add_bundle_assignment(
    args: argparse.Namespace,
    paths: AppPaths,
    state: PlatformStateStore,
    course_key: str,
) -> Mapping[str, Any]:
    """Create immutable delivery/input artifacts, then register one release."""
    from .privacy_file_guard import privacy_file_guard
    with privacy_file_guard(paths.root):
        return _add_bundle_assignment_guarded(args, paths, state, course_key)


def _add_bundle_assignment_guarded(args, paths, state, course_key):

    runner_reference = _assignment_runner_reference(args)
    store = _bundle_store(paths)
    starter = store.create_from_directory(args.starter, kind="starter")
    assessment_artifact = store.create_from_directory(
        args.assessment, kind="assessment"
    )
    builder = WorkspaceBuilder(paths.workspaces)
    expected_assessment = builder.digest_instructor_tree(
        args.assessment, label="assessment"
    )
    assessment = _materialize_instructor_bundle(
        paths,
        store,
        assessment_artifact.archive_sha256,
        kind="assessment",
        expected_tree_digest=expected_assessment.sha256,
    )
    data = None
    if args.data is not None:
        data_artifact = store.create_from_directory(args.data, kind="data")
        expected_data = builder.digest_instructor_tree(args.data, label="data")
        data = _materialize_instructor_bundle(
            paths,
            store,
            data_artifact.archive_sha256,
            kind="data",
            expected_tree_digest=expected_data.sha256,
        )

    assignment = state.register_bundle_assignment_release(
        assignment_id=args.assignment_id or new_public_id("basn"),
        course_key=course_key,
        assignment_key=args.assignment_key,
        release_id=args.release_id,
        environment_package=getattr(args, "environment_package", None),
        title=args.title,
        starter_path=str(starter.path),
        starter_digest=starter.archive_sha256,
        starter_size_bytes=starter.compressed_bytes,
        assessment_path=str(assessment.path),
        assessment_digest=assessment.sha256,
        data_path=str(data.path) if data is not None else None,
        dataset_digest=data.sha256 if data is not None else "",
        runner_image=runner_reference,
        rubric_version=args.rubric_version,
        max_score=args.max_score,
        result_policy=args.result_policy,
        opens_at=args.opens_at,
        due_at=args.due_at,
        ready=False,
    )
    # Registration is always a draft. Replaying an existing registration must
    # not silently hide a release that is already public.
    return _bundle_assignment_summary(assignment)


def _check_bundle_assignment(args, paths, state, course_key, *, grader=None, include_preview=False):
    from .privacy_file_guard import privacy_file_guard
    with privacy_file_guard(paths.root):
        return _check_bundle_assignment_guarded(args, paths, state, course_key, grader=grader,
                                                include_preview=include_preview)


def _python_feedback_preview(result):
    # check_python_example() uses the same fixed evaluator and sanitize_grade_result
    # as a real submission. Never rebuild this from the instructor's tests.json.
    fields = ("title", "score", "max_score", "status", "feedback", "hint", "line")
    return {key: {name: item[name] for name in fields if name in item}
            for key, item in result.rubric.items()
            if key in {"compile", "execution", "output"} or re.fullmatch(r"case_[1-9][0-9]*", key)}


def _python_test_statuses(rubric, count):
    """Keep only complete, ordered verdicts for an instructor's direct-mode check."""
    if type(count) is not int or not 1 <= count <= 50 or len(rubric) != count + 1:
        return None
    if rubric.get("compile", {}).get("status") != "passed":
        return None
    statuses = [rubric.get(f"case_{index}", {}).get("status") for index in range(1, count + 1)]
    if all(status in ("passed", "failed") for status in statuses):
        return statuses
    return None


def python_scores_match(actual, expected, maximum):
    """Allow decimal addition noise without collapsing a tiny positive scale to zero."""
    return math.isclose(actual, expected, rel_tol=0, abs_tol=min(1.0, maximum) * 1e-9)


def python_negative_matches(actual, expected, maximum):
    return (type(actual) in (int, float) and type(expected) in (int, float)
            and 0 <= actual < maximum and 0 <= expected < maximum
            and not python_scores_match(expected, maximum, maximum)
            and python_scores_match(actual, expected, maximum))


def python_score_warning(document):
    """Check only at review time so older drafts can still be opened and repaired."""
    if document.get("language") != "python" or document.get("mode") != "direct" or not document.get("tests"):
        return ""
    weights = [test["weight"] for test in document["tests"]]
    maximum = sum(weights)
    expected = document.get("negative_score", 0)
    if expected >= maximum or python_scores_match(expected, maximum, maximum):
        return "오답 기대 점수가 만점과 구별되지 않습니다. 오답이 틀릴 테스트를 확인하고 배점 합계보다 낮은 점수를 입력하세요."
    if maximum - min(weights) == maximum:
        return "만점에서 차감할 수 없을 정도로 작은 배점이 있습니다. 테스트별 배점의 차이를 줄여 주세요."
    return ""


def _discard_validation_copies(builder, prepared):
    # Only capabilities returned to this check, never an ID or a directory scan.
    for workspace in prepared:
        try:
            removed = builder.discard_prepared(workspace)
        except Exception:
            # Cleanup must not change the check verdict or expose paths or code.
            removed = False
        if not removed:
            emit_operator_event("validation_workspace_cleanup_failed", component="validation", level="warning")


def _check_bundle_assignment_guarded(args, paths, state, course_key, *, grader=None, include_preview=False):
    from .fixed_stdio_grader import FixedStdioContainerGrader, RECIPE_FILE

    assignment = state.get_bundle_assignment(args.assignment_id)
    if assignment.course_key != course_key:
        raise PlatformNotFound("assignment was not found in this course")
    if not math.isfinite(args.negative_score) or not 0 <= args.negative_score < assignment.max_score:
        raise ValueError("negative-score must be finite, nonnegative and below max-score")
    check_id = state.begin_bundle_release_check(assignment.assignment_id, course_key=course_key)
    details = {"cases": []}
    preview = None
    prepared = []
    verdict_saved = False
    try:
        _validate_bundle_assignment(paths, assignment)
        _check_runner_images(args, (assignment.runner_image,))
        grader = grader or _new_grader(args, paths, course_key)
        store = _bundle_store(paths)
        builder = WorkspaceBuilder(paths.workspaces)
        python_fixed = assignment.environment_package == "python-3.12" and assignment.rubric_version == "fixed-stdio-oci-v1"
        for label, source, expected in (("solution", args.solution, assignment.max_score),
                                        ("negative", args.negative_solution, args.negative_score)):
            artifact = store.create_from_directory(source, kind="submission")
            workspace = builder.prepare(
                new_public_id("validation"), artifact.path, assignment.assessment_path, assignment.data_path,
                expected_source_sha256=artifact.digest, expected_assessment_sha256=assignment.assessment_digest,
                expected_data_sha256=assignment.dataset_digest or None,
            )
            prepared.append(workspace)
            request = dict(workspace=workspace, runner_image=assignment.runner_image, max_score=assignment.max_score)
            issue = {}
            fixed_example = (python_fixed and isinstance(grader, FixedStdioContainerGrader)
                             and (workspace.assessment_path / RECIPE_FILE).exists())
            if fixed_example:
                result, issue = grader.check_python_example(**request)
            else:
                result = grader.grade(**request)
            if python_fixed:
                # Full marks are a categorical result, independent of the
                # tolerance used for a teacher's decimal partial-score input.
                all_passed = all(item.get("status") == "passed" for item in result.rubric.values())
                if label == "solution":
                    passed = all_passed and result.score == assignment.max_score
                else:
                    passed = not all_passed and python_negative_matches(result.score, expected, assignment.max_score)
            else:
                passed = math.isclose(result.score, expected, rel_tol=0, abs_tol=1e-9)
            passed = passed and result.max_score == assignment.max_score
            case = {"case": label, "source_sha256": artifact.digest, "expected_score": expected,
                    "score": result.score, "passed": passed}
            # A syntax error or an incomplete run can also earn the expected
            # zero. It proves nothing about the negative example's test cases.
            if python_fixed:
                syntax = result.rubric.get("compile", {})
                count = getattr(args, "expected_test_count", 0) if fixed_example else 0
                statuses = _python_test_statuses(result.rubric, count) if count else None
                if syntax.get("status") != "passed":
                    case.update(passed=False, reason="python_syntax_check")
                    if isinstance(syntax.get("line"), int):
                        case["line"] = syntax["line"]
                elif issue:
                    case.update(passed=False, **issue)
                elif (len(result.rubric) < 2 or (count and statuses is None)
                      or any(item.get("status") not in {"passed", "failed"} for item in result.rubric.values())):
                    case.update(passed=False, reason="incomplete_tests")
                elif (include_preview and statuses is not None and not passed
                      and result.max_score == assignment.max_score):
                    # A failed web job reloads this case from its release check.
                    # Never copy rubric text, diagnostics, source or I/O into that record.
                    case["test_statuses"] = statuses
            details["cases"].append(case)
            if not case["passed"]:
                raise ValueError(f"{label} test did not receive its expected score")
            if (include_preview and label == "negative" and fixed_example
                    and assignment.result_policy in (ResultPolicy.IMMEDIATE, ResultPolicy.AFTER_DEADLINE)):
                preview = _python_feedback_preview(result)
        state.finish_bundle_release_check(check_id, passed=True, details=details)
        verdict_saved = True
        # Keep the release audit and CLI output unchanged. Only the instructor
        # job receives the negative example's public rubric.
        cases = [dict(case, preview=preview) if preview and case["case"] == "negative" else case
                 for case in details["cases"]]
        return {"assignment_id": assignment.assignment_id, "check_id": check_id, "status": "passed", "cases": cases}
    except BaseException as exc:
        details["error_type"] = type(exc).__name__
        state.finish_bundle_release_check(check_id, passed=False, details=details)
        # A recorded mismatch is a completed evaluation. A grader exception
        # (even on the second case) leaves the whole check available for review.
        verdict_saved = bool(details["cases"] and not details["cases"][-1]["passed"])
        raise
    finally:
        closed = False
        try:
            if grader is not None:
                grader.close()
                closed = True
        finally:
            if prepared:
                if verdict_saved and closed:
                    _discard_validation_copies(builder, prepared)
                else:
                    emit_operator_event("validation_workspace_retained", component="validation", level="warning")


def _bundle_store(
    paths: AppPaths,
    *,
    max_compressed_bytes: int = DEFAULT_MAX_BUNDLE_COMPRESSED_BYTES,
    max_expanded_bytes: int = DEFAULT_MAX_BUNDLE_EXPANDED_BYTES,
    max_files: int = DEFAULT_MAX_BUNDLE_FILES,
) -> BundleStore:
    return BundleStore(
        paths.bundles,
        max_compressed_bytes=max_compressed_bytes,
        max_expanded_bytes=max_expanded_bytes,
        max_files=max_files,
    )


def _materialize_instructor_bundle(
    paths: AppPaths,
    store: BundleStore,
    digest: str,
    *,
    kind: str,
    expected_tree_digest: str,
):
    kind_root = paths.instructor_inputs / kind
    if os.path.lexists(kind_root) and kind_root.is_symlink():
        raise OSError(f"instructor input directory must not be a symlink: {kind_root}")
    kind_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not kind_root.is_dir():
        raise NotADirectoryError(kind_root)
    kind_root.chmod(0o700)
    digest_hex = digest.removeprefix("sha256:")
    destination = kind_root / digest_hex
    if not os.path.lexists(destination):
        store.materialize_directory(digest, destination, read_only=True)
    elif destination.is_symlink() or not destination.is_dir():
        raise OSError(
            f"materialized instructor input must be a directory: {destination}"
        )
    materialized = WorkspaceBuilder(paths.workspaces).digest_instructor_tree(
        destination, label=kind
    )
    if materialized.sha256 != expected_tree_digest:
        raise WorkspaceError(
            f"materialized {kind} bundle does not match its instructor source"
        )
    return materialized


def _validate_bundle_assignment(
    paths: AppPaths,
    assignment: BundleAssignmentRelease,
    *,
    store: BundleStore | None = None,
) -> None:
    active_store = store or _bundle_store(paths)
    starter = active_store.get(assignment.starter_digest)
    if (
        starter.path != Path(assignment.starter_path)
        or starter.compressed_bytes != assignment.starter_size_bytes
        or starter.metadata.kind != "starter"
    ):
        raise BundleError("registered starter bundle metadata does not match storage")
    builder = WorkspaceBuilder(paths.workspaces)
    assessment_path = Path(assignment.assessment_path).resolve(strict=True)
    assessment_root = (paths.instructor_inputs / "assessment").resolve(strict=True)
    if not assessment_path.is_relative_to(assessment_root):
        raise WorkspaceError("registered assessment is outside managed storage")
    entrypoint = assessment_path / "grade.py"
    if entrypoint.is_symlink() or not entrypoint.is_file():
        raise WorkspaceError("assessment must contain a regular grade.py entrypoint")
    assessment = builder.digest_instructor_tree(
        assessment_path, label="assessment"
    )
    if assessment.sha256 != assignment.assessment_digest:
        raise WorkspaceError("registered assessment digest does not match storage")
    if assignment.data_path is not None:
        data_path = Path(assignment.data_path).resolve(strict=True)
        data_root = (paths.instructor_inputs / "data").resolve(strict=True)
        if not data_path.is_relative_to(data_root):
            raise WorkspaceError("registered dataset is outside managed storage")
        data = builder.digest_instructor_tree(data_path, label="data")
        if data.sha256 != assignment.dataset_digest:
            raise WorkspaceError("registered dataset digest does not match storage")
    elif assignment.dataset_digest:
        raise WorkspaceError("registered dataset digest has no data directory")


def _bundle_assignment_summary(
    assignment: BundleAssignmentRelease,
) -> Mapping[str, Any]:
    return {
        "assignment_id": assignment.assignment_id,
        "assignment_key": assignment.assignment_key,
        "release_id": assignment.release_id,
        "environment_package": assignment.environment_package,
        "title": assignment.title,
        "delivery_mode": "bundle",
        "starter_digest": assignment.starter_digest,
        "starter_size_bytes": assignment.starter_size_bytes,
        "assessment_digest": assignment.assessment_digest,
        "dataset_digest": assignment.dataset_digest,
        "runner_image": assignment.runner_image,
        "grading_runtime": (
            "pilot-local"
            if assignment.runner_image == PILOT_LOCAL_RUNNER
            else "container"
        ),
        "max_score": assignment.max_score,
        "result_policy": assignment.result_policy.value,
        "opens_at": assignment.opens_at,
        "due_at": assignment.due_at,
        "ready": assignment.ready,
        "active": assignment.active,
    }


def _check_runner_images(
    args: argparse.Namespace,
    runner_images: Sequence[str],
) -> tuple[RunnerImageAvailability, ...]:
    """Inspect unique local runner digests using the command's runtime policy."""

    runtime = args.grading_runtime
    if runtime == "pilot-local":
        if any(reference != PILOT_LOCAL_RUNNER for reference in runner_images):
            raise ValueError(
                "ready container assignments require explicit --grading-runtime docker or podman"
            )
        return ()
    if any(reference == PILOT_LOCAL_RUNNER for reference in runner_images):
        raise ValueError(
            "pilot-local assignments require --grading-runtime pilot-local"
        )
    checker = RunnerImageAvailabilityChecker(
        runtime=runtime,
        timeout_seconds=args.runner_image_inspect_timeout,
    )
    return checker.check_many(runner_images)


def _assignment_runner_reference(args: argparse.Namespace) -> str:
    """Resolve the persisted runner contract for one assignment command."""

    runtime = args.grading_runtime
    runner_image = args.runner_image
    if runtime == "pilot-local":
        if runner_image not in {None, PILOT_LOCAL_RUNNER}:
            raise ValueError(
                "--runner-image is not used by pilot-local; select docker or podman explicitly"
            )
        return PILOT_LOCAL_RUNNER
    if runner_image is None:
        raise ValueError(
            "--runner-image is required with --grading-runtime docker or podman"
        )
    return normalize_runner_image(runner_image)


def _new_grader(
    args: argparse.Namespace,
    paths: AppPaths,
    course_key: str,
) -> Grader:
    """Create only the explicitly selected grading implementation."""

    if args.grading_runtime == "pilot-local":
        emit_operator_event(
            "pilot_local_unsandboxed",
            component="grader",
            level="warning",
        )
        return PilotLocalGrader()
    from .fixed_stdio_grader import PortalContainerGrader
    return PortalContainerGrader(
        runtime=args.grading_runtime,
        instance_label=_grader_instance_label(paths, course_key),
    )


def _grader_instance_label(paths: AppPaths, course_key: str) -> str:
    """Return a non-sensitive, restart-stable label for one course data root."""

    material = (
        b"autograde-container-instance-v1\0"
        + os.fsencode(paths.root.resolve(strict=True))
        + b"\0"
        + course_key.encode("utf-8", "strict")
    )
    return f"service-{hashlib.sha256(material).hexdigest()[:32]}"
