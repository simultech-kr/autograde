"""Offline, deterministic release snapshots with no dependency on a vendor checkout."""
import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

if sys.platform not in ("darwin", "linux") or not shutil.which("git"):
    pytest.skip("Institutional archive checks require macOS or Ubuntu with Git", allow_module_level=True)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/python_trial_history.py"
spec = importlib.util.spec_from_file_location("history", SCRIPT)
history = importlib.util.module_from_spec(spec)
spec.loader.exec_module(history)


@pytest.fixture
def trees(tmp_path):
    root = tmp_path.resolve() / "개발 원본 (시험)"
    older, newer = (root / rev for rev in history.REVISIONS)
    for folder in older, newer:
        (folder / "web").mkdir(parents=True)
        (folder / "web/.gitignore").write_bytes(b"*.dat\n")
        (folder / "web/fixture.dat").write_bytes(b"\x00\nM 120000 inline linked\n\r\x00\n")
        (folder / "start.sh").write_bytes(b"#!/bin/sh\r\n")
        (folder / "start.sh").chmod(0o755)
        (folder / "version.txt").write_text(folder.name)
    (older / "old.txt").write_bytes(b"")
    (newer / "new.txt").write_bytes(b"new")
    return older, newer, root / "autograde.bundle"


def git(folder, *args):
    env = dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_ATTR_NOSYSTEM="1", LC_ALL="C", GIT_ALLOW_PROTOCOL="file")
    return subprocess.check_output(["git", *args], cwd=folder, env=env).decode().strip()


def test_repeatable_history_preserves_binary_files_modes_and_deletions(trees, monkeypatch):
    older, newer, bundle = trees
    result = history.create_bundle(older, newer, bundle)
    assert hashlib.sha256(bundle.read_bytes()).hexdigest() == result["sha256"]
    assert set(result["commits"]) == set(history.REVISIONS)
    assert bundle.stat().st_mode & 0o777 == 0o600
    root = bundle.parent
    foreign = root / "other"
    git(root, "init", "--quiet", "--template=", str(foreign))
    sentinel = foreign / ".git/config"
    original = sentinel.read_bytes()
    # A build launched from a configured/wrapped Git process must stay isolated.
    for key, value in dict(GIT_DIR=str(foreign / ".git"), GIT_WORK_TREE=str(foreign),
                           GIT_INDEX_FILE=str(foreign / ".git/index"), GIT_AUTHOR_NAME="personal",
                           GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.autocrlf",
                           GIT_CONFIG_VALUE_0="true", GIT_DEFAULT_HASH="sha256",
                           GIT_TEMPLATE_DIR=str(foreign)).items():
        monkeypatch.setenv(key, value)
    (newer / "version.txt").touch()
    assert history.create_bundle(older, newer, root / "repeat") == result
    for name, rev in zip(("old", "new"), history.REVISIONS, strict=True):
        dest = root / name
        commit = history.checkout(bundle, result["sha256"], dest, rev)
        assert git(dest, "rev-parse", "HEAD") == commit == result["commits"][rev]
        assert git(dest, "rev-parse", "main") == result["commits"][history.REVISIONS[-1]]
        assert git(dest, "remote") == git(dest, "status", "--porcelain") == ""
        assert git(dest, "fsck", "--strict", "--full") == ""
        assert git(dest, "tag").splitlines() == list(history.REVISIONS)
        assert (dest / "version.txt").read_text() == rev
        assert (dest / f"{name}.txt").is_file()
        assert (dest / "start.sh").stat().st_mode & 0o100
        assert (dest / "start.sh").read_bytes() == b"#!/bin/sh\r\n"
        assert (dest / "web/fixture.dat").read_bytes() == (older / "web/fixture.dat").read_bytes()
        assert git(dest, "diff", "--name-status", *history.REVISIONS).splitlines() == [
            "A\tnew.txt", "D\told.txt", "M\tversion.txt"]
        assert git(dest, "log", "main", "--format=%ae %ct").splitlines() == [
            "archive@autograde.invalid 946684842", "archive@autograde.invalid 946684841"]
    assert sentinel.read_bytes() == original
    assert not (foreign / ".git/index").exists()
    assert git(foreign, "for-each-ref") == ""
    git(root, "clone", "--template=", "-q", str(bundle), "clone")
    assert git(root / "clone", "rev-parse", "HEAD") == result["commits"]["R10.49.42"]
    assert git(root / "clone", "symbolic-ref", "HEAD") == "refs/heads/main"


