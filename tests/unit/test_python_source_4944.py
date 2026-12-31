"""Standalone, read-only .44 recovery. No developer-side package imports or application execution."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


if sys.platform not in ("darwin", "linux"):
    pytest.skip("Source recovery targets Ubuntu and macOS", allow_module_level=True)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/python_source_4944.py"
spec = importlib.util.spec_from_file_location("recovery", SCRIPT)
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)
BASELINE = SCRIPT.with_name("python_source_base_4944.json")
ENGINE = SCRIPT.with_name("python_source_4930.py")
COMMIT = "75481c712df20cd7190760e8632219058eab9404"
TREE = "3f0eec26623f4a34b70fb864f1586490d022fc52"
INVENTORY = "5ab3b41b53a55e4844e63aa4a7babb46e5888566e4f59efcb34764a3ecf820dd"
INSTALLER = {
    "standard": "fa8caf461f6e9825f7f892be54f45ba8a20133f64879cc6477ffb9c2c612bc2b",
    "google": "5758131f49be93449d7b4d9e6a30be730931720ecca5a3df13503c45ba04625c",
}
CATALOG = "src/autograde/workshops/python_score_catalog.json"


@pytest.fixture(scope="module")
def server():
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", SCRIPT.parents[2] / "output")).absolute()
    folder = root / "Autograde-Python-Institution-R10.49.44/server"
    if not folder.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the issued institutional release pair")
    return folder


@pytest.fixture(scope="module")
def reviewed(server):
    engine = recovery.load_engine()
    kit = engine.RELEASES[44]
    files, inputs = engine.reviewed_sources(server, kit)
    return engine, kit, files, inputs


def test_only_current_clean_commit_and_build_only_object_ids():
    engine = recovery.load_engine()
    assert set(engine.RELEASES) == {44}
    kit = engine.RELEASES[44]
    assert kit.version == "R10.49.44"
    assert kit.counts == dict(matched=425, missing=0, modified=0)
    assert kit.manifest_size == 428
    assert {key: info[1] for key, info in kit.archives.items()} == INSTALLER
    assert engine.sha(BASELINE.read_bytes()) == kit.baseline_sha256
    snapshot = json.loads(BASELINE.read_bytes())
    assert snapshot["source_commit"] == COMMIT == engine.BASE
    assert snapshot["commit_object"].startswith("tree " + TREE + "\nparent d636b448a5c1dd5e577e3cef0f905370b5b05377\n")
    assert len(snapshot["build_only_blobs"]) == 36
    assert all(len(bytes.fromhex(blob)) == 20 for blob in snapshot["build_only_blobs"].values())


@pytest.mark.parametrize("flags", [("--target", "41"), ("--target", "42"), ("--coaching",),
                                    ("--target", "30"), ("--target", "43"), ("--require-head",),
                                    ("--rebuild",), ("--setuptools", "missing")])
def test_legacy_versions_and_partial_rebuild_never_fall_back(tmp_path, flags):
    with pytest.raises(SystemExit) as exc:
        recovery.main(["--server", str(tmp_path), *flags])
    assert exc.value.code == 2


@pytest.mark.parametrize("bad", ["missing", "symlink", "replaced", "hardlink"])
def test_unverified_engine_never_executes(tmp_path, bad):
    folder = tmp_path.resolve()
    engine = folder / ENGINE.name
    target = folder / "unreviewed.py"
    target.write_text('open("unexpected", "w").close()')
    if bad == "symlink":
        engine.symlink_to(target)
    if bad == "replaced":
        engine.write_bytes(target.read_bytes())
    if bad == "hardlink":
        target.write_bytes(ENGINE.read_bytes())
        engine.hardlink_to(target)
    (folder / SCRIPT.name).write_bytes(SCRIPT.read_bytes())
    test = subprocess.run([sys.executable, "-SB", SCRIPT.name, "--server", folder],
                          cwd=folder, capture_output=True, timeout=15)
    assert test.returncode == 1 and not (folder / "unexpected").exists()
    failure = json.loads(test.stderr)
    assert not failure["ok"] and ENGINE.name in failure["error"]


def test_git_compatible_commit_detects_even_one_edited_source(reviewed):
    engine, kit, files, _ = reviewed
    assert len(files) == 425 and CATALOG in files
    checked = engine.baseline(files, kit)
    assert checked.keys() == files.keys()
    assert not checked.keys() & json.loads(BASELINE.read_bytes())["build_only_blobs"].keys()
    edited = dict(files)
    edited[CATALOG] += b"\n"
    with pytest.raises(engine.Stop, match="Git"):
        engine.baseline(edited, kit)
    edited.pop(CATALOG)
    with pytest.raises(engine.Stop, match="제작 전용"):
        engine.baseline(edited, kit)


def test_reassemble_without_executing_any_application_code(reviewed):
    engine, kit, files, inputs = reviewed
    assert inputs["standard"]["source/" + engine.LOCK] != inputs["google"]["source/" + engine.LOCK]
    for edition, archive in inputs.items():
        assert engine.rebuilt_hash(archive, files, archive["source/" + engine.WHEEL],
                                   archive["source/" + engine.LOCK]) == INSTALLER[edition]
        metadata = json.loads(archive["RELEASE.json"])
        assert metadata["source_commit"] == COMMIT and metadata["modified"] is False
        assert metadata["trial"] and not metadata["production_approved"]


def test_standalone_inspection_restore_and_check(tmp_path, server):
    local = tmp_path.resolve()
    for item in (SCRIPT, ENGINE, BASELINE):
        (local / item.name).write_bytes(item.read_bytes())
    dest = local / "복구 사본"
    cmd = [sys.executable, "-ISB", SCRIPT.name, "--server", server]
    for mode in ([], ["--output", dest], ["--check", dest]):
        result = json.loads(subprocess.check_output([*cmd, *mode], cwd=local, timeout=30))
        assert result["version"] == "R10.49.44" and not result["production_approved"]
        assert result["base_commit"] == COMMIT and result["inventory_sha256"] == INVENTORY
        assert result["source_files"] == 425 and result["restored_files_checked"] == bool(mode)
        assert result["build"] is None
    assert not (dest / "source/release").exists() and not (dest / "source/.git").exists()
    assert not (dest / "source/examples/python-workshop/build_kit.py").exists()
    (dest / "source" / CATALOG).write_bytes(b"edited")
    for action in ("--check", "--output"):
        failed = subprocess.run([*cmd, action, dest], cwd=local, capture_output=True, timeout=30)
        assert failed.returncode == 1 and not json.loads(failed.stderr)["ok"]
        assert (dest / "source" / CATALOG).read_bytes() == b"edited"
    (local / BASELINE.name).write_bytes(b"{}")
    failed = subprocess.run([*cmd, "--output", local / "other"], cwd=local, capture_output=True, timeout=30)
    assert failed.returncode == 1 and not (local / "other").exists()


@pytest.mark.parametrize("problem", ["swapped", "changed", "symlink"])
def test_never_restore_a_wrong_pair_or_link(tmp_path, server, problem):
    folder = tmp_path.resolve()
    (folder / "standard.tar.gz").write_bytes((server / "standard.tar.gz").read_bytes())
    google = folder / "google.tar.gz"
    if problem == "swapped":
        google.write_bytes((server / "standard.tar.gz").read_bytes())
    elif problem == "changed":
        google.write_bytes((server / "google.tar.gz").read_bytes()[:-1] + b"x")
    else:
        google.symlink_to(server / "google.tar.gz")
    assert recovery.main(["--server", str(folder), "--output", str(folder / "copy")]) == 1
    assert not (folder / "copy").exists()
