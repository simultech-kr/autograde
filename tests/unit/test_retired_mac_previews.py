"""Tiny synthetic preview/receipt pairs only. Never use the developer's dist or output."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

if os.name != "posix":
    pytest.skip("Requires POSIX directory descriptors", allow_module_level=True)

from scripts.maintenance import retired_mac_previews as retire

builds, delivery = retire.builds, retire.delivery
APP = retire.APP
PREVIEW = "local-practice-0.5.25"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def age(path):
    old = time.time() - 2 * builds.AGE
    for entry in (*path.rglob("*"), path):
        os.utime(entry, (old, old), follow_symlinks=False)


def successor(root, monkeypatch):
    name, archive, _, prefix, extras = delivery.KITS["mac"]
    kit = root.parent / "output" / name
    kit.mkdir(parents=True)
    with ZipFile(kit / archive, "x") as z:
        z.writestr(prefix + "package.json", b'{"version": "0.5.46"}')
    for filename in extras:
        (kit / filename).parent.mkdir(parents=True, exist_ok=True)
        (kit / filename).write_bytes(b"verified")
    pins = {p: digest(kit / p) for p in (archive, *extras)}
    (kit / "SHA256SUMS").write_text("".join(f"{pin}  {p}\n" for p, pin in sorted(pins.items())))
    pins["SHA256SUMS"] = digest(kit / "SHA256SUMS")
    record = root / "docs/testing/assets/seat164/media.sha256"
    record.parent.mkdir(parents=True)
    record.write_text("".join(f"{pin}  {name}/{p}\n" for p, pin in pins.items()))
    record.with_name("mac.json").write_text(json.dumps(dict(archive_sha256=pins[archive], passed=True,
        production_approved=False, scratch_removed=True, extension="0.5.46", zip_bytes=(kit / archive).stat().st_size)))
    monkeypatch.setattr(delivery, "RECORD", record)
    monkeypatch.setitem(delivery.KITS, "mac", (name, archive, pins[archive], prefix, extras))
    return kit


@pytest.fixture
def sample(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    root = tmp_path.resolve() / "project"
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("dist/\n")
    older = root / "dist" / PREVIEW
    tree = older / APP
    meta = older / delivery.BUILTIN / "package.json"
    meta.parent.mkdir(parents=True)
    meta.write_bytes(b'{"version": "0.5.25"}')
    binary = tree / "Contents/editor"
    binary.write_bytes(b"binary")
    (binary.parent / "inside").symlink_to("editor")
    archive = older / retire.ARCHIVE
    with ZipFile(archive, "x") as z:
        for part in (tree, *tree.rglob("*")):
            key = part.relative_to(older).as_posix()
            if part.is_symlink():
                info = ZipInfo(key)
                info.external_attr = part.lstat().st_mode << 16
                z.writestr(info, os.readlink(part))
            else:
                z.write(part, key)
    pin = digest(archive)
    monkeypatch.setitem(retire.PREVIEWS, PREVIEW, ("0.5.25", pin))
    (older / retire.SUMS).write_text(f"{pin}  {archive.name}\n")
    (older / "autograde-vscode-0.5.25.vsix").write_bytes(b"retain VSIX")
    age(older)
    latest = successor(root, monkeypatch)
    monkeypatch.setattr(builds, "idle", lambda _: None)
    monkeypatch.setattr(builds, "check_metadata", lambda _: None)
    for target in (root / "dist" / APP, root / "dist/node26-0.5.22" / APP):
        target.mkdir(parents=True)
        (target / "keep").write_text("untouched")
    yield SimpleNamespace(root=root, older=older, tree=tree, meta=meta, binary=binary, archive=archive, latest=latest)
    for target in (root / "dist" / APP, root / "dist/node26-0.5.22" / APP):
        assert (target / "keep").read_text() == "untouched"
    assert (older / "autograde-vscode-0.5.25.vsix").read_bytes() == b"retain VSIX"


def test_default_is_read_only_then_only_the_fixture_expansion_is_retired(sample):
    item = sample
    total = item.binary.stat().st_size + item.meta.stat().st_size
    receipt = {p: builds.stamp(p.lstat()) for p in item.root.parent.rglob("*")}
    assert retire.sweep(item.root) == [dict(trial=PREVIEW, status="verified", bytes=total)]
    assert receipt == {p: builds.stamp(p.lstat()) for p in item.root.parent.rglob("*")}
    assert retire.sweep(item.root, apply=True) == [dict(trial=PREVIEW, status="removed", bytes=total)]
    assert not os.path.lexists(item.tree)
    assert all(builds.stamp(p.lstat()) == stamp for p, stamp in receipt.items()
               if p.is_relative_to(item.latest) or p in (item.archive, item.older / retire.SUMS))
    assert set(os.listdir(item.older)) == {retire.ARCHIVE, retire.SUMS, "autograde-vscode-0.5.25.vsix"}
    assert not retire.sweep(item.root, apply=True)


@pytest.mark.parametrize("change", ["missing", "empty", "chmod", "edit", "zip", "sums", "latest", "latest-guide",
                                    "latest-receipt", "alias", "hardlink", "alias-zip", "extra", "hold", "dist-hold",
                                    "resume", "busy", "metadata", "fresh", "tracked", "foreign-link", "root-alias"])
def test_any_mismatch_retains_the_synthetic_directory(sample, change, monkeypatch):
    s = sample
    if change == "missing":
        s.binary.unlink()
    elif change == "empty":
        s.binary.write_bytes(b"")
    elif change == "chmod":
        s.binary.chmod(0o711)
    elif change == "edit":
        s.binary.write_bytes(b"update")
    elif change == "zip":
        s.archive.write_bytes(b"invalid")
    elif change == "sums":
        (s.older / retire.SUMS).write_text("wrong")
    elif change == "latest":
        (s.latest / retire.ARCHIVE).unlink()
    elif change == "latest-guide":
        (s.latest / "START.html").write_bytes(b"wrong")
    elif change == "latest-receipt":
        delivery.RECORD.with_name("mac.json").write_text("{}")
    elif change == "alias":
        s.meta.unlink()
        s.meta.symlink_to(s.binary)
    elif change == "hardlink":
        os.link(s.binary, s.root / "user-file")
    elif change == "alias-zip":
        original = s.archive.rename(s.root / "user-zip")
        s.archive.symlink_to(original)
    elif change == "extra":
        (s.tree / "student.txt").write_text("keep")
    elif change in ("hold", "dist-hold"):
        ((s.older if change == "hold" else s.older.parent) / ".keep").touch()
    elif change == "resume":
        (s.older / ".build-journal.json").write_text("{}")
    elif change == "busy":
        monkeypatch.setattr(builds, "idle", lambda _: (_ for _ in ()).throw(builds.StillOpen("held")))
    elif change == "metadata":
        monkeypatch.setattr(builds, "check_metadata", lambda _: (_ for _ in ()).throw(ValueError("metadata")))
    elif change == "tracked":
        subprocess.run(["git", "-C", s.root, "add", "-f", "--", s.binary], check=True)
    elif change == "foreign-link":
        alias = s.binary.parent / "inside"
        alias.unlink()
        alias.symlink_to(s.root / ".gitignore")
    elif change == "root-alias":
        original = s.tree.rename(s.root / "external")
        s.tree.symlink_to(original, target_is_directory=True)
    if change != "fresh":
        age(s.older)
    else:
        os.utime(s.binary)
    start = {p: builds.stamp(p.lstat()) for p in s.older.rglob("*")}
    result = retire.sweep(s.root, apply=True)
    assert len(result) == 1 and result[0]["status"] == "retained"
    assert start == {p: builds.stamp(p.lstat()) for p in s.older.rglob("*")}


def test_changed_successor_during_staging_halts_before_discard(sample, monkeypatch):
    def guard(path):
        if path.parent.name.startswith(".retiring-"):
            (sample.latest / "START.html").write_text("changed")
    monkeypatch.setattr(builds, "idle", guard)
    monkeypatch.setattr(builds, "discard", lambda *_: pytest.fail("unverified removal"))
    row, = retire.sweep(sample.root, apply=True)
    assert row["status"] == "review_required"
    assert (sample.older / row["folder"] / APP / "Contents/editor").read_bytes() == b"binary"
    assert sample.archive.is_file()
