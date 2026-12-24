"""Restored seat policies and credentials must match the stopped installation."""
from contextlib import closing
import hashlib
import json
import sqlite3
import uuid

import pytest

from autograde import operations_cli
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService
from autograde.deployment_backup import create_snapshot, rehearse_restore
from autograde.operations import SeatRegistry
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformStateStore
from autograde.restore_seats import check_seats
from autograde.settings import AppPaths


SEAT = "synthetic-seat"
LABEL = "모의 좌석"


@pytest.fixture
def school(tmp_path):
    paths = AppPaths(tmp_path.resolve() / "school").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    CourseAdminService(PlatformStateStore(paths.database))
    backups = tmp_path / "safe"
    backups.mkdir(mode=0o700)
    registry = SeatRegistry(paths.root)
    token = registry.register(SEAT, LABEL)["report_token"]
    return paths, backups, registry, token


@pytest.mark.parametrize("action", ["revoke", "rotate", "tighten", "register"])
def test_restore_rejects_a_superseded_seat_authority(school, action, capsys):
    paths, backups, registry, token = school
    if action == "tighten":
        registry.set_policy(SEAT, "next_start")
    old = create_snapshot(paths, backups)
    if action == "revoke":
        registry.revoke(SEAT)
    elif action == "rotate":
        new_token = registry.rotate(SEAT)["report_token"]
    elif action == "tighten":
        registry.set_policy(SEAT, "on_exit")
    else:
        registry.register("seat2", "추가 좌석")
    new = create_snapshot(paths, backups)
    previous = paths.root.with_name("preserved")
    paths.root.rename(previous)
    reference = previous / "operations.sqlite3"
    original = reference.read_bytes()
    for command in ("rehearse-restore", "restore"):
        args = [command, old["archive"], "--sha256", old["sha256"], "--compare-data-root", str(previous)]
        if command == "restore":
            args.extend(["--target", str(paths.root)])
        assert operations_cli.main(args) == 1
        output = capsys.readouterr().out
        assert json.loads(output)["error"] == "seat_authority_mismatch"
        for secret in (token, hashlib.sha256(token.encode()).hexdigest(), SEAT, LABEL, str(previous), "token_hash"):
            assert secret not in output
        assert not paths.root.exists()
    assert operations_cli.main(["restore", new["archive"], "--sha256", new["sha256"],
                                "--compare-data-root", str(previous), "--target", str(paths.root)]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["checks"]["seat_history_compared"]
    assert reference.read_bytes() == original
    restored = SeatRegistry(paths.root)
    if action in ("revoke", "rotate"):
        with pytest.raises(PlatformAPIError):
            restored.policy(token, SEAT)
    if action != "revoke":
        assert restored.policy(new_token if action == "rotate" else token, SEAT)["cleanup_mode"] == "on_exit"


def test_telemetry_changes_do_not_invalidate_a_seat_snapshot(school):
    paths, backups, registry, token = school
    snapshot = create_snapshot(paths, backups)
    registry.report(token, {"seat_id": SEAT, "report_id": str(uuid.uuid4()), "ide_version": "1.0",
                            "extension_version": "1.0", "platform": "linux", "architecture": "x64",
                            "cleanup": "ok", "update": "current"})
    for compare in (None, paths.root):
        result = rehearse_restore(snapshot["archive"], sha256=snapshot["sha256"], compare_data_root=compare)
        assert result["checks"]["seat_history_compared"] is (compare is not None)


@pytest.mark.parametrize("fault", ["missing", "invalid", "private-column", "stale-journal"])
def test_reference_registry_damage_is_reported_without_database_details(school, fault):
    paths, backups, registry, token = school
    snapshot = create_snapshot(paths, backups)
    if fault == "missing":
        registry.path.unlink()  # Preserve the installation marker.
    elif fault == "invalid":
        registry.path.write_bytes(b"damaged file")
    elif fault == "private-column":
        with closing(sqlite3.connect(registry.path)) as db, db:
            db.execute("ALTER TABLE seats RENAME COLUMN token_hash TO private_verifier")
    else:
        registry.path.with_suffix(".sqlite3-journal").write_bytes(b"pending")
    with pytest.raises(SnapshotCheckError) as exc:
        rehearse_restore(snapshot["archive"], sha256=snapshot["sha256"], compare_data_root=paths.root)
    assert exc.value.code == "seat_reference_incomplete"
    for item in (str(paths.root), token, "private_verifier", "token_hash", SEAT):
        assert item not in str(exc.value)


def test_pre_policy_schema_matches_default_without_migrating_it(school):
    paths, backups, registry, token = school
    legacy = backups / "operations.sqlite3"
    with closing(sqlite3.connect(legacy)) as db, db:
        db.execute("CREATE TABLE seats(seat_id TEXT PRIMARY KEY,active INTEGER,token_hash TEXT)")
        db.execute("INSERT INTO seats VALUES(?,1,?)", (SEAT, hashlib.sha256(token.encode()).hexdigest()))
    before = legacy.read_bytes()
    check_seats(backups, paths.root)
    registry.set_policy(SEAT, "next_start")
    with pytest.raises(SnapshotCheckError) as exc:
        check_seats(backups, paths.root)
    assert exc.value.code == "seat_authority_mismatch"
    assert legacy.read_bytes() == before
