"""Verify the .45 to .46 external policy against both issued editions."""
from hashlib import sha256
import json
import os
from pathlib import Path
import tarfile

import pytest

from scripts import classroom_fast_upgrade as policy
from scripts.build_fast_classroom import ARCHIVES, CHANGES
from scripts.classroom_recovery_policy import RECOVERY

PINS = {45: RECOVERY, 46: ARCHIVES}
OUTPUT = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", Path(__file__).resolve().parents[3] / "output"))


def test_exclusive_fast_grader_transition():
    assert policy.transition(45) == policy.TRANSITION == "fast-classroom-r10.49.45-r10.49.46"
    assert set(policy.RELEASES.values()) == set(policy.PAYLOADS) == {
        (edition, version) for edition in ("standard", "google") for version in (45, 46)
    }
    assert len(policy.RELEASES) == len(set(policy.PAYLOADS.values())) == 4
    for other in (None, False, 44, 46, 47, "45", 45.0):
        with pytest.raises(ValueError, match="R10.49.45"):
            policy.transition(other)
    for action in ("rollback", "rollback-plan", "recover-upgrade", None, "install"):
        with pytest.raises(ValueError, match="되돌릴"):
            policy.check_compatibility(None, None, action)


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    temp = tmp_path_factory.mktemp("issued").resolve()
    roots = {}
    for version, editions in PINS.items():
        for edition, pin in editions.items():
            base = OUTPUT / f"Autograde-Python-Institution-R10.49.{version}/server"
            if not base.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
                pytest.skip("Requires the issued .45 and .46 institutional servers")
            archive = base / (edition + ".tar.gz")
            assert sha256(archive.read_bytes()).hexdigest() == pin
            target = temp / (edition + str(version))
            with tarfile.open(archive, "r:gz") as stream:
                stream.extractall(target, filter="data")
            roots[edition, version] = target / "Autograde-Institution-Python/source"
    return roots


def _changed(before, after):
    return {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_issued_compatible_pair_changes_only_the_grader_and_preserves_schema(sources, edition):
    old, new = sources[edition, 45], sources[edition, 46]
    a, b = (json.loads((p / policy.tree._MANIFEST).read_bytes()) for p in (old, new))
    assert CHANGES == {"src/autograde/fixed_stdio_grader.py", "src/autograde/platform_grader.py"}
    assert _changed(a, b) == CHANGES | {"release/school_autograde-0.1.0-py3-none-any.whl"}
    before, after = (policy.core._inspect(p) for p in (old, new))
    assert _changed(before, after) == {path.removeprefix("src/") for path in CHANGES}
    assert policy.core._GUIDANCE_SCHEMA in before
    for key in ("autograde/platform_state.py", "autograde/deployment_backup.py",
                "autograde/restore_students.py", "autograde/backup_integrity.py",
                "autograde/workshops/python_score_catalog.json"):
        assert before[key] == after[key]

    plan = policy.check_compatibility(old, new, "upgrade-plan")
    assert policy.check_compatibility(old, new, "upgrade") == plan
    assert plan["reviewed_transition"] == policy.TRANSITION
    assert plan["source_manifest_sha256"] == policy.core._fingerprint(a)
    assert plan["target_manifest_sha256"] == policy.core._fingerprint(b)
    assert plan["storage_sha256"] == policy.core._fingerprint(before)
    assert plan["target_sha256"] == policy.core._fingerprint(after)
    assert plan["edition"] == edition
    assert plan["platform_schema"] == plan["source_platform_schema"] == 28
    assert plan["migration_required"] is plan["rollback_supported"] is False
    assert plan["proxy_policy"] == "manual-review-required"
    assert "reviewed_transition" not in policy.check_compatibility(new, new)
    other = sources["google" if edition == "standard" else "standard", 46]
    for start, end in ((old, old), (new, old), (old, other), (new, other)):
        with pytest.raises(ValueError, match="같은 판"):
            policy.check_compatibility(start, end)


def test_installed_snapshot_omits_examples_and_keeps_web_builds_out_of_candidate(sources, tmp_path):
    # Model deploy._copy_snapshot rather than accepting just the freshly
    # unpacked archive. The outer switcher verifies these installed web outputs.
    old, new = sources["google", 45], sources["google", 46]
    snapshot = tmp_path.resolve() / "source"
    manifest = json.loads((old / policy.tree._MANIFEST).read_bytes())
    for name in (*manifest, policy.tree._MANIFEST):
        path = snapshot / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes((old / name).read_bytes())
    for folder in ("web/.next", "web/node_modules"):
        path = snapshot / folder / "artifact"
        path.parent.mkdir()
        path.write_bytes(b"verified separately")
    assert policy.check_compatibility(snapshot, new)["edition"] == "google"
    with pytest.raises(ValueError, match="설치 목록에 없는"):
        policy.check_compatibility(new, snapshot)


@pytest.mark.parametrize("side,name", [
    (45, "src/autograde/backup_integrity.py"),
    (46, "release/school_autograde-0.1.0-py3-none-any.whl"),
    (46, "web/package-lock.json"),
    (46, "src/autograde/fixed_stdio_grader.py"),
])
def test_reject_mutation_with_original_or_rewritten_manifest(sources, side, name):
    old, new = sources["standard", 45], sources["standard", 46]
    root = sources["standard", side]
    index = root / policy.tree._MANIFEST
    file = root / name
    original, content = index.read_bytes(), file.read_bytes()
    try:
        file.write_bytes(content + b"\n")
        with pytest.raises(ValueError, match="실제 파일"):
            policy.check_compatibility(old, new)
        files = json.loads(original)
        files[name] = sha256(file.read_bytes()).hexdigest()
        index.write_text(json.dumps(files))
        with pytest.raises(ValueError, match="설치 목록"):
            policy.check_compatibility(old, new)
    finally:
        file.write_bytes(content)
        index.write_bytes(original)


def test_reject_duplicate_manifest_entries_and_aliases(sources, tmp_path):
    old, new = sources["standard", 45], sources["standard", 46]
    alias = tmp_path.resolve() / "alias"
    alias.symlink_to(old, target_is_directory=True)
    with pytest.raises(ValueError, match="실제 경로"):
        policy.check_compatibility(alias, new)
    index = new / policy.tree._MANIFEST
    original = index.read_bytes()
    try:
        key, value = next(iter(json.loads(original).items()))
        index.write_bytes(json.dumps({key: value}).encode()[:-1] + b"," + original.lstrip()[1:])
        with pytest.raises(ValueError, match="중복"):
            policy.check_compatibility(old, new)
    finally:
        index.write_bytes(original)
