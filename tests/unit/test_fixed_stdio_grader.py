import base64
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import stat
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from autograde import assignment_admin_grader, fixed_stdio_container_driver
from autograde.fixed_stdio_grader import FixedStdioContainerGrader, PortalContainerGrader, write_recipe
from autograde.platform_grader import InfrastructureGradingError, ProcessResult
from autograde.workspace import PreparedWorkspace


IMAGE = "example.invalid/toolchain@sha256:" + "ab" * 32
LEGACY_C_RECIPE = (
    b'{"backend_sha256":"d43a6313c7e45598dfc6a77c2ef36e634d2e30abaa8ca77a19b15f4ab68c7363",'
    b'"contract":"autograde.fixed-stdio","driver_sha256":"b9bb5385a68b44fa30a56e7fb999f4047b935fdaf367e8b365231184d5ff0ddf",'
    b'"evaluator_sha256":"f58bca50b1bcb6863aba8cd9d37f5b8084bcc30f35a74fe0e5409a3ffcb7bc94","version":1}\n'
)
FIRST_PYTHON_RECIPE = (
    b'{"backend_sha256":"634739f23536312013cb5db967a6021791e2681585947685b74d00add83b91f5",'
    b'"contract":"autograde.fixed-stdio","driver_sha256":"9a8bb1a5bc7db7b7f8d4c9cdf055a30609cd8d80a68b0fbe30cf48e5ed9c8ed8",'
    b'"evaluator_sha256":"c8602307c29332034b25a06008f69f4a410afe837c343945202f3a8ead7ee3c0","version":1}\n'
)
PRE_WORKSPACE_RECIPE = (
    b'{"backend_sha256":"c3df7e5f24d5524f7c338310f94c9d29ff008ffea4dcf3d8b1611f4df7501786",'
    b'"contract":"autograde.fixed-stdio","driver_sha256":"d40855ced597184a6f6400064c684e2ea514fa583888a587b7c5e6e7caf17a88",'
    b'"evaluator_sha256":"d5e90ba2cae5ff33fd83a1dad9d39c288d0361d67c8722be600c630ae5c214d0","version":1}\n'
)
FILENAMES = {"c": "main.c", "cpp": "main.cpp", "python": "main.py"}
R95_RECIPE = (
    b'{"backend_sha256":"453669cb602f5ca449ca34d7d11abf22cb2210a855f00289d6d7a1967995bcae",'
    b'"contract":"autograde.fixed-stdio","driver_sha256":"d40855ced597184a6f6400064c684e2ea514fa583888a587b7c5e6e7caf17a88",'
    b'"evaluator_sha256":"d5e90ba2cae5ff33fd83a1dad9d39c288d0361d67c8722be600c630ae5c214d0","version":1}\n'
)
PRE_BUDGET_RECIPE = (
    b'{"backend_sha256":"6ce50853851239a5406bcfd774a6e5a99c5b0f84d39e2f47e820c627cd51d4ee",'
    b'"contract":"autograde.fixed-stdio","driver_sha256":"a89e4f144ccd60c89ed257835a69501ae8d8d8431ff4159c801a56b57ef47fba",'
    b'"evaluator_sha256":"abe579c676c00bcdda72fbd8a63d5639db52974416b7e0bf4727a45e93365b44","version":1}\n'
)
PRE_STARTUP_RECIPE = (
    b'{"backend_sha256":"213fa46eea9b4afaee6043a62ea21a2f728bdf4a89f2130472d8852e83e57dd6",'
    b'"contract":"autograde.fixed-stdio","driver_sha256":"a89e4f144ccd60c89ed257835a69501ae8d8d8431ff4159c801a56b57ef47fba",'
    b'"evaluator_sha256":"ccadc10e8e25bffd04af2e7ffb65a29c1bc8e287f0459c9016fe072fb4d91a14","version":1}\n'
)
PRE_OUTPUT_LOCATION_RECIPE = (
    b'{"backend_sha256":"b534ac90e5359ec443c3fb9dc25a1cc2ab4517868cd0b19f70ee210f2072e9c5",'
    b'"contract":"autograde.fixed-stdio","driver_sha256":"d43286254c5057bf0408caa6dd57d739ba9d6f40bd9b5e4f6cb771b995916770",'
    b'"evaluator_sha256":"ccadc10e8e25bffd04af2e7ffb65a29c1bc8e287f0459c9016fe072fb4d91a14","version":1}\n'
)


R104938_RECIPE = (Path(__file__).parents[1] / "fixtures/fixed-stdio-104938.json").read_bytes()
R104945_RECIPE = (Path(__file__).parents[1] / "fixtures/fixed-stdio-104945.json").read_bytes()
R104959_RECIPE = (Path(__file__).parents[1] / "fixtures/fixed-stdio-104959.json").read_bytes()
R104960_RECIPE = (Path(__file__).parents[1] / "fixtures/fixed-stdio-104960.json").read_bytes()
R104948_RECIPE = (
    b'{"backend_sha256":"b1292f36c4cb73c19fbcbb78f53ccb38b25973aa2b4fa2f13ef174fff0660541",'
    b'"contract":"autograde.fixed-stdio","driver_sha256":"d43286254c5057bf0408caa6dd57d739ba9d6f40bd9b5e4f6cb771b995916770",'
    b'"evaluator_sha256":"e8d5926b7d46aa3cd6cd6637d5245e3813a710498208aee55bd1b119b1526e5b","version":1}\n'
)


def phase(output=b"", status=0, failure=None):
    return {"status": status, "failure": failure,
            "stdout": base64.b64encode(output).decode(), "stderr": ""}


class Executor:
    def __init__(self, output=b"Hello, World!\n", *, failure=None):
        self.output, self.failure, self.calls, self.requests = output, failure, [], []

    def run(self, argv, **_limits):
        self.calls.append(tuple(argv))
        if argv[1:3] == ("image", "inspect"):
            return ProcessResult(0, json.dumps({"RepoDigests": [IMAGE], "Os": "linux"}).encode())
        if argv[1] in {"create", "run"}:
            mounts = [argv[i + 1] for i, arg in enumerate(argv) if arg == "--mount"]
            assert len(mounts) == 1 and mounts[0].endswith(",dst=/workspace/submission,readonly")
            folder = Path(mounts[0].split("src=", 1)[1].split(",dst=", 1)[0])
            files = {p.name: p.read_bytes() for p in folder.iterdir()}
            request = json.loads(files["request.json"])
            assert set(files) == {FILENAMES[request["language"]], "stdin.in", "empty.in", "request.json", "driver.py"}
            assert b"secret-expected-output" not in b"".join(files.values())
            self.requests.append(request)
            if argv[1] == "create":
                return ProcessResult(0, b"container-id")
        if argv[1] in {"start", "run"}:
            if self.failure:
                return self.failure
            stage = self.requests[-1]["stage"]
            follow_up = self.requests[-1]["language"] == "python" and stage == "run"
            return ProcessResult(0, json.dumps({"compile": None if follow_up else phase(),
                "run": phase(self.output) if stage in {"python_first", "run"} else None}).encode())
        if argv[1] in {"rm", "ps"}:
            return ProcessResult(0)
        raise AssertionError(argv)


