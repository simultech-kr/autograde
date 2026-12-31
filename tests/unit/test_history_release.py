"""Cross-check the complete handoff without requiring installation files or a running server."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys

import pytest

if os.name != "posix":
    pytest.skip("The portal kit verifier is POSIX-only.", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_history_release as release
finally:
    sys.path[:] = saved


def test_read_only_replay_does_not_require_a_build_folder(monkeypatch):
    def refused(*args, **kwargs):
        pytest.fail("Replay tried to use a live installation or original media")

    monkeypatch.setattr(release.machines.inputs, "manifest", refused)
    monkeypatch.setattr(release.candidate, "checked", refused)
    monkeypatch.setattr(release.desk, "build", refused)
    files = tuple(f for f in (release.PROOF / "pair").rglob("*") if f.is_file())
    assert len(files) == 5
    snapshot = {f: (f.stat().st_mtime_ns, sha256(f.read_bytes()).digest()) for f in files}
    result = release.check()
    assert result["passed"] and not result["production_approved"]
    assert not result["current_checked"] and not result["media_checked"]
    assert result["live_installations"] == 0 and result["vm_disks_removed"]
    assert result["ubuntu_amd64"] == "intake_only"
    assert set(result["ubuntu_arm64"]) == {"standard", "google"}
    assert snapshot == {f: (f.stat().st_mtime_ns, sha256(f.read_bytes()).digest()) for f in files}


def test_current_requires_the_real_archives():
    with pytest.raises(ValueError, match="--media"):
        release.check(current=True)


@pytest.mark.parametrize("record,key,value", [
    ("guide", "receipts", {}), ("guide", "release", "e0d6c0c18db4"), ("guide", "commands_matched", 1),
    ("guide", "prior_release_blocked", False), ("guide", "replayed", {"google": ["fresh"]}),
    ("guide", "desk_sha256", "a" * 64), ("guide", "production_approved", True),
    ("reuse", "reused", 1), ("reuse", "disks_removed", False), ("reuse", "receipts", None),
    ("pair/result", "previous", "abc69d6ee0b9"), ("pair/result", "architecture", "x86_64"),
    ("pair/standard/verified", "synthetic", False), ("pair/google/summary", "scratch_removed", False),
])
def test_block_mixed_partial_and_obsolete_evidence(tmp_path, monkeypatch, record, key, value):
    source = release.PROOF
    shutil.copytree(source / "pair", tmp_path / "pair")
    for name in ("guide.json", "reuse.json"):
        shutil.copyfile(source / name, tmp_path / name)
    monkeypatch.setattr(release, "PROOF", tmp_path)
    file = tmp_path / (record + ".json")
    data = json.loads(file.read_bytes())
    assert type(data[key]) != type(value) or data[key] != value
    data[key] = value
    file.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    with pytest.raises(ValueError):
        release.check()
