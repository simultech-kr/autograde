"""Installed portal queue CLI using disposable files, a fake engine and synthetic receipts."""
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
    pytest.skip("The Ubuntu queue observer requires POSIX", allow_module_level=True)

from scripts import build_field_queue as build
from scripts.portal_installer import field_queue as cli
from test_grading_recovery import COURSE, interrupt, prepare, retry_interrupted


PRIVATE = "private-test-installation"
EMPTY = dict(waiting=0, running=0, latest=0, older=0, blocked=0, other_failures=0)


def test_isolated_program_binds_renderer_without_modifying_the_other_kit(tmp_path):
    body = build.program()
    with ZipFile(BytesIO(body)) as app:
        renderer = app.read("scripts/portal_setup/queue_page.py")
        assert f'_RELEASE = "{cli.VERSION}"'.encode() in renderer
        assert app.read("scripts/portal_installer/field_queue.py") == Path(cli.__file__).read_bytes()
    assert cli.queue_page._RELEASE == "R10.49.62"
    tool = tmp_path / build.TOOL
    tool.write_bytes(body)
    proc = subprocess.run([sys.executable, "-ISB", tool, "--help"], cwd=tmp_path,
                          capture_output=True, timeout=15, check=True)
    assert not proc.stderr and b"--watch-seconds" in proc.stdout and build.TOOL.encode() in proc.stdout


@pytest.mark.parametrize("flags", [
    [], ["--roo", PRIVATE], ["--root", PRIVATE, "--root", PRIVATE],
    *(["--root", PRIVATE, *extra] for extra in (
        ["--json", "--html"], ["--json", "--save", "new.html"], ["--html", "--save", "new.html"],
        ["--json", "--json"], ["--html", "--html"], ["--save", "a", "--save", "b"],
        ["--engine", "a", "--engine", "b"], ["--watch-seconds", "5", "--watch-seconds", "6"],
        ["--course", "one", "--course", "two"], ["--watch-seconds", "4"], ["--watch-seconds", "1801"],
        ["--watch-seconds", PRIVATE], ["--course", ""], ["--course", "../" + PRIVATE],
        ["--course", "a" * 129], ["--unknown=" + PRIVATE],
    )),
])
def test_invalid_arguments_are_not_echoed(flags, capsys):
    with pytest.raises(SystemExit) as error:
        cli.parse(flags)
    out, err = capsys.readouterr()
    assert error.value.code == 2 and not out and "--help" in err and PRIVATE not in err


@pytest.mark.parametrize("seconds", [5, 1800])
def test_watch_bounds_and_paths(monkeypatch, tmp_path, seconds):
    root = tmp_path.resolve()
    monkeypatch.chdir(root)
    course = "A._~-" + "b" * 123
    args = cli.parse(["--root", str(root / "portal"), "--engine", "engine.pyz", "--course", course,
                      "--save", "report.html", "--watch-seconds", str(seconds)])
    assert args.watch_seconds == seconds and args.course == course
    assert args.root == root / "portal" and args.engine == root / "engine.pyz" and args.save == root / "report.html"


@pytest.fixture
def engine(tmp_path, monkeypatch):
    source = tmp_path.resolve() / "pinned.pyz"
    source.write_bytes(b"synthetic engine, never run")
    monkeypatch.setattr(cli, "ENGINE", sha256(source.read_bytes()).hexdigest())
    return source


def test_engine_only_copies_regular_pinned_bytes_and_rechecks_before_invoking(engine, monkeypatch):
    folder = engine.parent
    assert cli.engine_copy(None, folder) is None and cli.status(None) == "not_checked"
    link = folder / "alias.pyz"
    link.symlink_to(engine)
    wrong = folder / "other.pyz"
    wrong.write_bytes(b"wrong version")
    for path in (link, folder / "missing", wrong):
        with pytest.raises(cli.Failure, match="^configuration$"):
            cli.engine_copy(path, folder)
    assert not (folder / "engine.pyz").exists()
    copy = cli.engine_copy(engine, folder)
    with pytest.raises(cli.Failure, match="^configuration$"):
        cli.engine_copy(engine, folder)
    engine.write_bytes(b"changed")
    assert copy.read_bytes() != engine.read_bytes()
    copy.write_bytes(b"tampered")
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **kw: pytest.fail("unverified engine"))
    with pytest.raises(cli.Failure, match="^configuration$"):
        cli.status(copy)


