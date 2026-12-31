"""Check the standalone inspection path without running installation scripts."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


if sys.platform not in ("darwin", "linux"):
    pytest.skip("Source recovery targets Ubuntu and macOS", allow_module_level=True)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/python_source_4942.py"
spec = importlib.util.spec_from_file_location("recovery", SCRIPT)
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)
EDITS = {
    "config/nginx-autograde-portal.conf.example",
    "web/src/features/student/client.ts",
    "web/src/features/student/PracticeDraftPanel.tsx",
    "web/tests/practice-editor.test.ts",
    "web/tests/student-client-retry.test.ts",
}


def test_only_the_current_edition_is_available():
    engine = recovery.load_engine()
    assert engine.RELEASES.keys() == {42}
    kit = engine.RELEASES[42]
    assert kit.version == "R10.49.42"
    assert kit.counts == {"matched": 224, "missing": 47, "modified": 151}
    assert kit.baseline == engine.PRACTICE.baseline
    assert EDITS <= json.loads(SCRIPT.with_name(kit.baseline).read_bytes())["different_git_blobs"].keys()
    assert len({pin for edition in (kit, engine.PRACTICE) for size, pin in edition.archives.values()
                if size > 0 and len(pin) == 64}) == 4


@pytest.mark.parametrize("flags", [("--target", "41"), ("--coaching",), ("--target", "30")])
def test_no_implicit_fallback_or_version_override(tmp_path, flags):
    with pytest.raises(SystemExit) as exc:
        recovery.main(["--server", str(tmp_path), *flags])
    assert exc.value.code == 2


@pytest.mark.parametrize("bad", ["missing", "symlink", "replaced", "hardlink"])
def test_unverified_engine_never_executes(tmp_path, bad):
    folder = tmp_path.resolve()
    engine = folder / "python_source_4930.py"
    target = folder / "unreviewed.py"
    target.write_text('open("unexpected", "w").close()')
    if bad == "symlink":
        engine.symlink_to(target)
    if bad == "replaced":
        engine.write_bytes(target.read_bytes())
    if bad == "hardlink":
        target.write_bytes(SCRIPT.with_name(engine.name).read_bytes())
        engine.hardlink_to(target)
    (folder / SCRIPT.name).write_bytes(SCRIPT.read_bytes())
    # Refuse the replacement even when sibling modules are importable.
    test = subprocess.run([sys.executable, "-SB", SCRIPT.name, "--server", folder],
                          cwd=folder, capture_output=True)
    assert test.returncode == 1 and not (folder / "unexpected").exists()
    failure = json.loads(test.stderr)
    assert not failure["ok"] and "python_source_4930.py" in failure["error"]


def test_standalone_recovery_and_exact_reassembly(tmp_path):
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", SCRIPT.parents[2] / "output")).absolute()
    folder = root / "Autograde-Python-Institution-R10.49.42/server"
    if not folder.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the local institutional release pair")
    engine = recovery.load_engine()
    kit = engine.RELEASES[42]
    local = tmp_path.resolve()
    for item in (SCRIPT, SCRIPT.with_name("python_source_4930.py"), SCRIPT.with_name(kit.baseline)):
        (local / item.name).write_bytes(item.read_bytes())
    dest = local / "restored"
    cmd = [sys.executable, "-ISB", SCRIPT.name, "--server", folder]
    for mode in ("--output", "--check"):
        result = json.loads(subprocess.check_output([*cmd, mode, dest], cwd=local))
        assert result["version"] == kit.version and not result["production_approved"]
        assert result["source_files"] == 422 and result["restored_files_checked"]
        assert result["inventory_sha256"] == engine.sha((dest / "inventory.json").read_bytes())
        assert result["inventory_sha256"] == "5b5017d8d7f0f98519bab795f01534530c20a0ce28fcb3d5f40a8cbfc66e550a"
        assert result["base_comparison"] == kit.counts
    files, inputs = engine.reviewed_sources(folder, kit)
    hashes = {name: engine.sha(data) for name, data in files.items()}
    snapshot = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert engine.sha(snapshot) == "2d08bba19d3f101d658181052a981e8d4e37550eb82e27eb5ddda7ff5e4c6719"
    for edition, archive in inputs.items():
        assert engine.rebuilt_hash(archive, files, archive["source/" + engine.WHEEL],
                                   archive["source/" + engine.LOCK]) == kit.archives[edition][1]
    (dest / "source/web/src/features/student/client.ts").write_bytes(b"unreviewed")
    assert subprocess.run([*cmd, "--check", dest], cwd=local, capture_output=True).returncode == 1
    (local / kit.baseline).write_bytes(b"{}")
    failed = subprocess.run([*cmd, "--output", local / "other"], cwd=local, capture_output=True)
    assert failed.returncode == 1 and not (local / "other").exists()


def test_only_the_five_reviewed_files_changed_and_wrong_pair_never_restores(tmp_path):
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", SCRIPT.parents[2] / "output")).absolute()
    current = root / "Autograde-Python-Institution-R10.49.42/server"
    previous = SCRIPT.parents[2] / "output/Autograde-Python-Institution-R10.49.41/server"
    if not (current.exists() and previous.exists()) and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires both generations of the local institutional release pair")
    engine = recovery.load_engine()
    old, before = engine.reviewed_sources(previous, engine.PRACTICE)
    new, after = engine.reviewed_sources(current, engine.RELEASES[42])
    assert old.keys() == new.keys()
    assert {k for k in old if new[k] != old[k]} == EDITS
    for edition in before:
        for key in (engine.LOCK, engine.WHEEL, engine.LAB):
            assert before[edition]["source/" + key] == after[edition]["source/" + key]
    pair = tmp_path.resolve()
    (pair / "google.tar.gz").write_bytes((previous / "google.tar.gz").read_bytes())
    (pair / "standard.tar.gz").write_bytes((current / "standard.tar.gz").read_bytes())
    assert recovery.main(["--server", str(pair), "--output", str(pair / "copy")]) == 1
    assert not (pair / "copy").exists()
