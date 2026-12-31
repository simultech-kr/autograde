"""No Docker, dependency downloads, installation, port binds or real accounts."""
import ast
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
build = runpy.run_path(str(ROOT / "scripts/build_feedback_check.py"))["build"]
tool = runpy.run_path(str(ROOT / "scripts/feedback_check.py"))


def test_reproducible_pinned_tools_and_only_needed_helpers(tmp_path):
    first, second = tmp_path / "A.pyz", tmp_path / "B.pyz"
    built = build(first)
    assert build(second)["sha256"] == built["sha256"] == sha256(first.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        build(first)
    with ZipFile(first) as archive:
        assert sha256(archive.read(tool["RUNNER"])).hexdigest() == tool["QA_CHECKER"]
        assert archive.read(tool["FILE"]) == (ROOT / tool["FILE"]).read_bytes()
        helpers = archive.read("tests/isolated/test_institution_outage.py")
        assert b"def _loopback(" in helpers and b"def _check(" in helpers and b"kill(" not in helpers
    assert built["kits"] == runpy.run_path(str(ROOT / "scripts/prepare_python_feedback_update.py"))["BATCH"]


def test_wrong_edition_file_and_existing_report_never_run(tmp_path):
    runner = tmp_path / "Feedback-Check.pyz"
    build(runner)
    folder = tmp_path / "standard"
    folder.mkdir()
    (folder / tool["KIT"]).write_bytes(b"private-sentinel")
    report = tmp_path / "report.json"
    command = [sys.executable, "-ISB", runner, "--edition", "standard", "--report", report]
    result = subprocess.run(command, capture_output=True, cwd=tmp_path)
    data = json.loads(report.read_bytes())
    assert result.returncode == 1 and not data["passed"] and data["failed_stage"] == "input"
    assert data["mode"] == "verify-only" and "metrics" not in data
    assert b"private-sentinel" not in result.stdout and not report.stat().st_mode & 0o077
    assert subprocess.run(command, capture_output=True).returncode == 2
    assert json.loads(report.read_bytes()) == data
    assert subprocess.run(command + ["--verify-only", "--run"], capture_output=True).returncode == 2


@pytest.mark.parametrize("patch", [{"students": 19}, {"duplicate_denied": True}, {"acknowledgements": 20.0},
                                   {"foreign_reads_denied": 19}, {"target": "checkout"}, {"student_key": "secret"}])
def test_counts_fail_closed(patch):
    row = dict(tool["COUNTS"], target="google", kit_sha256="a"*64)
    row.update(patch)
    with pytest.raises(ValueError):
        tool["_metrics"](json.dumps(row), "google", "a"*64)


@pytest.mark.parametrize("release,pin", [
    ("R10.49.15", "d992480f872cb34f88f7c8a12806c42daca0e20285575159892efba636e41ba7"),
    ("R10.49.16", "747088c3a0091e15b40c85cdcead5a6f195ae1473bb7e486c58e654bb72123ec"),
    ("R10.49.17", "6c6925441c7ef672a6cd0b3c6a851a616a44a44da066625cf566aafa9b52dc5a"),
    ("R10.49.18", "b42a72f8691048f86efc64fcc90b9e84222911021e5c9373571d865906ee8698"),
    ("R10.49.19", "065b58d1198dadcdaa5dd5adfa001e59456c270e0ba44e1a52bb15eac886e21f"),
    ("R10.49.20", "14b5932407e8c9866dce1a4c5be21a111f1110acd6bbad9f10f1b034fdbbe717"),
])
def test_pre_maintenance_tool_bytes_are_unchanged(tmp_path, release, pin):
    assert build(tmp_path / "tool.pyz", release=release)["sha256"] == pin


@pytest.mark.parametrize("release", ["R10.49.15", "R10.49.16", "R10.49.17", "R10.49.18"])
def test_checker_expects_complete_junit_and_exact_private_json(tmp_path, monkeypatch, release):
    runner = tmp_path / "Feedback-Check.pyz"
    info = build(runner, release=release)
    main = runpy.run_path(str(runner))
    assert info["schema"] == main["SCHEMA"] and info["release"] == release
    assert info["metrics"] == main["COUNTS"] and info["help"] == main["HELP"]
    monkeypatch.setenv("AUTOGRADE_CHECK_FOLLOWUP", "0" if main["FOLLOWUP"] else "1")
    with ZipFile(runner) as archive:
        qa_path = tmp_path / "qa.pyz"
        qa_path.write_bytes(archive.read(main["RUNNER"]))
    qa = runpy.run_path(str(qa_path))
    for key in ("PIP_TARGET", "PIP_PREFIX", "PIP_USER", "PIP_ROOT", "PIP_CONFIG_FILE", "DOCKER_CONTEXT"):
        monkeypatch.setenv(key, "private-sentinel")
    def dependencies(root, stage, env):
        assert env["PIP_CONFIG_FILE"] == os.devnull
        assert not any(k in env for k in ("PIP_TARGET", "PIP_PREFIX", "PIP_USER", "PIP_ROOT", "DOCKER_CONTEXT"))
        assert env["DOCKER_HOST"] == "unix:///local"
        return Path("qa/bin/python")
    qa.update(host_checks=lambda image: "linux/arm64", environment=dependencies)
    monkeypatch.setitem(main["_run"].__globals__, "_local_docker", lambda: "unix:///local")
    monkeypatch.setattr(main["platform"], "machine", lambda: "arm64")
    payload = json.dumps(dict(main["COUNTS"], target="google", kit_sha256="a"*64)).encode()
    results = dict(edition="google", kit_sha256="a"*64)
    def mock(cmd, **kwargs):
        assert cmd[cmd.index("--classroom-workers")+1] == "8"
        assert "--rehearse-institution-install" in cmd and kwargs["start_new_session"]
        assert kwargs["env"]["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
        assert kwargs["env"]["AUTOGRADE_BATCH_STAGE"] == str(tmp_path)
        assert kwargs["env"].get("AUTOGRADE_CHECK_FOLLOWUP") == ("1" if release != "R10.49.15" else None)
        path = cmd[cmd.index("--basetemp")+1] / "test_python_batch_capacity0"
        path.mkdir(parents=True, exist_ok=True)
        (path / "batch-capacity.json").write_bytes(payload + b"\n")
        cmd[cmd.index("--junitxml")+1].write_text(
            '<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0">'
            '<testcase name="test_python_batch_capacity"/></testsuite></testsuites>')
        kwargs["stdout"].write(b"hidden-test-output\nWEB_BATCH_GUIDANCE_METRICS " + payload + b"\n")
        return SimpleNamespace(wait=lambda timeout: 0)
    monkeypatch.setattr(main["subprocess"], "Popen", mock)
    main["_run"](qa, tmp_path, tmp_path, tmp_path / "kit.tar.gz", results)
    assert results["metrics"] == main["COUNTS"] and "hidden-test-output" not in json.dumps(results)
    payload = payload.replace(b'"students": 20', b'"students": 20, "students": 20')
    with pytest.raises(ValueError):
        main["_run"](qa, tmp_path, tmp_path, tmp_path / "kit.tar.gz", results)


@pytest.mark.parametrize("release,pinset,prior", [
    ("R10.49.16", "FOLLOWUP", "BATCH"), ("R10.49.17", "GUIDED", "FOLLOWUP"),
    ("R10.49.18", "MAINTENANCE", "GUIDED"),
])
def test_followup_requires_new_retries_private_access_checks_and_matching_kit(tmp_path, release, pinset, prior):
    runner = tmp_path / "Feedback-Check.pyz"
    info = build(runner, release=release)
    assert info["sha256"] == build(tmp_path / "copy.pyz", release=info["release"])["sha256"]
    assert info["schema"] == "autograde.batch-feedback-check.v2"
    versions = runpy.run_path(str(ROOT / "scripts/prepare_python_feedback_update.py"))
    assert info["kits"] == versions[pinset]
    assert not (set(info["kits"].values()) & set(versions[prior].values()))
    extra = {f"followup_{key}": 20 for key in
             ("retries", "improved", "compared", "confirmed", "private_denials")}
    assert info["metrics"] == {**tool["COUNTS"], **extra}
    main = runpy.run_path(str(runner))
    for edition, digest in info["kits"].items():
        row = dict(info["metrics"], target=edition, kit_sha256=digest)
        assert main["_metrics"](json.dumps(row), edition, digest) == info["metrics"]
        for key in extra:
            missing = dict(row)
            missing.pop(key)
            for invalid in (missing, dict(row, **{key: 19}), dict(row, **{key: 20.0})):
                with pytest.raises(ValueError):
                    main["_metrics"](json.dumps(invalid), edition, digest)
        with pytest.raises(ValueError):
            main["_metrics"](json.dumps(row), edition, versions[prior][edition])
        with pytest.raises(ValueError):
            tool["_metrics"](json.dumps(row), edition, digest)
    with pytest.raises(ValueError):
        build(tmp_path / "unknown.pyz", release="R10.49.999")


def test_docker_requires_local_socket_before_any_daemon_request(monkeypatch):
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("DOCKER_HOST", "tcp://remote:2375")
    def metadata(cmd, **kwargs):
        assert cmd[:3] == ["docker", "context", "inspect"]
        return b"ssh://remote\n"
    monkeypatch.setattr(subprocess, "check_output", metadata)
    with pytest.raises(ValueError):
        tool["_local_docker"]()
    monkeypatch.setenv("DOCKER_CONTEXT", "other")
    with pytest.raises(ValueError):
        tool["_local_docker"]()
    monkeypatch.setattr(subprocess, "check_output", lambda *_a, **_k: b"unix:///local\n")
    monkeypatch.setattr(Path, "is_socket", lambda path: str(path) == "/local")
    assert tool["_local_docker"]() == "unix:///local"


@pytest.mark.parametrize("cancel", [KeyboardInterrupt(), subprocess.TimeoutExpired("pytest", 1800)])
def test_cancel_requests_fixture_shutdown_and_falls_back_to_private_stop(tmp_path, monkeypatch, cancel):
    trial = tmp_path / "ag-setup-batch"
    server = trial / "server"
    source = trial / "kit/Autograde-Institution-Python/source"
    source.mkdir(parents=True)
    server.mkdir()
    (trial / ".stop-required").touch()
    profile = trial / "local.json"
    profile.write_text(json.dumps({"install_dir": str(server)}))
    events = []
    def wait(timeout):
        if not events:
            raise cancel
        assert events == [signal.SIGINT]
        events.append("exit")
        return 2
    def stop(cmd, **kwargs):
        assert cmd == ["python", "-B", source / "scripts/deploy/deploy.py", "stop", "--profile", profile]
        assert kwargs["cwd"] == source
        events.append("stop")
        return b'{"ok":true,"result":{"running":false}}'
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: SimpleNamespace(wait=wait, send_signal=events.append))
    monkeypatch.setattr(subprocess, "check_output", stop)
    previous = signal.getsignal(signal.SIGTERM)
    result = {}
    with pytest.raises(ValueError):
        tool["_rehearse"](["python"], tmp_path, tmp_path, {}, result)
    assert signal.getsignal(signal.SIGTERM) == previous
    assert events == [signal.SIGINT, "exit", "stop"] and result["failed_stage"] == "interrupted"
    profile.write_text(json.dumps({"install_dir": "/other"}))
    events.clear()
    with pytest.raises(ValueError):
        tool["_rehearse"](["python"], tmp_path, tmp_path, {}, result)
    assert result["failed_stage"] == "cleanup" and events == [signal.SIGINT, "exit"]


@pytest.mark.parametrize("nested", [False, True], ids=["entry", "installed-trial"])
def test_offline_wheelhouse_is_a_single_existing_local_directory(tmp_path, monkeypatch, nested):
    validate = tool["_wheelhouse"]
    if nested:
        checker = tmp_path / "Feedback-Check.pyz"
        build(checker, release="R10.49.17")
        with ZipFile(checker) as archive:
            helper = archive.extract("scripts/feedback_check.py", tmp_path)
        validate = runpy.run_path(helper)["_wheelhouse"]
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.setenv("PIP_FIND_LINKS", str(tmp_path))
    env = {}
    validate(env)
    assert env == {"PIP_NO_INDEX": "1", "PIP_FIND_LINKS": str(tmp_path.resolve())}
    offline = runpy.run_path(str(ROOT / "scripts/prepare_offline_classroom.py"))
    cache = tmp_path.resolve() / "실습실 설치"
    folder = cache / "wheels"
    folder.mkdir(parents=True)
    uri = offline["exports"](cache)["PIP_FIND_LINKS"]
    monkeypatch.setenv("PIP_FIND_LINKS", uri)
    env = {}
    validate(env)
    assert env == {"PIP_NO_INDEX": "1", "PIP_FIND_LINKS": uri}
    alias = tmp_path.resolve() / "alias"
    alias.symlink_to(folder, target_is_directory=True)
    for value in ("https://example.org", "./relative", str(tmp_path / "missing"), f"{tmp_path} /other",
                  alias.as_uri(), "file://host" + str(tmp_path), "file:///" + str(tmp_path),
                  uri + "?query", uri + "#fragment", uri + "/..", uri + " " + uri, uri + "%00"):
        monkeypatch.setenv("PIP_FIND_LINKS", value)
        with pytest.raises(ValueError):
            validate({})

def test_followup_error_reports_only_known_phases():
    stage = tool["_failed_stage"]
    assert stage(BytesIO(b'private data\nFEEDBACK_STAGE fake\n')) == "test"
    for name in tool["STAGES"]:
        raw = b"FEEDBACK_STAGE first\nFEEDBACK_STAGE " + name.encode()
        log = BytesIO(raw + b"\nanswer body\nFEEDBACK_STAGE password\nFEEDBACK_STAGE \xff\n")
        log.seek(0, 2)
        assert stage(log) == name
    assert stage(BytesIO(b'FEEDBACK_STAGE first\n' + b'x'*65536 + b'\nFEEDBACK_STAGE retry\n')) == "first"


def test_extended_installation_only_for_approved_kit(tmp_path):
    with pytest.raises(ValueError, match="R10.49.20"):
        build(tmp_path / "reject.pyz", release="R10.49.19", install_checks=True)
    path = tmp_path / "extended.pyz"
    info = build(path, release="R10.49.20", install_checks=True)
    normal = build(tmp_path / "default.pyz", release="R10.49.20")
    assert info["sha256"] == "41b272bd46b87c2e9a415ce6b993d66dc98a333c1f5f7cc6ab3e43f346a2aea2"
    assert info["test_sha256"] == "386e0b12ae90ddea68492e3c2bb071bf3eb3307d1df00ae8fd14fd0b7cb57639"
    for key in ("runner_sha256", "metrics", "release", "kits", "schema"):
        assert info[key] == normal[key]
    assert "install_timeout" not in normal["help"]
    with ZipFile(path) as z:
        source = z.read(tool["FILE"])
        assert b'_feedback_install(suite, run, _stage)' in source
        assert b'assert run("install")' not in source
        assert b'def run(action, timeout=550):' in source
        assert b'check_output(command(action), cwd=source, env=env, timeout=timeout)' in source


@pytest.mark.parametrize("expected", ["install", "install_timeout", "repeat_install",
                                      "repeat_install_timeout", "startup"])
def test_embedded_installation_limits_and_private_stage_reporting(tmp_path, expected, capsys, monkeypatch):
    # Run only the two installation helpers from the actual shipped ZIPs. The
    # fake deploy command prevents real processes or network access in this test.
    path = tmp_path / "extended.pyz"
    build(path, release="R10.49.20", install_checks=True)
    main = runpy.run_path(str(path))
    with ZipFile(path) as z, ZipFile(BytesIO(z.read(tool["RUNNER"]))) as qa:
        trial = ast.parse(z.read(tool["FILE"]))
        suite = ast.parse(qa.read("tests/isolated/test_python_institution_install.py"))
    functions = [node for node in trial.body + suite.body if isinstance(node, ast.FunctionDef)
                 and node.name in {"_stage", "_feedback_install", "_verify_install_pair"}]
    ns = {"os": os, "subprocess": subprocess}
    exec(compile(ast.Module(functions, []), "feedback-install", "exec"), ns)
    monkeypatch.setenv("AUTOGRADE_CHECK_FOLLOWUP", "1")
    calls = []

    def deploy(action, timeout):
        calls.append((action, timeout))
        step = "install" if len(calls) == 1 else "repeat_install"
        if expected == step + "_timeout":
            raise subprocess.TimeoutExpired("credential-sentinel", timeout, output=b"private-answer")
        if expected == step:
            return {"status": "invalid"}
        return {"status": "installed" if len(calls) == 1 else "already-installed"}

    def probe():
        ns["_feedback_install"](SimpleNamespace(_verify_install_pair=ns["_verify_install_pair"]),
                                deploy, ns["_stage"])
    if expected == "startup":
        probe()
    else:
        with pytest.raises(AssertionError):
            probe()
    assert calls == ([("install", 900)] if expected.startswith("install") else
                     [("install", 900), ("install", 120)])
    stdout = capsys.readouterr().out
    assert main["_failed_stage"](BytesIO(stdout.encode())) == expected
    assert "credential-sentinel" not in stdout and "private-answer" not in stdout
    if expected.endswith("_timeout"):
        assert str(calls[-1][1]) in main["HELP"][expected]
