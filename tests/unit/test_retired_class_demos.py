"""Only synthetic, ignored app copies in a temporary Git repository."""
from hashlib import sha256
import os
import subprocess
import time
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Requires POSIX directory descriptors", allow_module_level=True)

from scripts.maintenance import retired_class_demos as retire

KEY = "R10.15"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def age(home):
    old = time.time() - 48 * 3600
    for path in (*home.rglob("*"), home):
        os.utime(path, (old, old), follow_symlinks=False)


def snapshot(home):
    return {p: retire.vb.stamp(p.lstat()) for p in home.rglob("*")}


@pytest.fixture
def demo(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    root = tmp_path.resolve()
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("build/\n")
    home = root / "build/python-class-demo/mac-class-r1015"
    app = home / "시연/Autograde Class.app"
    binary = app / "Contents/MacOS/editor"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"editor")
    info = app / "Contents/Info.plist"
    info.write_bytes(b"plist")
    archive = home / "delivery/Autograde-Class-Mac-arm64.zip"
    sums = archive.with_name("SHA256SUMS")
    live = home / "qa/live3.json"
    archive.parent.mkdir()
    live.parent.mkdir()
    with ZipFile(archive, "x") as bundle:
        for part in (app, *app.rglob("*")):
            part.chmod(0o700 if part.is_dir() else 0o600)
            bundle.write(part, part.relative_to(app.parent).as_posix())
    sums.write_text(f"{digest(archive)}  {archive.name}\n")
    live.write_bytes(b'{"synthetic":true}\n')
    for part in (home.parent.parent, home.parent, home, app.parent, archive.parent, live.parent):
        part.chmod(0o700)
    for part in (archive, sums, live):
        part.chmod(0o600)
    age(home)
    monkeypatch.setitem(retire.CASES, KEY, (home.name, "delivery", live.name,
                                          digest(archive), digest(sums), digest(live)))
    monkeypatch.setattr(retire, "_signature", lambda *args: None)
    monkeypatch.setattr(retire.vb, "idle", lambda *args: None)
    monkeypatch.setattr(retire.vb, "check_metadata", lambda *args: None)
    monkeypatch.setattr(retire.copies.vb, "check_metadata", lambda *args: None)
    return SimpleNamespace(root=root, home=home, app=app, binary=binary, info=info,
                           archive=archive, sums=sums, live=live)


def test_preview_then_remove_only_the_validated_copy_and_skip_on_repeat(demo):
    d = demo
    other = d.home.parent / "current/시연/Autograde Class.app/student.py"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"keep")
    before = snapshot(d.home.parent)
    expected_bytes = d.binary.stat().st_size + d.info.stat().st_size
    preview = retire.run(d.root, KEY)
    assert preview["status"] == "eligible" and preview["bytes"] == expected_bytes
    assert snapshot(d.home.parent) == before
    applied = retire.run(d.root, KEY, apply=True)
    assert applied["status"] == "removed" and applied["bytes"] == expected_bytes
    assert not os.path.lexists(d.app)
    for path in (other, d.archive, d.sums, d.live):
        assert retire.vb.stamp(path.lstat()) == before[path]
    remaining = snapshot(d.home.parent)
    assert retire.run(d.root, KEY, apply=True)["status"] == "absent"
    assert snapshot(d.home.parent) == remaining


@pytest.mark.parametrize("change", [
    "edit", "missing", "permissions", "extra-file", "beside-app", ".keep", ".building",
    ".preserve", ".retain", ".in-use",
    "symlink", "hardlink", "linked-app", "linked-zip", "zip", "sums", "live", "fresh", "tracked",
])
def test_uncertain_or_protected_copy_is_preserved(demo, change):
    d = demo
    if change == "edit":
        d.binary.write_bytes(b"edited")  # Same size as the retained member.
    elif change == "missing":
        d.info.unlink()
    elif change == "permissions":
        d.binary.chmod(0o700)
    elif change == "extra-file":
        (d.app / "Contents/student.py").write_bytes(b"keep")
    elif change == "beside-app":
        (d.app.parent / "student.py").write_bytes(b"keep")
    elif change.startswith("."):
        (d.home / change).touch()
    elif change == "symlink":
        original = d.binary.rename(d.root / "editor")
        d.binary.symlink_to(original)
    elif change == "hardlink":
        os.link(d.binary, d.root / "editor")
    elif change == "linked-app":
        original = d.app.rename(d.root / "student.app")
        d.app.symlink_to(original, target_is_directory=True)
    elif change == "linked-zip":
        original = d.archive.rename(d.root / "original.zip")
        d.archive.symlink_to(original)
    elif change == "zip":
        d.archive.write_bytes(b"damaged")
    elif change == "sums":
        d.sums.write_text(f"{'0' * 64}  {d.archive.name}\n")
    elif change == "live":
        d.live.write_bytes(b"{}")
    elif change == "tracked":
        subprocess.run(["git", "-C", d.root, "add", "-f", "--", d.binary], check=True)
    age(d.home)
    if change == "fresh":
        os.utime(d.binary)
    before = snapshot(d.root)
    with pytest.raises((ValueError, OSError, BadZipFile)):
        retire.run(d.root, KEY, apply=True)
    assert snapshot(d.root) == before


def test_app_opened_during_inspection_is_not_removed(demo, monkeypatch):
    calls = []

    def idle(path):
        if path == demo.app:
            calls.append(path)
        if len(calls) > 1:
            raise retire.vb.StillOpen("held")

    monkeypatch.setattr(retire.vb, "idle", idle)
    before = snapshot(demo.home)
    with pytest.raises(retire.vb.StillOpen):
        retire.run(demo.root, KEY, apply=True)
    assert len(calls) >= 2
    assert snapshot(demo.home) == before


def test_evidence_replaced_mid_check_stops_before_removal(demo, monkeypatch):
    def replace_receipt(*args):
        demo.live.write_bytes(b"changed")

    monkeypatch.setattr(retire, "_signature", replace_receipt)
    before = snapshot(demo.app)
    with pytest.raises(ValueError):
        retire.run(demo.root, KEY, apply=True)
    assert demo.live.read_bytes() == b"changed"
    assert snapshot(demo.app) == before


def test_absent_copy_is_not_success_if_the_archive_is_lost(demo):
    demo.app.rename(demo.root / "elsewhere.app")
    demo.archive.write_bytes(b"damaged")
    age(demo.home)
    with pytest.raises(ValueError):
        retire.run(demo.root, KEY, apply=True)
    assert (demo.root / "elsewhere.app/Contents/MacOS/editor").read_bytes() == b"editor"
