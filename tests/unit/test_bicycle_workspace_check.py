"""Exercise the real fixed-stdio path with an in-memory Docker adapter only."""
from base64 import b64encode
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from autograde import operations_grading_engine as engine, operations_python as grading
from autograde.platform_grader import ProcessResult, SubprocessExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.bicycle_mac import workspace_check as probe
finally:
    sys.path.pop(0)


@pytest.fixture
def live(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    monkeypatch.setenv("TMPDIR", str(base))
    monkeypatch.setattr(tempfile, "tempdir", str(base))
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("DOCKER_HOST", "unix:///synthetic/engine.sock")
    monkeypatch.setattr(SubprocessExecutor, "run", lambda *a, **kw: pytest.fail("Unexpected CLI call"))
    return SimpleNamespace(ROOT=base, IMAGE=probe._IMAGE, dependencies=Mock())


@pytest.mark.parametrize("invalid", [
    {"DOCKER_HOST": ""}, {"DOCKER_HOST": "unix:///"}, {"DOCKER_CONTEXT": "default"},
    {"DOCKER_HOST": "tcp://localhost:1234"}, {"DOCKER_HOST": "unix:///a?b"},
    {"DOCKER_HOST": "unix:///a\n/second"},
])
def test_preflight_never_connects_outside_pinned_session(live, monkeypatch, invalid):
    for key, value in invalid.items():
        monkeypatch.setenv(key, value)
    assert probe.check(live) == "REMOTE"
    live.dependencies.assert_not_called()


def test_refuses_unreviewed_image_or_fallback_temporary_directory(live, monkeypatch):
    live.IMAGE = "example.test/image@sha256:" + "a" * 64
    assert probe.check(live) == "GRADER"
    live.IMAGE = probe._IMAGE
    monkeypatch.setenv("TMPDIR", str(live.ROOT.parent))
    assert probe.check(live) == "SPACE"
    live.dependencies.assert_not_called()


@pytest.mark.parametrize("update", [
    {"solution_score": 99}, {"negative_score": False}, {"tests_per_answer": 5.0},
    {"code": "python_score_mismatch"}, {"code": "python_check_failed"}, {"code": "ok", "negative_score": 10},
])
def test_only_exact_grading_evidence_counts(live, monkeypatch, update):
    result = dict(code="ok", solution_score=100, negative_score=0, tests_per_answer=5)
    monkeypatch.setattr(grading, "exercise_python", lambda *_: result | update)
    assert probe.check(live) == "GRADER"


def test_engine_loss_is_not_a_mount_failure(live, monkeypatch):
    monkeypatch.setattr(grading, "exercise_python", lambda *_: {"code": "python_runtime_unavailable"})
    monkeypatch.setattr(engine, "check_grading_engine", lambda _: {"code": "permission_denied"})
    assert probe.check(live) == "DOCKER"


@pytest.mark.skipif(os.name != "posix", reason="Mac classroom grading uses POSIX permissions")
@pytest.mark.parametrize(("error", "expected"), [
    (b"", None),
    (b"invalid mount config for type bind: bind source path does not exist: /private", "WORKSPACE"),
    (b"Mounts denied: The path /private/synthetic is not shared from the host", "WORKSPACE"),
    (b"can't open file '/workspace/submission/driver.py': Permission denied", "WORKSPACE"),
    (b"error while creating mount source path /hidden: no space left on device", "SPACE"),
    (b"permission denied while trying to connect to the Docker daemon socket", "DOCKER"),
    (b"unexpected runtime error /private/synthetic", "GRADER"),
])
def test_exact_case_mount_permissions_and_cleanup(live, monkeypatch, capsys, error, expected):
    creates, lookups = [], []
    monkeypatch.setattr(engine, "check_grading_engine", lambda _: {"code": "ok"})

    def run(self, argv, **limits):
        if argv[1] == "image":
            return ProcessResult(0, json.dumps({"RepoDigests": [live.IMAGE], "Os": "linux"}).encode())
        if argv[1] == "ps":
            lookups.append(argv[-1])
            return ProcessResult(0)
        if argv[1] == "run":
            assert argv[2] == "--rm"
            mount = argv[argv.index("--mount") + 1]
            source = Path(mount.split(",")[1].split("=", 1)[1])
            creates.append((argv, source, (source / "main.py").read_bytes(), (source / "stdin.in").read_bytes()))
            if error:
                return ProcessResult(1, stderr=error)
            _, _, code, data = creates[-1]
            expected_fee = {30: 0, 50: 1000, 31: 500, 63: 2000, 125: 3000}[int(data)]
            fee = expected_fee if b"extra_minutes" in code else -1
            phase = dict(status=0, failure=None, stdout="", stderr="")
            output = phase | {"stdout": b64encode(f"{fee}\n".encode()).decode()}
            request = json.loads((creates[-1][1] / "request.json").read_bytes())
            return ProcessResult(0, json.dumps({"compile": None if request["stage"] == "run" else phase,
                                                "run": output}).encode())
        pytest.fail("Unexpected sandbox operation")

    monkeypatch.setattr(SubprocessExecutor, "run", run)
    assert probe.check(live) == expected
    live.dependencies.assert_called_once_with(live.ROOT)
    assert len(creates) == (2 if error else 10)
    assert lookups == (["label=" + args[4] for args, *_ in creates] if error else [])
    assert len({args[4] for args, *_ in creates}) == len(creates)
    for args, folder, *_ in creates:
        assert folder.is_relative_to(live.ROOT) and not folder.exists()
        assert args.count("--mount") == 1
        assert args[args.index("--mount")+1] == f"type=bind,src={folder},dst=/workspace/submission,readonly"
        assert "--read-only" in args and "--pull=never" in args and live.IMAGE in args
        assert args[args.index("--network")+1] == "none" and args[args.index("--cap-drop")+1] == "ALL"
        assert args[args.index("--user")+1].split(":")[0] != "0"
        assert "no-new-privileges:true" in args and "--memory" in args and "--pids-limit" in args
    if error:
        assert creates[-1][2:] == (b"pass\n", b"")
    assert not list(live.ROOT.iterdir())
    assert capsys.readouterr() == ("", "")
