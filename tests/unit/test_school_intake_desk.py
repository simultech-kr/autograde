"""Restart the guided school intake with a tiny, locally signed synthetic order."""
from datetime import timedelta
from hashlib import sha256
import json
import os
import sys
from types import SimpleNamespace

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School intake requires POSIX", allow_module_level=True)

from scripts.school_dispatch import receipt
from scripts.school_intake import desk
from scripts.school_ledger import status
from test_school_dispatch import sample, received, prepared, signed  # noqa: F401

REJECTED = (OSError, ValueError)


@pytest.fixture
def school(signed):
    options, support, sign = signed
    root = support.parent.parent / "새 설치 자료"
    root.mkdir(mode=0o700)
    shipment = support.parent.rename(root / "shipment")
    inputs = tuple(options[k] for k in ("base", "supplement", "config", "template", "tool"))
    answers = tuple(options[k] for k in ("expect", "institution", "order_id", "fingerprint"))

    def run(*values, renew=False):
        replies, output = iter(values), []

        def ask(prompt):
            output.append(prompt)
            answer = next(replies)
            return answer() if callable(answer) else answer

        try:
            return desk.run(inputs, root, ask=ask, say=output.append, renew=renew)
        finally:
            assert all(secret not in "\n".join(output) for secret in (*answers[1:], str(root)))

    def request(renew=False):
        result = run("yes", *answers, renew=True) if renew else run(*answers)
        assert result["step"] == "requested"
        folder = result["folder"]
        assert folder.is_absolute() and folder.is_relative_to(root) and not folder.is_relative_to(shipment)
        assert not folder.stat().st_mode & 0o077
        raw = (folder / "request.json").read_bytes()
        digest = sha256((shipment / "support/dispatch.json").read_bytes()).hexdigest()
        assert status.read_request(raw)["dispatch_sha256"] == digest
        assert all(secret.encode() not in raw for secret in (*answers[1:], str(root)))
        return folder

    def respond(folder, state="active"):
        body = status.response((folder / "request.json").read_bytes(), state)
        (folder / "response.json").write_bytes(body)
        sign(folder / "response.json.sig", body, status.NAMESPACE)

    return SimpleNamespace(root=root, run=run, request=request, respond=respond, answers=answers)


def test_restart_wait_check_prepare_and_keep_original_files(school):
    folder = school.request()
    waiting = school.run()
    assert waiting["step"] == "waiting" and waiting["folder"] == folder
    school.respond(folder)
    verified = folder / "verified"
    assert school.run("")["step"] == "checked" and not verified.exists()
    assert school.run("yes")["step"] == "prepared"
    assert (verified / "classroom/START.html").is_file()
    receipt_raw = (verified / "classroom/receipt.json").read_bytes()
    snapshot = json.loads((verified / "status.json").read_bytes())
    assert snapshot == json.loads((folder / "response.json").read_bytes())
    assert snapshot["dispatch_sha256"] == json.loads(receipt_raw)["dispatch_sha256"]
    before = {p: (p.stat().st_ino, p.read_bytes()) for p in verified.rglob("*") if p.is_file()}
    with pytest.raises(ValueError, match=desk.ERROR["existing"]):
        school.run("yes")
    assert before == {p: (p.stat().st_ino, p.read_bytes()) for p in verified.rglob("*") if p.is_file()}


@pytest.mark.parametrize("index,other", [(0, "standard"), (1, "ORG-TEST00000001"),
                                          (2, "ORD-TEST00000002"), (3, "SHA256:" + "A" * 43)])
def test_wrong_recipient_or_profile_never_issues_request(school, index, other):
    answers = list(school.answers)
    answers[index] = other
    with pytest.raises(REJECTED):
        school.run(*answers)
    assert not list(school.root.rglob("request.json"))
    assert not list(school.root.rglob("verified"))


@pytest.mark.parametrize("state", ["cancelled", "replaced"])
def test_negative_reply_cannot_be_prepared(school, state):
    folder = school.request()
    school.respond(folder, state)
    with pytest.raises(REJECTED):
        school.run("yes")
    assert not (folder / "verified").exists()


def test_renewal_does_not_reuse_earlier_valid_approval(school):
    old = school.request()
    school.respond(old)
    original = {name: (old / name).read_bytes() for name in ("request.json", "response.json", "response.json.sig")}
    current = school.request(renew=True)
    assert current != old and (current / "request.json").read_bytes() != original["request.json"]
    os.utime(old)
    waiting = school.run()
    assert waiting["step"] == "waiting" and waiting["folder"] == current
    for name in ("response.json", "response.json.sig"):
        (current / name).write_bytes(original[name])
    with pytest.raises(REJECTED):
        school.run("yes")
    assert not list(school.root.rglob("verified"))
    assert all((old / name).read_bytes() == data for name, data in original.items())
    school.respond(current)
    assert school.run("yes")["step"] == "prepared"
    assert (current / "verified/classroom/START.html").is_file()
    assert not (old / "verified").exists()


