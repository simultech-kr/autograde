"""Synthetic workspaces only. No test reads or mutates the developer's delivery folder."""
from hashlib import sha256
import os
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unicodedata import normalize
from zipfile import ZipFile, ZipInfo

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("retirement uses POSIX descriptors", allow_module_level=True)

from scripts.maintenance import retired_handouts as tool

FLAT = tool.PREFIX + "Demo"
WRAPPED = tool.PREFIX + "Setup-R10.49.44"
REAL_IDLE = tool.vb.idle
DATA = {"START.html": b"demo", "example/sample.py": b"print(123)", "example/설명.txt": b"instructions"}


def _zip(case, monkeypatch, *, names=DATA, prefix=None, mode=0o100600):
    if prefix is None:
        prefix = case.name + "/" if case.name == WRAPPED else ""
    with ZipFile(case.archive, "w") as archive:
        for path, data in names.items():
            item = ZipInfo(prefix + path)
            item.external_attr = mode << 16
            archive.writestr(item, data)
    case.archive.chmod(0o600)
    raw = case.archive.read_bytes()
    pin = sha256(raw).hexdigest()
    monkeypatch.setattr(tool, "HANDOUTS", {case.name: pin})
    if case.name == WRAPPED:
        case.side.write_text(f"{pin}  {case.archive.name}\n")
    return raw


@pytest.fixture
def build(tmp_path, monkeypatch):
    # Keep all --apply-equivalent calls in independent tiny synthetic trees.
    monkeypatch.setattr(tool.vb, "AGE", -600)
    monkeypatch.setattr(tool.vb, "idle", lambda *_: None)
    root = tmp_path.resolve() / "project"
    out = root.parent / "output"
    root.mkdir(mode=0o700)
    out.mkdir(mode=0o700)

    def make(name=FLAT):
        target = out / name
        case = SimpleNamespace(name=name, root=root, media=out, target=target, archive=out / (name + ".zip"),
                               side=out / (name + ".zip.sha256"))
        target.mkdir(mode=0o700)
        (target / "example").mkdir(mode=0o700)
        for filename, payload in DATA.items():
            leaf = target / normalize("NFD", filename)
            leaf.write_bytes(payload)
            leaf.chmod(0o600)
        case.original = _zip(case, monkeypatch)
        return case

    return make


def _run(case, apply=True):
    assert case.root.parent != tool.vb.ROOT.parent
    row, = tool.sweep(case.root, apply=apply)
    return row


def _kept(case):
    assert _run(case)["status"] == "retained"
    assert os.path.lexists(case.target)
    assert not list(case.media.glob(".retiring-handout-*"))


@pytest.mark.parametrize("name", [FLAT, WRAPPED])
def test_matching_handout_preserves_archive_sums_and_all_other_outputs(build, name):
    case = build(name)
    other = case.media / "Autograde-Portal-Review-abc69d6ee0b9"
    shutil.copytree(case.target, other)
    (case.media / (other.name + ".zip")).write_bytes(case.original)
    side = case.side.read_bytes() if case.side.exists() else None
    before = case.archive.stat()
    row, = tool.sweep(case.root)
    assert row["status"] == "eligible" and row["files"] == 3 and row["bytes"] == sum(map(len, DATA.values()))
    assert case.target.exists() and not list(case.media.glob(".retiring-handout-*"))
    assert _run(case) == dict(row, status="removed")
    assert not case.target.exists() and not list(case.media.glob(".retiring-handout-*"))
    assert not tool.sweep(case.root, apply=True)
    assert (other / "START.html").read_bytes() == b"demo"
    assert case.archive.read_bytes() == case.original and os.path.samestat(before, case.archive.stat())
    assert (case.side.read_bytes() if case.side.exists() else None) == side