def workspace(tmp_path, *, direct=False, language="c"):
    root = tmp_path / "workspace"
    for role in ("submission", "assessment", "data"):
        (root / role).mkdir(parents=True)
    root.chmod(0o700)
    (root / "submission" / FILENAMES[language]).write_text(
        "raise AssertionError('never run on host')" if language == "python" else "int main(void){return 0;}")
    write_recipe(root / "assessment")
    config = {"mode": "direct" if direct else "template", "language": language, "tests": []}
    if direct:
        config["tests"] = [{"input": "current input", "output": "secret-expected-output", "weight": 10,
            "public": False, "hint": "Check the case", "evaluation": "Compare the output"}]
    (root / "data/tests.json").write_text(json.dumps(config))
    return PreparedWorkspace("id", root, root / "submission", root / "manifest.json", "a" * 64, 1, 1, 26,
        root / "assessment", root / "data", "b" * 64, "c" * 64)


def no_host_code(*_args, **_kwargs):
    raise AssertionError("untrusted code must never execute on the server")


@pytest.mark.parametrize("language", ["c", "cpp", "python"])
@pytest.mark.parametrize("runtime", ["docker", "podman"])
def test_fixed_recipe_runs_every_phase_in_disposable_containers(tmp_path, monkeypatch, language, runtime):
    executor = Executor()
    monkeypatch.setattr(assignment_admin_grader, "run", no_host_code)
    monkeypatch.setattr(assignment_admin_grader.shutil, "which", no_host_code)
    grader = PortalContainerGrader(executor=executor, runtime=runtime)
    result = grader.grade(workspace=workspace(tmp_path, language=language), runner_image=IMAGE, max_score=10)
    assert result.score == 10
    assert all(item["language"] == language for item in executor.requests)
    expected = ["python_first"] if language == "python" else ["compile", "compile", "run"]
    assert [item["stage"] for item in executor.requests] == expected
    creates = [call for call in executor.calls if call[1] in {"create", "run"}]
    assert len(creates) == len(expected)
    for argv in creates:
        assert argv[-4:] == ("-I", "-B", "-S", "/workspace/submission/driver.py")
        assert "--pull=never" in argv and "--read-only" in argv
        if runtime == "docker":
            assert "--log-driver=none" in argv
        assert argv[argv.index("--network") + 1] == "none"
        assert argv[argv.index("--cap-drop") + 1] == "ALL"
        assert argv[argv.index("--user") + 1].split(":")[0] != "0"
        assert "no-new-privileges:true" in argv
        assert argv[argv.index("--tmpfs") + 1].endswith(",exec")
        assert "/workspace/assessment" not in " ".join(argv)
        assert "/workspace/data" not in " ".join(argv)
    names = [argv[argv.index("--name") + 1] for argv in creates]
    assert len(set(names)) == len(expected)
    if runtime == "docker":
        assert [call[1] for call in executor.calls] == ["image"] + ["run"] * len(expected)
        assert all(argv[2:4] == ("--rm", "--label") for argv in creates)
        assert len({argv[4] for argv in creates if argv[4].startswith("io.autograde.case=")}) == len(expected)
    else:
        assert [call[1] for call in executor.calls] == ["image"] + ["create", "start", "rm"] * len(expected)
        assert [call[-1] for call in executor.calls if call[1] == "rm"] == names
    assert not grader.active_container_names


class PausedInspection(Executor):
    """Hold only the first inspect call. Never contact a real runtime."""

    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()
        self.error = None

    def run(self, argv, **limits):
        if argv[1] == "image":
            self.calls.append(tuple(argv))
            if not self.started.is_set():
                self.started.set()
                assert self.release.wait(5)
                if self.error:
                    raise self.error
            return ProcessResult(0, json.dumps({"RepoDigests": [argv[-1]], "Os": "linux"}).encode())
        return super().run(argv, **limits)


@pytest.mark.parametrize("outcome", ["ok", "failed", "interrupted", "closed"])
def test_only_simultaneous_jobs_share_image_inspection(tmp_path, monkeypatch, outcome):
    class Interrupted(BaseException):
        pass

    executor = PausedInspection()
    if outcome == "failed":
        executor.error = OSError("private runtime detail")
    if outcome == "interrupted":
        executor.error = Interrupted()
    grader = PortalContainerGrader(executor=executor)
    jobs = [workspace(tmp_path / str(index), language="python") for index in range(2)]
    joined = threading.Event()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(grader.grade, workspace=jobs[0], runner_image=IMAGE, max_score=10)
        try:
            assert executor.started.wait(2)
            pending, = grader._inspections.values()
            result = pending.result

            def observed_wait(timeout):
                joined.set()
                return result(timeout=timeout)

            monkeypatch.setattr(pending, "result", observed_wait)
            second = pool.submit(grader.grade, workspace=jobs[1], runner_image=IMAGE, max_score=10)
            assert joined.wait(2)
            if outcome == "closed":
                grader.close()
                assert second.exception(timeout=2).code == "grader_closed"
                assert not first.done()
        finally:
            executor.release.set()
        if outcome == "ok":
            assert first.result(timeout=2).score == second.result(timeout=2).score == 10
            assert [call[1] for call in executor.calls] == ["image", "run", "run"]
            assert all("--pull=never" in call for call in executor.calls[1:])
            assert len({call[call.index("--name") + 1] for call in executor.calls[1:]}) == 2
        else:
            expected = "grader_closed" if outcome == "closed" else "runner_image_runtime_unavailable"
            for job in (first, second):
                if job is first and outcome == "interrupted":
                    with pytest.raises(Interrupted):
                        job.result(timeout=2)
                    continue
                with pytest.raises(InfrastructureGradingError) as caught:
                    job.result(timeout=2)
                assert caught.value.code == expected
                assert "private runtime detail" not in str(caught.value)
            assert [call[1] for call in executor.calls] == ["image"]
    assert not grader._inspections
    if outcome == "closed":
        with pytest.raises(InfrastructureGradingError) as caught:
            grader._check_image(IMAGE)
        assert caught.value.code == "grader_closed" and len(executor.calls) == 1
    else:
        grader._check_image(IMAGE)
        assert sum(call[1] == "image" for call in executor.calls) == 2


def test_inspection_wait_is_bounded_and_timeout_does_not_cancel_the_owner(monkeypatch):
    executor = PausedInspection()
    grader = PortalContainerGrader(executor=executor)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(grader._check_image, IMAGE)
        try:
            assert executor.started.wait(2)
            pending, = grader._inspections.values()
            wait = pending.result

            def expire(timeout):
                assert 0 < timeout <= 15
                return wait(timeout=0)

            with monkeypatch.context() as patch:
                patch.setattr(pending, "result", expire)
                with pytest.raises(InfrastructureGradingError) as caught:
                    grader._check_image(IMAGE)
                assert caught.value.code == "runner_image_inspect_timeout"
                assert not pending.done() and len(executor.calls) == 1
        finally:
            executor.release.set()
        first.result(timeout=2)
    assert not grader._inspections


@pytest.mark.parametrize("different", ["grader", "runtime", "executor", "image"])
def test_image_inspection_is_specific_to_grader_runtime_executor_and_digest(different):
    executor = PausedInspection()
    grader = PortalContainerGrader(executor=executor)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(grader._check_image, IMAGE)
        try:
            assert executor.started.wait(2)
            target = PortalContainerGrader(executor=executor) if different == "grader" else grader
            if different == "runtime":
                target.runtime = "podman"
            if different == "executor":
                target.executor = Executor()
            image = IMAGE.replace("ab" * 32, "cd" * 32) if different == "image" else IMAGE
            pool.submit(target._check_image, image).result(timeout=2)
            assert target.executor.calls[-1][0] == target.runtime
            assert target.executor.calls[-1][-1] == image
            assert len(target.executor.calls) == (1 if different == "executor" else 2)
        finally:
            executor.release.set()
        first.result(timeout=2)
    assert not grader._inspections


