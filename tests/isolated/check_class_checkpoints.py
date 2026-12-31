"""Rehearse and restore 40 synthetic IDE workspaces without a running service."""
import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService
from autograde.deployment_backup import create_snapshot, rehearse_restore, restore_snapshot
from autograde.learning_checkpoints import LearningCheckpointStore
from autograde.operations import OperationsService
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_bundle import BundleStore
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from scripts.maintenance.qa_run import attempt


def exercise(root, result):
    paths = AppPaths(root / "sandbox").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    courses = CourseAdminService(PlatformStateStore(paths.database))
    course = courses.create_course(code="qa101", name="QA", year=2027, semester="1")["course_key"]
    courses.set_status(course, "active")
    backups = root / "backups"
    backups.mkdir()
    uploads = BundleStore(root / "client")
    storage = paths.database.with_name(paths.database.name + ".learning-checkpoints")
    work = LearningCheckpointStore(storage, BundleStore(paths.bundles))
    source = root / "editor"
    source.mkdir()
    scopes = [dict(course_key=course, assignment_id="fixture", student_identity=sha256(f"qa-{i}".encode()).hexdigest())
              for i in range(40)]
    start = datetime.now(timezone.utc)
    expected, timings = {}, {}

    def timed(name, method, *args, **kwargs):
        begin = monotonic()
        value = method(*args, **kwargs)
        timings[name] = round(monotonic() - begin, 3)
        return value

    def save(student, number):
        (source / "main.py").write_text(f"print({student}, {number})\n")
        archive = uploads.create_from_directory(source, kind="submission").path.read_bytes()
        saved = work.save(**scopes[student], idempotency_key=f"attempt-{student}-{number}",
                          source=BytesIO(archive), content_length=len(archive),
                          clock=lambda: start + timedelta(minutes=number), authorize=lambda: None)
        assert not saved["replayed"]
        expected.setdefault(student, []).insert(0, (saved["checkpoint"], sha256(archive).digest()))

    for student in range(40):
        save(student, 1)
    first = timed("first_backup", create_snapshot, paths, backups)
    operations = OperationsService(paths, read_only_seats=True)

    def observe():
        return operations.snapshot(force=True)["backup"]

    for key in ("cold", "cached"):
        status = timed("watch_" + key, observe)
        assert status["coverage"] == "current"
        assert status["ide_changes"] == {"checkpoints": "same", "extensions": "same"}
    # One student changes a file of the same length after the class backup.
    save(39, 2)
    changed = timed("watch_after_save", observe)
    assert changed["coverage"] == "ide_changed" and changed["submission_delta"]["receipts"] == 0
    assert changed["ide_changes"] == {"checkpoints": "changed", "extensions": "same"}
    final = timed("latest_backup", create_snapshot, paths, backups)
    assert timed("watch_after_backup", observe)["coverage"] == "current"
    reference = paths.root.rename(root / "preserved")
    try:
        restore_snapshot(first["archive"], paths.root, sha256=first["sha256"], compare_data_root=reference)
    except SnapshotCheckError as exc:
        assert exc.code == "checkpoint_history_mismatch"
    else:
        raise AssertionError("stale restore accepted")
    assert not paths.root.exists()
    options = dict(sha256=final["sha256"], compare_data_root=reference)
    trial = timed("rehearse", rehearse_restore, final["archive"], **options)
    assert not paths.root.exists() and trial["offline_checks_passed"]
    restored = timed("restore", restore_snapshot, final["archive"], paths.root, **options)
    assert restored["restored"]
    for answer in (trial, restored):
        checks = answer["checks"]
        assert checks["checkpoint_history_compared"] and checks["learning_checkpoints"] == 41
        assert checks["submission_receipts"] == 0
    reopened = LearningCheckpointStore(storage, BundleStore(paths.bundles))
    downloaded = 0
    for student, scope in enumerate(scopes):
        history = reopened.history(**scope)
        assert history["checkpoints"] == [item for item, _ in expected[student]]
        for item, pin in expected[student]:
            path, meta = reopened.download(**scope, checkpoint_id=item["checkpoint_id"])
            assert meta == item and sha256(path.read_bytes()).digest() == pin
            downloaded += 1
    assert downloaded == 41
    result.update(passed=True, production_approved=False, synthetic=True, identity_scopes=len(scopes),
                  sequential=True, official_submissions=0, stale_restore_blocked=True, ide_warning_cleared=True,
                  versions_downloaded_and_matched=downloaded, wall_seconds=timings,
                  temporary_file_bytes=sum(p.stat().st_size for p in root.rglob("*")
                                           if not p.is_symlink() and p.is_file()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not __debug__ or os.geteuid() == 0:
        parser.error("Run with assertions enabled as an unprivileged user.")
    os.umask(0o077)
    with attempt(args.output.absolute(), ROOT.parent / "output") as (scratch, result):
        exercise(scratch, result)