@pytest.mark.parametrize("kind", ["link", "linked-dir", "hardlink", "fifo", "hidden", "attributes",
                                  "case", "path", "parent", "inside"])
def test_reject_unexpected_sources_without_writing(trees, kind, monkeypatch):
    older, newer, output = trees
    data = older / "version.txt"
    if kind == "link":
        (newer / "link").symlink_to(data)
    elif kind == "linked-dir":
        (newer / "dir").symlink_to(older)
    elif kind == "hardlink":
        (newer / "hard").hardlink_to(data)
    elif kind == "fifo":
        os.mkfifo(newer / "pipe")
    elif kind == "hidden":
        (newer / ".GiT").mkdir()
    elif kind == "attributes":
        (newer / ".gitattributes").write_text("*.sh text")
    elif kind == "case":
        # Simulate an Ubuntu source listing even on a case-insensitive Mac volume.
        walk = os.fwalk

        def colliding_listing(*args, **kwargs):
            for base, directories, files, fd in walk(*args, **kwargs):
                if Path(base) == newer:
                    files = files + ["Version.txt"]
                yield base, directories, files, fd

        monkeypatch.setattr(os, "fwalk", colliding_listing)
    elif kind == "path":
        (newer / "file\nM 100644").touch()
    elif kind == "parent":
        alias = output.parent / "shortcut"
        alias.symlink_to(newer)
        newer = alias
    elif kind == "inside":
        output = older / "bundle"
    with pytest.raises((ValueError, OSError), match="대소문자" if kind == "case" else None):
        history.create_bundle(older, newer, output)
    assert not output.exists()


def test_pin_and_revision_checked_before_git(trees, monkeypatch):
    older, newer, bundle = trees
    pin = history.create_bundle(older, newer, bundle)["sha256"]
    dest = bundle.parent / "copy"
    monkeypatch.setattr(history, "_git", lambda *a, **kw: pytest.fail("Untrusted bundle reached Git"))
    with pytest.raises(ValueError):
        history.checkout(bundle, pin, dest, "main")
    bundle.write_bytes(bundle.read_bytes()[:-10])
    with pytest.raises(ValueError, match="SHA-256"):
        history.checkout(bundle, pin, dest)
    alias = bundle.parent / "linked"
    alias.symlink_to(bundle)
    with pytest.raises(ValueError):
        history.checkout(alias, hashlib.sha256(bundle.read_bytes()).hexdigest(), dest)
    assert not dest.exists()


def test_bad_pack_or_extra_ref_never_installed_even_with_new_digest(trees):
    older, newer, bundle = trees
    history.create_bundle(older, newer, bundle)
    original = bundle.read_bytes()
    head = original.splitlines()[1]
    dest = bundle.parent / "copy"
    for changed in (original[:-10], original.replace(head, head + b"\n" + head[:41] + b"refs/heads/private")):
        bundle.write_bytes(changed)
        with pytest.raises(ValueError):
            history.checkout(bundle, hashlib.sha256(changed).hexdigest(), dest)
        assert not dest.exists()


def test_existing_outputs_are_not_replaced(trees):
    older, newer, bundle = trees
    pin = history.create_bundle(older, newer, bundle)["sha256"]
    with pytest.raises(ValueError):
        history.create_bundle(newer, older, bundle)
    dest = bundle.parent / "existing"
    dest.mkdir()
    with pytest.raises(ValueError):
        history.checkout(bundle, pin, dest)
    assert not list(dest.iterdir())
    alias = bundle.parent / "shortcut"
    alias.symlink_to(dest)
    with pytest.raises(ValueError):
        history.checkout(bundle, pin, alias / "copy")
    assert not list(dest.iterdir())