def timed_executor(monkeypatch, wall_seconds):
    """Charge fake container overhead only to the evaluator's wall clock."""
    class TimedExecutor(Executor):
        elapsed = 0

        def run(self, argv, **limits):
            result = super().run(argv, **limits)
            if argv[1] in {"rm", "run"}:
                self.elapsed += wall_seconds
            return result

    executor = TimedExecutor()
    monkeypatch.setattr(assignment_admin_grader, "time", SimpleNamespace(monotonic=lambda: executor.elapsed))
    return executor


@pytest.mark.parametrize("validation", [True, False], ids=["teacher", "submission"])
@pytest.mark.parametrize("wall_seconds,started", [(0.75, 50), (2.43, 49), (2.51, 48), (3.1, 39)])
def test_container_overhead_never_shortens_or_scores_missing_python_cases(
        tmp_path, monkeypatch, validation, wall_seconds, started):
    job = workspace(tmp_path, direct=True, language="python")
    tests = [{"input": str(index), "output": "Hello, World!\n", "weight": 2} for index in range(50)]
    (job.data_path / "tests.json").write_text(json.dumps({"mode": "direct", "language": "python", "tests": tests}))
    executor = timed_executor(monkeypatch, wall_seconds)
    grader = PortalContainerGrader(executor=executor)
    run = grader.check_python_example if validation else grader.grade
    if started < len(tests):
        with pytest.raises(InfrastructureGradingError) as error:
            run(workspace=job, runner_image=IMAGE, max_score=100)
        assert error.value.code == "fixed_stdio_budget_exhausted"
    else:
        answer = run(workspace=job, runner_image=IMAGE, max_score=100)
        assert (answer[0] if validation else answer).score == 100
    assert len(executor.requests) == started
    assert all(request["seconds"] == 2 for request in executor.requests)
    assert not grader.active_container_names and not list(job.path.glob(".fixed-stdio-*"))


@pytest.mark.parametrize("language", ["c", "cpp"])
@pytest.mark.parametrize("wall_seconds,started", [(106, 1), (59.5, 2)])
def test_compiled_languages_also_get_full_compile_and_run_limits(
        tmp_path, monkeypatch, language, wall_seconds, started):
    job = workspace(tmp_path, language=language)
    executor = timed_executor(monkeypatch, wall_seconds)
    with pytest.raises(InfrastructureGradingError) as error:
        PortalContainerGrader(executor=executor).grade(workspace=job, runner_image=IMAGE, max_score=10)
    assert error.value.code == "fixed_stdio_budget_exhausted"
    assert [request["seconds"] for request in executor.requests] == [15] * started


def test_completed_python_example_survives_slow_final_teardown(tmp_path, monkeypatch):
    job = workspace(tmp_path, language="python")
    executor = timed_executor(monkeypatch, 121)
    outcome = PortalContainerGrader(executor=executor).grade(workspace=job, runner_image=IMAGE, max_score=10)
    assert outcome.score == 10 and len(executor.requests) == 1


def test_private_inputs_stay_under_only_their_workspace_and_are_cleaned(tmp_path):
    prepared = workspace(tmp_path, language="python", direct=True)
    class ContainedExecutor(Executor):
        def run(self, argv, **limits):
            if argv[1] in {"create", "run"}:
                mount = argv[argv.index("--mount") + 1]
                request = Path(mount.split("src=", 1)[1].split(",dst=", 1)[0])
                assert request.parent.parent == prepared.path.resolve()
                assert request.parent.name.startswith(".fixed-stdio-evaluation-")
                assert request.name.startswith(".fixed-stdio-input-")
                assert stat.S_IMODE(request.parent.stat().st_mode) == 0o700
                assert stat.S_IMODE(request.stat().st_mode) == 0o500
                assert all(stat.S_IMODE(item.stat().st_mode) == 0o400 for item in request.iterdir())
            return super().run(argv, **limits)

    executor = ContainedExecutor()
    result = PortalContainerGrader(executor=executor).grade(workspace=prepared, runner_image=IMAGE, max_score=10)
    assert [request["stage"] for request in executor.requests] == ["python_first"] and result.score == 0
    assert not list(prepared.path.glob(".fixed-stdio-*"))


def test_never_stage_private_inputs_in_a_shared_writable_workspace(tmp_path):
    prepared = workspace(tmp_path, language="python")
    prepared.path.chmod(0o770)
    executor = Executor()
    with pytest.raises(InfrastructureGradingError):
        PortalContainerGrader(executor=executor).grade(workspace=prepared, runner_image=IMAGE, max_score=10)
    assert not executor.calls and not list(prepared.path.glob(".fixed-stdio-*"))


@pytest.mark.parametrize("language", ["c", "cpp"])
def test_exact_previous_recipe_remains_compatible_with_published_c_assignments(tmp_path, language):
    prepared = workspace(tmp_path, language=language)
    (prepared.assessment_path / "fixed-stdio.json").write_bytes(LEGACY_C_RECIPE)
    result = PortalContainerGrader(executor=Executor()).grade(workspace=prepared, runner_image=IMAGE, max_score=10)
    assert result.score == 10


@pytest.mark.parametrize("language,recipe", [("python", LEGACY_C_RECIPE), ("cpp", LEGACY_C_RECIPE.rstrip())])
def test_previous_recipe_cannot_be_repurposed_or_modified(tmp_path, language, recipe):
    prepared = workspace(tmp_path, language=language)
    (prepared.assessment_path / "fixed-stdio.json").write_bytes(recipe)
    executor = Executor()
    with pytest.raises(InfrastructureGradingError):
        PortalContainerGrader(executor=executor).grade(workspace=prepared, runner_image=IMAGE, max_score=10)
    assert not executor.calls


def test_python_has_no_local_syntax_check_or_execution_path(tmp_path, monkeypatch):
    monkeypatch.setattr(assignment_admin_grader, "run", no_host_code)
    monkeypatch.setattr(assignment_admin_grader.shutil, "which", no_host_code)
    prepared = workspace(tmp_path, language="python")
    with pytest.raises(RuntimeError, match="isolated_grading_required"):
        assignment_admin_grader.evaluate(prepared.submission_path, {"language": "python", "mode": "template"}, tmp_path)
    assert not (tmp_path / "main.py").exists()


def test_python_driver_rejects_incompatible_runtime_before_checking_source(tmp_path, monkeypatch):
    (tmp_path / "request.json").write_text('{"language":"python","stage":"compile","seconds":2}')
    monkeypatch.setattr(fixed_stdio_container_driver, "ROOT", tmp_path)
    monkeypatch.setattr(fixed_stdio_container_driver.sys, "version_info", (3, 11, 0))
    monkeypatch.setattr(fixed_stdio_container_driver, "execute", no_host_code)
    with pytest.raises(RuntimeError, match="python_3_12_required"):
        fixed_stdio_container_driver.main()


@pytest.mark.parametrize("language", ["c", "cpp", "python"])
@pytest.mark.parametrize("recipe", [R95_RECIPE, PRE_BUDGET_RECIPE, PRE_STARTUP_RECIPE, PRE_OUTPUT_LOCATION_RECIPE,
                                    R104938_RECIPE, R104945_RECIPE, R104948_RECIPE, R104959_RECIPE, R104960_RECIPE],
                         ids=["r95", "pre_budget", "r104920", "r104929", "r104938", "r104945", "r104948", "r104959", "r104960"])
