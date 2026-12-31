"""Exercise real snapshots, committed closures, the administrator checks and preflight together."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import time

import pytest

from autograde import backup_health as health, deployment_backup as vault, operations_cli
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService
from autograde.operations import OperationsService
from autograde.operations_readiness import ClassroomReadiness
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from autograde.workspace import WorkspaceBuilder
from test_python_web_submission import classroom, enabled, publish as _publish  # noqa: F401
from test_restore_submission_history import attempt, grade


@pytest.fixture
def campus(tmp_path, monkeypatch):
    paths = AppPaths(tmp_path.resolve() / "data").ensure()
    (paths.root / ".operations").mkdir(mode=0o700)
    create_or_load_auth_secret(paths.platform_auth_secret)
    courses = CourseAdminService(PlatformStateStore(paths.database))
    output = paths.root.parent / "backups"
    output.mkdir(mode=0o700)
    config = SimpleNamespace(values={"data_root": str(paths.root), "grading_runtime": "pilot-local"})
    ready = ClassroomReadiness(public_api_url="https://api.example", public_web_url="https://lab.example",
                               probe=lambda *a, **k: dict(state="ok", code="ok", http_status=200))
    ops = OperationsService(paths, workers=[SimpleNamespace(healthy=True)], readiness=ready)
    monkeypatch.setattr("autograde.operations.shutil.disk_usage",
                        lambda _: SimpleNamespace(free=20 * 1024**3, total=100 * 1024**3))
    return SimpleNamespace(paths=paths, courses=courses, config=config, output=output, ops=ops,
                           marker=paths.root / ".operations/backup-status.json")


def observe(site, code, *, force=True):
    report = site.ops.snapshot(force=force)
    backup = report["backup"]
    assert backup["coverage"] == code
    fresh = code == "current"
    assert ("backup_attention" in report["alerts"]) != fresh
    card, = (c for c in report["readiness"]["checks"] if c["id"] == "backup")
    assert (card["state"] == "ok") == fresh
    assert operations_cli.preflight(site.config)["checks"]["backup_verified"] == fresh
    diagnostics = json.dumps(site.ops.diagnostics(), ensure_ascii=False)
    assert not any(text in diagnostics for text in ("come2201", "closure_stamp", "snapshot_id",
                                                   str(site.paths.root), "private-sentinel"))
    return backup, card


def test_archive_delete_then_rebackup_requires_matching_current_history(campus):
    paths, ops = campus.paths, campus.ops
    first = vault.create_snapshot(paths, campus.output)
    original = observe(campus, "current")[0]
    assert set(original) == {"status", "last_success_at", "age_seconds", "coverage", "submission_delta", "ide_changes"}
    assert original["ide_changes"] == {"checkpoints": "same", "extensions": "same"}
    assert original["submission_delta"] == dict(status="same", receipts=0, results=0, published=0)
    campus.courses.set_status("come2201", "archived")
    assert ops.check_readiness()
    # A user-initiated run must not reuse the previous green DB/backup cache.
    until = time.monotonic() + 3
    while ops.snapshot()["readiness"]["checking"] and time.monotonic() < until:
        time.sleep(0.01)
    assert ops.snapshot()["readiness"]["state"] == "attention"
    changed, card = observe(campus, "closure_changed", force=False)
    assert changed["submission_delta"] == _NO_DELTA
    assert changed["last_success_at"] == original["last_success_at"]
    assert "보관·삭제" in card["summary"] and "파기 이력" in card["actions"][0]
    with pytest.raises(SnapshotCheckError) as error:
        vault.rehearse_restore(first["archive"], sha256=first["sha256"], compare_data_root=paths.root)
    assert error.value.code == "restore_would_revive_data"
    archived = vault.create_snapshot(paths, campus.output)
    observe(campus, "current")
    assert ops.snapshot()["readiness"]["state"] == "ready"
    before = health.read_marker(paths.root)
    assert before["closure_stamp"] != "empty" and "come2201" not in campus.marker.read_text()
    preview = campus.courses.deletion_preview("come2201")
    campus.courses.delete_course("come2201", confirm_course="come2201", expected_state=preview["expected_state"])
    observe(campus, "closure_changed")
    assert vault.verify_snapshot(archived["archive"], sha256=archived["sha256"])
    observe(campus, "closure_changed")  # verifying an old archive is not a new backup
    current = vault.create_snapshot(paths, campus.output)
    observe(campus, "current")
    assert before["closure_stamp"] != health.read_marker(paths.root)["closure_stamp"]
    assert vault.rehearse_restore(current["archive"], sha256=current["sha256"],
                                   compare_data_root=paths.root)["checks"]["closure_history_compared"]


def test_replaced_server_needs_own_backup(campus):
    src = campus.paths.root
    saved = vault.create_snapshot(campus.paths, campus.output)
    old = src.rename(src.parent / "stopped")
    vault.restore_snapshot(saved["archive"], src, sha256=saved["sha256"], compare_data_root=old)
    report, card = observe(campus, "restored")
    assert report["last_success_at"] and "복원 후" in card["summary"]
    vault.create_snapshot(campus.paths, campus.output)
    observe(campus, "current")


def test_pending_or_unknown_closures_block_green_even_with_fresh_wall_clock(campus):
    campus.courses.set_status("come2201", "archived")
    vault.create_snapshot(campus.paths, campus.output)
    with closing(sqlite3.connect(campus.paths.database)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("UPDATE admin_course_privacy_archives SET cleanup_status='pending'")
        observe(campus, "current")  # uncommitted writes must not be seen
        writer.commit()
        observe(campus, "closure_pending")
        writer.execute("ALTER TABLE admin_course_privacy_archives RENAME COLUMN job_id TO unreadable")
        writer.commit()
        observe(campus, "closure_unknown")


def test_legacy_marker_has_no_proof_of_closures(campus):
    campus.marker.write_text(json.dumps(dict(status="verified", last_success_at=datetime.now(timezone.utc).isoformat())))
    current, _ = observe(campus, "current")
    assert current["submission_delta"] == _NO_DELTA
    campus.courses.set_status("come2201", "archived")
    observe(campus, "closure_changed")


@pytest.mark.parametrize("destination", ["missing", "inside", "alias", "parent_reference"])
def test_last_attempt_rejected_preserves_last_good_time(campus, destination):
    saved = vault.create_snapshot(campus.paths, campus.output)
    stamp = observe(campus, "current")[0]["last_success_at"]
    root = campus.paths.root
    alias = campus.output / "link"
    alias.symlink_to(campus.output, target_is_directory=True)
    target = {"missing": root.parent / "not-created", "inside": root, "alias": alias,
              "parent_reference": campus.output / ".." / "data"}[destination]
    with pytest.raises(ValueError):
        vault.create_snapshot(campus.paths, target)
    report, card = observe(campus, "destination")
    assert report["status"] == "failed" and report["last_success_at"] == stamp
    assert "폴더" in card["summary"] and Path(saved["archive"]).is_file()


def test_interrupt_never_leaves_previous_success_green(campus, monkeypatch):
    vault.create_snapshot(campus.paths, campus.output)
    stamp = observe(campus, "current")[0]["last_success_at"]

    def stop(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(vault, "verify_snapshot", stop)
    with pytest.raises(KeyboardInterrupt):
        vault.create_snapshot(campus.paths, campus.output)
    assert observe(campus, "incomplete")[0]["last_success_at"] == stamp
    assert len(list(campus.output.iterdir())) == 1


@pytest.mark.parametrize("kind", ["link", "directory", "hardlink", "fifo", "huge", "recursive", "list",
                                  "path", "bytes", "missing", "badstamp", "ancient"])
def test_invalid_marker_is_bounded_and_private(campus, kind):
    target = campus.marker
    value = dict(status="verified", last_success_at=datetime.now(timezone.utc).isoformat())
    other = campus.output / "private-sentinel"
    other.write_text(json.dumps(value))
    if kind == "link":
        target.symlink_to(other)
    elif kind == "directory":
        target.mkdir()
    elif kind == "hardlink":
        os.link(other, target)
    elif kind == "fifo":
        os.mkfifo(target)
    elif kind == "huge":
        target.write_bytes(b" " * 8193)
    elif kind == "badstamp":
        target.write_text(json.dumps({**value, "closure_stamp": "private-sentinel"}))
    elif kind == "recursive":
        target.write_text("[" * 1200 + "]" * 1200)
    elif kind == "list":
        target.write_text("[]")
    elif kind == "path":
        target.write_text(json.dumps({**value, "last_success_at": "private-sentinel"}))
    elif kind == "ancient":
        target.write_text(json.dumps({**value, "last_success_at": "0001-01-01T00:00:01+23:59"}))
    elif kind == "bytes":
        target.write_bytes(b"\xff")
    _, card = observe(campus, {"missing":"missing", "badstamp":"closure_unknown"}.get(kind, "invalid"))
    assert card["state"] == "warning"


@pytest.mark.parametrize("age,ok", [(-6, False), (-5, True), (0, True), (129599, True), (129600, False)])
def test_freshness_boundary_matches_cards_and_status(campus, age, ok):
    now = datetime.now(timezone.utc)
    raw = dict(status="verified", last_success_at=(now - timedelta(seconds=age)).isoformat())
    campus.marker.write_text(json.dumps(raw))
    with closing(sqlite3.connect(campus.paths.database)) as db:
        result = health.observe(campus.paths.root, db, now)
    assert health.recent(result) is ok
    service = ClassroomReadiness(now=lambda: now)
    assert (service._backup({"backup": result})["state"] == "ok") == ok


@pytest.mark.parametrize("free,total,expected", [(0,0,"unknown"), (-1,1,"unknown"), (4,2,"unknown"),
                                                  (2**31, 2**36, "low"), (2**31, 10*2**31,"ok")])
def test_storage_readiness_matches_preflight(campus, monkeypatch, free, total, expected):
    monkeypatch.setattr("autograde.operations.shutil.disk_usage", lambda _: SimpleNamespace(free=free, total=total))
    report = campus.ops.snapshot(force=True)
    assert operations_cli.preflight(campus.config)["checks"]["storage_reserve"] == (expected == "ok")
    if expected != "ok":
        assert "storage_" + expected in report["alerts"]
        card = next(r for r in report["readiness"]["checks"] if r["id"] == "workers")
        assert card["state"] != "ok"


_NO_DELTA = dict(status="unknown", receipts=None, results=None, published=None)
_UNCHANGED = dict(status="same", receipts=0, results=0, published=0)


@pytest.fixture
def publish(_publish, tmp_path):
    """Include a real managed grader tree in the web submission fixture."""
    paths = AppPaths.from_value(tmp_path / "data")
    assessment = paths.instructor_inputs / "assessment" / "lesson"
    assessment.mkdir(parents=True)
    (assessment / "grade.py").write_text("raise RuntimeError('never execute a backup')")
    digest = WorkspaceBuilder(paths.workspaces).digest_instructor_tree(assessment, label="assessment")
    return lambda **kwargs: _publish(assessment_path=str(assessment), assessment_digest=digest.sha256, **kwargs)


@pytest.fixture
def lesson(enabled, tmp_path):
    paths = enabled.admin.paths
    create_or_load_auth_secret(paths.platform_auth_secret)
    out = tmp_path / "snapshots"
    out.mkdir(mode=0o700)
    ops = OperationsService(paths)
    return SimpleNamespace(room=enabled, paths=paths, state=enabled.admin.state,
                           backup=lambda: vault.create_snapshot(paths, out),
                           check=lambda: ops.snapshot(force=True)["backup"], ops=ops)


def test_real_snapshot_covers_only_the_accepted_work_in_that_copy(lesson, monkeypatch):
    staged_paths = []
    create_stamp = vault.submission_stamp

    def from_copy(staged, *args):
        path = Path(staged.execute("PRAGMA database_list").fetchone()[2])
        assert path != lesson.paths.database
        assert path.is_file() and path.is_relative_to(lesson.paths.root.parent / "snapshots")
        staged_paths.append(path)
        return create_stamp(staged, *args)

    monkeypatch.setattr(vault, "submission_stamp", from_copy)
    lesson.backup()
    assert lesson.check()["submission_delta"] == _UNCHANGED
    first = attempt(lesson.room, "a")

    def assert_change(receipts, results, published):
        backup = lesson.check()
        assert health.recent(backup)
        expected = dict(status="changed", receipts=receipts, results=results, published=published)
        assert backup["submission_delta"] == expected
        config = SimpleNamespace(values={"data_root": str(lesson.paths.root), "grading_runtime": "pilot-local"})
        preflight = operations_cli.preflight(config)
        assert preflight["backup_submission_delta"] == expected and preflight["checks"]["backup_verified"]
        assert "backup_submission_delta" not in preflight["blocking_checks"]
        raw = json.dumps(lesson.ops.diagnostics()["backup"])
        assert all(item not in raw for item in ("come2201", first, "990001", "submission_stamp", "digest"))

    assert_change(1, 0, 0)
    grade(lesson.state, first, 2)
    assert_change(1, 1, 0)
    lesson.backup()
    assert lesson.check()["submission_delta"] == _UNCHANGED
    lesson.state.publish_bundle_result(first)
    assert_change(0, 0, 1)
    second = attempt(lesson.room, "b")
    grade(lesson.state, second, 4)
    lesson.state.publish_bundle_result(second)
    assert_change(1, 1, 2)
    lesson.backup()
    assert lesson.check()["submission_delta"] == _UNCHANGED
    assert first not in json.dumps(health.read_marker(lesson.paths.root))
    assert len(staged_paths) == 3 and not any(path.exists() for path in staged_paths)


@pytest.mark.parametrize("mutation", [
    "DELETE FROM bundle_submission_results",
    "UPDATE bundle_submission_results SET score=1",
    "UPDATE bundle_submission_results SET result_id='replacement'",
    "UPDATE bundle_submission_results SET published_at='2001-01-01T00:00:00Z'",
    "UPDATE bundle_submission_results SET published_at=NULL",
    "ALTER TABLE bundle_submission_results RENAME COLUMN published_at TO invalid",
])
def test_replaced_graded_history_is_not_reported_as_zero(lesson, mutation):
    first = attempt(lesson.room, "a")
    grade(lesson.state, first, 2)
    lesson.state.publish_bundle_result(first)
    lesson.backup()
    assert lesson.check()["submission_delta"] == _UNCHANGED
    with closing(sqlite3.connect(lesson.paths.database)) as db, db:
        db.execute(mutation)
    assert lesson.check()["submission_delta"] == _NO_DELTA


def test_unrelated_database_and_replaced_copies_are_not_the_verified_installation(campus):
    vault.create_snapshot(campus.paths, campus.output)
    original = campus.paths.database
    other = campus.output / "other.db"
    with closing(sqlite3.connect(original)) as src, closing(sqlite3.connect(other)) as dst:
        src.backup(dst)
        wrong = health.observe(campus.paths.root, dst, datetime.now(timezone.utc))
        assert wrong["submission_delta"] == _NO_DELTA
    other.replace(original)
    assert campus.ops.snapshot(force=True)["backup"]["submission_delta"] == _NO_DELTA


@pytest.mark.parametrize("field,invalid", [
    ("receipts", True), ("results", -1), ("published", 1), ("digest", "private-sentinel")
])
def test_invalid_baseline_cannot_reuse_cached_evidence(campus, field, invalid):
    vault.create_snapshot(campus.paths, campus.output)
    assert campus.ops.snapshot(force=True)["backup"]["submission_delta"] == _UNCHANGED
    marker = health.read_marker(campus.paths.root)
    marker["submission_stamp"][field] = invalid
    campus.marker.write_text(json.dumps(marker))
    assert campus.ops.snapshot(force=True)["backup"]["submission_delta"] == _NO_DELTA


def test_snapshot_delta_cache_expires_on_wal_commit_and_never_relabels_old_snapshot(lesson, monkeypatch):
    first = attempt(lesson.room, "a")
    lesson.backup()
    checks = []
    fingerprint = health._fingerprint

    def tracked(*args):
        checks.append(1)
        return fingerprint(*args)

    monkeypatch.setattr(health, "_fingerprint", tracked)
    monitor = health.SubmissionMonitor()
    root = lesson.paths.root
    with closing(sqlite3.connect(lesson.paths.database)) as reader:
        reader.execute("PRAGMA journal_mode=WAL")

        def current():
            before = monitor.snapshot_key(root)
            reader.execute("BEGIN")
            try:
                return health.observe(root, reader, datetime.now(timezone.utc),
                                      monitor=monitor, before=before)["submission_delta"]
            finally:
                reader.rollback()

        assert current() == current() == _UNCHANGED
        assert len(checks) == 1
        before = monitor.snapshot_key(root)
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM bundle_submission_results").fetchone()
        grade(lesson.state, first, 2)
        result = health.observe(root, reader, datetime.now(timezone.utc), monitor=monitor, before=before)
        assert result["submission_delta"] == _UNCHANGED
        reader.rollback()
        assert current() == dict(status="changed", receipts=0, results=1, published=0)
        assert len(checks) == 3


def test_direct_read_does_not_mix_closure_and_grade_snapshots(lesson, monkeypatch):
    sid = attempt(lesson.room, "a")
    lesson.backup()
    real = health.closure_stamp

    def grade_after_closures(db):
        observed = real(db)
        assert db.in_transaction
        grade(lesson.state, sid, 2)
        return observed

    with closing(sqlite3.connect(lesson.paths.database)) as reader:
        reader.execute("PRAGMA journal_mode=WAL")
        with monkeypatch.context() as patch:
            patch.setattr(health, "closure_stamp", grade_after_closures)
            old = health.observe(lesson.paths.root, reader, datetime.now(timezone.utc))
            assert old["submission_delta"] == _UNCHANGED
        assert not reader.in_transaction
        current = health.observe(lesson.paths.root, reader, datetime.now(timezone.utc))
        assert current["submission_delta"] == dict(status="changed", receipts=0, results=1, published=0)


def test_deadline_does_not_turn_incomplete_comparison_into_a_zero_delta(lesson, monkeypatch):
    attempt(lesson.room, "a")
    lesson.backup()
    clock = iter((10., 11.))
    monkeypatch.setattr(health, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    report = lesson.check()
    assert health.recent(report) and report["submission_delta"] == _NO_DELTA


def test_no_symlink_sidecars_or_out_of_range_inventories_can_be_cached(lesson, monkeypatch):
    first = attempt(lesson.room, "a")
    lesson.backup()
    monkeypatch.setattr(health, "MAX_SUBMISSIONS", 0)
    assert lesson.check()["submission_delta"] == _NO_DELTA
    lesson.backup()
    marker = health.read_marker(lesson.paths.root)
    assert "submission_stamp" not in marker and first not in json.dumps(marker)
    assert lesson.check()["submission_delta"] == _NO_DELTA
    folder = lesson.paths.root.parent / "empty"
    folder.mkdir()
    (folder / "state.sqlite3").touch()
    (folder / "state.sqlite3-wal").symlink_to(lesson.paths.database)
    assert health.SubmissionMonitor.snapshot_key(folder) is None
    assert health.SubmissionMonitor.snapshot_key(folder / "missing") is None
