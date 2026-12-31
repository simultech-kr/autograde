"""Exercise retired Mac installer inputs with a private synthetic Git repository."""
import json
import os
import stat
import subprocess
import sys
import time

import pytest

if sys.platform != "darwin":
    pytest.skip("Mac build workspace", allow_module_level=True)

from scripts.maintenance import retired_setup_inputs as app
from test_setup_payloads import BODY, digest, installer

KEY = "10.49.2"


def seal(target, archive, proof, **changes):
    row = dict(release=KEY, synthetic=True, passed=True, production_approved=False,
               progress_through_scoring=True, temporary_cleanup=True,
               installer_sha256=digest(target), setup_sha256=digest(archive))
    proof.write_text(json.dumps({**row, **changes}))
    old = int(time.time()) - 3 * app.vb.AGE
    for n, path in enumerate((target, archive, proof)):
        path.chmod(0o600)
        os.utime(path, (old + n, old + n))
    app.CASES[KEY].update(receipt=digest(proof), size=len(BODY), mtime=target.stat().st_mtime_ns)


@pytest.fixture
def trial(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "checkout"
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("build/\n")
    monkeypatch.setattr(app.vb, "ROOT", root)
    monkeypatch.setattr(app.vb, "idle", lambda path: None)
    monkeypatch.setattr(app.vb, "check_metadata", lambda path: None)
    monkeypatch.setitem(app.CASES, KEY, app.CASES[KEY].copy())
    folder = root / "build/python-professor-check/live492.MYHpvP"
    target = folder / f"Autograde-Python-Trial-{KEY}-arm64.pyz"
    archive = folder / f"Autograde-Python-Setup-{KEY}-arm64.zip"
    proof = folder / "setup-check/setup.json"
    proof.parent.mkdir(parents=True)
    for parent in proof.parents:
        if parent == root:
            break
        parent.chmod(0o700)
    target.write_bytes(BODY)
    installer(archive)
    seal(target, archive, proof)
    return target, archive, proof


def test_only_original_payload_is_retired_and_restoration_is_protected(trial):
    target, archive, proof = trial
    other = target.with_name("unrelated.pyz")
    other.write_bytes(b"keep")
    retained = {p: (p.stat().st_ino, p.read_bytes()) for p in (archive, proof, other)}
    assert app.process(KEY)["status"] == "eligible" and target.read_bytes() == BODY
    assert app.process(KEY, "apply")["status"] == "removed"
    assert app.process(KEY, "verify")["status"] == "packed" and not os.path.lexists(target)
    assert app.process(KEY, "restore")["status"] == "restored"
    assert target.read_bytes() == BODY and stat.S_IMODE(target.stat().st_mode) == 0o600
    assert app.process(KEY, "verify")["status"] == "present"
    with pytest.raises(ValueError):
        app.process(KEY, "apply")
    assert target.read_bytes() == BODY
    assert all((p.stat().st_ino, p.read_bytes()) == expected for p, expected in retained.items())


@pytest.mark.parametrize("change", [
    {"release": "10.49.3"}, {"synthetic": False}, {"passed": 1}, {"progress_through_scoring": False},
    {"temporary_cleanup": False}, {"production_approved": True}, {"installer_sha256": "f" * 64},
    {"setup_sha256": "f" * 64},
])
def test_pinned_receipt_still_has_to_prove_the_matching_trial(trial, change):
    seal(*trial, **change)
    with pytest.raises(ValueError):
        app.process(KEY, "apply")
    assert trial[0].read_bytes() == BODY


@pytest.mark.parametrize("issue", [
    "payload", "zip", "proof", "mtime", "hardlink", "symlink", "archive-link", "proof-link",
    "folder-link", ".preserve", ".building", "SHA256SUMS", "tracked", "busy",
])
def test_unverified_and_protected_inputs_stay_in_place(trial, monkeypatch, issue):
    target, archive, proof = trial
    root = app.vb.ROOT
    if issue in ("payload", "zip", "proof"):
        path = {"payload": target, "zip": archive, "proof": proof}[issue]
        stamp = path.stat().st_mtime_ns
        if issue == "zip":
            installer(path, body=BODY[::-1])
        else:
            path.write_bytes(path.read_bytes()[::-1])
        os.utime(path, ns=(stamp, stamp))
    elif issue == "mtime":
        app.CASES[KEY]["mtime"] += 1
    elif issue == "hardlink":
        os.link(target, root / "second")
    elif issue in ("symlink", "archive-link", "proof-link", "folder-link"):
        path = {"symlink": target, "archive-link": archive, "proof-link": proof, "folder-link": target.parent}[issue]
        path.symlink_to(path.rename(root / "outside"))
    elif issue in (".preserve", ".building", "SHA256SUMS"):
        (target.parent / issue).touch()
    elif issue == "tracked":
        subprocess.run(["git", "-C", root, "add", "-f", target], check=True)
    else:
        def busy(path):
            raise RuntimeError("in use")
        monkeypatch.setattr(app.vb, "idle", busy)
    original = target.lstat().st_ino, target.read_bytes()
    with pytest.raises((ValueError, OSError, RuntimeError)):
        app.process(KEY, "apply")
    assert (target.lstat().st_ino, target.read_bytes()) == original


@pytest.mark.parametrize("issue", ["replacement", "proof", "marker"])
def test_late_changes_during_idle_check_are_preserved(trial, monkeypatch, issue):
    target, _, proof = trial

    def change(path):
        if path != target:
            return
        if issue == "marker":
            (target.parent / ".keep").touch()
        elif issue == "proof":
            proof.write_bytes(b"updated proof")
        else:
            replacement = app.vb.ROOT / "replacement"
            replacement.write_bytes(BODY[::-1])
            replacement.chmod(0o600)
            os.utime(replacement, ns=(app.CASES[KEY]["mtime"],) * 2)
            replacement.replace(target)

    monkeypatch.setattr(app.vb, "idle", change)
    with pytest.raises(ValueError):
        app.process(KEY, "apply")
    assert target.read_bytes() == (BODY[::-1] if issue == "replacement" else BODY)


@pytest.mark.parametrize("change", [{"body": BODY[::-1]}, {"duplicate": True}, {"mode": stat.S_IFLNK | 0o600}])
def test_archive_needs_one_matching_regular_member(trial, change):
    installer(trial[1], **change)
    seal(*trial)
    with pytest.raises(ValueError):
        app.process(KEY, "apply")
    assert trial[0].read_bytes() == BODY


@pytest.mark.parametrize("issue", ["replacement", "dangling", "proof", "archive"])
def test_restore_never_overwrites_a_replacement_or_uses_changed_evidence(trial, issue):
    target, archive, proof = trial
    assert app.process(KEY, "apply")["status"] == "removed"
    if issue == "replacement":
        target.write_bytes(BODY[::-1])
        target.chmod(0o600)
    elif issue == "dangling":
        target.symlink_to(app.vb.ROOT / "missing")
    elif issue == "proof":
        proof.write_bytes(b"changed")
    else:
        installer(archive, body=BODY[::-1])
    with pytest.raises((ValueError, OSError)):
        app.process(KEY, "restore")
    if issue == "replacement":
        assert target.read_bytes() == BODY[::-1]
    elif issue == "dangling":
        assert target.is_symlink() and not target.exists()
    else:
        assert not os.path.lexists(target)


@pytest.mark.parametrize("action", ["apply", "restore"])
def test_folder_lock_prevents_concurrent_cleanup_or_restoration(trial, action):
    target = trial[0]
    if action == "restore":
        app.process(KEY, "apply")
    with app.vb.exclusive(target.parent), pytest.raises(BlockingIOError):
        app.process(KEY, action)
    if action == "apply":
        assert target.read_bytes() == BODY
    else:
        assert not os.path.lexists(target)