def test_exact_published_recipe_can_grade_after_upgrading(tmp_path, language, recipe):
    job = workspace(tmp_path, language=language)
    (job.assessment_path / "fixed-stdio.json").write_bytes(recipe)
    executor = Executor()
    score = PortalContainerGrader(executor=executor).grade(workspace=job, runner_image=IMAGE, max_score=10)
    assert score.score == 10
    assert [r["stage"] for r in executor.requests] == (
        ["python_first"] if language == "python" else ["compile", "compile", "run"])


@pytest.mark.parametrize("recipe", [R104948_RECIPE, R104959_RECIPE, R104960_RECIPE], ids=["r104948", "r104959", "r104960"])
def test_modified_previous_recipe_rejected_before_image_check(tmp_path, recipe):
    job = workspace(tmp_path, language="python")
    (job.assessment_path / "fixed-stdio.json").write_bytes(recipe.rstrip())
    executor = Executor()
    with pytest.raises(InfrastructureGradingError) as caught:
        PortalContainerGrader(executor=executor).grade(workspace=job, runner_image=IMAGE, max_score=10)
    assert caught.value.code == "fixed_stdio_invalid_recipe"
    assert not executor.calls


@pytest.mark.parametrize("changed", ["backend_sha256", "evaluator_sha256", "driver_sha256"])
def test_mixed_old_and_new_recipes_are_refused_before_launch(tmp_path, changed):
    job = workspace(tmp_path, language="python")
    path = job.assessment_path / "fixed-stdio.json"
    recipe = json.loads(R95_RECIPE)
    recipe[changed] = json.loads(path.read_bytes())[changed]
    path.write_bytes((json.dumps(recipe, sort_keys=True, separators=(",", ":")) + "\n").encode())
    executor = Executor()
    with pytest.raises(InfrastructureGradingError):
        PortalContainerGrader(executor=executor).grade(workspace=job, runner_image=IMAGE, max_score=10)
    assert executor.calls == []


@pytest.mark.parametrize("stop", ["probe", "syntax", "run"])
def test_first_python_case_runs_separate_limited_processes_in_order(tmp_path, monkeypatch, stop):
    (tmp_path / "request.json").write_text('{"language":"python","stage":"python_first","seconds":4}')
    monkeypatch.setattr(fixed_stdio_container_driver, "ROOT", tmp_path)
    monkeypatch.setattr(fixed_stdio_container_driver.sys, "version_info", (3, 12, 0))
    calls = []

    def execute(args, seconds, stdin_path):
        assert args[1:5] == ["-I", "-B", "-X", "utf8"]
        assert "-S" not in args
        calls.append((seconds, Path(stdin_path).name))
        if len(calls) == 1:
            assert args[-2] == "-c" and "compile(" in args[-1] and "pass" in args[-1]
            return phase(status=int(stop == "probe"))
        if len(calls) == 2:
            assert args[-1] == "--check-python"
            return phase(status=int(stop == "syntax"))
        assert args[-1] == str(tmp_path / "main.py")
        return phase(b"ok")

    monkeypatch.setattr(fixed_stdio_container_driver, "execute", execute)
    if stop == "probe":
        with pytest.raises(RuntimeError, match="toolchain_unavailable"):
            fixed_stdio_container_driver.main()
        assert calls == [(15, "empty.in")]
    else:
        result = fixed_stdio_container_driver.main()
        assert calls == [(15, "empty.in"), (15, "empty.in")] + ([(2, "stdin.in")] if stop == "run" else [])
        assert result["run"] == (phase(b"ok") if stop == "run" else None)


@pytest.mark.parametrize("syntax,execution", [(0, None), (1, phase(b"ok"))])
def test_inconsistent_first_case_is_an_infrastructure_error(tmp_path, syntax, execution):
    class Broken(Executor):
        def run(self, argv, **kwargs):
            if argv[1] == "run":
                self.calls.append(argv)
                return ProcessResult(0, json.dumps({"compile": phase(status=syntax), "run": execution}).encode())
            return super().run(argv, **kwargs)

    job = workspace(tmp_path, language="python")
    executor = Broken()
    with pytest.raises(InfrastructureGradingError) as error:
        PortalContainerGrader(executor=executor).grade(workspace=job, runner_image=IMAGE, max_score=10)
    assert error.value.code == "fixed_stdio_protocol_error"
    assert executor.calls[-1][1:3] == ("run", "--rm")
    assert not list(job.path.glob(".fixed-stdio-*"))


@pytest.mark.parametrize("runtime", ["docker", "podman"])
def test_python_uses_exactly_one_fresh_container_for_each_input_even_when_inputs_repeat(tmp_path, runtime):
    job = workspace(tmp_path, language="python", direct=True)
    tests = [{"weight": 2, "public": False, "input": value, "output": "ok"}
             for value in ("alpha", "beta", "alpha", "gamma", "delta")]
    (job.data_path / "tests.json").write_text(json.dumps({"language": "python", "mode": "direct", "tests": tests}))
    inputs, names = [], []

    class PerInput(Executor):
        def run(self, argv, **kwargs):
            if argv[1] in {"create", "run"}:
                folder = Path(argv[argv.index("--mount") + 1].split("src=", 1)[1].split(",dst=", 1)[0])
                inputs.append((folder / "stdin.in").read_text())
                names.append(argv[argv.index("--name") + 1])
                assert (folder / "main.py").read_bytes() == (job.submission_path / "main.py").read_bytes()
            return super().run(argv, **kwargs)

    executor = PerInput(output=b"ok")
    with PortalContainerGrader(runtime=runtime, executor=executor) as grader:
        grade = grader.grade(workspace=job, runner_image=IMAGE, max_score=10)
    assert inputs == [case["input"] for case in tests]
    assert [req["stage"] for req in executor.requests] == ["python_first"] + ["run"] * 4
    assert len(set(names)) == 5
    if runtime == "podman":
        assert [call[-1] for call in executor.calls if call[1] == "rm"] == names
        assert [call[1] for call in executor.calls] == ["image"] + ["create", "start", "rm"] * 5
    else:
        assert [call[1] for call in executor.calls] == ["image"] + ["run"] * 5
        assert all(call[2] == "--rm" for call in executor.calls[1:])
        assert len({call[4] for call in executor.calls[1:] if call[4].startswith("io.autograde.case=")}) == 5
    assert grade.score == 10


def test_checked_python_source_is_frozen_only_until_the_next_submission(tmp_path):
    job = workspace(tmp_path, language="python", direct=True)
    (job.assessment_path / "fixed-stdio.json").write_bytes(R104960_RECIPE)
    source = job.submission_path / "main.py"
    source.write_bytes(b"# first")
    cases = [{"weight": 5, "input": value, "output": "ok"} for value in ("a", "b")]
    (job.data_path / "tests.json").write_text(json.dumps(dict(mode="direct", language="python", tests=cases)))
    observed = []

    class Changed(Executor):
        def run(self, argv, **kwargs):
            result = super().run(argv, **kwargs)
            if argv[1] == "run":
                folder = Path(argv[argv.index("--mount") + 1].split("src=", 1)[1].split(",dst=", 1)[0])
                observed.append(((folder / "main.py").read_bytes(), self.requests[-1]["stage"]))
                if len(observed) == 1:
                    source.write_bytes(b"# second")
                    return ProcessResult(0, json.dumps(dict(compile=phase(), run=phase(status=1))).encode())
            return result

    with PortalContainerGrader(executor=Changed(output=b"ok")) as grader:
        assert grader.grade(workspace=job, runner_image=IMAGE, max_score=10).score == 5
        assert grader.grade(workspace=job, runner_image=IMAGE, max_score=10).score == 10
    assert observed == [(value, stage) for value in (b"# first", b"# second") for stage in ("python_first", "run")]


