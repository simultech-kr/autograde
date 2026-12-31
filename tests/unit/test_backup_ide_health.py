"""An operator must see IDE changes even when the official submission count has not moved."""
from io import BytesIO
from itertools import count
import json
import os
import re
from types import SimpleNamespace

import pytest

from autograde import backup_health as health, extension_distribution, operations_cli
from autograde import backup_ide_health as live
from autograde.course_admin import CourseAdminService
from autograde.extension_distribution import ExtensionDistribution
from autograde.learning_checkpoints import LearningCheckpointStore
from test_backup_health import _publish, classroom, enabled, lesson, publish  # noqa: F401
from test_extension_distribution import vsix
from test_python_web_submission import COURSE, KEY, RELEASE
from test_restore_learning_checkpoints import damage_empty_owner, ide, rejected_first_upload, save  # noqa: F401
from test_restore_submission_history import attempt, grade


TEACHER = "synthetic-ide-instructor"
STUDENT = "모의학생-비공개"
FILENAME = "private-synthetic-tool.vsix"
UNCHANGED = dict(status="same", receipts=0, results=0, published=0)
SUBMITTED = dict(status="changed", receipts=1, results=1, published=1)


@pytest.fixture
def extensions(lesson):
    return ExtensionDistribution(lesson.state, lesson.paths.root / "ide-extensions")


def check(lesson, coverage, *, checkpoints="same", extensions="same", delta=UNCHANGED, private=()):
    report = lesson.ops.snapshot(force=True)
    backup = report["backup"]
    assert backup["status"] == "verified" and backup["coverage"] == coverage
    assert backup["ide_changes"] == dict(checkpoints=checkpoints, extensions=extensions)
    assert backup["submission_delta"] == delta
    fresh = coverage == "current"
    assert health.recent(backup) is fresh
    assert ("backup_attention" in report["alerts"]) == (not fresh)
    card, = (check for check in report["readiness"]["checks"] if check["id"] == "backup")
    assert card["state"] == ("ok" if fresh else "warning")
    config = SimpleNamespace(values={"data_root": str(lesson.paths.root), "grading_runtime": "pilot-local"})
    preflight = operations_cli.preflight(config)
    assert preflight["checks"]["backup_verified"] is fresh
    assert preflight["backup_submission_delta"] == delta
    assert preflight["backup_ide_changes"] == backup["ide_changes"]
    assert preflight["backup_ide_changes"] == backup["ide_changes"]
    diagnostic = lesson.ops.diagnostics()
    assert diagnostic["backup"]["ide_changes"] == backup["ide_changes"]
    shared = json.dumps([diagnostic, preflight], ensure_ascii=False)
    assert not re.search(r"[a-f0-9]{40,}", shared)
    assert all(value not in shared for value in (
        json.dumps(KEY), STUDENT, TEACHER, FILENAME, COURSE, RELEASE, str(lesson.paths.root),
        "private marker", "main.py", "school.teaching-tool", "snapshot_id", "submission_stamp", "ide_stamp", *private))


def test_reading_an_empty_history_and_saving_identical_files_do_not_raise_alerts(lesson, ide, monkeypatch):
    monkeypatch.setattr(LearningCheckpointStore, "MAX_VERSIONS", 1)
    lesson.backup()
    check(lesson, "current")
    assert ide.service.list_learning_checkpoints(ide.token, RELEASE)["latest"] is None
    check(lesson, "current")
    first, bundle = save(ide, 1)
    check(lesson, "ide_changed", checkpoints="changed", private=(first["checkpoint_id"],))
    lesson.backup()
    check(lesson, "current")
    repeated = ide.service.save_learning_checkpoint(
        ide.token, "synthetic-retry", RELEASE, BytesIO(bundle), len(bundle))
    assert repeated["replayed"] and repeated["checkpoint"] == first
    check(lesson, "current")
    next_item, _ = save(ide, 2)
    assert ide.service.list_learning_checkpoints(ide.token, RELEASE)["checkpoints"] == [next_item]
    check(lesson, "ide_changed", checkpoints="changed", private=(next_item["checkpoint_id"],))
    lesson.backup()
    check(lesson, "current")


