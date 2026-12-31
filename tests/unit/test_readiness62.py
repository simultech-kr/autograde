"""Exercise the exact operator binding and the presentation boundary. No real network here."""
import csv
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
    pytest.skip("Institution operator tools need POSIX paths", allow_module_level=True)

from scripts import build_readiness62 as build
from scripts.portal_setup import diagnose, readiness_cli as cli, readiness_page as page, stability

PRIVATE = "student-path-token-private"
INSTALL = Path("/") / PRIVATE
ACTIONS = ["status", "check", "status"]
STAMP = "2026-12-28T03:30:00+00:00"


def trial(monkeypatch, *, fault=None, step=1):
    profile = {"http_server": "uvicorn-asgi", "install_dir": str(INSTALL)}
    monkeypatch.setattr(cli.operations, "_inspect", lambda *args: (INSTALL, profile, "release"))
    counter, events = [], []

    def read(path, limit):
        if fault == path.name and len(counter) == step:
            return b"changed"
        return b"original"

    def execute(root, env, action):
        assert root == INSTALL and action in ("check", "status")
        events.append(action)
        index = len(counter)
        fail = index == step
        if action == "status":
            if fail and fault == "stopped":
                return dict(ok=True, result=dict(running=False))
            if fail and fault == "control":
                raise ValueError(PRIVATE)
            procs = dict(portal=785432, web=785433 + int(fail and fault == "restart"))
            return dict(ok=True, result=dict(running=True, http_server="uvicorn-asgi", processes=procs))
        if fail and fault == "error":
            raise OSError(PRIVATE)
        if fail and fault == "cancel":
            raise KeyboardInterrupt
        routes = {key: {k: True for k in diagnose.ROUTES} for key in diagnose.AREAS}
        if fail and fault in routes:
            routes[fault]["student_portal"] = False
        return dict(ok=not (fail and fault in routes), result=dict(**routes, hidden=PRIVATE))

    monkeypatch.setattr(cli.operations, "_read", read)
    def installation(*args):
        if fault == "oversized" and len(counter) == step:
            list(csv.reader(["x" * (csv.field_size_limit() + 1)]))
        return "release"

    monkeypatch.setattr(cli.operations, "installation", installation)
    monkeypatch.setattr(cli.operations, "_execute", execute)
    original = stability.run
    monkeypatch.setattr(stability, "run", lambda *a, **kw: original(*a, **kw, sleep=lambda _: None))
    args = SimpleNamespace(profile=INSTALL, kits=INSTALL)
    row = cli._check(args, {}, INSTALL, counter.append)
    row.update(release=cli.RELEASE, checked_at=STAMP)
    assert len(counter) == (step if fault else 3)
    for output in (json.dumps(row), page.console(row), page.render(row)):
        assert PRIVATE not in output and "78543" not in output
    return row, events


def test_exact_success_has_no_saved_credentials_or_approval(monkeypatch):
    result, events = trial(monkeypatch)
    assert result["ok"] is True and result["completed"] == result["required"] == 3
    assert events == ACTIONS * 3 and result["code"] == "stable"
    html = page.render(result)
    assert html.count("<tbody>") == 8 and html.count(">정상</td>") == 16
    assert "3회 연속 정상 응답" in html and " UTC" in html and "학생 PC" in html
    assert "default-src 'none'" in html and "<script" not in html
    assert not any(key in result for key in ("internal", "https", "pid", "deployment"))


@pytest.mark.parametrize("step", [1, 2, 3])
@pytest.mark.parametrize("fault,code", [
    ("stopped", "stopped"), ("deployment.json", "installation_changed"),
    ("oversized", "installation_changed"),
    ("pilot.csv", "installation_changed"), ("internal", "internal"), ("https", "https"),
    ("error", "check_failed"), ("control", "control_unavailable"), ("cancel", "interrupted"),
])
def test_never_report_prior_success(monkeypatch, step, fault, code):
    row, events = trial(monkeypatch, step=step, fault=fault)
    assert row["code"] == code and row["ok"] is False
    assert row["completed"] == step - 1 and row["failed_at"] == step
    html = page.render(row)
    assert f"{step}회차에서 중단" in html and "3회 연속 정상 응답" not in html
    if fault in ("pilot.csv", "deployment.json", "oversized"):
        assert events == ACTIONS * (step - 1)
    if fault in diagnose.AREAS:
        assert len(row["checks"]) == 16 and html.count(">실패</td>") == 1
        assert "학생 화면" in page.console(row)
    else:
        assert not row["checks"] and "<table" not in html


