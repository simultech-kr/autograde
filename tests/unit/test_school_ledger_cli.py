"""Supplier CLI in isolated processes with a synthetic ledger and no signing keys."""
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional dispatch requires POSIX", allow_module_level=True)

from scripts.school_ledger import status, store


CLI = Path(store.__file__).resolve().with_name("main.py")
ORG, NUMBER, ACTOR = "ORG-CLI000000001", "ORD-CLI000000001", "OP-TEST"
PIN = "SHA256:" + "A" * 43
DIGEST = sha256(b"synthetic dispatch").hexdigest()


def run(action, db, *args, ok=True):
    command = [sys.executable, "-ISB", CLI, action, "--db", db, *args]
    result = subprocess.run(command, capture_output=True, timeout=30, cwd=db.parent)
    assert not result.stderr, result.stderr.decode(errors="replace")
    body = json.loads(result.stdout)
    assert (result.returncode == 0) is ok, body
    assert body["ok"] is ok
    if ok:
        assert body["action"] == action
    else:
        assert body["stage"] and body["message"]
        assert str(db) not in json.dumps(body, ensure_ascii=False)
    return body


def seed(db, *, active=True):
    store.register(db, institution=ORG, order_id=NUMBER, actor=ACTOR, edition="standard",
                   target="ubuntu-amd64", fingerprint=PIN, bind=lambda: DIGEST)
    if active:
        store.transition(db, institution=ORG, order_id=NUMBER, actor=ACTOR,
                         event="activate", verify=lambda row: DIGEST)


def request_for(db, digest=DIGEST):
    request = db.with_name("학교 요청.json")
    request.write_bytes(status.request(digest))
    request.chmod(0o600)
    return request


@pytest.fixture
def db(tmp_path):
    home = tmp_path.resolve() / "공급사 대장"
    home.mkdir(mode=0o700)
    path = home / "ledger.sqlite3"
    store.init(path)
    return path


def test_cli_init_show_and_no_reinitialization(tmp_path):
    tmp_path.chmod(0o700)
    path = tmp_path.resolve() / "발급 대장.sqlite3"
    run("show", path, ok=False)
    assert not path.exists()
    assert run("init", path)["records"] == 0
    assert path.stat().st_mode & 0o077 == 0
    assert store.listing(path) == []
    seed(path)
    before = store.listing(path)
    run("init", path, ok=False)
    assert store.listing(path) == before
    result = run("show", path)
    assert result["records"] == 1
    assert result["rows"] == [{k: v for k, v in before[0].items() if k != "fingerprint"}]


def test_cli_cancel_requires_scope_and_correct_reason_then_is_terminal(db):
    seed(db)
    before = store.listing(db)
    fields = ("--institution", ORG, "--order-id", NUMBER, "--actor", ACTOR, "--reason", "lost")
    for index, invalid in [(1, "ORG-CLI000000002"), (3, "ORD-CLI000000002"), (5, "A"), (7, "note")]:
        args = list(fields)
        args[index] = invalid
        run("cancel", db, *args, ok=False)
        assert store.listing(db) == before
    result = run("cancel", db, *fields)
    assert result["event"] == "cancel" and result["state"] == "cancelled"
    assert result["dispatch_sha256"] == DIGEST and result["release_checked"] is False
    row, = store.listing(db)
    assert row["state"] == "cancelled"
    event = row["history"][-1]
    assert (event["event"], event["actor"], event["reason"]) == ("cancel", ACTOR, "lost")
    run("cancel", db, *fields, ok=False)
    assert store.listing(db) == [row]


def test_cli_report_is_a_private_read_only_snapshot_with_projected_fields(db):
    seed(db)
    before = store.listing(db)
    report = db.with_name("기관별 이력.html")
    result = run("report", db, "--output", report)
    assert result["records"] == 1 and result["sha256"] == sha256(report.read_bytes()).hexdigest()
    assert report.stat().st_mode & 0o077 == 0
    html = report.read_text(encoding="utf-8")
    assert PIN not in html and str(db) not in html and "{{data}}" not in html
    match = re.search(r'<template id="data">(.*?)</template>', html, re.S)
    assert match
    data = json.loads(unescape(match[1]))
    assert data["generated_at"].endswith("Z")
    assert data["rows"] == [{k: v for k, v in before[0].items() if k != "fingerprint"}]
    assert store.listing(db) == before