@pytest.mark.parametrize("damage", ["symlink", "file", "git_ref", "subfolder", "content"])
def test_rejected_upload_is_empty_only_while_its_archive_directory_is_safe(lesson, ide, tmp_path, damage):
    lesson.backup()
    archives = rejected_first_upload(ide)
    check(lesson, "current")
    assert not lesson.ops._backup_monitor.ide_files
    damage_empty_owner(archives, damage, tmp_path)
    check(lesson, "ide_unknown", checkpoints="unknown", private=(archives.parent.name,))


def test_adding_an_archive_during_an_empty_history_scan_is_not_cached(lesson, ide, monkeypatch):
    archives = rejected_first_upload(ide)
    lesson.backup()
    check(lesson, "current")
    verify = live._empty_owner
    extra = archives / ".unexpected"

    def concurrent_write(owner):
        verify(owner)
        # The owner itself is unchanged. The second inventory must detect
        # the new entry inside its child before declaring the history empty.
        extra.touch()
        os.utime(archives, (1, 1))

    with monkeypatch.context() as race:
        race.setattr(live, "_empty_owner", concurrent_write)
        observed = lesson.check()
    assert extra.exists() and observed["coverage"] == "ide_unknown"
    assert observed["ide_changes"] == dict(checkpoints="unknown", extensions="same")
    assert not lesson.ops._backup_monitor.ide_files
    extra.unlink()
    check(lesson, "current")
    save(ide, 1)
    check(lesson, "ide_changed", checkpoints="changed")


def test_draft_approval_withdrawal_and_reapproval_are_each_visible(lesson, extensions, monkeypatch):
    # Approval rows can be identical before and after a withdrawal. The audit trail still changed.
    monkeypatch.setattr(extension_distribution, "utc_iso", lambda: "2026-01-01T00:00:00.000000Z")
    lesson.backup()
    row = extensions.upload(COURSE, vsix(), FILENAME, TEACHER)
    release = row["release_id"]
    assert not extensions.list_for_student(COURSE)
    check(lesson, "ide_changed", extensions="changed", private=(release,))
    lesson.backup()
    check(lesson, "current")
    extensions.publish(COURSE, release, TEACHER)
    check(lesson, "ide_changed", extensions="changed", private=(release,))
    offered = extensions.list_for_student(COURSE)
    lesson.backup()
    extensions.publish(COURSE, release, TEACHER)  # Already approved, no new audit entry.
    check(lesson, "current")
    extensions.withdraw(COURSE, release, TEACHER)
    check(lesson, "ide_changed", extensions="changed", private=(release,))
    extensions.publish(COURSE, release, TEACHER)
    assert extensions.list_for_student(COURSE) == offered
    check(lesson, "ide_changed", extensions="changed", private=(release,))
    lesson.backup()
    check(lesson, "current")


@pytest.mark.parametrize("unreadable", ["checkpoints", "extensions"])
def test_failed_comparison_keeps_submission_counts_and_does_not_hide_other_changes(
        lesson, ide, extensions, unreadable):
    with lesson.state._write() as db:
        db.execute("""INSERT OR REPLACE INTO admin_student_profiles(student_id,name,updated_at)
            SELECT id,?,updated_at FROM platform_students WHERE student_key=?""", (STUDENT, KEY))
    save(ide, 1)
    row = extensions.upload(COURSE, vsix(), FILENAME, TEACHER)
    lesson.backup()
    check(lesson, "current")
    sid = attempt(lesson.room, "a")
    grade(lesson.state, sid, 3)
    lesson.state.publish_bundle_result(sid)
    private = (sid, row["release_id"], ide.token)
    check(lesson, "current", delta=SUBMITTED, private=private)
    if unreadable == "checkpoints":
        index, = ide.store.root.glob("*/index.json")
        index.write_bytes(b"{")
        check(lesson, "ide_unknown", checkpoints="unknown", delta=SUBMITTED, private=private)
        extensions.publish(COURSE, row["release_id"], TEACHER)
        check(lesson, "ide_changed", checkpoints="unknown", extensions="changed", delta=SUBMITTED, private=private)
    else:
        with lesson.state._write() as db:
            db.execute("ALTER TABLE ide_extension_audit RENAME TO unavailable")
        check(lesson, "ide_unknown", extensions="unknown", delta=SUBMITTED, private=private)
        save(ide, 2)
        check(lesson, "ide_changed", checkpoints="changed", extensions="unknown", delta=SUBMITTED, private=private)