@pytest.mark.parametrize("update,rc,expected", [
    ({}, 0, "ready"), ({"cpu": "arm64"}, 0, "ready"), ({"cpu": "x86"}, 0, "unknown"),
    ({"code": "unavailable", "ok": False}, 1, "offline"),
    ({"code": "needs_grader", "ok": False}, 1, "needs_grader"),
    ({"code": PRIVATE, "ok": False}, 1, "unknown"), ({"release": "old"}, 0, "unknown"),
    ({"production_approved": 0}, 0, "unknown"), ({"ok": 1}, 0, "unknown"), ({}, 1, "unknown"),
    ("timeout", 0, "unknown"), ("stderr", 0, "unknown"), ("duplicate", 0, "unknown"),
    ("oversize", 0, "unknown"), ("malformed", 0, "unknown"),
])
def test_only_versioned_engine_status_is_accepted(engine, update, rc, expected, monkeypatch):
    calls = []

    def invoke(command, **kw):
        calls.append((command, kw))
        if update == "timeout":
            raise subprocess.TimeoutExpired(PRIVATE, 35)
        row = dict(schema="autograde.engine.v1", release=cli.VERSION, cpu="amd64", production_approved=False,
                   code="ready", ok=True, details=PRIVATE)
        if isinstance(update, dict):
            row.update(update)
        raw = json.dumps(row).encode()
        if update == "duplicate":
            raw = b'{"ok":false,' + raw[1:]
        elif update == "oversize":
            raw += b" " * 1024
        elif update == "malformed":
            raw = b"invalid"
        return SimpleNamespace(stdout=raw, stderr=b"warning" if update == "stderr" else b"", returncode=rc)

    monkeypatch.setattr(cli.subprocess, "run", invoke)
    assert cli.status(engine) == expected
    [(command, opts)] = calls
    assert command == [sys.executable, "-ISB", engine, "status", "--json"]
    assert opts["cwd"] == engine.parent and opts["stdin"] == subprocess.DEVNULL and opts["capture_output"]
    assert opts["timeout"] == 35 and set(opts["env"]) == {"PATH", "LANG", "HOME"}
    assert opts["env"]["HOME"] == str(engine.parent)


@pytest.mark.parametrize("flags,state,expected", [
    ({"blocked": 1}, "offline", "attention"), ({"other_failures": 1}, "unknown", "attention"),
    ({"latest": 1}, "offline", "engine"), ({"older": 1, "waiting": 1}, "ready", "interrupted"),
    ({"running": 1}, "not_checked", "waiting"), ({}, "ready", "attention"),
])
def test_summary_prioritizes_manual_review_and_engine_outage(flags, state, expected):
    assert cli.outcome(dict(EMPTY, **flags), dict(tracked=1, unresolved=1), state) == expected


@pytest.mark.parametrize("mode", ["resolved", "deadline", "restart", "lost", "during_read", "cancelled", "missing"])
def test_follow_original_receipt_and_drop_partial_results_on_failure(tmp_path, monkeypatch, mode):
    root = tmp_path.resolve()
    (root / "data").mkdir(mode=0o700)
    h = prepare(root / "data")
    retry = interrupt(h)
    args = cli.parse(["--root", str(root), "--course", COURSE, "--watch-seconds", "7"])
    events, checks, sleeps = [], [], []

    def installation(path):
        assert path == root
        checks.append(sum(sleeps))
        if mode == "during_read" and len(checks) == 2:
            return "different"
        if sleeps and mode == "lost":
            raise cli.Failure("stopped")
        return (9, 11 if sleeps and mode == "restart" else 10)

    def sleep(delay):
        sleeps.append(delay)
        if mode == "resolved":
            retry_interrupted(h.state, **retry)
            h.processor.process(h.submission_id)
        elif mode == "cancelled":
            cli.cancel()
        elif mode == "missing":
            with h.state._write() as db:
                db.execute("DELETE FROM bundle_submission_receipts")

    monkeypatch.setattr(cli, "identity", installation)
    monkeypatch.setattr(cli, "time", SimpleNamespace(monotonic=lambda: sum(sleeps), sleep=sleep))
    result = cli.inspect(args, lambda *args: events.append(args))
    assert all(value not in str((result, events)) for value in (COURSE, h.submission_id, h.token, str(root)))
    if mode == "resolved":
        assert checks == [0, 0, 5, 5] and sleeps == [5]
        assert events == [(1, "interrupted", "not_checked"), (2, "resolved", "not_checked")]
        assert result["code"] == "resolved" and result["samples"] == 2 and result["elapsed_seconds"] == 5
        assert result["follow"] == dict(tracked=1, completed=1, published=1, held=0, unresolved=0)
    elif mode == "deadline":
        assert sleeps == [5, 2] and result["samples"] == 3 and result["elapsed_seconds"] == 7
        assert result["code"] == "interrupted" and result["follow"]["unresolved"] == 1
    else:
        assert events == ([] if mode == "during_read" else [(1, "interrupted", "not_checked")])
        assert result["code"] == {"cancelled": "cancelled", "missing": "mismatch"}.get(mode, "changed")
        assert result["counts"] is result["follow"] is None and result["samples"] == 0