@pytest.mark.parametrize("fault", [
    "changed", "mode", "missing", "extra", "extra-dir", "hardlink", "alias", "alias-dir", "alias-root",
    "alias-archive", "other-archive", "missing-archive", "archive-hardlink", "side", "missing-side",
    "protect-parent", "protect-target", "keep", "recent", "active", "archive-open", "tag", "tracked",
])
def test_unsafe_or_changed_trees_are_kept(build, monkeypatch, fault):
    case = build(WRAPPED)
    t = case.target
    file = t / "START.html"
    if fault == "changed":
        file.write_bytes(b"edit")
    elif fault == "mode":
        file.chmod(0o644)
    elif fault == "missing":
        file.unlink()
    elif fault == "extra":
        (t / "hidden").touch()
    elif fault == "extra-dir":
        (t / "empty").mkdir(mode=0o700)
    elif fault == "hardlink":
        os.link(file, case.media / "linked")
    elif fault.startswith("alias"):
        selected = {"alias": file, "alias-dir": t / "example", "alias-root": t, "alias-archive": case.archive}[fault]
        real = selected.rename(case.media / "private")
        selected.symlink_to(real)
    elif fault == "other-archive":
        case.archive.write_bytes(b"not reviewed")
    elif fault == "missing-archive":
        case.archive.unlink()
    elif fault == "archive-hardlink":
        os.link(case.archive, case.media / "other")
    elif fault == "side":
        case.side.write_bytes(b"wrong")
    elif fault == "missing-side":
        case.side.unlink()
    elif fault == "protect-parent":
        (case.media / ".building").touch()
    elif fault == "protect-target":
        (case.media / (case.name + ".keep")).touch()
    elif fault == "keep":
        (t / ".keep").touch()
    elif fault == "recent":
        monkeypatch.setattr(tool.vb, "AGE", 86400)
    elif fault in ("active", "archive-open"):
        def busy(path):
            if path == (t if fault == "active" else case.archive):
                raise tool.vb.StillOpen("사용 중")
        monkeypatch.setattr(tool.vb, "idle", busy)
    elif fault == "tag":
        def tagged(_):
            raise ValueError("추가 메타데이터 확인 필요")
        monkeypatch.setattr(tool.vb, "check_metadata", tagged)
    elif fault == "tracked":
        subprocess.run(["git", "init", "-q", str(case.media)], check=True)
        subprocess.run(["git", "-C", str(case.media), "add", case.name], check=True)
    else:
        pytest.fail("case not implemented")
    _kept(case)


@pytest.mark.parametrize("change", ["archive", "file", "root", "protection", "new-file", "new-target"])
def test_rechecks_after_isolation_and_never_overwrites_concurrent_changes(build, monkeypatch, change):
    case = build()
    original = tool._publish

    def intercept(src, dest):
        original(src, dest)
        if src != case.target:
            return
        if change == "archive":
            case.archive.rename(case.media / "previous")
            case.archive.write_bytes(case.original)
        elif change == "file":
            (dest / "START.html").write_bytes(b"edit")
        elif change == "root":
            dest.rename(case.media / "saved")
            shutil.copytree(case.media / "saved", dest)
        elif change == "protection":
            (case.media / ".keep").touch()
        elif change == "new-file":
            (dest / "notes.txt").touch()
        elif change == "new-target":
            src.mkdir(mode=0o700)
            (src / "separate").write_bytes(b"new")

    monkeypatch.setattr(tool, "_publish", intercept)
    if change == "new-target":
        report = _run(case)
        assert report["status"] == "review_required"
        assert (case.media / report["folder"] / case.name / "START.html").read_bytes() == b"demo"
        assert (case.target / "separate").read_bytes() == b"new"
    else:
        _kept(case)
        assert (case.target / "START.html").read_bytes() == (b"edit" if change == "file" else b"demo")
        if change == "new-file":
            assert (case.target / "notes.txt").is_file()
    assert case.archive.read_bytes() == case.original


@pytest.mark.parametrize("fault", ["wrapped", "traversal", "symlink", "alias"])
def test_malformed_review_inputs_cannot_change_the_scope(build, monkeypatch, fault):
    case = build()
    if fault == "wrapped":
        _zip(case, monkeypatch, prefix=case.name + "/")
    elif fault == "traversal":
        _zip(case, monkeypatch, names={"../outside": b"demo"})
    elif fault == "symlink":
        _zip(case, monkeypatch, mode=0o120600)
    elif fault == "alias":
        _zip(case, monkeypatch, names={**DATA, normalize("NFD", "example/설명.txt"): b"extra"})
    _kept(case)
    assert not (case.media / "outside").exists()


def test_rejects_linked_root_and_linked_output(build):
    case = build()
    alias = case.media.parent / "alias"
    alias.symlink_to(case.root)
    with pytest.raises(ValueError):
        tool.sweep(alias, apply=True)
    actual = case.media.rename(case.media.parent / "saved")
    case.media.symlink_to(actual)
    with pytest.raises(ValueError):
        tool.sweep(case.root, apply=True)
    assert case.target.exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="Mac system lsof and xattr probes")
def test_mac_open_handles_prevent_retirement_until_closed(build, monkeypatch):
    case = build()
    monkeypatch.setattr(tool.vb, "idle", REAL_IDLE)
    with (case.target / "example/sample.py").open("rb"):
        _kept(case)
    with case.archive.open("rb"):
        _kept(case)
    assert _run(case)["status"] == "removed"
    assert case.archive.read_bytes() == case.original
