"""Delayed Mac handle release must never expand the cleanup scope."""
import json
import os

import pytest

if os.name != "posix":
    pytest.skip("POSIX file identity checks", allow_module_level=True)

from test_field_trial_profiles import arm, profile, NEW


@pytest.mark.parametrize("case", ["normal", "released", "held", "replaced", "extra", "changed", "bad-report", "bad-proof"])
def test_finish_single_trial(tmp_path, monkeypatch, case):
    client = arm.protocol(profile(NEW))
    out = tmp_path.resolve()
    work = out / "work-qa"
    home = work / "guest"
    home.mkdir(parents=True)
    ids = tuple(arm.qa_run._identity(p.lstat()) for p in (out, work, home))
    for name in ["staged.json", "staged.sha256", "guest.log", "report.raw"]:
        (home / name).write_bytes(b"test")
    receipt = {"passed": True}
    record = dict(client._evidence(home, receipt), passed=True, production_approved=False)
    pending = dict(record, busy_scratch=True, scratch_removed=False)
    if case == "normal":
        for entry in home.iterdir():
            entry.unlink()
        home.rmdir()
        work.rmdir()
        pending = dict(record, scratch_removed=True)
    (out / "verified.json").write_bytes(client._encode(record))
    (out / "summary.json").write_bytes(client._encode(pending))
    monkeypatch.setattr(client, "verify", lambda *_: {} if case == "bad-report" else receipt)
    monkeypatch.setattr(client, "_check_guest", lambda *_: None)
    monkeypatch.setattr(client.guest, "manifest", lambda *_: b"")
    monkeypatch.setattr(client.guest, "recover", lambda *_: None)
    monkeypatch.setattr(arm.verified_builds, "_open_names", lambda *_: {b"/guest"} if case == "held" else set())
    monkeypatch.setattr(arm.verified_builds.time, "sleep", lambda *_: None)
    if case == "replaced":
        home.rename(out / "keep")
        home.mkdir()
        for entry in (out / "keep").iterdir():
            (home / entry.name).write_bytes(entry.read_bytes())
    elif case == "extra":
        (home / "submission.py").write_text("keep")
    elif case == "changed":
        (home / "report.raw").write_bytes(b"modified")
    elif case == "bad-proof":
        (out / "verified.json").write_bytes(b"{}")
    args = (client, out, out, receipt, record, work, ids)
    if case in ("normal", "released"):
        arm._finish_trial(*args)
        assert not work.exists()
        if case == "released":
            assert json.loads((out / "cleanup.json").read_bytes()) == dict(
                record, cleanup_retried=True, scratch_removed=True)
        else:
            assert not (out / "cleanup.json").exists()
    else:
        with pytest.raises(ValueError):
            arm._finish_trial(*args)
        assert home.is_dir() and not (out / "cleanup.json").exists()
    assert (out / "summary.json").read_bytes() == client._encode(pending)
