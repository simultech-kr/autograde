"""Offline notary CLI tests. No real signer, system commands, accounts or network."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if sys.version_info < (3, 11) or sys.platform == "win32":
    pytest.skip("Uses POSIX release tooling and hashlib.file_digest", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import bicycle_mac_notary as tool
finally:
    sys.path.pop(0)


TEAM = "ABCDEFGHI0"
JOB = "eee633d8-5029-4106-9d9e-3a3751548135"
OTHER = "8a6c45f3-cb17-4514-810f-68414c4b20b4"
PROFILE = "test profile"
BINARY = "Contents/MacOS/AutogradePython"
FACULTY = "Contents/Resources/Faculty/START.html"


@pytest.fixture
def trial(tmp_path, monkeypatch):
    # Monkeypatch before any signing imports. Guard against accidental calls to
    # subprocess APIs even if a future revision changes how the tools run.
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("Unexpected process"))
    original = tmp_path / "서명된 앱.zip"
    dest = tmp_path / "티켓.zip"
    with ZipFile(original, "x") as z:
        z.writestr(BINARY, b"program")
        z.writestr(FACULTY, b"reviewed faculty content")
    pin = sha256(original.read_bytes()).hexdigest()
    state = SimpleNamespace(source=original, output=dest, pin=pin, events=[], fail=None,
                            receipt=tool.notary.receipt_path(original), submit={"id": JOB},
                            info={"id": JOB, "status": "Accepted"},
                            log={"jobId": JOB, "status": "Accepted", "sha256": pin, "statusCode": 0})

    def unpack(archive, directory, *, stapled):
        assert not list(directory.iterdir()) and directory != tmp_path
        app = directory / tool.APP
        state.events.append("unpack-final" if stapled else "unpack")
        if state.fail == state.events[-1]:
            raise ValueError("rejected archive")
        with ZipFile(archive) as z:
            for filename in z.namelist():
                assert filename in (BINARY, FACULTY, tool.TICKET)
                path = app / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(z.read(filename))
                path.chmod(0o700 if filename == BINARY else 0o600)
        if stapled and state.fail == "changed-payload":
            (app / FACULTY).write_bytes(b"altered")
        if stapled and state.fail == "changed-ticket":
            (app / tool.TICKET).write_bytes(b"foreign")
        if stapled and state.fail == "changed-permissions":
            (app / BINARY).chmod(0o600)
        if state.fail == "extra":
            (directory / "extra").touch()
        return app

    def verify(app, team, *, stapled):
        assert app.name == tool.APP and team == TEAM
        state.events.append("verify-final" if stapled else "verify")
        if state.fail == state.events[-1] or stapled != (app / tool.TICKET).is_file():
            raise ValueError("rejected signature")
        return {"version": "1.8.0", "production_approved": False}

    def run(command, **kwargs):
        assert kwargs["check"] and kwargs["capture_output"] and kwargs["stdin"] == subprocess.DEVNULL
        binary, *args = command
        if binary == tool.notary.XCRUN:
            kind, event, item, *options = args
            if kind == "notarytool":
                assert options[:2] == ["--keychain-profile", PROFILE]
                if event == "submit":
                    assert "--no-wait" in options and "--force" not in options
                    assert item != original and tool.fingerprint(item) == pin
                    assert json.loads(state.receipt.read_bytes())["submission_id"] is None
                else:
                    assert item == JOB and event in ("log", "info")
            else:
                assert kind == "stapler" and item.name == tool.APP
                ticket = item / tool.TICKET
                if event == "staple":
                    ticket.write_bytes(b"ticket")
                    if state.fail == "swap-on-staple":
                        (item / BINARY).write_bytes(b"altered")
                else:
                    assert event == "validate" and ticket.read_bytes() == b"ticket"
        elif binary == "/usr/bin/ditto":
            event = "pack"
            app, archive = args[-2:]
            assert args[:-2] == ["-c", "-k", "--keepParent", "--norsrc"] and app.name == tool.APP
            assert archive != dest
            with ZipFile(archive, "x") as z:
                for name in (BINARY, FACULTY, tool.TICKET):
                    z.write(app / name, name)
            state.latest = archive
        else:
            assert binary == "/usr/sbin/spctl" and args[:-1] == [
                "--assess", "--type", "execute", "--ignore-cache", "--no-cache"]
            assert args[-1].name == tool.APP
            event = "assess"
            if state.fail == "race":
                dest.write_bytes(b"keep")
            if state.fail == "race-package":
                state.latest.write_bytes(b"changed")
        if state.fail == "replace-at-" + event:
            state.receipt.write_text(state.receipt.read_text().replace(JOB, OTHER))
        state.events.append(event)
        if event == state.fail:
            raise subprocess.CalledProcessError(1, command, stderr=b"sensitive tool error")
        return SimpleNamespace(stdout=json.dumps(getattr(state, event, {})).encode())

    def invoke(action, *extra, source=original, expected=pin, team=TEAM, profile=PROFILE):
        argv = [action, "--archive", str(source), "--team-id", team, "--sha256", expected]
        if action not in ("verify", "verify-final"):
            argv += ["--keychain-profile", profile]
        if action == "finalize":
            argv += ["--output", str(dest)]
        return tool.main(argv + list(extra))

    monkeypatch.setitem(sys.modules, "scripts.bicycle_mac_sign",
                        SimpleNamespace(extract_candidate=unpack, verify_signed=verify))
    monkeypatch.setattr(subprocess, "run", run)
    state.invoke = invoke
    return state


def test_local_check_uses_only_the_signed_bytes(trial, capsys):
    assert trial.invoke("verify") == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "Verified" and result["sha256"] == trial.pin
    assert not any(result[key] for key in ("submitted", "ticket_validated", "gatekeeper_assessed",
                                           "production_approved"))
    assert trial.events == ["unpack", "verify"] and not trial.receipt.exists()


def test_sign_to_stapled_zip_and_second_mac(trial, capsys):
    r = trial
    assert r.invoke("submit", "--submit-to-apple") == 0
    assert r.events == ["unpack", "verify", "submit"]
    assert json.loads(r.receipt.read_bytes()) == dict(sha256=r.pin, team_id=TEAM, submission_id=JOB)
    assert json.loads(capsys.readouterr().out)["status"] == "Submitted"
    with pytest.raises(SystemExit):
        r.invoke("submit", "--submit-to-apple")
    assert r.events.count("submit") == 1
    assert r.invoke("status") == 0
    assert r.events[-4:] == ["unpack", "verify", "info", "log"]
    assert json.loads(capsys.readouterr().out)["status"] == "Accepted"
    r.events.clear()
    assert r.invoke("finalize") == 0
    assert r.events == ["unpack", "verify", "info", "log", "staple", "verify-final", "pack",
                        "unpack-final", "verify-final", "validate", "assess"]
    result = json.loads(capsys.readouterr().out)
    assert result["submitted_sha256"] == r.pin == tool.fingerprint(r.source)
    assert result["sha256"] == tool.fingerprint(r.output) != r.pin
    assert result["ticket_validated"] and result["gatekeeper_assessed"] and not result["production_approved"]
    r.events.clear()
    r.receipt.unlink()
    assert r.invoke("verify-final", source=r.output, expected=result["sha256"]) == 0
    assert r.events == ["unpack-final", "verify-final", "validate", "assess"]
    assert json.loads(capsys.readouterr().out)["status"] == "VerifiedFinal"


@pytest.mark.parametrize("failure", ["no-opt-in", "abbreviated", "team", "sha", "profile", "unpack", "extra",
                                      "verify", "symlink", "existing-output", "missing-record", "no-ticket"])
def test_bad_inputs_stop_before_apple(trial, failure):
    r = trial
    r.fail = failure
    source = r.source
    if failure == "symlink":
        source = r.source.with_name("link.zip")
        source.symlink_to(r.source)
    if failure == "existing-output":
        r.output.write_bytes(b"existing")
    with pytest.raises(SystemExit):
        if failure in ("no-opt-in", "abbreviated"):
            r.invoke("submit", *([] if failure == "no-opt-in" else ["--submit-to"]))
        elif failure in ("existing-output", "missing-record"):
            r.invoke("finalize")
        elif failure == "no-ticket":
            r.invoke("verify-final")
        else:
            r.invoke("submit", "--submit-to-apple", source=source, expected="0"*64 if failure == "sha" else r.pin,
                     team="bad" if failure == "team" else TEAM, profile="--force" if failure == "profile" else PROFILE)
    assert set(r.events) <= {"verify", "verify-final", "unpack", "unpack-final"}
    assert not r.receipt.exists()
    if r.output.exists():
        assert r.output.read_bytes() == b"existing"


def test_ambiguous_submission_recovery_checks_the_exact_log(trial, capsys):
    r = trial
    r.fail = "submit"
    for _ in range(2):
        with pytest.raises(SystemExit):
            r.invoke("submit", "--submit-to-apple")
    assert r.events.count("submit") == 1
    error = capsys.readouterr().err
    assert "--submission-id" in error and PROFILE not in error and "sensitive tool error" not in error
    r.fail = None
    r.info["status"] = "In Progress"
    assert not r.invoke("status", "--submission-id", JOB)
    assert json.loads(r.receipt.read_bytes())["submission_id"] is None
    r.info["status"] = "Accepted"
    r.log["sha256"] = "0"*64
    with pytest.raises(SystemExit):
        r.invoke("status", "--submission-id", JOB)
    assert json.loads(r.receipt.read_bytes())["submission_id"] is None
    r.log["sha256"] = r.pin
    assert not r.invoke("status", "--submission-id", JOB)
    assert json.loads(r.receipt.read_bytes())["submission_id"] == JOB


@pytest.mark.parametrize("field", ["team_id", "sha256", "submission_id", "symlink", "hardlink",
                                   "duplicate", "malformed", "oversize", "unexpected"])
def test_submission_binding(trial, field):
    r = trial
    r.invoke("submit", "--submit-to-apple")
    r.events.clear()
    data = json.loads(r.receipt.read_bytes())
    if field == "symlink":
        r.receipt.unlink()
        r.receipt.symlink_to(r.source)
    elif field == "hardlink":
        r.receipt.with_name("alias").hardlink_to(r.receipt)
    elif field == "duplicate":
        r.receipt.write_text('{"sha256": "wrong",' + r.receipt.read_text()[1:])
    elif field == "malformed":
        r.receipt.write_text("[]")
    elif field == "oversize":
        r.receipt.write_text(r.receipt.read_text() + " " * 1024)
    else:
        data[field] = OTHER
        r.receipt.write_text(json.dumps(data))
    with pytest.raises(SystemExit):
        r.invoke("status", "--submission-id", JOB)
    assert r.events == ["unpack", "verify"]


@pytest.mark.parametrize("mode", ["In Progress", "Invalid", "Rejected", "unknown", "id", "jobId", "status",
                                  "sha256", "statusCode"])
def test_matching_log_required_to_finalize(trial, mode):
    r = trial
    r.invoke("submit", "--submit-to-apple")
    if mode in r.log:
        r.log[mode] = OTHER
    elif mode == "id":
        r.info["id"] = OTHER
    else:
        r.info["status"] = mode
    with pytest.raises(SystemExit):
        r.invoke("finalize")
    assert "staple" not in r.events and not r.output.exists()


@pytest.mark.parametrize("failure", ["info", "log", "staple", "swap-on-staple", "pack", "unpack-final",
                                      "verify-final", "changed-payload", "changed-ticket", "changed-permissions",
                                      "validate", "assess", "race", "race-package", "replace-at-log",
                                      "replace-at-assess"])
def test_finalize_is_atomic_and_never_overwrites(trial, failure):
    r = trial
    r.invoke("submit", "--submit-to-apple")
    r.fail = failure
    with pytest.raises(SystemExit):
        r.invoke("finalize")
    assert tool.fingerprint(r.source) == r.pin
    if failure == "race":
        assert r.output.read_bytes() == b"keep"
    else:
        assert not r.output.exists()