def test_csv_change_just_after_inspection_is_safe(tmp_path, monkeypatch):
    tool = tmp_path / "fixture.pyz"
    with ZipFile(tool, "x") as z:
        z.writestr("archives.sha256", b"fixture")
    monkeypatch.setattr(sys, "argv", [str(tool)])
    monkeypatch.setattr(cli.driver, "pins", lambda _: {})
    monkeypatch.setattr(cli.operations, "_inspect", lambda *args: (INSTALL, {}, "release"))

    def changed(*args):
        raise csv.Error(PRIVATE)

    monkeypatch.setattr(cli.operations, "installation", changed)
    result = cli.inspect(SimpleNamespace(profile=INSTALL, kits=INSTALL), lambda _: pytest.fail())
    assert not result["ok"] and result["code"] == "installation"
    assert PRIVATE not in json.dumps(result)


def test_server_replacement_does_not_query_other_installation(monkeypatch):
    row, calls = trial(monkeypatch, step=2, fault="restart")
    assert calls == ACTIONS + ["status"]
    assert row["code"] == "server_changed" and "바뀌었습니다" in page.console(row)


def test_report_escapes_all_visible_failure_text(monkeypatch):
    row, _ = trial(monkeypatch, fault="https")
    for item in row["checks"]:
        item["message"] = "<script>bad()</script>"
    html = page.render(row)
    assert "<script>" not in html and "&lt;script&gt;" in html


@pytest.fixture
def media():
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Private .62 replacements required")
    return Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)


def test_pinned_build_is_reproducible_and_read_only(tmp_path, media):
    tool = tmp_path.resolve() / build.NAME
    result = build.build(media, tool)
    before = tool.stat().st_mtime_ns
    actual = tool.read_bytes()
    assert result["size"] == len(actual) <= build.LIMIT and result["sha256"] == sha256(actual).hexdigest()
    assert build.build(media, tool, check=True) == dict(result, checked=True)
    assert before == tool.stat().st_mtime_ns and not result["signed"] and not result["production_approved"]
    with ZipFile(BytesIO(actual)) as package:
        for name, data in build.base._operator(media).items():
            assert package.read(name) == data
    with pytest.raises(FileExistsError):
        build.build(media, tool)
    tool.write_bytes(b"changed")
    with pytest.raises(ValueError):
        build.build(media, tool, check=True)
    assert tool.read_bytes() == b"changed"


@pytest.mark.parametrize("flags,expected", [
    (["--json", "--html"], 2), (["--profile", PRIVATE, "--profile", PRIVATE], 2),
    (["--kits", PRIVATE, "--kits", PRIVATE], 2), (["--pi", PRIVATE], 2),
    (["--unknown=" + PRIVATE], 2), (["--json"], 1), (["--html"], 1), ([], 1),
])
def test_isolated_cli_rejects_untrusted_setup_without_echoing_data(tmp_path, media, flags, expected):
    work = tmp_path.resolve()
    path = work / build.NAME
    build.build(media, path)
    (work / "classroom.json").write_bytes(PRIVATE.encode())
    child = subprocess.run([sys.executable, "-ISB", path, *flags], cwd=work, capture_output=True, timeout=15)
    assert child.returncode == expected and PRIVATE.encode() not in child.stdout + child.stderr
    assert b"Traceback" not in child.stdout + child.stderr
    if flags == ["--json"]:
        result = json.loads(child.stdout)
        assert not child.stderr and not result["ok"] and result["code"] == "configuration"
        assert result["release"] == cli.RELEASE and result["signed"] is result["production_approved"] is False
    if flags == ["--html"]:
        assert child.stdout.startswith(b"<!doctype html>") and b"<table" not in child.stdout
    assert {p.name for p in work.iterdir()} == {build.NAME, "classroom.json"}
