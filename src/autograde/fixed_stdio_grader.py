"""Fixed C, C++ and Python scoring with all student processes confined to OCI.

Only the installed, trusted evaluator runs on the server. No uploaded Python,
build command, source program or executable runs there. Each disposable OCI
container receives one source and its current input; expected outputs, scores,
the full dataset and server paths are never mounted. Evidence from the
container is untrusted and cannot supply the final score.
"""
from __future__ import annotations

import base64
import binascii
from concurrent.futures import Future, TimeoutError as FutureTimeout
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

from . import assignment_admin_grader, fixed_stdio_container_driver
from .platform_grader import (
    ContainerGrader, GradeRequest, InfrastructureGradingError,
    sanitize_grade_result,
)
from .platform_runner_image import RunnerImageAvailabilityChecker, RunnerImageAvailabilityError


RECIPE_FILE = "fixed-stdio.json"
# Exact v1 recipe published by d497c6a, before Python support. Its C and C++
# evaluation and scoring are unchanged. Do not allow mixing component hashes.
LEGACY_C_RECIPE_SHA256 = "71aceb03be129fcb69ec44dddaa53347adde7d394c572a5188042e72ea66acdb"
# First Python teacher kit. Preserve its exact feedback and score semantics.
FIRST_PYTHON_RECIPE_SHA256 = "bbdc61686d32e90f44446a8bab2f14ce7ecdd40df0f2f630b402518eff9b92b2"
# The first detailed Python evaluator used the same public evidence and
# scoring rules, but its guidance did not distinguish numeric mismatches.
DETAILED_PYTHON_RECIPE_SHA256 = "c7210cec5ae8a7d45741b6a2a228d6215eba0c6d2e1bd3364943d11a1498bd74"
# Only the scratch directory changed in this revision. Honor the previous
# complete recipe without accepting user-selected evaluator or driver hashes.
PRE_WORKSPACE_RECIPE_SHA256 = "0b775ee41a748605939e07544c29d303e96453678ce62702dbd838149afdbbb8"
# The first example used to have dedicated probe and syntax containers.
# R9.5 receipts still have the same evidence, scores and visibility rules.
SEPARATE_CHECKS_RECIPE_SHA256 = "8ab6cbb477fc6fd9257f1e2411be28d89dc8834b8ddc8405aa310458714b1a14"
# Keep existing receipts usable while refusing to publish incomplete runs
# when the server cannot grant every case its full time limit.
PRE_BUDGET_RECIPE_SHA256 = "1b1e694f98b595f6d6423b3dc0fd7d384a21ab74a4c2ad9c4ef467abfca34bc2"
# Whole recipe used through R10.49.20. The lighter supervisor preserves
# its one-input protocol, interpreter flags for students and scoring.
PRE_STARTUP_RECIPE_SHA256 = "342894e7bb40739f40b86843330e28b7667d5f62585b53e6162c0f2f3258313b"
# Before first-difference positions and explicit public-example truncation.
# Keep the complete recipe usable without permitting other component combinations.
PRE_OUTPUT_LOCATION_RECIPE_SHA256 = "530429255b869ab0bf6e553c5fd6ef236254150585da8a9b6458e490fefdfb0f"
# R10.49.38 uses the same driver and evaluator. Only OCI scheduling changed.
PRE_PARALLEL_CREATE_RECIPE_SHA256 = "edad265a4c9e059036f5ed3178e28f9b3232a74f04438834131875cb4cd6f6d1"
# R10.49.39–45 used separate Docker clients for create, start and removal.
# Only orchestration changed. Match the complete old receipt, not components.
PRE_ATTACHED_RUN_RECIPE_SHA256 = "19fb0b668394001f4e390bc6f029b4a2f1cc7afd7261f1bc2367350fc8721e25"
# R10.49.46–48 inspected the same pinned image separately for each job.
PRE_SHARED_INSPECT_RECIPE_SHA256 = "78ec6068a9e80730640eb41ed2fa89cec70054b6ee12edf0b01895d447237105"
# R10.49.49–59 used attached Docker runs for Python only. The evaluator,
# driver and per-input boundaries are unchanged for all three languages.
PRE_COMPILED_ATTACH_RECIPE_SHA256 = "ad9e4f2fd11e1f2eeeb4d9a8727680c0a5fc5dd26daac2144d3e7de0f6da91d2"
# R10.49.60 repeated the initial syntax check for each Python input.
# The same first check, interpreter, scoring and per-input isolation apply.
PRE_SINGLE_SYNTAX_RECIPE_SHA256 = "d2a9597413af7b7bb03bda3f407fc1e5810e327cedca34cb1e515e63b51dbb80"
RECIPE = (json.dumps({"contract": "autograde.fixed-stdio", "version": 1,
    "evaluator_sha256": hashlib.sha256(Path(assignment_admin_grader.__file__).read_bytes()).hexdigest(),
    "driver_sha256": hashlib.sha256(Path(fixed_stdio_container_driver.__file__).read_bytes()).hexdigest(),
    "backend_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
    sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
ENTRYPOINT = b'# autograde fixed stdio OCI recipe v1\nraise RuntimeError("fixed_stdio_backend_required")\n'


def write_recipe(directory):
    (directory / RECIPE_FILE).write_bytes(RECIPE)
    (directory / "grade.py").write_bytes(ENTRYPOINT)


def _error(code="fixed_stdio_protocol_error"):
    return InfrastructureGradingError(code, "Isolated fixed stdio grading is unavailable; no host fallback was attempted.")


def _regular_bytes(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise _error("fixed_stdio_invalid_recipe")
    with path.open("rb") as stream:
        value = stream.read(limit + 1)
    if len(value) > limit:
        raise _error("fixed_stdio_invalid_recipe")
    return value


def _python_frame(stderr, source):
    """Untrusted public-case evidence. Discard every message, value and identifier."""
    header = b"Traceback (most recent call last):\n"
    _, marker, trace = stderr.rpartition(header)
    if not marker:
        return None
    line = None
    for part in trace.splitlines():
        frame = re.match(rb'^  File "/workspace/submission/main\.py", line ([1-9][0-9]{0,6}), in ', part)
        if frame:
            line = int(frame[1])
        elif part and not part.startswith((b" ", b"\t")):
            # Accept only the final exception class, never its message.
            kind = part.partition(b":")[0]
            if line and kind in assignment_admin_grader.PYTHON_RUNTIME_HINTS and line <= len(source.splitlines()):
                return kind, line
            break
    return None


class FixedStdioContainerGrader(ContainerGrader):
    """Server-owned scoring, per-case unprivileged compiler/execution containers."""

    def __init__(self, **options):
        super().__init__(**options)
        self._inspections: dict[tuple[str, int, str], Future[str | None]] = {}

    def close(self):
        with self._lifecycle_lock:
            self._closed = True
            for pending in self._inspections.values():
                pending.set_result("grader_closed")
            self._inspections.clear()
        super().close()

    def _check_image(self, image):
        """Share only an in-progress inspection. Every case still uses --pull=never."""
        checker = RunnerImageAvailabilityChecker(runtime=self.runtime, executor=self.executor)
        key = (checker.runtime, id(checker.executor), image)
        with self._lifecycle_lock:
            if self._closed:
                raise _error("grader_closed")
            pending = self._inspections.get(key)
            leader = pending is None
            if leader:
                pending = self._inspections[key] = Future()

        # Keep runtime I/O and waiting outside the lifecycle lock. Share only a
        # failure code, never exception objects, runtime output or job details.
        if leader:
            failure = "runner_image_runtime_unavailable"
            try:
                checker.check(image)
                failure = None
            except RunnerImageAvailabilityError as exc:
                failure = exc.code
            finally:
                with self._lifecycle_lock:
                    if self._inspections.pop(key, None) is not None:
                        pending.set_result(failure)
        try:
            failure = pending.result(timeout=checker.timeout_seconds)
        except FutureTimeout as exc:
            raise _error("runner_image_inspect_timeout") from exc
        if failure is not None:
            raise _error(failure)

    def grade(self, *, workspace, runner_image, max_score):
        return self._grade(workspace=workspace, runner_image=runner_image, max_score=max_score, check=None)

    def check_python_example(self, *, workspace, runner_image, max_score):
        """Report a failed run to the instructor, separate from published score fields."""
        check = {}
        result = self._grade(workspace=workspace, runner_image=runner_image, max_score=max_score, check=check)
        return result, check

    def _grade(self, *, workspace, runner_image, max_score, check):
        image = self._immutable_image(runner_image)
        # Reuse prepared-workspace checks without granting the container any
        # assessment/data mounts. A receipt cannot choose arbitrary host paths.
        self._mounts(GradeRequest.from_workspace(workspace, runner_image=image, max_score=max_score))
        root = self._mount_path(workspace.path, "workspace")
        info = root.stat()
        if not hasattr(os, "geteuid") or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise _error("fixed_stdio_input_permissions")
        assessment, dataset = workspace.assessment_path, workspace.data_path
        if assessment is None or dataset is None:
            raise _error("fixed_stdio_invalid_recipe")
        if (set(p.name for p in assessment.iterdir()) != {RECIPE_FILE, "grade.py"}
                or _regular_bytes(assessment / "grade.py", 256) != ENTRYPOINT):
            raise _error("fixed_stdio_invalid_recipe")
        recipe = _regular_bytes(assessment / RECIPE_FILE, 1024)
        fingerprint = hashlib.sha256(recipe).hexdigest()
        legacy_c = fingerprint == LEGACY_C_RECIPE_SHA256
        supports_details = recipe == RECIPE or fingerprint in {
            DETAILED_PYTHON_RECIPE_SHA256, PRE_WORKSPACE_RECIPE_SHA256, SEPARATE_CHECKS_RECIPE_SHA256,
            PRE_BUDGET_RECIPE_SHA256, PRE_STARTUP_RECIPE_SHA256, PRE_OUTPUT_LOCATION_RECIPE_SHA256,
            PRE_PARALLEL_CREATE_RECIPE_SHA256, PRE_ATTACHED_RUN_RECIPE_SHA256, PRE_SHARED_INSPECT_RECIPE_SHA256,
            PRE_COMPILED_ATTACH_RECIPE_SHA256, PRE_SINGLE_SYNTAX_RECIPE_SHA256,
        }
        if not supports_details and not legacy_c and fingerprint != FIRST_PYTHON_RECIPE_SHA256:
            raise _error("fixed_stdio_invalid_recipe")
        try:
            configuration = json.loads(_regular_bytes(dataset / "tests.json", 2 * 1024 * 1024))
            if not isinstance(configuration, dict) or set(configuration) != {"mode", "language", "tests"}:
                raise ValueError("invalid configuration")
            if legacy_c and configuration["language"] not in ("c", "cpp"):
                raise ValueError("unsupported legacy language")
            # Same bounded document contract as instructor authoring; never
            # eval/exec/import anything from assessment or submitted files.
            from .assignment_admin import _document
            validated = _document({**configuration, "negative_score": 0})
            configuration = {key: validated[key] for key in ("mode", "language", "tests")}
            expected_maximum = 10 if configuration["mode"] == "template" else sum(t["weight"] for t in configuration["tests"])
            if expected_maximum != max_score or expected_maximum <= 0:
                raise ValueError("score mismatch")
        except (ValueError, TypeError, KeyError) as exc:
            raise _error("fixed_stdio_invalid_recipe") from exc
        self._check_image(image)
        language = configuration["language"]
        filename = assignment_admin_grader.SOURCE_FILES[language]
        # The server decides which inputs are public. No frame or exception
        # class from a hidden execution may reach rubric or IDE diagnostics.
        python_details = {} if language == "python" and supports_details else None
        public_runs = ({"case"} if configuration["mode"] == "template" else {
            f"case{index}" for index, test in enumerate(configuration["tests"], 1) if test.get("public") is True
        })
        # A hard kill skips TemporaryDirectory cleanup. Keep both source and
        # case-specific input under the managed receipt, outside its immutable
        # input subdirectories, so a course purge also erases abandoned copies.
        with tempfile.TemporaryDirectory(prefix=".fixed-stdio-evaluation-", dir=root) as temporary:
            work = Path(temporary)
            source_bytes = None

            def compiler_result(compiled):
                # Only a bounded compiler location enters public feedback.
                diagnostic = compiled["stderr"].replace(
                    ("/workspace/submission/" + filename).encode(), filename.encode())
                (work / "compile.err").write_bytes(diagnostic)
                return compiled["status"], compiled["stdout"], compiled["failure"]

            def run_result(label, selected):
                if (python_details is not None and label in public_runs and selected["status"] == 1
                        and selected["failure"] is None):
                    python_details[label] = _python_frame(selected["stderr"], source_bytes)
                if (check is not None and not check and language == "python"
                        and (selected["status"] or selected["failure"])):
                    # Only normal termination can demonstrate an expected wrong answer.
                    reason = {"time_limit": "python_time_limit", "output_limit": "python_output_limit"}.get(
                        selected["failure"], "python_runtime_error")
                    check.update(reason=reason, test_number=int(label[4:] or "1"))
                return selected["status"], selected["stdout"], selected["failure"]

            def python_first(path, label, timeout, stdin):
                nonlocal source_bytes
                snapshot = _regular_bytes(path, 1024 * 1024)
                evidence = self._run_case(image, language, snapshot, stdin, "python_first", timeout, work=work)
                compiled, execution = evidence["compile"], evidence["run"]
                if (execution is None) != bool(compiled["status"] or compiled["failure"]):
                    raise _error()
                # Retain only a syntax-checked immutable snapshot in this
                # submission. A runtime error need not block other inputs.
                source_bytes = snapshot if execution is not None else None
                return compiler_result(compiled), None if execution is None else run_result(label, execution)

            def isolated_run(path, label, timeout, stdin=b""):
                nonlocal source_bytes
                if label in {"probe", "compile"}:
                    source = _regular_bytes(path, 1024 * 1024)
                    if label == "compile":
                        source_bytes = source
                    stage = "compile"
                else:
                    if source_bytes is None:
                        raise _error("fixed_stdio_invalid_recipe")
                    source, stage = source_bytes, "run"
                evidence = self._run_case(image, language, source, stdin, stage, timeout, work=work)
                if language == "python" and stage == "run":
                    return run_result(label, evidence["run"])
                compiled = evidence["compile"]
                selected = evidence["run"] if stage == "run" else compiled
                if stage == "run" and (compiled["status"] or compiled["failure"] or selected is None):
                    # Recompilation must agree with the separate compile step.
                    # Infrastructure/memory changes must not award a zero grade.
                    raise _error("fixed_stdio_recompile_failed")
                if label == "compile":
                    return compiler_result(compiled)
                if stage == "run":
                    return run_result(label, selected)
                return selected["status"], selected["stdout"], selected["failure"]

            try:
                result = assignment_admin_grader.evaluate(workspace.submission_path, configuration, work,
                    runner=isolated_run, total_seconds=120, require_full_budget=True, python_details=python_details,
                    python_first=python_first if language == "python" else None)
            except assignment_admin_grader.EvaluationBudgetExhausted as exc:
                raise _error("fixed_stdio_budget_exhausted") from exc
            except RuntimeError as exc:
                if isinstance(exc, InfrastructureGradingError):
                    raise
                raise _error("fixed_stdio_toolchain_unavailable") from exc
        return sanitize_grade_result(result, assignment_max_score=max_score)

    def _run_case(self, image, language, source, stdin, stage, seconds, *, work):
        # No writable host mount: the compiler binary and all runtime files are
        # confined to a bounded container tmpfs, destroyed after each case.
        with tempfile.TemporaryDirectory(prefix=".fixed-stdio-input-", dir=work) as temporary:
            request = Path(temporary)
            if not hasattr(os, "getuid"):
                raise _error("fixed_stdio_unsupported_server")
            owner = int(self.container_user.split(":")[0])
            if os.getuid() not in {0, owner}:
                raise _error("fixed_stdio_input_permissions")
            filename = assignment_admin_grader.SOURCE_FILES[language]
            files = {filename: source, "stdin.in": stdin, "empty.in": b"",
                "request.json": json.dumps({"language": language, "stage": stage, "seconds": max(.01, seconds)}).encode(),
                "driver.py": Path(fixed_stdio_container_driver.__file__).read_bytes()}
            for name, value in files.items():
                (request / name).write_bytes(value)
                (request / name).chmod(0o400)
                if os.getuid() == 0:
                    os.chown(request / name, owner, -1)
            if os.getuid() == 0:
                os.chown(request, owner, -1)
            request.chmod(0o500)
            try:
                raw = self._execute_case(image, request, min(30, 18 + seconds))
            finally:
                request.chmod(0o700)
            try:
                envelope = json.loads(raw)
                if not isinstance(envelope, dict) or set(envelope) != {"compile", "run"}:
                    raise ValueError("invalid evidence")
                run_only = language == "python" and stage == "run"
                if run_only and (envelope["compile"] is not None or envelope["run"] is None):
                    raise ValueError("invalid Python follow-up evidence")
                for phase in ("compile", "run"):
                    item = envelope[phase]
                    if item is None and (phase == "run" or run_only):
                        continue
                    if not isinstance(item, dict) or set(item) != {"status", "failure", "stdout", "stderr"}:
                        raise ValueError("invalid evidence")
                    if (type(item["status"]) is not int or not -255 <= item["status"] <= 255
                            or item["failure"] not in {None, "time_limit", "output_limit"}):
                        raise ValueError("invalid evidence")
                    for stream in ("stdout", "stderr"):
                        item[stream] = base64.b64decode(item[stream], validate=True)
                    if len(item["stdout"]) + len(item["stderr"]) > assignment_admin_grader.OUTPUT_LIMIT:
                        raise ValueError("unbounded evidence")
                return envelope
            except (ValueError, TypeError, KeyError, binascii.Error) as exc:
                raise _error() from exc

    def _remove_interrupted_case(self, case_label):
        """A failed run may never have owned its requested name. Never remove by name here."""
        listed = self._execute(
            (self.runtime, "ps", "--all", "--quiet", "--no-trunc",
             "--filter", f"label={self.MANAGED_LABEL}=true",
             "--filter", f"label={self.INSTANCE_LABEL}={self.instance_label}",
             "--filter", f"label={case_label}"),
            timeout_seconds=self.limits.runtime_operation_timeout_seconds,
        )
        if listed.returncode or listed.timed_out or listed.stdout_truncated or listed.stderr_truncated:
            raise _error("sandbox_cleanup_failed")
        ids = self._container_ids(listed.stdout)
        if len(ids) > 1 or (ids and len(ids[0]) != 64):
            raise _error("sandbox_cleanup_failed")
        if ids:
            error = self._remove(ids[0])
            if error:
                raise error

    def _docker_case(self, name, arguments, timeout):
        # Foreground docker run --rm waits for removal. Keep the creation
        # reservation until it returns, including interruption cleanup. This
        # holds no lifecycle mutex during I/O and prevents late starts on close.
        label = f"io.autograde.case={secrets.token_hex(16)}"
        arguments[1:2] = ["run", "--rm", "--label", label]
        with self._creating_container(name, auto_remove=True):
            try:
                execution = self._execute(arguments, timeout_seconds=timeout)
                if (execution.returncode or execution.timed_out or execution.stdout_truncated
                        or execution.stderr_truncated):
                    raise _error("fixed_stdio_execution_failed")
            except BaseException:
                # A timeout can kill the CLI before its container exits. Use
                # the unique label and immutable ID, never another job's name.
                self._remove_interrupted_case(label)
                raise
        return execution.stdout

    def _execute_case(self, image, request, timeout):
        name = self._container_name(self._name_factory())
        arguments = list(self._create_args(name=name, image=image, mounts=[(request, "/workspace/submission")]))
        # Docker's tmpfs default is noexec. Compiled binaries must execute only
        # in this disposable, size-bounded filesystem; no host path is writable.
        tmpfs_index = arguments.index("--tmpfs") + 1
        arguments[tmpfs_index] += ",exec"
        # Override image entrypoint and command with our installed fixed driver.
        index = arguments.index(image)
        # Only the supervisor runs without site initialization. The separate
        # probe, compiler and student processes keep their normal environment.
        arguments[index:] = ["--entrypoint", "/usr/local/bin/python3", image, "-I", "-B", "-S", "/workspace/submission/driver.py"]
        # Each compiler probe, compilation and input still has its own sandbox.
        # Use one foreground Docker client per sandbox, independent of language.
        if Path(self.runtime).name.casefold() in {"docker", "docker.exe"}:
            return self._docker_case(name, arguments, timeout)
        registered = cleanup_attempted = False
        try:
            with self._creating_container(name):
                registered = True
                created = self._execute(arguments, timeout_seconds=self.limits.runtime_operation_timeout_seconds)
                if created.returncode or created.timed_out or created.stdout_truncated or created.stderr_truncated:
                    raise _error("sandbox_create_failed")
            execution = self._execute((self.runtime, "start", "--attach", name), timeout_seconds=timeout)
            cleanup = self._remove(name)
            cleanup_attempted = True
            if cleanup:
                raise cleanup
            # OCI timeout/driver death is not a trustworthy student result.
            # Per-program timeout/output limits are reported inside the protocol.
            if (execution.returncode or execution.timed_out or execution.stdout_truncated
                    or execution.stderr_truncated):
                raise _error("fixed_stdio_execution_failed")
            return execution.stdout
        finally:
            if registered:
                if not cleanup_attempted:
                    self._best_effort_remove(name)
                with self._lifecycle_lock:
                    self._active_containers.discard(name)


class PortalContainerGrader(FixedStdioContainerGrader):
    """Route immutable fixed recipes; preserve explicit custom OCI assignments."""

    def grade(self, *, workspace, runner_image, max_score):
        if workspace.assessment_path and (workspace.assessment_path / RECIPE_FILE).exists():
            return super().grade(workspace=workspace, runner_image=runner_image, max_score=max_score)
        return ContainerGrader.grade(self, workspace=workspace, runner_image=runner_image, max_score=max_score)
