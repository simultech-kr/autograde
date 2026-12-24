"""The recovery kit accepts only private, matched handovers and full, role-specific proof."""
from hashlib import sha256
import importlib
import io
import json
import os
from pathlib import Path
import tarfile

import pytest


@pytest.fixture
def app(monkeypatch):
    if os.name != "posix":
        pytest.skip("The recovery launcher runs only on Ubuntu")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    trial = importlib.import_module("restore_classroom_trial")
    monkeypatch.setattr(trial, "_machine", lambda nonce: "1" * 64)
    return trial


@pytest.fixture
def transfer(tmp_path, app, monkeypatch):
    base = tmp_path.resolve()

    def generate(mode="latest", **changes):
        files = base / "private"
        files.mkdir(mode=0o700)
        for name in app.COMMON:
            (files / name).write_bytes(b"synthetic")
        if mode == "latest":
            (files / "latest").mkdir()
            (files / "latest/state.sqlite3").write_bytes(b"reference")
            (files / "before-rotation.tar.gz").write_bytes(b"older")
        nonce = os.urandom(16).hex()
        record = dict(kit=app.KIT_SHA, site=str(app._site(nonce) / "server"),
                      history=sha256(b"synthetic").hexdigest(), backup=sha256(b"synthetic").hexdigest())
        (files / "expected.json").write_text(json.dumps(record))
        metadata = app._meta(nonce, mode, 37.8)
        metadata.update(changes)
        bundle = base / "archive"
        digest = app._pack(files, bundle, metadata)
        bundle.chmod(0o600)
        monkeypatch.setattr(app, "_machine", lambda nonce: "2" * 64)
        return bundle, digest, base / "received"
    return generate


@pytest.mark.parametrize("mode", ("latest", "ledger"))
def test_handover_is_private_and_separate_from_public_report(transfer, app, mode):
    path, digest, location = transfer(mode)
    result = app._read_transfer(path, digest, location)
    assert result["mode"] == mode and result["kit"] == app.KIT_SHA
    assert result["tag"] != app._machine(result["nonce"])
    assert (location / "synthetic.json").stat().st_mode & 0o777 == 0o600
    assert (location / "latest").exists() == (mode == "latest")
    assert (location / "before-rotation.tar.gz").exists() == (mode == "latest")


@pytest.mark.parametrize("changes", [
    {"kit": "f" * 64}, {"nonce": "../another-path"}, {"tag": "2" * 64}, {"schema": "other"},
    {"synthetic": False}, {"seconds": True}, {"seconds": 0}, {"seconds": float("nan")}, {"extra": "secret"},
])
def test_different_kit_same_host_wrong_role_or_untrusted_metadata_are_not_accepted(transfer, app, changes):
    with pytest.raises(app.Stop) as exc:
        app._read_transfer(*transfer(**changes))
    assert "secret" not in str(exc.value) and "another-path" not in str(exc.value)


@pytest.mark.parametrize("problem", ["readable", "link", "hardlink", "extra-byte", "wrong-digest"])
def test_untrusted_file_rejected_before_unpacking(transfer, app, problem):
    path, digest, location = transfer()
    if problem == "readable":
        path.chmod(0o644)
    elif problem == "link":
        path.symlink_to(path.rename(path.with_suffix(".real")))
    elif problem == "hardlink":
        path.with_suffix(".alias").hardlink_to(path)
    elif problem == "extra-byte":
        with path.open("ab") as stream:
            stream.write(b"x")
    else:
        digest = "0" * 64
    with pytest.raises(app.Stop):
        app._read_transfer(path, digest, location)
    assert not location.exists()


@pytest.mark.parametrize("name,kind", [
    ("../outside", tarfile.REGTYPE), ("/outside", tarfile.REGTYPE), ("latest", tarfile.SYMTYPE),
    ("latest", tarfile.LNKTYPE), ("backup.tar.gz", tarfile.FIFOTYPE), ("random", tarfile.REGTYPE),
])
def test_unexpected_members_cannot_write_outside_the_trial(app, tmp_path, name, kind):
    path = tmp_path.resolve() / "bad"
    with tarfile.open(path, "x:gz") as archive:
        member = tarfile.TarInfo(name)
        member.type = kind
        member.linkname = "../outside" if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE) else ""
        archive.addfile(member, io.BytesIO())
    path.chmod(0o600)
    with pytest.raises(app.Stop):
        app._read_transfer(path, app.host.digest(path), path.parent / "result")
    assert not (tmp_path / "outside").exists()


@pytest.mark.parametrize("role", ("source", "recover"))
@pytest.mark.parametrize("mode", ("latest", "ledger"))
def test_no_success_when_a_check_is_skipped_or_services_are_still_running(app, role, mode):
    lines = list(app.SOURCE if role == "source" else app.RECOVER + app.GUARDS[mode])
    status = dict(role=role, latest=mode == "latest", stopped=True, sha256=app.KIT_SHA, synthetic=True)
    end = json.dumps(status)
    app._verified(lines + [end], role, mode)
    for index, line in enumerate(lines):
        with pytest.raises(app.Stop):
            app._verified(lines[:index] + lines[index + 1:] + [end], role, mode)
        with pytest.raises(app.Stop):
            app._verified(lines + [line, end], role, mode)
    for changed in ({"latest": mode != "latest"}, {"stopped": False}, {"sha256": "a" * 64}):
        with pytest.raises(app.Stop):
            app._verified(lines + [json.dumps({**status, **changed})], role, mode)


def test_cleanup_removes_locked_answer_trees_without_changing_any_link_targets(tmp_path, app):
    outside = tmp_path.resolve() / "external"
    outside.mkdir()
    control = outside / "existing.txt"
    control.write_bytes(b"stay")
    site = tmp_path.resolve() / "owned"
    directory = site / "server/server/data/answer"
    directory.mkdir(parents=True)
    (directory / "main.py").write_bytes(b"print(1)")
    (directory / "link").symlink_to(outside)
    try:
        outside.chmod(0o500)
        directory.chmod(0o500)
        app._cleanup(site)
        assert not site.exists()
        assert outside.stat().st_mode & 0o777 == 0o500 and control.read_bytes() == b"stay"
    finally:
        outside.chmod(0o700)


@pytest.mark.parametrize("marker", ["nginx.pid", "control.sock", "supervisor.lock"])
def test_a_potentially_live_trial_is_never_erased(tmp_path, app, marker):
    site = tmp_path.resolve() / "new"
    run = site / "server/server/run"
    run.mkdir(parents=True)
    with (run / marker).open("xb") as lock:
        app.fcntl.flock(lock, app.fcntl.LOCK_EX)
        with pytest.raises(app.Stop, match="종료"):
            app._cleanup(site)
        assert (run / marker).exists()
    (run / marker).unlink()
    app._cleanup(site)
    assert not site.exists()


@pytest.mark.parametrize("drained", [False, True])
def test_timeout_requests_graceful_stop_and_waits_before_cleanup(app, monkeypatch, tmp_path, drained):
    from unittest.mock import Mock
    site = tmp_path.resolve() / "trial"
    child = Mock()
    timeout = app.subprocess.TimeoutExpired("test", 1)
    child.communicate.side_effect = [timeout, (b"", b"") if drained else timeout]
    child.poll.return_value = 0 if drained else None
    monkeypatch.setattr(app.subprocess, "Popen", lambda *a, **kw: child)
    with pytest.raises(app.Stop):
        app._process([], tmp_path, {}, site)
    child.terminate.assert_called_once()
    assert child.communicate.call_count == 2 and site.exists() != drained
