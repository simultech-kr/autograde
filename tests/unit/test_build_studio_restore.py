"""Only the reviewed .25 manifests and release labels may differ from the original checker."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_studio_restore as kit
    from scripts.prepare_python_readiness_update import BULK_MANIFESTS, COHORT_MANIFESTS
finally:
    sys.path.pop(0)


def test_standalone_tool_changes_only_approved_labels_and_two_pins(tmp_path):
    target = tmp_path.resolve() / "new" / kit.NAME
    template = kit.TEMPLATE.read_bytes()
    assert sha256(template).hexdigest() == "1db7bbd299035a9141a8612ed111d47aeb425a55d14c32a9d911108bb218a3ec"
    assert kit.build(target) == kit.build(target, check=True) == kit.RESTORE_SHA256
    data = target.read_bytes()
    assert data == kit.render() and sha256(data).hexdigest() == kit.RESTORE_SHA256
    if os.name == "posix":
        assert target.stat().st_mode & 0o777 == 0o600
    module = runpy.run_path(str(target))
    assert {pin: (role, 25) for pin, role in module["MANIFESTS"].items()} == BULK_MANIFESTS
    assert set(module["MANIFESTS"].values()) == {"google", "standard"}
    assert not set(module["MANIFESTS"]).intersection(COHORT_MANIFESTS)
    assert data.count(b"R10.49.25") == 3 and b"R10.49.24" not in data
    original = data.replace(b"R10.49.25", b"R10.49.24")
    for old, (role, _) in COHORT_MANIFESTS.items():
        new, = [pin for pin, pair in BULK_MANIFESTS.items() if pair == (role, 25)]
        original = original.replace(new.encode(), old.encode())
    assert original == template == kit.TEMPLATE.read_bytes()


def test_unknown_release_refused_even_for_correct_local_identity(tmp_path):
    root = tmp_path.resolve()
    tool = root / kit.NAME
    kit.build(tool)
    module = runpy.run_path(str(tool))
    profile = dict(deployment="institution", schema="autograde.deployment.v1", install_dir=str(root),
                   platform="macos" if sys.platform == "darwin" else "ubuntu", installation_id="test")
    manifest = {module["CHECKER"]: "1" * 64, module["WHEEL"]: "2" * 64}
    release = "test-" + sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    state = dict(status="installed", release_id=release, source_manifest=manifest)
    for file, obj in (("deployment.json", profile), ("installation.json", state)):
        (root / file).write_text(json.dumps(obj))
        (root / file).chmod(0o600)
    with pytest.raises(module["Failure"], match="installation"):
        module["installation"](root)


@pytest.mark.parametrize("damage", ["template", "redirect", "output-pin"])
def test_unreviewed_sources_or_output_stop_before_writing(tmp_path, monkeypatch, damage):
    root = tmp_path.resolve()
    if damage == "output-pin":
        monkeypatch.setattr(kit, "RESTORE_SHA256", "0" * 64)
    else:
        source = root / "template.py"
        if damage == "redirect":
            source.symlink_to(kit.TEMPLATE)
        else:
            source.write_bytes(kit.TEMPLATE.read_bytes() + b"\nraise AssertionError('must never run')\n")
        monkeypatch.setattr(kit, "TEMPLATE", source)
    with pytest.raises(ValueError):
        kit.build(root / "new" / kit.NAME)
    assert not (root / "new").exists()


def test_no_overwrite_or_check_time_repair(tmp_path):
    root = tmp_path.resolve()
    target = root / kit.NAME
    with pytest.raises(ValueError):
        kit.build(target, check=True)
    assert not target.exists()
    target.write_bytes(kit.TEMPLATE.read_bytes())
    with pytest.raises(FileExistsError):
        kit.build(target)
    with pytest.raises(ValueError):
        kit.build(target, check=True)
    assert target.read_bytes() == kit.TEMPLATE.read_bytes()
    with pytest.raises(ValueError):
        kit.build(root / "check_cohort_restore.py")
    assert not (root / "check_cohort_restore.py").exists()
