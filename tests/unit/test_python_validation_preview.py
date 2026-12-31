"""The sample student's feedback belongs only to an instructor's successful validation."""
from concurrent.futures import ThreadPoolExecutor
import json
from types import SimpleNamespace

import pytest

from autograde import assignment_admin_operations as operations
from autograde.assignment_admin import AssignmentAdminService
from autograde.fixed_stdio_grader import FixedStdioContainerGrader
from autograde.platform_grader import PublicGradeResult
from autograde.platform_state import PlatformStateStore
from autograde.privacy_file_guard import PrivacyFileBusy, privacy_file_guard
from autograde.settings import AppPaths


COURSE = "come2201"


@pytest.fixture
def admin(tmp_path, monkeypatch):
    """Keep real jobs, SQLite, release checks and bundles. Substitute only the container."""
    monkeypatch.setattr(operations.RunnerImageAvailabilityChecker, "check", lambda *args: None)
    monkeypatch.setattr(operations, "_check_runner_images", lambda *args: None)
    monkeypatch.setattr(FixedStdioContainerGrader, "reconcile_orphans", lambda self: 0)

    def example(self, *, workspace, max_score, runner_image):
        negative = (workspace.submission_path / "main.py").read_bytes() == b"pass\n"
        score = 5 if negative else max_score
        return PublicGradeResult(score, max_score, {
            "compile": {"title": "문법 검사", "status": "passed", "feedback": "문법 통과",
                        "score": 2, "max_score": 2},
            "execution": {"title": "정상 실행", "status": "passed", "feedback": "정상 종료",
                          "score": 3, "max_score": 3},
            "output": {"title": "출력 비교", "status": "failed" if negative else "passed",
                       "feedback": "학생에게 공개할 안내" if negative else "DO_NOT_STORE_SOLUTION",
                       "hint": "대소문자 확인", "score": score - 5, "max_score": 5,
                       "stdout": "DO_NOT_STORE_STDOUT", "input": "DO_NOT_STORE_INPUT"},
        }, ({"message": "DO_NOT_STORE_DIAGNOSTIC"},)), {}

    monkeypatch.setattr(FixedStdioContainerGrader, "check_python_example", example)
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    return AssignmentAdminService(PlatformStateStore(paths.database), paths,
        grading_runtime="docker", runner_image="registry.example.edu/autograde/course@sha256:" + "a" * 64)


def check(admin, policy="immediate"):
    draft = admin.create_draft(COURSE, language="python", mode="template", result_policy=policy,
                               due_at="2099-01-01T00:00:00Z")
    job = admin.queue_check(COURSE, draft["draft_id"], 1, True)
    assert admin.run_one()
    checked = admin.get_check(COURSE, job["job_id"])
    assert checked["status"] == "succeeded", checked["details"]
    return checked


@pytest.mark.parametrize("policy", ["immediate", "after_deadline", "score_only"])
def test_preview_is_opt_in_for_instructor_jobs_only(admin, policy):
    job = check(admin, policy)
    details = job["details"]
    positive, negative = details["cases"]
    assert "preview" not in positive
    assert "DO_NOT_STORE" not in json.dumps(details)
    if policy == "score_only":
        assert "preview" not in negative
    else:
        preview = negative["preview"]
        assert set(preview) == {"compile", "execution", "output"}
        assert preview["output"] == {"title": "출력 비교", "status": "failed", "score": 0, "max_score": 5,
                                      "feedback": "학생에게 공개할 안내", "hint": "대소문자 확인"}
    assert admin.queue_check(COURSE, job["draft_id"], 1, True, refresh_preview=True) == job
    audit = admin.state.bundle_operation_history(job["assignment_id"], course_key=COURSE)
    assert "preview" not in json.dumps(audit["checks"])


@pytest.fixture
def validation_args(admin, tmp_path):
    job = check(admin)
    solution, negative = tmp_path / "answer", tmp_path / "wrong"
    for folder, text in [(solution, 'print("Hello, World!")\n'), (negative, "pass\n")]:
        folder.mkdir()
        (folder / "main.py").write_text(text)
    return SimpleNamespace(assignment_id=job["assignment_id"], solution=solution,
                           negative_solution=negative, negative_score=5, grading_runtime="docker")


