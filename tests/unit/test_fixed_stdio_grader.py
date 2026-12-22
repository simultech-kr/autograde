import base64
import json
import stat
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
        if argv[1] == "create":
            mounts = [argv[i + 1] for i, arg in enumerate(argv) if arg == "--mount"]
            assert len(mounts) == 1 and mounts[0].endswith(",dst=/workspace/submission,readonly")
            folder = Path(mounts[0].split("src=", 1)[1].split(",dst=", 1)[0])
            files = {p.name: p.read_bytes() for p in folder.iterdir()}
            request = json.loads(files["request.json"])
            assert set(files) == {FILENAMES[request["language"]], "stdin.in", "empty.in", "request.json", "driver.py"}
            assert b"secret-expected-output" not in b"".join(files.values())
            self.requests.append(request)
            return ProcessResult(0, b"container-id")
        if argv[1] == "start":
            if self.failure:
                return self.failure
            stage = self.requests[-1]["stage"]
            return ProcessResult(0, json.dumps({"compile": phase(),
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
def test_fixed_recipe_runs_every_phase_in_disposable_containers(tmp_path, monkeypatch, language):
    executor = Executor()
    monkeypatch.setattr(assignment_admin_grader, "run", no_host_code)
    monkeypatch.setattr(assignment_admin_grader.shutil, "which", no_host_code)
    grader = PortalContainerGrader(executor=executor)
    result = grader.grade(workspace=workspace(tmp_path, language=language), runner_image=IMAGE, max_score=10)
    assert result.score == 10
    assert all(item["language"] == language for item in executor.requests)
    expected = ["python_first"] if language == "python" else ["compile", "compile", "run"]
    assert [item["stage"] for item in executor.requests] == expected
    creates = [call for call in executor.calls if call[1] == "create"]
    for argv in creates:
        assert "--pull=never" in argv and "--read-only" in argv
        assert argv[argv.index("--network") + 1] == "none"
        assert argv[argv.index("--cap-drop") + 1] == "ALL"
        assert argv[argv.index("--user") + 1].split(":")[0] != "0"
        assert "no-new-privileges:true" in argv
        assert argv[argv.index("--tmpfs") + 1].endswith(",exec")
        assert "/workspace/assessment" not in " ".join(argv)
        assert "/workspace/data" not in " ".join(argv)
    assert len([call for call in executor.calls if call[1] == "rm"]) == len(creates)
    assert not grader.active_container_names


def timed_executor(monkeypatch, wall_seconds):
    """Charge fake container overhead only to the evaluator's wall clock."""
    class TimedExecutor(Executor):
        elapsed = 0

        def run(self, argv, **limits):
            result = super().run(argv, **limits)
            if argv[1] == "rm":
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
            if argv[1] == "create":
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
@pytest.mark.parametrize("recipe", [R95_RECIPE, PRE_BUDGET_RECIPE], ids=["r95", "pre_budget"])
def test_exact_published_recipe_can_grade_after_upgrading(tmp_path, language, recipe):
    job = workspace(tmp_path, language=language)
    (job.assessment_path / "fixed-stdio.json").write_bytes(recipe)
    executor = Executor()
    score = PortalContainerGrader(executor=executor).grade(workspace=job, runner_image=IMAGE, max_score=10)
    assert score.score == 10
    assert [r["stage"] for r in executor.requests] == (
        ["python_first"] if language == "python" else ["compile", "compile", "run"])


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
        calls.append((seconds, stdin_path.name))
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
            if argv[1] == "start":
                return ProcessResult(0, json.dumps({"compile": phase(status=syntax), "run": execution}).encode())
            return super().run(argv, **kwargs)

    job = workspace(tmp_path, language="python")
    executor = Broken()
    with pytest.raises(InfrastructureGradingError) as error:
        PortalContainerGrader(executor=executor).grade(workspace=job, runner_image=IMAGE, max_score=10)
    assert error.value.code == "fixed_stdio_protocol_error"
    assert [call[1] for call in executor.calls][-1] == "rm"
    assert not list(job.path.glob(".fixed-stdio-*"))


def test_python_uses_exactly_one_fresh_container_for_each_input_even_when_inputs_repeat(tmp_path):
    job = workspace(tmp_path, language="python", direct=True)
    tests = [{"weight": 2, "public": False, "input": value, "output": "ok"}
             for value in ("alpha", "beta", "alpha", "gamma", "delta")]
    (job.data_path / "tests.json").write_text(json.dumps({"language": "python", "mode": "direct", "tests": tests}))
    inputs, names = [], []

    class PerInput(Executor):
        def run(self, argv, **kwargs):
            if argv[1] == "create":
                folder = Path(argv[argv.index("--mount") + 1].split("src=", 1)[1].split(",dst=", 1)[0])
                inputs.append((folder / "stdin.in").read_text())
                names.append(argv[argv.index("--name") + 1])
                assert (folder / "main.py").read_bytes() == (job.submission_path / "main.py").read_bytes()
            return super().run(argv, **kwargs)

    executor = PerInput(output=b"ok")
    with PortalContainerGrader(executor=executor) as grader:
        grade = grader.grade(workspace=job, runner_image=IMAGE, max_score=10)
    assert inputs == [case["input"] for case in tests]
    assert [req["stage"] for req in executor.requests] == ["python_first"] + ["run"] * 4
    assert len(set(names)) == 5
    assert [call[-1] for call in executor.calls if call[1] == "rm"] == names
    assert grade.score == 10


def _python_feedback(tmp_path, monkeypatch, *, errors=(), output=b"", failure=None, compile_error=b"",
                     public=True, template=False, recipe=None, validation=False):
    """Exercise the installed evaluator against bounded, synthetic execution evidence."""
    prepared = workspace(tmp_path, language="python", direct=not template)
    (prepared.submission_path / "main.py").write_bytes(b"# synthetic\n" * 7)
    if recipe:
        (prepared.assessment_path / "fixed-stdio.json").write_bytes(recipe)
    if not template:
        count = len(errors) or 1
        tests = [{"weight": 10 / count, "public": public, "input": "x\n", "output": "answer\n",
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
        return {"compile": compiled, "run": execution}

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
def test_runtime_or_protocol_failure_cleans_up_and_never_falls_back(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(assignment_admin_grader, "run", no_host_code)
    executor = Executor(failure=failure)
    grader = FixedStdioContainerGrader(executor=executor)
    with pytest.raises(InfrastructureGradingError):
        grader.grade(workspace=workspace(tmp_path), runner_image=IMAGE, max_score=10)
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