def test_expiry_and_course_erasure_take_priority_over_ide_changes(lesson, ide, extensions, monkeypatch):
    courses = CourseAdminService(lesson.state)
    empty = courses.create_course(code="empty", name="Synthetic closure", year=2026, semester="1")["course_key"]
    courses.set_status(empty, "active")
    lesson.backup()
    save(ide, 1)
    extensions.upload(COURSE, vsix(), FILENAME, TEACHER)
    check(lesson, "ide_changed", checkpoints="changed", extensions="changed")
    with monkeypatch.context() as expired:
        expired.setattr(health, "MAX_AGE", 0)
        check(lesson, "expired", checkpoints="changed", extensions="changed")
    courses.set_status(empty, "archived")
    report = lesson.ops.snapshot(force=True)
    assert report["backup"]["coverage"] == "closure_changed"
    assert "backup_attention" in report["alerts"] and not health.recent(report["backup"])


def test_monitor_skips_unchanged_index_and_never_caches_a_raced_read(lesson, ide, tmp_path, monkeypatch):
    item, _ = save(ide, 1)
    lesson.backup()
    index, = ide.store.root.glob("*/index.json")
    original = index.read_bytes()
    replacement = tmp_path / "replacement"
    replacement.write_bytes(original)
    read = live._read
    reads = []

    def watched(name, *args, **kwargs):
        data = read(name, *args, **kwargs)
        if name == "index.json":
            reads.append(len(data))
            if len(reads) == 2:
                os.replace(replacement, index)
        return data

    monkeypatch.setattr(live, "_read", watched)
    # Each call bypasses the operations page cache but reuses its monitor.
    assert lesson.check()["coverage"] == lesson.check()["coverage"] == "current"
    assert reads == [len(original)]
    cache = lesson.ops._backup_monitor.ide_files.copy()
    assert cache and all(value not in repr(cache) for value in (
        item["checkpoint_id"], index.parent.name, COURSE, RELEASE, str(ide.root), ide.token))
    # Force a cold index read. During that read another writer atomically
    # installs an identical file, so comparing only the bytes would miss it.
    cold = tmp_path / "cold"
    cold.write_bytes(original)
    os.replace(cold, index)
    raced = lesson.check()
    assert raced["coverage"] == "ide_unknown"
    assert raced["ide_changes"] == dict(checkpoints="unknown", extensions="same")
    assert index.read_bytes() == original and not replacement.exists()
    assert lesson.ops._backup_monitor.ide_files == cache
    assert lesson.check()["coverage"] == lesson.check()["coverage"] == "current"
    assert reads == [len(original)] * 3


@pytest.mark.parametrize("unsafe", ["symlink", "hardlink", "fifo", "oversized"])
def test_cached_checkpoint_cannot_mask_an_unsafe_or_oversized_index(lesson, ide, tmp_path, unsafe):
    save(ide, 1)
    lesson.backup()
    check(lesson, "current")
    index, = ide.store.root.glob("*/index.json")
    other = index.rename(tmp_path / "private-older-index")
    if unsafe == "symlink":
        index.symlink_to(other)
    elif unsafe == "hardlink":
        os.link(other, index)
    elif unsafe == "fifo":
        os.mkfifo(index, 0o600)
    else:
        # Otherwise valid JSON, including the same retained version.
        index.write_bytes(other.read_bytes().ljust((1 << 20) + 1, b" "))
    check(lesson, "ide_unknown", checkpoints="unknown", private=(other.name,))
    index.unlink()
    other.rename(index)
    check(lesson, "current")