def test_default_bundle_check_has_no_preview_even_for_fixed_python(admin, validation_args):
    standard = operations._check_bundle_assignment(validation_args, admin.paths, admin.state, COURSE)
    assert standard["status"] == "passed" and "preview" not in json.dumps(standard)


@pytest.mark.parametrize("mismatch", [False, True])
def test_discard_only_new_validation_copies_after_saved_verdict_and_grader_close(
    admin, validation_args, monkeypatch, mismatch
):
    args = validation_args
    root = admin.paths.workspaces
    assert not list(root.glob("validation_*"))  # The web job in the fixture also finished.
    for name in ("validation_previous", "bsub_unrelated"):
        (root / name).mkdir()
        (root / name / "untouched").write_text("preserve")
    grader = operations._new_grader(args, admin.paths, COURSE)
    discarded = []
    original = operations.WorkspaceBuilder.discard_prepared

    def observe(builder, workspace):
        audit = admin.state.bundle_operation_history(args.assignment_id, course_key=COURSE)["checks"][0]
        discarded.append((workspace.path, grader.closed, audit["status"], audit["id"]))
        return original(builder, workspace)

    monkeypatch.setattr(operations.WorkspaceBuilder, "discard_prepared", observe)
    if mismatch:
        args.negative_score = 2
        with pytest.raises(ValueError, match="negative test did not receive its expected score"):
            operations._check_bundle_assignment(args, admin.paths, admin.state, COURSE, grader=grader)
    else:
        result = operations._check_bundle_assignment(args, admin.paths, admin.state, COURSE, grader=grader)
        assert result["status"] == "passed"
    audit = admin.state.bundle_operation_history(args.assignment_id, course_key=COURSE)["checks"][0]
    assert len(discarded) == len({entry[0] for entry in discarded}) == 2
    for path, closed, status, identifier in discarded:
        assert path.parent == root and path.name.startswith("validation_") and not path.exists()
        assert closed and identifier == audit["id"] and status == ("failed" if mismatch else "passed")
    for name in ("validation_previous", "bsub_unrelated"):
        assert (root / name / "untouched").read_text() == "preserve"
    assert (args.solution / "main.py").is_file() and (args.negative_solution / "main.py").is_file()
    operations._validate_bundle_assignment(admin.paths, admin.state.get_bundle_assignment(args.assignment_id))
    # The instructor's source archives are independent of the transient workspaces.
    cases = json.loads(audit["details_json"])["cases"]
    store = operations._bundle_store(admin.paths)
    assert len(cases) == 2 and all(store.get(case["source_sha256"]).path.is_file() for case in cases)


def test_course_erasure_cannot_overlap_validation_copy_disposal(admin, monkeypatch):
    # Archive, course deletion and startup recovery all take this exclusive
    # lease before moving files. Use a different thread so leases aren't nested.
    def erasure_allowed():
        try:
            with privacy_file_guard(admin.state.database.parent, exclusive=True):
                return True
        except PrivacyFileBusy:
            return False

    original = operations.WorkspaceBuilder.discard_prepared
    observations = []
    with ThreadPoolExecutor(max_workers=1) as pool:
        def observe(builder, workspace):
            observations.append(pool.submit(erasure_allowed).result(timeout=5))
            return original(builder, workspace)

        monkeypatch.setattr(operations.WorkspaceBuilder, "discard_prepared", observe)
        check(admin)
        assert observations == [False, False]
        assert pool.submit(erasure_allowed).result(timeout=5)