@pytest.fixture
def operator(tmp_path, monkeypatch):
    # Simulate the packaged entry point without changing process-wide umask or signal handlers.
    class Runtime(SimpleNamespace):
        @property
        def stderr(self):
            return sys.stderr

    root = tmp_path.resolve() / PRIVATE
    root.mkdir(mode=0o700)
    monkeypatch.setattr(cli.queue_page, "_RELEASE", cli.VERSION)
    monkeypatch.setattr(cli, "sys", Runtime(platform="linux", version_info=(3, 12),
                        flags=SimpleNamespace(isolated=True, no_site=True), dont_write_bytecode=True))
    monkeypatch.setattr(cli, "os", SimpleNamespace(getuid=lambda: 1001, geteuid=lambda: 1001, environ={},
                        path=os.path, fsync=os.fsync, umask=lambda mode: None))
    monkeypatch.setattr(cli, "signal", SimpleNamespace(SIGTERM=15, signal=lambda *args: None))
    return root


@pytest.mark.parametrize("reason", ["sudo", "root", "runtime", "site", "renderer"])
def test_ineligible_host_does_not_read_the_installation(operator, reason, monkeypatch, capsys):
    if reason == "sudo":
        cli.os.environ["SUDO_USER"] = PRIVATE
    elif reason == "root":
        cli.os.getuid = cli.os.geteuid = lambda: 0
    elif reason == "runtime":
        cli.sys.version_info = (3, 11)
    elif reason == "site":
        cli.sys.flags.no_site = False
    else:
        monkeypatch.setattr(cli.queue_page, "_RELEASE", "other")
    monkeypatch.setattr(cli, "inspect", lambda *args: pytest.fail("unexpected inspection"))
    assert cli.main(["--root", str(operator)]) == 2
    out, err = capsys.readouterr()
    assert not out and "-ISB" in err and PRIVATE not in err


@pytest.mark.parametrize("problem,code", [
    (cli.Failure("stopped"), "stopped"), (cli.Failure(PRIVATE), "internal"), (RuntimeError(PRIVATE), "internal"),
])
def test_cli_suppresses_diagnostics_and_does_not_write_error_report(operator, monkeypatch, capsys, problem, code):
    def failed(path):
        raise problem

    monkeypatch.setattr(cli, "identity", failed)
    flags = ["--root", str(operator)]
    assert cli.main([*flags, "--json"]) == 2
    out, err = capsys.readouterr()
    assert PRIVATE not in out and not err
    row = json.loads(out)
    assert not row["ok"] and row["code"] == code and row["scope"] == "site"
    assert row["counts"] is row["follow"] is None and row["samples"] == 0
    dest = operator.parent / "report.html"
    assert cli.main([*flags, "--save", str(dest)]) == 2 and not dest.exists()
    out, err = capsys.readouterr()
    assert PRIVATE not in out + err and f"[{code}]" in out


def test_cli_aggregate_streams_and_exclusive_html_save(operator, monkeypatch, capsys):
    data = operator / "data"
    data.mkdir(mode=0o700)
    h = prepare(data)
    retry = interrupt(h)
    monkeypatch.setattr(cli, "identity", lambda root: (10, 11))
    flags = ["--root", str(operator), "--course", COURSE]
    dest = operator.parent / "summary.html"
    assert cli.main([*flags, "--save", str(dest)]) == 1
    raw = dest.read_text(encoding="utf-8")
    out, err = capsys.readouterr()
    assert "[interrupted]" in out and "Content-Security-Policy" in raw and "<code>interrupted</code>" in raw
    assert all(value not in out + err + raw for value in (PRIVATE, COURSE, h.submission_id, h.token))
    retry_interrupted(h.state, **retry)
    h.processor.process(h.submission_id)
    capsys.readouterr()
    assert cli.main([*flags, "--json", "--watch-seconds", "5"]) == 0
    out, err = capsys.readouterr()
    assert err.strip() == "[queue:1] quiet not_checked"
    row = json.loads(out)
    assert row["schema"] == "autograde.queue.v1" and row["release"] == cli.VERSION and row["scope"] == "course"
    assert row["ok"] and row["production_approved"] is False and row["code"] == "quiet" and row["counts"] == EMPTY
    assert all(value not in out for value in (PRIVATE, COURSE, h.submission_id, h.token))
    assert cli.main([*flags, "--html"]) == 0
    out, err = capsys.readouterr()
    assert not err and out.startswith("<!doctype html>") and "<code>quiet</code>" in out
    assert cli.main([*flags, "--save", str(dest)]) == 2 and dest.read_text(encoding="utf-8") == raw


def test_invalid_report_destinations_are_rejected_before_reading(operator, monkeypatch, capsys):
    parent = operator.parent
    (parent / "alias").symlink_to(operator, target_is_directory=True)
    (parent / "dangling.html").symlink_to(parent / "absent")
    monkeypatch.setattr(cli, "inspect", lambda *args: pytest.fail("destination must be checked first"))
    for dest in (operator / "x.html", parent / "alias/x.html", parent / "dangling.html", parent / "x.csv",
                 parent / "missing/x.html", operator / "../x.html"):
        assert cli.main(["--root", str(operator), "--save", str(dest)]) == 2
        out, err = capsys.readouterr()
        assert not out and "HTML" in err and PRIVATE not in err
    assert not list(operator.iterdir()) and not (parent / "absent").exists()
