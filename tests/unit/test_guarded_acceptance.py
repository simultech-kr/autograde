"""Exercise the delivered runner without touching real ports, credentials or installations."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_guarded_acceptance as build
    from scripts import rehearsal_diagnostics as diagnostics
finally:
    sys.path.pop(0)


ISSUED = "7ae078c38662417cde3c5da5fc9e14a40b7ee51e12814c59b046236c4443fb10"
STEPS = ("python_probe", "admin_setup", "loopback_config", "service_start", "css_detection",
         "api_detection", "https_verification", "portal_verified")
MARKERS = ["AUTOGRADE_CHECK_STEP " + stage for stage in STEPS]
PRIVATE = "fake-secret-that-must-not-reach-a-report"


@pytest.fixture(scope="module")
def runner(tmp_path_factory):
    path = tmp_path_factory.mktemp("guarded").resolve() / "tool.pyz"
    assert build.build(path) == sha256(path.read_bytes()).hexdigest()
    return path


def test_separate_reproducible_tool_preserves_issued_qa_and_embeds_both_guards(runner, tmp_path):
    original = tmp_path.resolve() / "QA3.pyz"
    assert build.qa.build(original)["sha256"] == ISSUED
    assert build.build(runner, check=True) != ISSUED
    assert build.payload() == runner.read_bytes()
    with ZipFile(original) as old, ZipFile(runner) as new:
        assert len(new.namelist()) == len(set(new.namelist()))
        assert set(new.namelist()) == set(old.namelist()) | {
            build.GUARD, "institution_guard.py", "rehearsal_diagnostics.py"}
        for name in old.namelist():
            if name not in ("__main__.py", build.SUITE):
                assert old.read(name) == new.read(name)
        assert new.read(build.GUARD) == new.read("institution_guard.py") == (build.qa.ROOT / build.GUARD).read_bytes()
        assert new.read("rehearsal_diagnostics.py") == (build.qa.ROOT / build.DIAGNOSTICS).read_bytes()
        suite = new.read(build.SUITE).decode()
        offsets = [suite.index('print("' + marker + '"') for marker in MARKERS]
        assert offsets == sorted(offsets) and all(suite.count(marker) == 1 for marker in MARKERS)
        start = suite.index('assert all(run("start")', offsets[3])
        assert offsets[3] < suite.index("check_ports()", offsets[3]) < start < offsets[4]
        assert 'print("AUTOGRADE_CHECK_STEP " + exc.code' in suite[offsets[3]:start]
    assert sha256(original.read_bytes()).hexdigest() == ISSUED
    subprocess.run([sys.executable, "-ISB", runner, "--help"], cwd=tmp_path, capture_output=True,
                   timeout=10, check=True)


def test_guarded_builder_rejects_unreviewed_input_and_changed_output(tmp_path, runner, monkeypatch):
    out = tmp_path.resolve() / "changed.pyz"
    out.write_bytes(runner.read_bytes()[:-1] + b"x")
    with pytest.raises(ValueError):
        build.build(out, check=True)
    with pytest.raises(FileExistsError):
        build.build(out)
    source = build.qa._source
    monkeypatch.setattr(build.qa, "_source", lambda root, name: source(root, name) +
                        (b"\n" if name == build.SUITE else b""))
    with pytest.raises(ValueError, match="지문"):
        build.payload()


@pytest.mark.parametrize("failed", (True, False))
def test_only_an_ordered_exact_prefix_identifies_a_startup_problem(failed):
    parse = diagnostics.startup_failure
    assert parse([PRIVATE], failed=failed) == (None if failed else "evidence")
    assert parse([PRIVATE, *MARKERS, PRIVATE], failed=failed) is None
    for i in range(len(MARKERS)-1):
        expected = STEPS[i] if failed else "evidence"
        assert parse(MARKERS[:i+1], failed=failed) == expected
    for lines in (MARKERS[1:], MARKERS[::-1], MARKERS + MARKERS, MARKERS + [MARKERS[-1]],
                  [MARKERS[0] + " "], [MARKERS[0], MARKERS[0]], [MARKERS[0], MARKERS[2]],
                  MARKERS + [diagnostics.PREFIX + PRIVATE]):
        assert parse(lines, failed=failed) == "evidence"
    for guard in ("ports", "guard_unavailable"):
        for length in range(len(STEPS)+1):
            lines = [*MARKERS[:length], diagnostics.PREFIX + guard]
            assert parse(lines, failed=failed) == (guard if failed and length == 4 else "evidence")


@pytest.fixture
def cli(runner, tmp_path, monkeypatch, capsys):
    """Simulate only the host dependencies and child process. Use the ZIP's CLI and JSON writer."""
    for name in ("institution_guard", "rehearsal_diagnostics"):
        # Also restore absence when the module wasn't imported before this test.
        monkeypatch.setitem(sys.modules, name, None)
        del sys.modules[name]
    entry = runpy.run_path(str(runner))["main"]
    env = entry.__globals__
    report = tmp_path / "report.json"
    argv = [str(runner), "--kit", PRIVATE, "--sha256", "a" * 64, "--image",
            "registry.local/" + PRIVATE + "@sha256:" + "b" * 64, "--report", str(report)]
    monkeypatch.setattr(sys, "argv", argv)
    env["sys"] = SimpleNamespace(argv=argv, version_info=(3, 12), platform="darwin")
    env["os"] = SimpleNamespace(geteuid=lambda: 501, umask=lambda _: None, environ={})
    root = tmp_path / "kit/source"
    root.mkdir(parents=True)
    for name, value in (("verified_copy", tmp_path), ("unpack", root),
                        ("host_checks", "linux/arm64"), ("environment", tmp_path / "python")):
        env[name] = lambda *args, value=value: value
    state = SimpleNamespace(active=False, launches=0, guard_error=None, exit=1, timeout=False, lines=[])

    @contextmanager
    def lease():
        if state.guard_error:
            raise env["GuardError"](state.guard_error)
        state.active = True
        try:
            yield
        finally:
            state.active = False

    def pretend(command, **kwargs):
        assert state.active
        state.launches += 1
        text = "\n".join([PRIVATE, *state.lines, PRIVATE]).encode()
        if state.timeout:
            raise subprocess.TimeoutExpired([PRIVATE], 1800, output=text, stderr=PRIVATE.encode())
        xml = Path(command[command.index("--junitxml") + 1])
        xml.write_text('<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0">'
                       f'<testcase name="{env["TEST"]}"/></testsuite></testsuites>')
        return subprocess.CompletedProcess(command, state.exit, stdout=text, stderr=PRIVATE.encode())

    def run():
        code = entry()
        result = json.loads(report.read_bytes())
        out = capsys.readouterr()
        assert PRIVATE not in out.out + out.err + report.read_text()
        assert (code == 0) == result["passed"] and not state.active
        assert result["production_approved"] is False
        if code:
            assert result["guidance"] in out.out
        return result

    env["exclusive_rehearsal"] = lease
    monkeypatch.setattr(env["subprocess"], "run", pretend)
    state.complete = [*env["COMMON"].values(), *env["PREVIEW"].values()]
    state.run = run
    return state


