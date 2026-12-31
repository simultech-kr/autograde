"""The offline proof reader never needs a database or the user's active server."""
import json
import sys

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX maintenance only", allow_module_level=True)

from scripts import check_progress_update as audit


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_receipt_matches_released_program_and_requires_every_check(edition):
    raw = audit.checked(audit.RECORDS / (edition + ".json"), audit.CHECKS[edition])
    audit.proof(json.loads(raw), edition)
    for path in (("operator_zip",), ("updater_sha256",), ("scratch_removed",), ("production_approved",),
                 ("previous_best",), ("latest_score",), ("target_sha256",), ("stale_backup_rejected",),
                 ("upgrade", "receipts"), ("rollback", "configuration_and_databases_unchanged"),
                 ("routes", 2, "https", "student_portal"), ("routes", 1, "internal", "instructor_portal")):
        data = branch = json.loads(raw)
        for key in path[:-1]:
            branch = branch[key]
        branch[path[-1]] = "invalid"
        with pytest.raises(ValueError):
            audit.proof(data, edition)


def test_no_unreviewed_inventories_or_zip_aliases(tmp_path):
    original = {"app": "one"}
    with pytest.raises(ValueError):
        audit.changed(original, {"app": "one", "unlisted": "two"})
    target = tmp_path.resolve() / "updater"
    target.write_bytes(audit.package())
    assert audit.checked(target, audit.UPDATER)
    with pytest.raises(ValueError):
        audit.checked(target, "0" * 64)
    alias = target.with_suffix(".link")
    alias.symlink_to(target)
    with pytest.raises(ValueError):
        audit.checked(alias, audit.UPDATER)


def test_launcher_refuses_unrecognized_installation(tmp_path):
    import subprocess

    kit = tmp_path.resolve()
    tool = kit / audit.NAME
    tool.write_bytes(audit.package())
    root = kit / "campus"
    (root / "source").mkdir(parents=True)
    (root / "deployment.json").write_text(json.dumps({"install_dir": str(root)}))
    source = root / "source/.autograde-source-manifest.json"
    source.write_text('{"unknown":"manifest"}')
    invalid = kit / "other.zip"
    invalid.write_bytes(b"test-only")
    command = [sys.executable, "-ISB", tool, "--root", root, "--installer", invalid, "upgrade-plan"]
    result = subprocess.run(command, capture_output=True, timeout=10)
    assert result.returncode and json.loads(result.stderr)["ok"] is False
    assert not (root / "releases").exists()
    assert source.read_text() == '{"unknown":"manifest"}'
