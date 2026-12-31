"""Offline release checks. No Apple services, credentials, signing or Xcode needed."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_notary as tool
finally:
    sys.path.pop(0)


JOB = "c17e5bfe-7c17-46f5-8865-58922fe05d00"
TEAM = "ABCDEFGHI0"
PROFILE = "internal profile"
OTHER = "66666666-4444-4444-4444-444444444444"


def archive(path, *, append=None, symlink=None):
    with ZipFile(path, "w") as z:
        for name in tool.FILES:
            info = ZipInfo(name)
            mode = stat.S_IFLNK if symlink == name else stat.S_IFREG
            info.external_attr = (mode | (0o700 if name == tool.BINARY else 0o600)) << 16
            z.writestr(info, b"content")
        if append:
            z.writestr(append, b"unexpected")
    return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def release(tmp_path, monkeypatch):
    src, out = tmp_path / "signed setup.zip", tmp_path / "final.zip"
    pin = archive(src)
    state = SimpleNamespace(src=src, out=out, pin=pin, events=[], fail=None, receipt=tool.receipt_path(src),
                            submit={"id": JOB}, info={"id": JOB, "status": "Accepted"},
                            log={"jobId": JOB, "status": "Accepted", "statusCode": 0, "sha256": pin})

    def verify(app, team):
        assert team == TEAM and app.name == tool.setup.APP
        assert (app.parent / tool.BINARY).read_bytes() == b"content"
        if sys.platform != "win32":
            assert (app.parent / tool.BINARY).stat().st_mode & 0o100
        step = "recheck" if (app / "Contents/CodeResources").exists() else "verify"
        state.events.append(step)
        if state.fail == step:
            raise ValueError("Invalid code signature")

    def run(command, **kwargs):
        assert kwargs["check"] and kwargs["stdin"] == subprocess.DEVNULL and kwargs["capture_output"]
        exe, *args = command
        if exe == tool.XCRUN:
            kind, step, item, *options = args
            if kind == "notarytool":
                assert options[:2] == ["--keychain-profile", PROFILE]
                if step == "submit":
                    assert "--no-wait" in options and "--force" not in options
                    assert item != src and tool.setup.digest(item) == state.pin
                    assert json.loads(state.receipt.read_text())["submission_id"] is None
                else:
                    assert item == JOB and step in ("log", "info")
            else:
                assert kind == "stapler" and item.name == tool.setup.APP
                if step == "staple":
                    (item / "Contents/CodeResources").write_text("ticket")
                else:
                    assert step == "validate" and (item / "Contents/CodeResources").read_text() == "ticket"
        elif exe == "/usr/bin/ditto":
            if args[0] == "-c":
                step = "pack"
                assert "--keepParent" in args and args[-2].name == tool.setup.APP
                state.stapled = args[-2]
                args[-1].write_bytes(b"final-ready")
            else:
                step = "unpack"
                assert args[0] == "-x" and args[-2].read_bytes() == b"final-ready"
                shutil.copytree(state.stapled, args[-1] / tool.setup.APP)
                if state.fail == "swap":
                    (args[-1] / tool.CONTENTS / "Resources/Trial.pyz").write_bytes(b"substituted")
        else:
            assert exe == "/usr/sbin/spctl" and args[:3] == ["--assess", "--type", "execute"]
            step = "gatekeeper"
            if state.fail == "race":
                out.write_bytes(b"already here")
        state.events.append(step)
        if state.fail == step:
            raise subprocess.TimeoutExpired(command, 10, stderr=b"do not print this")
        return SimpleNamespace(stdout=json.dumps(getattr(state, step, {})).encode())

    def invoke(action, *more, team=TEAM):
        options = [action, "--archive", str(src), "--sha256", state.pin, "--team-id", team,
                   "--keychain-profile", PROFILE, *more]
        if action == "finalize":
            options += ["--output", str(out)]
        return tool.main(options)

    state.invoke = invoke
    monkeypatch.setattr(tool, "verify_setup", verify)
    monkeypatch.setattr(tool.subprocess, "run", run)
    return state


def test_verify_before_submit_has_no_keychain_or_network_step(release, capsys):
    args = ["verify", "--archive", str(release.src), "--sha256", release.pin, "--team-id", TEAM]
    assert tool.main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "Verified" and result["sha256"] == release.pin
    assert not result["production_approved"] and not result["submitted"] and not result["notarization_checked"]
    assert release.events == ["verify"] and not release.receipt.exists()
    release.fail = "verify"
    with pytest.raises(SystemExit):
        tool.main(args)
    with pytest.raises(SystemExit):
        tool.main(args + ["--submit-to-apple"])
    assert release.events == ["verify", "verify"] and not release.receipt.exists()


def test_upload_once_and_recheck_before_publish(release, capsys):
    r = release
    assert not r.invoke("submit", "--submit-to-apple")
    assert r.events == ["verify", "submit"]
    assert json.loads(r.receipt.read_text()) == dict(sha256=r.pin, team_id=TEAM, submission_id=JOB)
    with pytest.raises(SystemExit):
        r.invoke("submit", "--submit-to-apple")
    assert r.events.count("submit") == 1
    r.info["status"] = "In Progress"
    assert not r.invoke("status")
    assert r.events[-1] == "info" and "log" not in r.events
    r.info["status"] = "Accepted"
    assert not r.invoke("status")
    assert r.events[-2:] == ["info", "log"]
    r.events.clear()
    assert not r.invoke("finalize")
    assert r.events == ["verify", "info", "log", "staple", "pack", "unpack",
                        "recheck", "validate", "gatekeeper"]
    assert r.out.read_bytes() == b"final-ready" and tool.setup.digest(r.src) == r.pin
    stdout, stderr = capsys.readouterr()
    assert tool.setup.digest(r.out) in stdout and PROFILE not in stdout + stderr
    with pytest.raises(SystemExit):
        r.invoke("finalize")
    assert r.events.count("staple") == 1


@pytest.mark.parametrize("error", ["no-opt-in", "abbreviation", "team", "sha", "traversal", "symlink",
                                    "unexpected", "verify", "missing", "id"])
def test_bad_inputs_never_reach_apple(release, error):
    r = release
    if error == "sha":
        r.pin = "0" * 64
    if error == "traversal":
        r.pin = archive(r.src, append="../outside")
    if error == "unexpected":
        r.pin = archive(r.src, append=tool.CONTENTS + "Resources/sidecar")
    if error == "symlink":
        r.pin = archive(r.src, symlink=tool.BINARY)
    if error == "verify":
        r.fail = "verify"
    with pytest.raises(SystemExit):
        if error in ("no-opt-in", "abbreviation"):
            r.invoke("submit", *([] if error == "no-opt-in" else ["--submit-to"]))
        elif error == "missing":
            r.invoke("finalize")
        elif error == "id":
            r.invoke("status", "--submission-id", "invalid")
        else:
            r.invoke("submit", "--submit-to-apple", team="bad" if error == "team" else TEAM)
    assert set(r.events) <= {"verify"} and not r.receipt.exists() and not r.out.exists()


@pytest.mark.parametrize("change", ["team_id", "sha256", "id", "refuse-symlink"])
def test_saved_receipt_is_bound_to_team_digest_and_job(release, change):
    r = release
    r.invoke("submit", "--submit-to-apple")
    r.events.clear()
    if change == "refuse-symlink":
        r.receipt.unlink()
        try:
            r.receipt.symlink_to(r.src)
        except PermissionError:
            pytest.skip("This host cannot create symbolic links")
    elif change != "id":
        data = json.loads(r.receipt.read_text())
        data[change] = "mismatch"
        r.receipt.write_text(json.dumps(data))
    with pytest.raises(SystemExit):
        r.invoke("status", "--submission-id", OTHER)
    assert r.events == ["verify"]


def test_ambiguous_upload_blocks_retries_and_can_recover_only_after_approval(release, capsys):
    r = release
    r.fail = "submit"
    for _ in range(2):
        with pytest.raises(SystemExit):
            r.invoke("submit", "--submit-to-apple")
    assert r.events.count("submit") == 1
    error = capsys.readouterr().err
    assert PROFILE not in error and "do not print this" not in error and "--submission-id" in error
    r.fail = None
    r.info["status"] = "In Progress"
    r.invoke("status", "--submission-id", JOB)
    assert json.loads(r.receipt.read_text())["submission_id"] is None
    r.info["status"] = "Accepted"
    r.invoke("status", "--submission-id", JOB)
    assert json.loads(r.receipt.read_text())["submission_id"] == JOB
    r.invoke("finalize")
    assert r.events.count("submit") == 1


@pytest.mark.parametrize("change", ["In Progress", "Invalid", "Rejected", "unknown", "wrong-id",
                                    "jobId", "sha256", "statusCode", "status"])
def test_only_matching_apple_log_can_unlock_stapling(release, change):
    r = release
    r.invoke("submit", "--submit-to-apple")
    if change in r.log:
        r.log[change] = OTHER
    elif change == "wrong-id":
        r.info["id"] = OTHER
    else:
        r.info["status"] = change
    with pytest.raises(SystemExit):
        r.invoke("finalize")
    assert "staple" not in r.events and not r.out.exists()


@pytest.mark.parametrize("step", ["info", "log", "staple", "pack", "unpack", "recheck", "validate",
                                  "gatekeeper", "race", "swap"])
def test_finalization_does_not_publish_partial_or_overwrite(release, step):
    r = release
    r.invoke("submit", "--submit-to-apple")
    r.fail = step
    with pytest.raises(SystemExit):
        r.invoke("finalize")
    assert tool.setup.digest(r.src) == r.pin
    if step == "race":
        assert r.out.read_bytes() == b"already here"
    else:
        assert not r.out.exists()