@pytest.mark.parametrize("reason", ["rehearsal_busy", "ports", "guard_unavailable"])
def test_outer_guard_stops_before_first_run(cli, reason):
    cli.guard_error = reason
    result = cli.run()
    assert result["failed_stage"] == reason and not result["runs"] and not cli.launches


@pytest.mark.parametrize("timeout", [False, True])
@pytest.mark.parametrize("reason", [*STEPS[:-1], "ports", "guard_unavailable", "evidence"])
def test_child_failures_have_only_a_known_stage_and_safe_guidance(cli, reason, timeout):
    cli.timeout = timeout
    if reason in STEPS:
        cli.lines = MARKERS[:STEPS.index(reason)+1]
    else:
        cli.lines = [*MARKERS[:4], diagnostics.PREFIX + (PRIVATE if reason == "evidence" else reason)]
    result = cli.run()
    assert cli.launches == 1 and result["failed_stage"] == reason
    if reason in STEPS:
        assert result["guidance"] == diagnostics.STARTUP[reason]


@pytest.mark.parametrize("markers", [[], MARKERS[:-1], MARKERS, MARKERS * 2])
def test_pass_needs_the_complete_stream_even_when_all_legacy_checks_pass(cli, markers):
    cli.exit = 0
    cli.lines = markers + cli.complete
    result = cli.run()
    assert result["passed"] == (markers == MARKERS)
    if not result["passed"]:
        assert result["failed_stage"] == "evidence"


def test_completed_startup_does_not_mask_a_later_backup_failure(cli):
    cli.lines = [*MARKERS, *[line for line in cli.complete if "backup" not in line.lower()]]
    assert cli.run()["failed_stage"] == "backup"
