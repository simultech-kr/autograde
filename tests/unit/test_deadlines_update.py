"""Exercise the operator entry point shipped to the school, including invalid evidence."""
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from zipfile import ZipFile

import pytest

from scripts import build_deadlines_update as kit

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution server is POSIX-only")


@pytest.fixture(scope="module")
def archive():
    raw = kit.package()
    assert kit.digest(raw) == kit.PIN
    with ZipFile(BytesIO(raw)) as package:
        yield package


@pytest.fixture
def commands(archive, monkeypatch):
    def activate(name):
        mod = ModuleType(name)
        monkeypatch.setitem(sys.modules, name, mod)
        exec(compile(archive.read(name + ".py"), name, "exec"), vars(mod))
        return mod

    activate("progress_release")
    return activate("operator_checks")


def test_operator_receipt_is_verified_and_program_switch_is_not_a_db_migration(commands):
    receipt = dict(status="upgraded", started=False, rollback_supported=False,
                   migration_required=True, migration_time="first-start", backup_checks=2,
                   portal_assets_verified=True, data_restored=False,
                   migration_rehearsal=dict(verified=True, from_schema=28, to_schema=29, data_changed=False))
    for field in list(receipt):
        invalid = dict(receipt)
        del invalid[field]
        with pytest.raises(ValueError):
            commands.verify_result("upgrade", invalid, 1, 2)
    for field, bad in (("verified", 1), ("data_changed", 0), ("from_schema", 27), ("to_schema", 28)):
        with pytest.raises(ValueError):
            commands.verify_result("upgrade", dict(receipt, migration_rehearsal={
                **receipt["migration_rehearsal"], field: bad}), 1, 2)
    commands.verify_result("upgrade", receipt, 1, 2)
    assert receipt["installed_version"] == "3d1ca87cd4ba"
    assert receipt["proxy_changed"] is False
    assert "처음 시작" in receipt["next_steps"][0]


@pytest.mark.parametrize("status,before,after", [
    ("previous-restored", 1, 1), ("switch-completed", 1, 2),
    ("no-pending-upgrade", 1, 1), ("no-pending-upgrade", 2, 2)])
def test_interrupted_switch_is_distinct_from_rollback(commands, status, before, after):
    result = dict(status=status, started=False)
    with pytest.raises(ValueError):
        commands.verify_result("recover-upgrade", result, before, 3 - after)
    commands.verify_result("recover-upgrade", result, before, after)
    assert result["installed_version"] == kit.release.COMMITS[after][:12]
    assert result["rollback_supported"] is False


def test_require_backup_and_dont_report_schema_success_for_same_version(commands):
    with pytest.raises(ValueError, match="backup"):
        commands.check_route(1, 2, "upgrade", False)
    for unsupported in ("rollback-plan", "rollback", "downgrade"):
        with pytest.raises(ValueError):
            commands.check_route(2, 2, unsupported, True)
    result = dict(status="up-to-date", started=False, rollback_supported=False,
                  compatibility=dict(source_platform_schema=29, platform_schema=29,
                                     migration_required=False, rollback_supported=False))
    commands.verify_result("upgrade-plan", result, 2, 2)
    assert "프로그램만" in result["next_steps"][0] and "스키마 28" in result["next_steps"][0]


def test_untrusted_details_never_appear_in_schema_diagnostics(archive):
    mod = ModuleType("diag")
    exec(compile(archive.read("assisted_diagnostics.py"), "diag", "exec"), vars(mod))
    for marker in ("schema_source_unverified", "schema_rehearsal_failed", "roster_initialization_missing"):
        for prefix in ("", mod.RESTORED):
            result = mod.failure("upgrade", prefix + marker + " · private-student-id")
            assert result["code"] == "UPD-SCHEMA"
            assert result["state"] == ("previous_restored" if prefix else "unknown")
            assert "private-student-id" not in json.dumps(result)
            assert result["release"] == kit.LABEL


def test_unchanged_kit_rebuild_and_refuse_partial_archive(tmp_path):
    dest = tmp_path.resolve() / kit.FOLDER
    kit.build(dest)
    digest, name = kit.pack(dest)
    assert name == kit.FOLDER + ".zip"
    assert kit.pack(dest, check=True) == (digest, name)
    file = dest / kit.NAME
    failure = subprocess.run([sys.executable, "-ISB", file, "rollback", "--root", str(tmp_path),
                              "--installer", "SNAPSHOT-PRIVATE"], capture_output=True, timeout=15)
    assert failure.returncode == 2 and json.loads(failure.stderr)["code"] == "UPD-ARGUMENT"
    assert b"SNAPSHOT-PRIVATE" not in failure.stderr
    file.write_bytes(file.read_bytes()[:-1])
    with pytest.raises(ValueError):
        kit.pack(dest, check=True)