@pytest.mark.parametrize("compiled,execution", [
    (None, None), (phase(), phase(b"ok")), (phase(status=1), None), (None, phase(status=True)),
])
def test_python_follow_up_accepts_only_complete_run_evidence(tmp_path, compiled, execution):
    class Broken(Executor):
        def run(self, argv, **kwargs):
            result = super().run(argv, **kwargs)
            if argv[1] == "run":
                return ProcessResult(0, json.dumps({"compile": compiled, "run": execution}).encode())
            return result

    with PortalContainerGrader(executor=Broken()) as grader, pytest.raises(InfrastructureGradingError) as caught:
        grader._run_case(IMAGE, "python", b"pass", b"", "run", 2, work=tmp_path)
    assert caught.value.code == "fixed_stdio_protocol_error"
    assert not list(tmp_path.iterdir())


def _python_feedback(tmp_path, monkeypatch, *, errors=(), output=b"", failure=None, compile_error=b"",
                     public=True, template=False, recipe=None, validation=False, cases=None):
    """Exercise the installed evaluator against bounded, synthetic execution evidence."""
    prepared = workspace(tmp_path, language="python", direct=not template)
    (prepared.submission_path / "main.py").write_bytes(b"# synthetic\n" * 7)
    if recipe:
        (prepared.assessment_path / "fixed-stdio.json").write_bytes(recipe)
    if not template:
        count = len(errors) or 1
        tests = cases or [{"weight": 10 / count, "public": public, "input": "x\n", "output": "answer\n",
                           "hint": "수업 보충 설명", "evaluation": "함수 호출"} for _ in range(count)]
        (prepared.data_path / "tests.json").write_text(json.dumps({
            "mode": "direct", "language": "python", "tests": tests}))
    runs = iter(errors)

    def run_case(_image, _language, source, _stdin, stage, _timeout, *, work):
        assert work.parent == prepared.path.resolve()
        syntax = compile_error if source != b"pass\n" else b""
        compiled = {"status": int(bool(syntax)), "stdout": b"", "stderr": syntax, "failure": None}
        execution = None
        if stage in {"run", "python_first"} and not syntax:
            stderr = next(runs, b"")
            execution = {"status": int(bool(stderr)), "stdout": output, "stderr": stderr, "failure": failure}
        return {"compile": None if stage == "run" else compiled, "run": execution}

    with PortalContainerGrader(executor=Executor()) as grader:
        monkeypatch.setattr(grader, "_run_case", run_case)
        run = grader.check_python_example if validation else grader.grade
        return run(workspace=prepared, runner_image=IMAGE, max_score=10)


def _trace(kind=b"NameError", line=b"2", filename=b"/workspace/submission/main.py"):
    return (b'Traceback (most recent call last):\n  File "/workspace/submission/main.py", line 1, in <module>\n'
            b'  File "' + filename + b'", line ' + line + b', in PRIVATE_FUNCTION\n'
            b'    raise PRIVATE_EXCEPTION\n' + kind + b': NEVER_FORWARD\n')


@pytest.mark.parametrize("error,hint", [
    (b"TabError", "탭"), (b"IndentationError", "한 단계"), (b"MissingColon", "콜론"),
    (b"UnclosedBracket", "괄호"), (b"UnclosedString", "따옴표"),
    (b"HOST_PRIVATE", "Python 3.12"),
])
def test_python_compile_categories_are_static_and_reported_once(tmp_path, monkeypatch, error, hint):
    result = _python_feedback(tmp_path, monkeypatch, compile_error=b"main.py:2:4: error: " + error + b"\n")
    diagnostic, = result.diagnostics
    assert (diagnostic["line"], diagnostic["column"]) == (2, 4)
    assert hint in diagnostic["message"] and hint in result.rubric["compile"]["hint"]
    assert result.rubric["case_1"]["status"] == "blocked"
    assert "HOST_PRIVATE" not in json.dumps(result.as_dict())


@pytest.mark.parametrize("kind,hint", [
    (b"NameError", "대소문자"), (b"UnboundLocalError", "분기"), (b"ValueError", "int()"),
    (b"TypeError", "자료형"), (b"EOFError", "split()"), (b"IndexError", "인덱스"),
    (b"KeyError", "딕셔너리"), (b"ZeroDivisionError", "나머지"), (b"AttributeError", "메서드"),
    (b"RecursionError", "재귀"), (b"ModuleNotFoundError", "표준 라이브러리"),
])
def test_python_only_publishes_allowlisted_category_and_bounded_location(tmp_path, monkeypatch, kind, hint):
    result = _python_feedback(tmp_path, monkeypatch, errors=[_trace(kind)] * 2)
    assert result.score == 0
    diagnostic, = result.diagnostics
    assert diagnostic["code"] == "python_" + kind.decode()
    assert hint in diagnostic["message"] and "수업 보충 설명" not in diagnostic["message"]
    assert (diagnostic["path"], diagnostic["line"]) == ("main.py", 2)
    for index in (1, 2):
        item = result.rubric[f"case_{index}"]
        assert item["line"] == 2 and "column" not in item
        assert hint in item["hint"] and "수업 보충 설명" in item["hint"]
        assert "함수 호출" in item["feedback"] and kind.decode() in item["feedback"]
    for private in ("PRIVATE", "NEVER_FORWARD", "/workspace", "Traceback"):
        assert private not in json.dumps(result.as_dict())


@pytest.mark.parametrize("params", [
    {"public": False}, {"recipe": FIRST_PYTHON_RECIPE}, {"failure": "time_limit"},
    {"failure": "output_limit"}, {"errors": [_trace(kind=b"ArbitraryError")]},
    {"errors": [_trace(line=b"8")]}, {"errors": [b"not a traceback"]},
    {"errors": [b'Traceback (most recent call last):\n  File "/etc/main.py", line 2, in foo\nNameError: x\n']},
])
def test_no_python_location_for_hidden_legacy_failed_or_ambiguous_evidence(tmp_path, monkeypatch, params):
    result = _python_feedback(tmp_path, monkeypatch, **({"errors": [_trace()]} | params))
    item = result.rubric["case_1"]
    assert result.score == 0 and not result.diagnostics
    assert item["status"] == "failed" and "수업 보충 설명" in item["hint"]
    assert not {"path", "line", "column"} & item.keys()
    assert "NameError" not in json.dumps(result.as_dict())


def test_editor_diagnostics_are_capped_independently_of_item_feedback(tmp_path, monkeypatch):
    result = _python_feedback(tmp_path, monkeypatch, errors=[_trace(line=str(i).encode()) for i in range(1, 8)])
    assert [d["line"] for d in result.diagnostics] == [1, 2, 3, 4, 5]
    assert result.rubric["case_7"]["line"] == 7


def test_template_runtime_failure_keeps_existing_partial_credit(tmp_path, monkeypatch):
    result = _python_feedback(tmp_path, monkeypatch, errors=[_trace()], template=True)
    assert result.score == 2 and result.rubric["execution"]["line"] == 2
    assert result.rubric["output"]["status"] == "blocked"


