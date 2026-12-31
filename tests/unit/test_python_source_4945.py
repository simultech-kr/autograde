"""Check the standalone .45 recovery tool against its release history and artifacts."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import build_quiz_recovery_institution as release, python_source_4945 as source


pytestmark = pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="Ubuntu and macOS recovery")
SCRIPT = Path(source.__file__).resolve()
COMMIT = "cd25886a797fdfb0bb8a0019889625da7a85e494"
TREE = "b28a34b240e9d92ede244cf0be1e2dd60f953f36"


def test_only_the_approved_commit_and_release_pair_are_selected():
    engine = source.load_engine()
    assert list(engine.RELEASES) == [45]
    kit = engine.RELEASES[45]
    assert engine.BASE == COMMIT and kit.version == release.VERSION
    assert kit.counts == {"matched": 425, "missing": 0, "modified": 0}
    assert {name: pin for name, (_, pin) in kit.archives.items()} == release.ARCHIVES
    raw = SCRIPT.with_name(kit.baseline).read_bytes()
    assert sha256(raw).hexdigest() == kit.baseline_sha256
    obj = json.loads(raw)
    assert len(obj["build_only_blobs"]) == 36
    assert obj["source_commit"] == COMMIT
    assert obj["commit_object"].startswith(f"tree {TREE}\nparent {release.PARENT}\n")
    assert source._git_id(b"commit", obj["commit_object"].encode()) == COMMIT
    assert all(key not in obj["build_only_blobs"] for key in release.CHANGES)


@pytest.mark.parametrize("option", [("--target", "44"), ("--coaching",), ("--rebuild",), ("--require-head",)])
def test_no_earlier_release_or_partial_options(tmp_path, option):
    with pytest.raises(SystemExit) as exc:
        source.main(["--server", str(tmp_path), *option])
    assert exc.value.code == 2


def test_only_reviewed_siblings_are_used(tmp_path):
    root = tmp_path.resolve()
    (root / SCRIPT.name).write_bytes(SCRIPT.read_bytes())
    (root / "python_source_4930.py").write_text('open("unexpected", "w").close()')
    result = subprocess.run([sys.executable, "-ISB", SCRIPT.name, "--server", root],
                            cwd=root, capture_output=True, timeout=15)
    assert result.returncode == 1 and not json.loads(result.stderr)["ok"]
    assert not (root / "unexpected").exists()


def test_two_archives_restore_all_425_common_inputs_including_recovery_and_erasure_guards(tmp_path):
    directory = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", SCRIPT.parents[2] / "output")).absolute()
    parent = directory / f"Autograde-Python-Institution-{release.VERSION}/server"
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not parent.is_dir():
        pytest.skip("Requires both .45 installation archives")
    root = tmp_path.resolve()
    for path in (SCRIPT, SCRIPT.with_name("python_source_4930.py"), SCRIPT.with_name("python_source_base_4945.json")):
        (root / path.name).write_bytes(path.read_bytes())
    dest = root / "새 사본"
    cmd = [sys.executable, "-ISB", SCRIPT.name, "--server", parent]
    for option in ("--output", "--check"):
        report = json.loads(subprocess.check_output([*cmd, option, dest], cwd=root, timeout=30))
        assert report["ok"] and report["restored_files_checked"] and report["build"] is None
        assert report["inventory_sha256"] == "84ad2706503af54c04ee1600bf7ed710d369566bfb46bf58b9a2f9d33bb84c78"
        assert report["version"] == release.VERSION and report["base_commit"] == COMMIT
        assert report["trial"] and not report["production_approved"]
    hashes = {name: sha256((dest / "source" / name).read_bytes()).hexdigest() for name in release.CHANGES}
    assert sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == release.INPUTS
    target = dest / "source/src/autograde/restore_students.py"
    raw = target.read_bytes()
    target.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    for option in ("--output", "--check"):
        failed = subprocess.run([*cmd, option, dest], cwd=root, capture_output=True, timeout=30)
        assert failed.returncode == 1 and not json.loads(failed.stderr)["ok"]
        assert target.read_bytes() != raw
