"""Exercise staging retirement only in a disposable synthetic checkout."""
from hashlib import sha256
import json
import os
import stat
import subprocess
import time
import zipfile

import pytest

if os.name != "posix":
    pytest.skip("Mac build host only", allow_module_level=True)

from scripts.maintenance import verified_trial_staging as staging

NAME = "synthetic/mac/old.pyz"
BODY = b"synthetic PYZ content"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def installer(path, member=staging.MEMBER, body=BODY, mode=stat.S_IFREG | 0o600, duplicate=False):
    entry = zipfile.ZipInfo(member)
    entry.external_attr = mode << 16
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(entry, body)
        if duplicate:
            with pytest.warns(UserWarning, match="Duplicate name"):
                z.writestr(member, body)


def repin(archive, proof, sums):
    sums.write_text("".join(f"{digest(p)}  {p.name}\n" for p in (archive, proof)))
    staging.portal.SETS["release"] = (digest(sums), archive.name, ("synthetic/mac",))
    staging.TRIALS[NAME] = ("release", digest(archive), sha256(BODY).hexdigest())


@pytest.fixture
def trial(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "checkout"
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("build/\n")
    copy = root / "build/python-professor-check" / NAME
    copy.parent.mkdir(parents=True)
    for path in copy.parents:
        if path == root:
            break
        path.chmod(0o700)
    copy.write_bytes(BODY)
    copy.chmod(0o600)
    delivery = root.parent / "output/release"
    delivery.mkdir(parents=True)
    archive = delivery / "setup.zip"
    installer(archive)
    proof = delivery / "classroom-20.json"
    proof.write_text(json.dumps(dict(synthetic=True, passed=True, production_approved=False)))
    sums = delivery / "SHA256SUMS"
    monkeypatch.setattr(staging, "TRIALS", {})
    monkeypatch.setattr(staging.portal, "SETS", {})
    repin(archive, proof, sums)
    now = time.time() + 2 * staging.vb.AGE
    monkeypatch.setattr(staging.time, "time", lambda: now)
    monkeypatch.setattr(staging.vb, "idle", lambda path: None)
    monkeypatch.setattr(staging.vb, "check_metadata", lambda path: None)
    return root, copy, archive, proof, sums


def test_preview_and_apply_preserve_archive_proof_and_neighbours(trial):
    root, copy, archive, proof, sums = trial
    other = copy.with_name("other.pyz")
    other.write_bytes(BODY)
    duplicate = copy.parent.parent / copy.name
    duplicate.write_bytes(BODY)
    retained = {p: p.read_bytes() for p in (other, duplicate, archive, proof, sums)}
    preview, = staging.sweep(root)
    assert preview == dict(copy=f"build/python-professor-check/{NAME}", status="eligible",
                           bytes=len(BODY), sha256=digest(copy), files_verified=2,
                           delivery="release/setup.zip", archive_sha256=digest(archive), member=staging.MEMBER)
    assert copy.read_bytes() == BODY
    assert staging.sweep(root, apply=True) == [{**preview, "status": "removed"}]
    assert not copy.exists() and staging.sweep(root, apply=True) == []
    assert all(path.read_bytes() == data for path, data in retained.items())


def test_folder_probe_never_sees_our_own_directory_handle(trial, monkeypatch):
    root, copy, *_ = trial
    events = []
    original_open = os.open

    def observe(path, flags, *args, **kwargs):
        if path == copy.parent and flags == staging.vb.DIRECTORY:
            events.append("open folder")
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", observe)
    monkeypatch.setattr(staging.vb, "idle", lambda path: events.append("probe"))
    preview, = staging.sweep(root)
    assert preview["status"] == "eligible" and events == ["probe", "probe", "open folder"]


@pytest.mark.parametrize("issue", [
    "wrong-path", "duplicate", "link", "bad-payload", "truncated", "wrong-mode",
    "zip-pin", "payload-pin", "failed", "live", "approved",
])
def test_complete_manifest_alone_is_insufficient(trial, issue):
    root, copy, archive, proof, sums = trial
    if issue == "wrong-path":
        installer(archive, member="another/Trial.pyz")
    elif issue == "duplicate":
        installer(archive, duplicate=True)
    elif issue == "link":
        installer(archive, mode=stat.S_IFLNK | 0o600)
    elif issue == "bad-payload":
        installer(archive, body=BODY[::-1])
    elif issue == "wrong-mode":
        installer(archive, mode=stat.S_IFREG | 0o644)
    elif issue == "truncated":
        archive.write_bytes(archive.read_bytes()[:-20])
    elif issue in ("failed", "live", "approved"):
        change = {"failed": {"passed": False}, "live": {"synthetic": False},
                  "approved": {"production_approved": True}}[issue]
        proof.write_text(json.dumps({**json.loads(proof.read_bytes()), **change}))
    repin(archive, proof, sums)
    if issue in ("zip-pin", "payload-pin"):
        package, outer, inner = staging.TRIALS[NAME]
        staging.TRIALS[NAME] = (package, "0" * 64 if issue == "zip-pin" else outer,
                                "0" * 64 if issue == "payload-pin" else inner)
    result, = staging.sweep(root, apply=True)
    assert result["status"] == "retained" and copy.read_bytes() == BODY


@pytest.mark.parametrize("issue", [
    "changed", "archive", "manifest", "missing-proof", "recent", "recent-proof", "mode", "tracked",
    "unignored", "metadata", "busy", "unknown", ".keep", ".building", "SHA256SUMS", ".git",
    "writable", "hardlink", "link", "archive-link", "parent-link",
])
def test_retain_changed_active_and_protected_paths(trial, monkeypatch, issue):
    root, copy, archive, proof, sums = trial
    if issue == "changed":
        copy.write_bytes(BODY[::-1])
    elif issue == "archive":
        archive.write_bytes(b"changed")
    elif issue == "manifest":
        sums.write_text("")
    elif issue == "missing-proof":
        proof.unlink()
    elif issue in ("recent", "recent-proof"):
        os.utime(copy if issue == "recent" else proof, (time.time(), time.time()))
    elif issue == "mode":
        copy.chmod(0o644)
    elif issue == "tracked":
        subprocess.run(["git", "-C", root, "add", "-f", copy], check=True)
    elif issue == "unignored":
        (root / ".gitignore").write_text("")
    elif issue in ("metadata", "busy", "unknown"):
        def blocked(path):
            if issue == "busy":
                raise staging.vb.StillOpen("busy")
            raise OSError("cannot check")
        monkeypatch.setattr(staging.vb, "check_metadata" if issue == "metadata" else "idle", blocked)
    elif issue in (".keep", ".building", "SHA256SUMS", ".git"):
        (copy.parent.parent / issue).touch()
    elif issue == "writable":
        copy.parent.chmod(0o770)
    elif issue == "hardlink":
        os.link(copy, root / "another")
    elif issue in ("link", "archive-link", "parent-link"):
        path = {"link": copy, "archive-link": archive, "parent-link": copy.parent}[issue]
        path.symlink_to(path.rename(root / "elsewhere"))
    before = copy.lstat().st_ino, copy.read_bytes()
    result, = staging.sweep(root, apply=True)
    assert result["status"] == "retained" and (copy.lstat().st_ino, copy.read_bytes()) == before


@pytest.mark.parametrize("issue", ["copy", "archive", "proof", "sums", "busy", "marker", "tracked"])
def test_recheck_before_unlink(trial, monkeypatch, issue):
    root, copy, archive, proof, sums = trial
    checks = 0

    def change(path):
        nonlocal checks
        assert path == copy.parent
        checks += 1
        if checks == 2:
            if issue == "busy":
                raise staging.vb.StillOpen("busy")
            if issue == "marker":
                (copy.parent / ".keep").touch()
                return
            if issue == "tracked":
                subprocess.run(["git", "-C", root, "add", "-f", copy], check=True)
                return
            source = {"copy": copy, "archive": archive, "proof": proof, "sums": sums}[issue]
            replacement = root / "replacement"
            replacement.write_bytes(source.read_bytes())
            replacement.chmod(0o600)
            replacement.replace(source)

    monkeypatch.setattr(staging.vb, "idle", change)
    row, = staging.sweep(root, apply=True)
    assert checks == 2 and row["status"] == "retained" and copy.read_bytes() == BODY