@pytest.mark.parametrize("params,reason", [
    ({"failure": "time_limit"}, "python_time_limit"),
    ({"failure": "output_limit"}, "python_output_limit"),
    ({"errors": [_trace()]}, "python_runtime_error"),
    ({"output": b"ordinary wrong answer\n"}, None),
])
def test_validation_distinguishes_zero_score_from_crash_without_changing_student_result(tmp_path, monkeypatch, params, reason):
    result, issue = _python_feedback(tmp_path, monkeypatch, public=False, validation=True, **params)
    assert issue == ({"reason": reason, "test_number": 1} if reason else {})
    assert result.score == 0 and result.rubric["case_1"]["status"] == "failed"
    assert not result.diagnostics and "test_number" not in json.dumps(result.as_dict())


@pytest.mark.parametrize("public", [True, False])
def test_previous_detailed_recipe_preserves_public_error_locations_only(tmp_path, monkeypatch, public):
    recipe = (
        b'{"backend_sha256":"5298a5fa13a666477babf1e723ce2e005225fbea7dc5a3bb8e03d4dbf4efde94",'
        b'"contract":"autograde.fixed-stdio","driver_sha256":"d40855ced597184a6f6400064c684e2ea514fa583888a587b7c5e6e7caf17a88",'
        b'"evaluator_sha256":"a898f8cae1da89b6765b2fdc794a48faf621a553062809f7cb6b8d83ae3dce54","version":1}\n'
    )
    result = _python_feedback(tmp_path, monkeypatch, errors=[_trace()], public=public, recipe=recipe)
    item = result.rubric["case_1"]
    assert result.score == 0
    assert (item.get("line") == 2) == public
    assert "PRIVATE" not in json.dumps(result.as_dict())


def test_pre_workspace_recipe_is_preserved_but_mixed_hashes_are_rejected(tmp_path, monkeypatch):
    result = _python_feedback(tmp_path / "original", monkeypatch, errors=[_trace()], recipe=PRE_WORKSPACE_RECIPE)
    assert result.score == 0 and result.rubric["case_1"]["line"] == 2
    mixed = json.loads(PRE_WORKSPACE_RECIPE)
    mixed["evaluator_sha256"] = json.loads(FIRST_PYTHON_RECIPE)["evaluator_sha256"]
    with pytest.raises(InfrastructureGradingError):
        _python_feedback(tmp_path / "mixed", monkeypatch, errors=[_trace()], recipe=(
            json.dumps(mixed, sort_keys=True, separators=(",", ":")) + "\n").encode())


def test_only_exact_older_python_recipe_supported(tmp_path, monkeypatch):
    mixed = json.loads(FIRST_PYTHON_RECIPE)
    mixed["backend_sha256"] = json.loads(LEGACY_C_RECIPE)["backend_sha256"]
    with pytest.raises(InfrastructureGradingError):
        _python_feedback(tmp_path, monkeypatch,
                         recipe=(json.dumps(mixed, sort_keys=True, separators=(",", ":")) + "\n").encode())


@pytest.mark.parametrize("actual,hint", [(b"", "출력이 없습니다"), (b"answer", "마지막 줄바꿈"),
                                        (b"answer \n", "공백이나 탭"), (b"PRIVATE\n", "1번째 줄")])
@pytest.mark.parametrize("public", [True, False])
def test_first_output_difference_is_public_case_only_and_never_echoes_output(tmp_path, monkeypatch, actual, hint, public):
    result = _python_feedback(tmp_path, monkeypatch, output=actual, public=public)
    guidance = result.rubric["case_1"]["hint"]
    assert (hint in guidance) == public and "수업 보충 설명" in guidance
    assert result.score == 0 and not result.diagnostics
    assert "PRIVATE" not in json.dumps(result.as_dict())


@pytest.mark.parametrize("actual,expected,detail", [
    (b"0\n", b"500\n", "예상한 정수"),
    (b"31\n-8\n", b"31\n-9\n", "2번째 줄"),
    (b"500.0\n", b"500\n", "소수점"),
    (b"PRIVATE: 500\n", b"500\n", "input()"),
    (b"500\nPRIVATE\n", b"500\n", "줄 수"),
    (b"500\n", b"500\n1000\n", "줄 수"),
    (b"500 \n", b"500\n", "공백이나 탭"),
])
def test_python_output_guidance_is_specific_without_repeating_the_submission(actual, expected, detail):
    hint = assignment_admin_grader._python_output_hint(actual, expected)
    assert detail in hint and "PRIVATE" not in hint
    assert ("input()" in hint) == (detail == "input()")


@pytest.mark.parametrize("actual,expected,location,difference", [
    ("한글\r\n답🌿 \n", "한글\n답🌿\n", "2행 3열", "예상 줄바꿈 / 실제 공백"),
    ("abc\tdef\n", "abc def\n", "1행 4열", "예상 공백 / 실제 탭"),
    ("수업", "수업\n", "1행 3열", "실제 출력 끝(누락)"),
    ("수업\n\n", "수업\n", "2행 1열", "빈 줄 추가"),
    ("\n", "정답\n", "1행 1열", "실제 빈 줄"),
    ("", "42", "1행 1열", "실제 출력 끝(누락)"),
    ("Abc", "abc", "1행 1열", "예상 소문자 / 실제 대문자"),
    ("13\n", "15\n", "1행 2열", "서로 다른 숫자"),
])
def test_public_mismatch_uses_normalized_output_coordinates(actual, expected, location, difference):
    hint = assignment_admin_grader._python_output_hint(actual.encode(), expected.encode())
    assert hint.startswith(f"첫 차이 {location} · ") and difference in hint.splitlines()[0]
    assert len(hint) < 240


def test_invalid_student_utf8_is_described_without_publishing_the_bytes():
    hint = assignment_admin_grader._python_output_hint(b"a\xffPRIVATE", "a�".encode())
    assert "첫 차이 1행 2열" in hint and "잘못된 UTF-8 바이트" in hint
    assert "PRIVATE" not in hint and "\ufffd" not in hint
    hint.encode("utf-8")


@pytest.mark.parametrize("validation", [False, True])
def test_teacher_and_student_receipts_keep_public_preview_and_position_without_stdout(tmp_path, monkeypatch, validation):
    cases = [{"input": "한" * 400 + "입력꼬리", "output": "값" * 400 + "결과꼬리", "weight": 10,
              "public": True, "evaluation": "평" * 2048, "hint": "함수 결과를 비교하세요."}]
    result = _python_feedback(tmp_path, monkeypatch, validation=validation, cases=cases,
                              output=("값" * 400 + "PRIVATE").encode())
    if validation:
        result, issue = result
        assert issue == {}
    item = result.rubric["case_1"]
    assert item["status"] == "failed" and result.score == 0
    assert item["hint"].startswith("첫 차이 1행 401열") and "실제 출력 407자" in item["hint"]
    assert "함수 결과를 비교하세요." in item["hint"]
    text = item["feedback"]
    assert "공개 예시 일부 생략" in text[:100] and "400자" in text[:100]
    assert "입력: " + "한" * 400 + "..." in text
    assert "예상 출력: " + "값" * 400 + "..." in text
    assert len(text) <= 2048 and "평가 요소: " in text
    for omitted in ("입력꼬리", "결과꼬리", "PRIVATE"):
        assert omitted not in json.dumps(result.as_dict(), ensure_ascii=False)


@pytest.mark.parametrize("public,recipe", [(False, None), (True, FIRST_PYTHON_RECIPE)])
def test_hidden_or_no_detail_output_never_adds_coordinates_or_lengths(tmp_path, monkeypatch, public, recipe):
    cases = [{"input": "입" * 401, "output": "답" * 401, "public": public, "weight": 10}]
    result = _python_feedback(tmp_path, monkeypatch, cases=cases, recipe=recipe, output=b"PRIVATE" * 100)
    text = json.dumps(result.as_dict(), ensure_ascii=False)
    for forbidden in ("첫 차이", "공개 예시 일부 생략", "401자", "700자", "PRIVATE"):
        assert forbidden not in text
    if not public:
        assert "입입" not in text and "답답" not in text


