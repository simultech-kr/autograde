"""Exercise the Python Mac preview retirement policy on tiny, synthetic releases."""
from hashlib import sha256
import json
import os
import shutil
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("preview retirement requires POSIX descriptors", allow_module_level=True)

from scripts.maintenance import retired_bicycle as tool


def _digest(path):
    return sha256(path.read_bytes()).hexdigest()


def _write(path, data, mode=0o600):
    path.write_bytes(data)
    path.chmod(mode)


def _seal(case, monkeypatch):
    # Keep the synthetic manifest and independent test record in sync. This
    # lets invalid receipts exercise policy checks beyond simple hash checks.
    _write(case.receipt, json.dumps(case.data).encode())
    _write(case.evidence, json.dumps({"handoff": case.data}).encode())
    files = (case.archive, case.receipt, case.readme)
    _write(case.sums, "".join(f"{_digest(p)}  {p.name}\n" for p in files).encode())
    monkeypatch.setattr(tool, "TRIALS", {"1.1": (_digest(case.sums), "python-bicycle-mac", "handoff")})


@pytest.fixture
def preview(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setattr(tool.vb, "AGE", -600)
    monkeypatch.setattr(tool.vb, "idle", lambda _: None)
    root = tmp_path.resolve() / "autograde"
    assert root.parent != tool.vb.ROOT.parent
    media = root.parent / "output"
    folder = media / (tool.PREFIX + "1.1")
    app = folder / tool.APP
    evidence = root / "docs/operations/evidence/python-bicycle-mac/check.json"
    for parent in (evidence.parent, app / "Contents/MacOS"):
        directory = root.parent
        for part in parent.relative_to(root.parent).parts:
            directory /= part
            directory.mkdir(mode=0o700)
    case = SimpleNamespace(root=root, media=media, folder=folder, app=app, evidence=evidence,
                           archive=folder / tool.ZIP, sums=folder / "SHA256SUMS",
                           receipt=folder / "CHECK.json", readme=folder / "README.md",
                           binary=app / "Contents/MacOS/AutogradePython", info=app / "Contents/Info.plist")
    _write(case.binary, b"fixture", 0o700)
    _write(case.info, b"sample")
    _write(case.readme, b"Archive notes")
    with ZipFile(case.archive, "x") as z:
        for path in (app, *sorted(app.rglob("*"))):
            z.write(path, path.relative_to(folder).as_posix())
    case.archive.chmod(0o600)
    case.data = dict(name=tool.ZIP, sha256=_digest(case.archive), size_bytes=case.archive.stat().st_size,
                     application_files=2, prepared_files_bytes=len(b"fixturesample"), changed_after_trial=False,
                     production_approved=False, signature="ad-hoc", notarized=False, architecture="arm64",
                     minimum_macos="15.0", classroom_stages=["ENGINE", "CLEAN", "PASSED"])
    _seal(case, monkeypatch)
    return case


def _snapshot(root):
    return {path: tool.vb.stamp(path.lstat()) for path in root.rglob("*")}


def test_dry_run_then_apply_preserves_originals_and_unlisted_versions(preview):
    p = preview
    other = p.media / (tool.PREFIX + "1.12")
    shutil.copytree(p.folder, other)
    before = _snapshot(p.root.parent)
    row, = tool.sweep(p.root)
    assert row["status"] == "eligible"
    assert row["bytes"] == p.data["prepared_files_bytes"]
    assert _snapshot(p.root.parent) == before
    removed, = tool.sweep(p.root, apply=True)
    assert removed["status"] == "removed"
    assert not p.app.exists()
    assert set(p.folder.iterdir()) == {p.archive, p.receipt, p.readme, p.sums}
    for path in (p.archive, p.receipt, p.readme, p.sums, p.evidence, other, *other.rglob("*")):
        assert tool.vb.stamp(path.lstat()) == before[path]
    assert _digest(p.archive) == p.data["sha256"]
    assert tool.sweep(p.root, apply=True) == []


@pytest.mark.parametrize("fault", [
    "edit", "mode", "extra", "missing", "extra-dir", "archive", "checksums", "readme", "receipt",
    "evidence", "missing-proof", "hardlink", "alias-file", "alias-app", "alias-archive", "alias-folder",
    "protect-folder", "protect-media", "protect-app", "recent", "busy", "busy-zip", "git", "git-env",
])
def test_changed_or_protected_previews_are_retained(preview, monkeypatch, fault):
    p = preview
    if fault == "edit":
        _write(p.info, b"edited")  # Same length as the original.
    elif fault == "mode":
        p.binary.chmod(0o600)
    elif fault == "extra":
        _write(p.app / "notes", b"new")
    elif fault == "missing":
        p.info.unlink()
    elif fault == "extra-dir":
        (p.app / "empty").mkdir(mode=0o700)
    elif fault == "archive":
        raw = p.archive.read_bytes()
        _write(p.archive, raw[:-1] + bytes([raw[-1] ^ 1]))
    elif fault == "checksums":
        _write(p.sums, p.sums.read_bytes() + b"\n")
    elif fault == "readme":
        _write(p.readme, b"edited")
    elif fault == "receipt":
        _write(p.receipt, b"{}")
    elif fault == "evidence":
        _write(p.evidence, json.dumps({"handoff": dict(p.data, sha256="0" * 64)}).encode())
    elif fault == "missing-proof":
        p.evidence.unlink()
    elif fault == "hardlink":
        os.link(p.info, p.media / "external")
    elif fault.startswith("alias-"):
        item = {"alias-file": p.info, "alias-app": p.app, "alias-archive": p.archive,
                "alias-folder": p.folder}[fault]
        dest = item.rename(p.media / "outside")
        item.symlink_to(dest)
    elif fault == "protect-folder":
        (p.folder / ".keep").touch()
    elif fault == "protect-media":
        (p.media / ".building").touch()
    elif fault == "protect-app":
        (p.app / ".preserve").touch()
    elif fault == "recent":
        monkeypatch.setattr(tool.vb, "AGE", 86400)
    elif fault in ("busy", "busy-zip"):
        def busy(path):
            if path == (p.app if fault == "busy" else p.archive):
                raise tool.vb.StillOpen("사용 중")
        monkeypatch.setattr(tool.vb, "idle", busy)
    elif fault == "git":
        (p.media / ".git").mkdir(mode=0o700)
    elif fault == "git-env":
        monkeypatch.setenv("GIT_WORK_TREE", str(p.media))
    else:
        pytest.fail("unhandled fixture")
    before = _snapshot(p.root.parent)
    row, = tool.sweep(p.root, apply=True)
    assert row["status"] == "retained"
    assert _snapshot(p.root.parent) == before


@pytest.mark.parametrize(("field", "value"), [
    ("changed_after_trial", True), ("production_approved", True), ("notarized", True),
    ("signature", "distribution"), ("classroom_stages", ["ENGINE", "FAILED"]),
    ("application_files", 3), ("prepared_files_bytes", 1), ("size_bytes", 2),
])
def test_receipt_must_qualify_even_with_matching_evidence(preview, monkeypatch, field, value):
    preview.data[field] = value
    _seal(preview, monkeypatch)
    before = _snapshot(preview.root.parent)
    row, = tool.sweep(preview.root, apply=True)
    assert row["status"] == "retained"
    assert _snapshot(preview.root.parent) == before


@pytest.mark.parametrize("change", ["edit", "replace-archive", "protect", "reuse-path"])
def test_recheck_after_isolation_preserves_concurrent_work(preview, monkeypatch, change):
    p = preview
    publish = tool._publish

    def during_rename(source, destination):
        publish(source, destination)
        if source != p.app:
            return
        if change == "edit":
            _write(destination / "Contents/Info.plist", b"edited")
        elif change == "replace-archive":
            original = p.archive.rename(p.media / "old.zip")
            _write(p.archive, original.read_bytes())
        elif change == "protect":
            (p.media / ".keep").touch()
        elif change == "reuse-path":
            p.app.mkdir(mode=0o700)
            _write(p.app / "other", b"new")

    monkeypatch.setattr(tool, "_publish", during_rename)
    row, = tool.sweep(p.root, apply=True)
    assert _digest(p.archive) == p.data["sha256"]
    if change == "reuse-path":
        assert row["status"] == "review_required"
        assert (p.app / "other").read_bytes() == b"new"
        assert (p.folder / row["folder"] / tool.APP / "Contents/Info.plist").read_bytes() == b"sample"
    else:
        assert row["status"] == "retained"
        assert p.info.read_bytes() == (b"edited" if change == "edit" else b"sample")
        assert not list(p.folder.glob(".retiring-*"))