@pytest.mark.parametrize("interrupted", ["grader", "close", "audit"])
def test_incomplete_validation_preserves_both_workspaces_and_the_exception(
    admin, validation_args, monkeypatch, interrupted
):
    args = validation_args
    grader = operations._new_grader(args, admin.paths, COURSE)
    grade = grader.check_python_example
    workspaces = []
    events = []
    error = RuntimeError("PRIVATE: instructor inputs")

    def interrupt(*a, **kw):
        raise error

    def run(**request):
        workspaces.append(request["workspace"])
        if interrupted == "grader" and len(workspaces) == 2:
            raise error
        return grade(**request)

    monkeypatch.setattr(grader, "check_python_example", run)
    monkeypatch.setattr(operations, "emit_operator_event", lambda name, **kw: events.append((name, kw)))
    if interrupted == "close":
        monkeypatch.setattr(grader, "close", interrupt)
    if interrupted == "audit":
        monkeypatch.setattr(admin.state, "finish_bundle_release_check", interrupt)
    with pytest.raises(RuntimeError) as caught:
        operations._check_bundle_assignment(args, admin.paths, admin.state, COURSE, grader=grader)
    assert caught.value is error
    assert len(workspaces) == 2 and all(ws.manifest_path.is_file() for ws in workspaces)
    assert events == [("validation_workspace_retained", {"component": "validation", "level": "warning"})]


@pytest.mark.parametrize("mismatch", [False, True])
def test_cleanup_failure_preserves_validation_outcome_and_logs_only_static_fields(
    admin, validation_args, monkeypatch, mismatch
):
    events, copies = [], []

    def fail_cleanup(builder, workspace):
        copies.append(workspace.path)
        if len(copies) == 1:
            raise OSError(f"PRIVATE: {workspace.path}")
        return False

    monkeypatch.setattr(operations, "emit_operator_event", lambda name, **kw: events.append((name, kw)))
    monkeypatch.setattr(operations.WorkspaceBuilder, "discard_prepared", fail_cleanup)
    if mismatch:
        validation_args.negative_score = 2
        with pytest.raises(ValueError, match="negative test did not receive its expected score"):
            operations._check_bundle_assignment(validation_args, admin.paths, admin.state, COURSE)
    else:
        result = operations._check_bundle_assignment(validation_args, admin.paths, admin.state, COURSE)
        assert [case["score"] for case in result["cases"]] == [10, 5]
    assert len(copies) == 2 and all(path.is_dir() for path in copies)
    assert events == [("validation_workspace_cleanup_failed", {"component": "validation", "level": "warning"})] * 2


def test_preview_recheck_preserves_old_record_and_ordinary_retries(admin):
    job = check(admin)
    job["details"]["cases"][1].pop("preview")
    with admin.state._write() as connection:
        connection.execute("UPDATE instructor_assignment_jobs SET details_json=? WHERE job_id=?",
                           (json.dumps(job["details"]), job["job_id"]))
    args = COURSE, job["draft_id"], 1, True
    assert admin.get_draft(COURSE, job["draft_id"])["can_publish"]
    assert admin.queue_check(*args) == job
    retry = admin.queue_check(*args, refresh_preview=True)
    assert retry["status"] == "queued" and retry["job_id"] != job["job_id"]
    assert admin.queue_check(*args, refresh_preview=True) == retry
    assert admin.run_one()
    assert admin.get_check(COURSE, job["job_id"]) == job
    current = admin.queue_check(*args, refresh_preview=True)
    assert current["job_id"] == retry["job_id"]
    assert current["details"]["cases"][1]["preview"]["output"]["status"] == "failed"


def test_private_diagnostics_and_unrecognized_rubric_keys_are_never_projected():
    view = operations._python_feedback_preview(PublicGradeResult(0, 20, {
        "compile": {"status": "passed"},
        "case_1": {"title": "테스트 1", "line": 2, "path": "main.py", "column": 4,
                   "status": "failed", "feedback": "출력 비교", "hint": "공백 확인"},
        "internal": {"feedback": "PRIVATE"},
        "case_1_origin": {"title": "PRIVATE"},
    }, ({"message": "PRIVATE"},)))
    assert view == {"compile": {"status": "passed"},
                    "case_1": {"title": "테스트 1", "line": 2, "status": "failed",
                               "feedback": "출력 비교", "hint": "공백 확인"}}