@pytest.mark.parametrize("length", [400, 401])
def test_large_receipt_keeps_difference_and_omission_notice_for_every_case(tmp_path, monkeypatch, length):
    cases = [{"input": f"{n:02d}" + "가" * (length - 2), "output": "나" * length, "public": True,
              "weight": 0.125 if n < 49 else 3.875, "evaluation": '평"\n' * 680, "hint": "조" * 2048}
             for n in range(50)]
    result = _python_feedback(tmp_path, monkeypatch, cases=cases, output=b"PRIVATE" * 100)
    receipt = json.dumps(result.as_dict(), ensure_ascii=False, separators=(",", ":")).encode()
    assert len(receipt) <= 64 * 1024 and b"PRIVATE" not in receipt
    for n in range(1, 51):
        item = result.rubric[f"case_{n}"]
        assert item["hint"].startswith("첫 차이 1행 1열") and "실제 출력 700자" in item["hint"]
        assert "공개 예시" in item["feedback"] and "생략" in item["feedback"]


@pytest.mark.parametrize("source", ["missing", "symlink", "oversize"])
def test_python_invalid_entry_blocks_execution_and_hides_test_material(tmp_path, source):
    prepared = workspace(tmp_path, language="python", direct=True)
    entry = prepared.submission_path / "main.py"
    entry.unlink()
    if source == "symlink":
        entry.symlink_to(prepared.data_path / "tests.json")
    elif source == "oversize":
        entry.write_bytes(b"#" * (1024 * 1024 + 1))
    executor = Executor()
    result = PortalContainerGrader(executor=executor).grade(workspace=prepared, runner_image=IMAGE, max_score=10)
    assert [request["stage"] for request in executor.requests] == ["compile"]  # Probe only.
    assert result.score == 0 and result.rubric["case_1"]["status"] == "blocked"
    assert "main.py" in json.dumps(result.as_dict()) and "secret-expected-output" not in json.dumps(result.as_dict())


def test_container_cannot_authorize_its_own_score_or_access_all_tests(tmp_path):
    executor = Executor(output=b'{"score":10,"max_score":10}')
    result = FixedStdioContainerGrader(executor=executor).grade(
        workspace=workspace(tmp_path, direct=True), runner_image=IMAGE, max_score=10)
    assert result.score == 0
    assert "Check the case" in result.rubric["case_1"]["hint"]
    assert "secret-expected-output" not in json.dumps(result.as_dict())


@pytest.mark.parametrize("failure", [
    ProcessResult(127), ProcessResult(0, timed_out=True),
    ProcessResult(0, stdout_truncated=True), ProcessResult(0, b'{"score":10}'),
])
@pytest.mark.parametrize("runtime", ["docker", "podman"])
def test_runtime_or_protocol_failure_cleans_up_and_never_falls_back(tmp_path, monkeypatch, failure, runtime):
    monkeypatch.setattr(assignment_admin_grader, "run", no_host_code)
    executor = Executor(failure=failure)
    grader = FixedStdioContainerGrader(executor=executor, runtime=runtime)
    with pytest.raises(InfrastructureGradingError):
        grader.grade(workspace=workspace(tmp_path), runner_image=IMAGE, max_score=10)
    if runtime == "docker":
        assert executor.calls[1][1:3] == ("run", "--rm")
        assert not any(call[1] == "rm" for call in executor.calls)
    else:
        assert any(call[1] == "rm" for call in executor.calls)
    assert not grader.active_container_names
    assert not list((tmp_path / "workspace").glob(".fixed-stdio-*"))


def test_modified_recipe_is_not_imported_or_executed(tmp_path):
    prepared = workspace(tmp_path)
    (prepared.assessment_path / "grade.py").write_text("raise AssertionError('must never run')")
    executor = Executor()
    with pytest.raises(InfrastructureGradingError, match="no host fallback"):
        PortalContainerGrader(executor=executor).grade(workspace=prepared, runner_image=IMAGE, max_score=10)
    assert not executor.calls


def test_diagnostics_keep_the_published_schema_29_recipe(tmp_path):
    job = workspace(tmp_path, language="python")
    recipe = (job.assessment_path / "fixed-stdio.json").read_bytes()
    assert sha256(recipe).hexdigest() == "960f466e1070ac9bd5445a9cb91c620c1e555d646572c22b13a44d06bcf2193b"


@pytest.mark.parametrize("result,code,phase_name", [
    (ProcessResult(-9, stdout_truncated=True, timed_out=True),
     "fixed_stdio_execution_failed", "fixed_stdio_execution_timeout"),
    (ProcessResult(125, stderr=b"private detail"),
     "fixed_stdio_execution_failed", "fixed_stdio_execution_nonzero"),
    (ProcessResult(0, stdout_truncated=True),
     "fixed_stdio_execution_failed", "fixed_stdio_execution_output_limit"),
    (ProcessResult(1, stderr_truncated=True),
     "fixed_stdio_execution_failed", "fixed_stdio_execution_output_limit"),
    (OSError("private detail"), "container_runtime_unavailable", None),
    (ProcessResult(True), "container_runtime_protocol_error", None),
    (ProcessResult(0, stdout=b"private detail"), "fixed_stdio_protocol_error", None),
])
def test_docker_uses_only_client_status_for_operator_diagnostics(tmp_path, result, code, phase_name):
    class FailedRun(Executor):
        def run(self, argv, **limits):
            if argv[1] == "run":
                self.calls.append(argv)
                if isinstance(result, Exception):
                    raise result
                return result
            return super().run(argv, **limits)

    executor = FailedRun()
    job = workspace(tmp_path, language="python")
    with PortalContainerGrader(executor=executor, runtime="docker") as grader:
        with pytest.raises(InfrastructureGradingError) as error:
            grader.grade(workspace=job, runner_image=IMAGE, max_score=10)
        assert error.value.code == code and error.value.operator_phase == phase_name
        assert "private detail" not in str(error.value)
        assert not grader.active_container_names
    # A successful client has already removed the case, even when its envelope was invalid.
    expected = ["image", "run"] if code == "fixed_stdio_protocol_error" else ["image", "run", "ps"]
    assert [argv[1] for argv in executor.calls] == expected
    assert not list(job.path.glob(".fixed-stdio-*"))


def test_failed_cleanup_takes_priority_over_docker_timeout(tmp_path):
    class FailedLookup(Executor):
        def run(self, argv, **limits):
            if argv[1] == "ps":
                return ProcessResult(1)
            return super().run(argv, **limits)

    executor = FailedLookup(failure=ProcessResult(-9, timed_out=True))
    with PortalContainerGrader(executor=executor) as grader:
        with pytest.raises(InfrastructureGradingError) as error:
            grader.grade(workspace=workspace(tmp_path, language="python"), runner_image=IMAGE, max_score=10)
        assert error.value.code == "sandbox_cleanup_failed" and error.value.operator_phase is None
        assert not grader.active_container_names