def test_expired_approval_requires_new_request(school, monkeypatch):
    old = school.request()
    school.respond(old)
    tomorrow = status._now() + timedelta(days=1, seconds=1)
    monkeypatch.setattr(status, "_now", lambda: tomorrow)
    with pytest.raises(REJECTED):
        school.run("yes")
    new = school.request(renew=True)
    assert new != old and not (old / "verified").exists()
    assert school.run()["step"] == "waiting"


def test_cancelled_while_operator_reads_prompt(school):
    folder = school.request()
    school.respond(folder)

    def approve():
        school.respond(folder, "cancelled")
        return "yes"

    with pytest.raises(REJECTED):
        school.run(approve)
    assert not (folder / "verified").exists()
    assert json.loads((folder / "response.json").read_bytes())["state"] == "cancelled"


@pytest.mark.parametrize("damage", ["partial_request", "missing_folder", "missing_record", "prior_record"])
def test_unreadable_latest_request_never_reactivates_previous_one(school, damage):
    previous = school.request()
    school.respond(previous)
    first, = previous.parent.glob("issued-*.json")
    current = school.request(renew=True)
    second, = set(current.parent.glob("issued-*.json")) - {first}
    if damage == "partial_request":
        (current / "request.json").write_bytes(b"partial copy")
    elif damage == "missing_folder":
        current.rename(school.root / "saved")
    elif damage == "missing_record":
        second.unlink()
    else:
        second.write_bytes(first.read_bytes())
    with pytest.raises(REJECTED):
        school.run("yes")
    assert not list(school.root.rglob("verified"))
    replacement = school.request(renew=True)
    assert replacement not in (previous, current) and school.run()["folder"] == replacement


@pytest.mark.parametrize("missing", ["response.json", "response.json.sig"])
def test_resume_after_copying_only_one_reply_file(school, missing):
    folder = school.request()
    school.respond(folder)
    original = (folder / "request.json").read_bytes()
    pending = (folder / missing).rename(school.root / "pending")
    with pytest.raises(ValueError, match=desk.ERROR["partial"]):
        school.run()
    assert not (folder / "verified").exists()
    pending.rename(folder / missing)
    assert school.run("")["step"] == "checked"
    assert (folder / "request.json").read_bytes() == original


def test_simultaneous_request_and_declined_renewal_leave_current_request_intact(school):
    folder = school.request()
    before = (folder / "request.json").read_bytes()
    with pytest.raises(ValueError, match=desk.ERROR["abort"]):
        school.run("", renew=True)
    school.respond(folder)

    def decline():
        with pytest.raises(ValueError, match=desk.ERROR["locked"]):
            school.run("yes", *school.answers, renew=True)
        return ""

    assert school.run(decline)["step"] == "checked"
    assert list(school.root.rglob("request.json")) == [folder / "request.json"]
    assert (folder / "request.json").read_bytes() == before


@pytest.mark.parametrize("filename", ["request.json", "response.json", "response.json.sig"])
@pytest.mark.parametrize("fault", ["changed", "linked"])
def test_resume_checks_actual_evidence_again(school, filename, fault):
    folder = school.request()
    school.respond(folder)
    assert school.run("")["step"] == "checked"
    path = folder / filename
    if fault == "changed":
        path.write_bytes(b"incomplete")
    else:
        saved = path.rename(school.root / "other-file")
        path.symlink_to(saved)
    with pytest.raises(REJECTED):
        school.run("yes")
    assert not (folder / "verified").exists()


def test_resume_checks_server_architecture_again(school, monkeypatch):
    folder = school.request()
    school.respond(folder)
    monkeypatch.setattr(receipt.offline, "local_target", lambda: "macos-arm64")
    with pytest.raises(REJECTED):
        school.run("yes")
    assert not (folder / "verified").exists()


def test_unsigned_change_to_grader_after_check_stops_preparation(school):
    folder = school.request()
    school.respond(folder)
    assert school.run("")["step"] == "checked"
    grader = school.root / "shipment/support" / receipt.grader(receipt.offline.local_target())
    grader.write_bytes(b"revised synthetic fixture")
    with pytest.raises(REJECTED):
        school.run("yes")
    assert not (folder / "verified").exists()


@pytest.mark.parametrize("state", ["replaced", "cancelled"])
def test_reissuing_active_reply_cannot_undo_verified_refusal_of_same_request(school, state):
    folder = school.request()
    school.respond(folder, state)
    with pytest.raises(ValueError, match=desk.ERROR[state]):
        school.run()
    school.respond(folder)
    with pytest.raises(ValueError, match=desk.ERROR[state]):
        school.run("yes")
    assert not (folder / "verified").exists()


def test_final_publication_checks_local_record_even_after_gate_finishes(school, monkeypatch):
    folder = school.request()
    school.respond(folder)
    run = desk.gate.run

    def after_preparation(inputs, **kw):
        result = run(inputs, **kw)
        if kw["action"] == "prepare":
            (folder.parent / "issued-000001.json").write_bytes(b"damaged")
        return result

    monkeypatch.setattr(desk.gate, "run", after_preparation)
    with pytest.raises(ValueError, match="진행 기록"):
        school.run("yes")
    assert not (folder / "verified").exists()
    assert not list(folder.glob(".ag-receive-*"))