def test_cli_pinned_restore_creates_a_separate_verified_ledger(db):
    seed(db)
    backup, output = (db.with_name(name + ".sqlite3") for name in ("backup", "restore"))
    result = run("backup", db, "--output", backup)
    pin = sha256(backup.read_bytes()).hexdigest()
    assert result["records"] == 1 and result["sha256"] == pin
    for args in [(), ("--sha256", "invalid"), ("--sha256", "0" * 64)]:
        run("restore", backup, "--output", output, *args, ok=False)
        assert not output.exists()
    restored = run("restore", backup, "--output", output, "--sha256", pin)
    assert restored["records"] == 1 and restored["sha256"] == sha256(output.read_bytes()).hexdigest()
    assert not output.samefile(backup) and not output.samefile(db)
    assert store.listing(output) == store.listing(backup) == store.listing(db)
    assert backup.stat().st_mode & 0o077 == output.stat().st_mode & 0o077 == 0


def test_cli_respond_records_exact_request_and_current_state_without_signing(db):
    seed(db)
    request = request_for(db)
    raw = request.read_bytes()
    for state in ("active", "cancelled"):
        if state == "cancelled":
            store.transition(db, institution=ORG, order_id=NUMBER, actor=ACTOR, event="cancel", reason="lost")
        before = store.listing(db)
        output = db.with_name(state + ".json")
        result = run("respond", db, "--request", request, "--output", output)
        assert result["state"] == state and result["signing_required"] is True
        assert result["response_sha256"] == sha256(output.read_bytes()).hexdigest()
        assert output.stat().st_mode & 0o077 == 0
        response = json.loads(output.read_bytes())
        assert response["request_sha256"] == sha256(raw).hexdigest()
        assert response["dispatch_sha256"] == DIGEST and response["state"] == state
        assert set(response) == {"schema", "request_sha256", "dispatch_sha256", "state", "issued_at"}
        assert request.read_bytes() == raw and store.listing(db) == before


@pytest.mark.parametrize("fault", ["missing", "malformed", "unknown", "draft", "wrong-extension", "alias"])
def test_cli_respond_rejects_invalid_requests_and_destinations(db, fault):
    seed(db, active=fault != "draft")
    request = request_for(db, "a" * 64 if fault == "unknown" else DIGEST)
    if fault == "malformed":
        request.write_bytes(b'{}\n')
    if fault == "missing":
        request.unlink()
    if fault == "alias":
        alias = db.with_name("alias.json")
        alias.symlink_to(request)
        request = alias
    output = db.with_name("answer.txt" if fault == "wrong-extension" else "answer.json")
    run("respond", db, "--request", request, "--output", output, ok=False)
    assert not output.exists()


@pytest.mark.parametrize("option", ["db", "output", "reason"])
def test_cli_repeated_options_are_rejected_before_writing(db, option):
    seed(db)
    before = store.listing(db)
    output = db.with_name("report.html")
    if option == "reason":
        run("cancel", db, "--institution", ORG, "--order-id", NUMBER, "--actor", ACTOR,
            "--reason", "mistake", "--reason", "lost", ok=False)
    else:
        run("report", db, "--output", output, "--" + option, db if option == "db" else output, ok=False)
    assert not output.exists() and store.listing(db) == before


@pytest.mark.parametrize("action", ["backup", "restore", "report", "respond"])
def test_cli_never_overwrites_an_existing_output(db, action):
    seed(db)
    suffix = {"report": ".html", "respond": ".json"}.get(action, ".sqlite3")
    output = db.with_name("existing" + suffix)
    output.write_bytes(b"retain this file")
    output.chmod(0o600)
    args = []
    if action == "respond":
        args = ["--request", request_for(db)]
    elif action == "restore":
        args = ["--sha256", sha256(db.read_bytes()).hexdigest()]
    run(action, db, "--output", output, *args, ok=False)
    assert output.read_bytes() == b"retain this file"


@pytest.mark.parametrize("fault", ["wrong-extension", "relative", "public-directory", "alias", "dangling-link"])
def test_cli_rejects_unsafe_report_destinations(db, fault):
    seed(db)
    target = db.with_name("out.html")
    output = target
    if fault == "wrong-extension":
        output = target = db.with_name("out.txt")
    elif fault == "relative":
        output = target.name
    elif fault == "public-directory":
        root = db.parent / "shared"
        root.mkdir()
        root.chmod(0o755)
        output = target = root / "out.html"
    elif fault == "alias":
        alias = db.parent / "alias"
        alias.symlink_to(db.parent, target_is_directory=True)
        output = alias / target.name
    else:
        output = db.with_name("alias.html")
        output.symlink_to(target)
    run("report", db, "--output", output, ok=False)
    assert not target.exists()
    if fault == "dangling-link":
        assert output.is_symlink()


def test_cli_rejects_shared_and_linked_databases(db):
    seed(db)
    alias = db.with_name("alias.sqlite3")
    alias.symlink_to(db)
    run("show", alias, ok=False)
    db.chmod(0o644)
    run("show", db, ok=False)