@pytest.mark.parametrize("failure", [
    ProcessResult(125), ProcessResult(0, timed_out=True),
    ProcessResult(0, stdout_truncated=True), ProcessResult(0, stderr_truncated=True),
    OSError(), KeyboardInterrupt(),
])
@pytest.mark.parametrize("language,phase_index", [("python", 0), ("c", 0), ("cpp", 1), ("c", 2)])
def test_interrupted_docker_case_removes_only_id_owned_by_this_attempt(tmp_path, failure, language, phase_index):
    active = b"7a" * 32

    class Interrupted(Executor):
        def run(self, argv, **limits):
            if argv[1] == "run" and len(self.requests) < phase_index:
                return super().run(argv, **limits)
            if argv[1] in {"run", "ps", "rm"}:
                self.calls.append(tuple(argv))
                if argv[1] == "run":
                    if isinstance(failure, BaseException):
                        raise failure
                    return failure
                if argv[1] == "ps":
                    return ProcessResult(0, active + b"\n")
                return ProcessResult(0)
            return super().run(argv, **limits)

    job = workspace(tmp_path, language=language)
    executor = Interrupted()
    with PortalContainerGrader(executor=executor, instance_label="isolated") as grader:
        with pytest.raises(KeyboardInterrupt if isinstance(failure, KeyboardInterrupt) else InfrastructureGradingError):
            grader.grade(workspace=job, runner_image=IMAGE, max_score=10)
        assert not grader.active_container_names
    inspect, *completed, run, lookup, remove = executor.calls
    assert len(completed) == phase_index and all(argv[4] != run[4] for argv in completed)
    assert inspect[1] == "image" and run[1:3] == ("run", "--rm")
    label, = [arg for arg in run if arg.startswith("io.autograde.case=")]
    assert len(label.split("=")[1]) == 32
    assert lookup == ("docker", "ps", "--all", "--quiet", "--no-trunc",
                      "--filter", "label=io.autograde.managed=true",
                      "--filter", "label=io.autograde.instance=isolated",
                      "--filter", "label=" + label)
    assert remove == ("docker", "rm", "--force", active.decode())
    assert not list(job.path.glob(".fixed-stdio-*"))


@pytest.mark.parametrize("listing", [
    ProcessResult(0, b""), ProcessResult(1), ProcessResult(0, timed_out=True),
    ProcessResult(0, b"aa" * 32, stdout_truncated=True), ProcessResult(0, b"1" * 12),
    ProcessResult(0, b"2" * 64 + b"\n" + b"a" * 64), ProcessResult(0, b"unverified"),
])
def test_failed_creation_never_removes_an_existing_container_by_name(tmp_path, listing):
    class Collision(Executor):
        def run(self, argv, **limits):
            if argv[1] == "ps":
                self.calls.append(argv)
                return listing
            return super().run(argv, **limits)

    executor = Collision(failure=ProcessResult(125))
    with PortalContainerGrader(executor=executor, name_factory=lambda: "autograde-existing") as grader:
        with pytest.raises(InfrastructureGradingError):
            grader.grade(workspace=workspace(tmp_path, language="python"), runner_image=IMAGE, max_score=10)
    assert [argv[1] for argv in executor.calls] == ["image", "run", "ps"]


@pytest.mark.parametrize("language", ["python", "c", "cpp"])
def test_docker_shutdown_joins_an_attached_case_before_forgetting_its_reservation(tmp_path, language):
    running, release = threading.Event(), threading.Event()

    class Paused(Executor):
        def run(self, argv, **limits):
            if argv[1] == "run":
                running.set()
                assert release.wait(5)
            return super().run(argv, **limits)

    job = workspace(tmp_path, language=language)
    executor = Paused()
    grader = PortalContainerGrader(executor=executor, name_factory=lambda: "autograde-test")
    with ThreadPoolExecutor(max_workers=2) as pool:
        work = pool.submit(grader.grade, workspace=job, runner_image=IMAGE, max_score=10)
        try:
            assert running.wait(3)
            with pytest.raises(InfrastructureGradingError) as collision:
                with grader._creating_container("autograde-test"):
                    pytest.fail("one reservation per name")
            assert collision.value.code == "container_name_collision"
            closing = pool.submit(grader.close)
            limit = time.monotonic() + 3
            while not grader.closed and time.monotonic() < limit:
                time.sleep(.005)
            assert grader.closed and not closing.done()
            assert grader.active_container_names == ("autograde-test",)
        finally:
            release.set()
        with pytest.raises(InfrastructureGradingError) as stopped:
            work.result(timeout=3)
        assert stopped.value.code == "grader_closed"
        closing.result(timeout=3)
    assert [argv[1] for argv in executor.calls] == ["image", "run"]
    assert not grader.active_container_names and not list(job.path.glob(".fixed-stdio-*"))


def test_previous_evaluator_revision_is_not_silently_regraded(tmp_path):
    prepared = workspace(tmp_path)
    recipe_path = prepared.assessment_path / "fixed-stdio.json"
    recipe = json.loads(recipe_path.read_bytes())
    recipe["evaluator_sha256"] = "0" * 64
    recipe_path.write_text(json.dumps(recipe, sort_keys=True, separators=(",", ":")) + "\n")
    executor = Executor()
    with pytest.raises(InfrastructureGradingError):
        PortalContainerGrader(executor=executor).grade(workspace=prepared, runner_image=IMAGE, max_score=10)
    assert not executor.calls


def test_mutable_or_pilot_image_is_rejected(tmp_path):
    with pytest.raises(InfrastructureGradingError):
        FixedStdioContainerGrader(executor=Executor()).grade(
            workspace=workspace(tmp_path), runner_image="pilot-local:v1", max_score=10)


@pytest.mark.parametrize("language", ["c", "python"])
def test_runtime_missing_fails_without_local_execution(tmp_path, monkeypatch, language):
    class Missing:
        def run(self, *_args, **_kwargs):
            raise FileNotFoundError("docker")
    monkeypatch.setattr(assignment_admin_grader, "run", no_host_code)
    with pytest.raises(InfrastructureGradingError):
        FixedStdioContainerGrader(executor=Missing()).grade(
            workspace=workspace(tmp_path, language=language), runner_image=IMAGE, max_score=10)


@pytest.mark.parametrize("runtime,image,allowed", [
    ("docker", IMAGE, True), ("podman", IMAGE, True), ("docker", None, False),
    ("docker", "example.invalid/toolchain:latest", False), ("pilot-local", IMAGE, False),
])
def test_authoring_config_requires_pinned_container_image(tmp_path, runtime, image, allowed):
    from autograde.pilot_config import load_pilot_config, PilotConfigError
    config = tmp_path / "server.csv"
    config.write_text("key,value\ncourse_key,come2201\ndata_root,state\nlisten,127.0.0.1\nport,18080\n"
        "public_base_url,https://api.example.edu:20000\nweb_port,18081\n"
        "web_public_base_url,https://web.example.edu:20010\ninstructor_assignment_web_enabled,true\n"
        f"grading_runtime,{runtime}\n" + (f"instructor_runner_image,{image}\n" if image else ""))
    if allowed:
        assert load_pilot_config(config).values["instructor_runner_image"] == IMAGE
    else:
        with pytest.raises(PilotConfigError):
            load_pilot_config(config)


def test_isolated_portal_mode_allows_pinned_authoring_and_refuses_host_runtime():
    from autograde.pilot_portal_cli import _validate_mode
    values = {"external_access_mode": "disabled", "grading_runtime": "docker",
        "public_base_url": "https://api.example.edu", "web_public_base_url": "https://web.example.edu",
        "instructor_assignment_web_enabled": True, "instructor_runner_image": IMAGE}
    _validate_mode(values, isolated=True)
    with pytest.raises(ValueError):
        _validate_mode({**values, "grading_runtime": "pilot-local"}, isolated=True)
    with pytest.raises(ValueError):
        _validate_mode({**values, "instructor_runner_image": None}, isolated=True)