def test_live_limits_never_pass_off_a_partial_comparison_as_current(lesson, ide, extensions, monkeypatch):
    save(ide, 1)
    extensions.upload(COURSE, vsix(), FILENAME, TEACHER)
    lesson.backup()
    check(lesson, "current")
    index, = ide.store.root.glob("*/index.json")
    total = index.stat().st_size + index.with_name("owner.json").stat().st_size
    with monkeypatch.context() as limited:
        limited.setattr(live, "MAX_OWNERS", 0)
        check(lesson, "ide_unknown", checkpoints="unknown")
    with monkeypatch.context() as limited:
        # The small extension history still fits. Both index and owner count
        # toward the checkpoint budget, even with a warmed digest cache.
        limited.setattr(live, "MAX_BYTES", total - 1)
        check(lesson, "ide_unknown", checkpoints="unknown")
    with monkeypatch.context() as limited:
        limited.setattr(live, "MAX_EVENTS", 1)  # The upload is a release and an audit event.
        check(lesson, "ide_unknown", extensions="unknown")
    with monkeypatch.context() as limited:
        limited.setattr(live, "monotonic", count(step=live.SCAN_SECONDS + 1).__next__)
        check(lesson, "ide_unknown", checkpoints="unknown", extensions="unknown")
    check(lesson, "current")


def test_invalid_or_missing_ide_proof_does_not_borrow_the_other_channels_proof(lesson, ide, extensions):
    item, _ = save(ide, 1)
    release = extensions.upload(COURSE, vsix(), FILENAME, TEACHER)
    lesson.backup()
    path = ide.root / ".operations" / "backup-status.json"
    marker = health.read_marker(ide.root)
    evidence = marker["ide_stamp"]
    with lesson.state._connection() as db:
        credentials = db.execute("""SELECT a.password_hash, s.auth_subject FROM student_accounts a
            JOIN platform_students s ON s.id=a.student_id WHERE a.student_key=?""", (KEY,)).fetchone()
    private = (ide.token, ide.scope["student_identity"], item["checkpoint_id"], release["release_id"], *credentials)
    assert all(value not in json.dumps(evidence) for value in (*private, json.dumps(KEY), FILENAME, COURSE, RELEASE, TEACHER))
    check(lesson, "current", private=private)
    # Two valid-looking records from the same installation are still scoped
    # to distinct histories. Reusing one cannot make the other look verified.
    path.write_text(json.dumps(marker | {"ide_stamp": evidence | {"extensions": evidence["checkpoints"]}}))
    check(lesson, "ide_unknown", extensions="unknown", private=private)
    path.write_text(json.dumps(marker | {"ide_stamp": evidence | {"checkpoints": ["private-marker"]}}))
    check(lesson, "ide_unknown", checkpoints="unknown", private=(*private, "private-marker"))
    del marker["ide_stamp"]
    path.write_text(json.dumps(marker))
    check(lesson, "ide_unknown", checkpoints="unknown", extensions="unknown", private=private)


def test_legacy_standalone_work_is_compared_without_exposing_its_name_or_contents(lesson, ide):
    ide.store.root.mkdir(mode=0o700, exist_ok=True)
    path = ide.store.root / f"{KEY}-synthetic-learner.py"
    path.write_bytes(b"print('private marker A')\n")
    lesson.backup()
    check(lesson, "current", private=(path.name,))
    path.write_bytes(b"print('private marker B')\n")
    check(lesson, "ide_changed", checkpoints="changed", private=(path.name,))
    lesson.backup()
    check(lesson, "current", private=(path.name,))
