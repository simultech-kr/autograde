"""Exact operator binding, aggregate output, scoped watch and safe interruptions."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu operator", allow_module_level=True)

from scripts import build_queue84 as build
from scripts.portal_setup import queue_cli as cli
from test_grading_recovery import prepare, interrupt, retry_interrupted, COURSE

SECRET = "PRIVATE-operator-key"


@pytest.fixture
def media():
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Private .62 replacements required")
    return Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)


@pytest.fixture
def program(tmp_path, media):
    path = tmp_path.resolve() / build.NAME
    info = build.build(media, path)
    data = path.read_bytes()
    assert info["size"] == len(data) <= build.LIMIT and info["sha256"] == sha256(data).hexdigest()
    assert build.build(media, path, check=True) == dict(info, checked=True)
    with ZipFile(BytesIO(data)) as tool:
        for name, content in build.base._operator(media).items():
            assert tool.read(name) == content
        assert tool.read("scripts/portal_setup/queue_cli.py") == Path(cli.__file__).read_bytes()
    return path


def test_issued_program_never_replaces_or_rewrites_existing(program, media):
    with pytest.raises(FileExistsError):
        build.build(media, program)
    program.write_bytes(b"changed")
    with pytest.raises(ValueError):
        build.build(media, program, check=True)
    assert program.read_bytes() == b"changed"


@pytest.mark.parametrize("flags", [
    ["--json", "--html"], ["--json", "--json"], ["--watch-seconds", "4"],
    ["--watch-seconds", "1801"], ["--course", "../"+SECRET],
    ["--engine", SECRET, "--engine", SECRET], ["--kits", SECRET, "--kits", SECRET],
    ["--course", "course", "--course", "other"], ["--profile", SECRET, "--profile", SECRET],
    ["--watch-seconds", "5", "--watch-seconds", "6"], ["--pi", SECRET], ["--unknown="+SECRET],
    ["--html"], ["--json"], [],
])
def test_invalid_arguments_or_profile_are_not_echoed(flags, program):
    (program.parent / "classroom.json").write_text(SECRET)
    proc = subprocess.run([sys.executable, "-ISB", program, *flags], capture_output=True, timeout=15, cwd=program.parent)
    assert proc.returncode == 2
    assert all(t not in proc.stdout + proc.stderr for t in (SECRET.encode(), b"Traceback", str(program.parent).encode()))
    if flags == ["--json"]:
        row = json.loads(proc.stdout)
        assert not proc.stderr and row["code"] == "configuration" and not row["ok"]
        assert not row["production_approved"] and row["counts"] is row["follow"] is None
    if flags == ["--html"]:
        assert b"<!doctype html>" in proc.stdout.lower() and b"Content-Security-Policy" in proc.stdout


def test_engine_verifies_bytes_before_invoking_copy(monkeypatch, tmp_path):
    work = tmp_path.resolve()
    raw = b"approved"
    path = work / "original.pyz"
    path.write_bytes(SECRET.encode())
    with pytest.raises(cli.Failure, match="configuration"):
        cli._engine_copy(path, work)
    assert not (work / "engine.pyz").exists()
    monkeypatch.setattr(cli, "ENGINE_SHA", sha256(raw).hexdigest())
    path.write_bytes(raw)
    link = work / "link"
    link.symlink_to(path)
    with pytest.raises(cli.Failure, match="configuration"):
        cli._engine_copy(link, work)
    copy = cli._engine_copy(path, work)
    path.write_bytes(SECRET.encode())
    assert copy.read_bytes() == raw


@pytest.mark.parametrize("code,ok,rc,expected", [
    ("ready", True, 0, "ready"), ("ready", False, 1, "unknown"),
    ("ready", True, 1, "unknown"), ("unavailable", False, 1, "offline"),
    ("needs_grader", False, 1, "needs_grader"), ("unavailable", True, 0, "unknown"),
    ("timeout", False, 1, "unknown"), (SECRET, False, 1, "unknown"),
])
def test_only_public_engine_status_classes(monkeypatch, code, ok, rc, expected, tmp_path):
    path = tmp_path / "tool"

    def run(cmd, cwd, env, timeout):
        assert cmd == [sys.executable, "-ISB", path, "status", "--json"] and cwd == tmp_path
        if code == "timeout":
            raise subprocess.TimeoutExpired(SECRET, 30)
        row = dict(schema="autograde.engine.v1", release=cli.RELEASE, code=code, ok=ok,
                   cpu="amd64", production_approved=False, private=SECRET)
        return SimpleNamespace(returncode=rc, stdout=json.dumps(row))

    monkeypatch.setattr(cli.driver, "invoke", run)
    assert cli._engine(path, {}) == expected


@pytest.mark.parametrize("fault", ["restart", "changed", "lost", "stopped", "cancel", "missing", "timeout", None])
def test_installed_watch_ends_at_results_or_fails_without_partial_counts(monkeypatch, program, fault):
    root = program.parent
    data = root / "data"
    data.mkdir(mode=0o700)
    h = prepare(data)
    retry = interrupt(h)
    counter, log = [], []
    clock = [0]
    args = cli.arguments(["--watch-seconds", "10", "--course", COURSE])
    monkeypatch.setattr(sys, "argv", [str(program)])
    monkeypatch.setattr(cli.driver, "pins", lambda raw: {})
    monkeypatch.setattr(cli.operations, "_inspect", lambda *args: (root, {}, "release"))
    monkeypatch.setattr(cli.operations, "installation", lambda *args: "release")
    monkeypatch.setattr(cli.operations, "_read", lambda path, size:
                        b"changed" if counter and fault == "changed" else b"same")

    def execute(base, env, action):
        assert action == "status" and base == root
        if counter and fault == "lost":
            return {"ok": False, "message": SECRET}
        running = not (counter and fault == "stopped")
        procs = dict(web=20, portal=22 if counter and fault == "restart" else 21)
        return dict(ok=True, result=dict(http_server="uvicorn-asgi", processes=procs, running=running))

    def wait(delay):
        assert delay == 5
        clock[0] += delay
        counter.append(1)
        if fault == "cancel":
            raise KeyboardInterrupt()
        if fault == "missing":
            with h.state._write() as db:
                db.execute("DELETE FROM bundle_submission_receipts")
        if not fault:
            retry_interrupted(h.state, **retry)
            h.processor.process(h.submission_id)

    monkeypatch.setattr(cli.operations, "_execute", execute)
    monkeypatch.setattr(cli, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=wait))
    row = cli.inspect(args, lambda *values: log.append(values))
    assert all(raw not in str((row, log)) for raw in (SECRET, h.submission_id, h.token, COURSE, str(root)))
    assert log[0] == (1, "interrupted", "not_checked")
    if fault == "timeout":
        assert row["code"] == "interrupted" and row["samples"] == 3 and row["elapsed_seconds"] == 10
        assert row["follow"]["unresolved"] == 1
    elif fault:
        assert row["code"] == {"stopped": "stopped", "missing": "mismatch", "cancel": "cancelled"}.get(fault, "changed")
        assert row["counts"] is row["follow"] is None and row["samples"] == 0
    else:
        assert row["code"] == "resolved" and row["samples"] == 2 and row["elapsed_seconds"] == 5
        assert row["follow"]["published"] == 1 and not row["follow"]["unresolved"]


def test_engine_outage_and_manual_review_override_normal_instructions():
    counts = dict(waiting=0, running=0, latest=0, older=0, blocked=0, other_failures=0)
    done = dict(tracked=0, unresolved=0)
    assert cli._code(counts, done, "ready") == "quiet"
    assert cli._code(dict(counts, waiting=1), done, "not_checked") == "waiting"
    assert cli._code(dict(counts, latest=1), done, "offline") == "engine"
    assert cli._code(dict(counts, older=1), done, "unknown") == "engine"
    assert cli._code(dict(counts, older=1, blocked=1), done, "ready") == "attention"
    assert cli._code(dict(counts, other_failures=1), done, "ready") == "attention"
    assert cli._code(counts, dict(tracked=1, unresolved=1), "ready") == "attention"
