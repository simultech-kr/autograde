"""A throwaway Mac app layout is sufficient. Never touch the developer's artifacts."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import time
import zipfile

import pytest

if os.name != "posix":
    pytest.skip("macOS scratch cleanup uses POSIX", allow_module_level=True)

HERE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("verified", HERE / "scripts/maintenance/verified_builds.py")
keep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(keep)


@pytest.mark.parametrize("state", ["closed", "delayed", "held", "inconclusive", "failed"])
def test_gui_cleanup_waits_only_for_a_confirmed_open_handle(tmp_path, monkeypatch, state):
    root = tmp_path / "synthetic"
    root.mkdir()
    calls = []
    pauses = []

    def probe(*args, **kwargs):
        calls.append(args)
        out = b"p24\nn" + os.fsencode(root) + b"-another/data\n"
        if state == "held" or (state == "delayed" and len(calls) < 3):
            out += b"n" + os.fsencode(root) + b"/User/cache\n"
        if state == "inconclusive":
            out = b""
        return subprocess.CompletedProcess(args, int(state == "failed"), out, b"")

    monkeypatch.setattr(keep.subprocess, "run", probe)
    monkeypatch.setattr(keep.time, "sleep", pauses.append)
    if state in ("closed", "delayed"):
        keep.wait_idle(root)
    elif state == "held":
        with pytest.raises(keep.StillOpen):
            keep.wait_idle(root)
    else:
        with pytest.raises(ValueError, match="열린 파일 확인 불가"):
            keep.wait_idle(root)
    assert len(calls) == {"delayed": 3, "held": 16}.get(state, 1)
    assert pauses == [1] * (len(calls) - 1)
    assert root.is_dir()


@pytest.mark.parametrize("state", ["closed", "brief", "open", "unknown"])
def test_last_probe_after_proof_was_saved(tmp_path, monkeypatch, state):
    names = []
    pauses = []

    def open_files(path):
        names.append(path)
        if state == "unknown":
            raise ValueError("cannot check")
        if state == "open" or state == "brief" and len(names) == 1:
            return {b"/archive.zip"}
        return set()

    monkeypatch.setattr(keep, "_open_names", open_files)
    monkeypatch.setattr(keep.time, "sleep", pauses.append)
    if state == "unknown":
        with pytest.raises(ValueError, match="cannot check"):
            keep.idle(tmp_path)
    elif state == "open":
        with pytest.raises(keep.StillOpen):
            keep.idle(tmp_path)
    else:
        keep.idle(tmp_path)
    assert pauses == ([1] if state in ("brief", "open") else [])
    assert len(names) == len(pauses) + 1


@pytest.fixture
def trial(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    subprocess.run(["git", "init", "--quiet", root], check=True)
    (root / ".gitignore").write_text("build/\n")
    path = root / "build/ide-trials/acceptance-01"
    qa = path / "qa"
    qa.mkdir(parents=True)
    tree = path / keep.APP
    (tree / "Contents/sub").mkdir(parents=True)
    binary = tree / "Contents/editor"
    binary.write_bytes(b"packaged editor")
    (tree / "Contents/sub/alias").symlink_to("../editor")
    (tree / "Contents/link").symlink_to("sub")
    # A framework alias can point into a directory deleted before its sibling.
    (tree / "Contents/sub/library").mkdir()
    (tree / "Contents/Library").symlink_to("link/library")
    archive = path / (keep.APP + ".zip")
    with zipfile.ZipFile(archive, "x") as z:
        for p in (tree, *tree.rglob("*")):
            name = p.relative_to(path).as_posix()
            if p.is_symlink():
                info = zipfile.ZipInfo(name)
                info.external_attr = p.lstat().st_mode << 16
                z.writestr(info, os.readlink(p))
            else:
                z.write(p, name)
    pin = hashlib.sha256(archive.read_bytes()).hexdigest()
    (path / (archive.name + ".sha256")).write_text(f"{pin}  {archive.name}\n")
    (qa / "mac_graphical.json").write_text(json.dumps(dict(version="0.5.39", loopback_launch=True,
          arch="arm64", signature="ad-hoc", workspace_trust_control=True, concurrent_launch_blocked=True,
          early_finish_blocked=True,
          normal_exit_cleanup=True, archiveSha256=pin)))
    (qa / "seat-rotation.json").write_text(json.dumps(dict(extension="0.5.39", synthetic=True, platform="macOS",
        client="bundled-node", graphical=False, cold_material_downloads=4, fresh_claims=4, saved_versions_each=2,
        clean_exits=2, restored_latest_each=True, export_preserved=True, interrupted_launcher_recovered=True,
        students=2, duplicate_launch_blocked=True, killed_client_cleaned=True, same_session_account_switch_blocked=True)))
    monkeypatch.setattr(keep, "idle", lambda path: None)
    return root, archive, qa, pin


def test_private_ditto_extraction_only_normalizes_mac_framework_link_permissions(monkeypatch):
    import stat
    monkeypatch.setattr(keep.sys, "platform", "darwin")
    assert keep.matches_mode(stat.S_IFLNK | 0o755, stat.S_IFLNK | 0o700)
    for kind in (stat.S_IFREG, stat.S_IFDIR):
        assert not keep.matches_mode(kind | 0o755, kind | 0o700)
        assert not keep.matches_mode(stat.S_IFLNK | 0o755, kind | 0o700)
    assert not keep.matches_mode(stat.S_IFLNK | 0o700, stat.S_IFLNK | 0o755)
    monkeypatch.setattr(keep.sys, "platform", "linux")
    assert not keep.matches_mode(stat.S_IFLNK | 0o755, stat.S_IFLNK | 0o700)


def test_only_exact_scratch_trial_is_discarded(trial):
    root, archive, qa, pin = trial
    for name in ("output", "dist", "build/python-class-demo/0.5.34", "build/ide-trials/other"):
        other = root / name
        other.mkdir(parents=True)
        (other / keep.APP).mkdir()
        assert keep.after_trial(root, other / archive.name, qa, pin) is None
        assert (other / keep.APP).is_dir()
    assert keep.after_trial(*trial) == len(b"packaged editor")
    assert not (archive.parent / keep.APP).exists()
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == pin and (qa / "seat-rotation.json").exists()


@pytest.mark.parametrize("issue", ["busy", "keep", "building", "tracked", "broken", "wrong_pin", "new_file",
                                   "changed", "external", "hardlink", "bad_record", "stale_pin", "wrong_mode"])
def test_mismatch_keeps_all_files(trial, issue, monkeypatch):
    root, archive, qa, pin = trial
    path = archive.parent
    app = path / keep.APP
    binary = app / "Contents/editor"
    other = root / "outside"
    other.write_bytes(b"packaged editor")
    if issue == "busy":
        monkeypatch.setattr(keep, "idle", lambda path: keep.require(False, "in use"))
    elif issue in ("keep", "building"):
        (path / ("." + issue)).touch()
    elif issue == "tracked":
        subprocess.run(["git", "-C", root, "add", "-f", str(binary)], check=True)
    elif issue == "broken":
        archive.write_bytes(b"invalid")
    elif issue == "wrong_pin":
        pin = "0" * 64
    elif issue == "new_file":
        (app / "student.py").write_text("preserve")
    elif issue == "changed":
        binary.write_bytes(b"modified editor")
    elif issue == "external":
        binary.unlink()
        binary.symlink_to(other)
    elif issue == "hardlink":
        os.link(binary, path / "another")
    elif issue == "bad_record":
        (qa / "seat-rotation.json").write_text("{}")
    elif issue == "stale_pin":
        (path / (archive.name + ".sha256")).write_text("0" * 64 + "  " + archive.name)
    elif issue == "wrong_mode":
        binary.chmod(0o555)
    with pytest.raises((ValueError, KeyError)):
        keep.after_trial(root, archive, qa, pin)
    assert binary.exists() and (app / "Contents/link").is_symlink() and other.read_bytes() == b"packaged editor"
    assert archive.exists() and qa.exists()


def test_retry_respects_age_and_check_only(trial, monkeypatch):
    root, archive, qa, pin = trial
    tree = archive.parent / keep.APP
    assert keep.sweep(root, True)[0]["status"] == "retained" and tree.exists()
    now = time.time()
    monkeypatch.setattr(keep.time, "time", lambda: now + keep.AGE + 60)
    assert keep.sweep(root)[0]["status"] == "verified" and tree.exists()
    assert keep.sweep(root, True)[0]["status"] == "removed"
    assert not tree.exists() and keep.sweep(root, True) == []


def test_replacement_after_read_is_preserved(trial, monkeypatch):
    root, archive, qa, pin = trial
    original = keep.inspect_tree
    def replace(path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        if "previous" not in kwargs:
            binary = path / "Contents/editor"
            old_mtime = binary.stat().st_mtime_ns
            binary.write_bytes(b"new version")
            os.utime(binary, ns=(old_mtime, old_mtime))
        return result
    monkeypatch.setattr(keep, "inspect_tree", replace)
    with pytest.raises(ValueError, match="검사 후 변경"):
        keep.after_trial(*trial)
    assert (archive.parent / keep.APP / "Contents/editor").read_bytes() == b"new version"


def test_alias_parent_and_parallel_cleanup_cannot_bypass_checks(trial):
    root, archive, qa, pin = trial
    with keep.exclusive(archive.parent), pytest.raises(BlockingIOError):
        keep.after_trial(*trial)
    renamed = root / "held"
    archive.parent.rename(renamed)
    archive.parent.symlink_to(renamed)
    with pytest.raises(ValueError):
        keep.after_trial(*trial)
    assert (renamed / keep.APP).is_dir()


@pytest.mark.parametrize("record,field,value", [
    ("mac_graphical", "workspace_trust_control", False),
    ("mac_graphical", "concurrent_launch_blocked", 1),
    ("seat-rotation", "cold_material_downloads", 3),
    ("seat-rotation", "saved_versions_each", 2.0),
])
def test_incomplete_trial_stays_in_place(trial, record, field, value):
    root, archive, qa, pin = trial
    receipt = qa / (record + ".json")
    receipt.write_text(json.dumps({**json.loads(receipt.read_text()), field: value}))
    with pytest.raises(ValueError, match="기록 불일치"):
        keep.after_trial(*trial)
    assert (archive.parent / keep.APP / "Contents/editor").is_file()


def test_interruption_is_reported_without_touching_a_new_app(trial, monkeypatch):
    root, archive, qa, pin = trial
    app = archive.parent / keep.APP
    def interrupted(staged, snapshot):
        assert not app.exists()
        app.mkdir()
        (app / "new").write_text("new build")
        (staged / "note").write_text("retain")
        raise OSError("busy")
    monkeypatch.setattr(keep, "discard", interrupted)
    monkeypatch.setattr(keep, "AGE", 0)
    row, = keep.sweep(root, True)
    assert row["status"] == "review_required"
    assert (archive.parent / row["folder"] / keep.APP / "note").read_text() == "retain"
    assert (app / "new").read_text() == "new build"
    assert archive.exists()


def test_new_metadata_preserved_before_move(trial, monkeypatch):
    root, archive, qa, pin = trial
    def attached(path):
        raise ValueError("metadata")
    monkeypatch.setattr(keep, "check_metadata", attached)
    with pytest.raises(ValueError, match="metadata"):
        keep.after_trial(*trial)
    assert (archive.parent / keep.APP / "Contents/editor").is_file()


@pytest.mark.skipif(keep.sys.platform != "darwin", reason="Mac extended attributes")
def test_real_custom_attribute_is_protected(trial):
    root, archive, qa, pin = trial
    binary = archive.parent / keep.APP / "Contents/editor"
    subprocess.run(["/usr/bin/xattr", "-w", "org.autograde.trial", "hold", binary], check=True)
    with pytest.raises(ValueError, match="메타데이터"):
        keep.after_trial(*trial)
    assert binary.is_file()
