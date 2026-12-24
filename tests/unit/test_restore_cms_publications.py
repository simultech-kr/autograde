"""Offline recovery must not re-open teaching material that has been withdrawn."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3

import pytest

from autograde.backup_integrity import _offline, SnapshotCheckError
from autograde.content_store import ContentService
from autograde.course_admin import CourseAdminService
from autograde.deployment_backup import create_snapshot, rehearse_restore, restore_snapshot
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.restore_students import check_students
from autograde.settings import AppPaths
from test_bundle_platform_state import BundleFixture
from test_platform_state import PlatformFixture


COURSE = "come2201"
NOW = datetime(2030, 11, 1, 4, tzinfo=timezone.utc)
TITLE = "비공개 수업 자료"
SUBJECT = "f" * 64


@pytest.fixture
def cms(tmp_path):
    paths = AppPaths(tmp_path.resolve() / "data").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    state = PlatformStateStore(paths.database)
    CourseAdminService(state)
    service = ContentService(state, paths.root / "content", clock=lambda: NOW)
    students = []
    for key in ("990001", "990002"):
        student = state.upsert_local_student(student_key=key, auth_subject="local:" + key)
        state.upsert_enrollment(student_id=student.id, course_key=COURSE)
        students.append(student.id)
    group = service.create(COURSE, title=TITLE, opens_at=NOW, actor="teacher")
    cid = group["collection_id"]
    draft = service.upload(COURSE, cid, revision=group["revision"], actor="teacher",
                           path="exercise.py", data=b"print(5)\n")
    service.publish(COURSE, cid, revision=draft["revision"], actor="teacher", idempotency_key="initial_publication")
    return paths, state, service, students, cid


@pytest.mark.parametrize("change", ["withdraw", "audience", "replace", "shorten"])
def test_older_backup_cannot_restore_previous_git_publication(cms, tmp_path, change):
    paths, _, service, students, cid = cms
    backups = tmp_path.resolve() / "backups"
    backups.mkdir(mode=0o700)
    released = service.get(COURSE, cid)
    assert service.list_for_student(COURSE, students[1], subject_scope=SUBJECT)
    stale = create_snapshot(paths, backups)
    options = dict(revision=released["revision"], actor="teacher")
    if change == "withdraw":
        service.withdraw(COURSE, cid, **options)
    else:
        if change == "replace":
            draft = service.upload(COURSE, cid, path="exercise.py", data=b"print(6)\n", **options)
        else:
            draft = service.update(COURSE, cid, title=TITLE, instructions="", opens_at=NOW,
                closes_at=NOW + timedelta(hours=1) if change == "shorten" else None,
                student_ids=[students[0]] if change == "audience" else None, **options)
        service.publish(COURSE, cid, revision=draft["revision"], actor="teacher", idempotency_key="second_publication")
    fresh = create_snapshot(paths, backups)
    reference = paths.root.with_name("latest")
    paths.root.rename(reference)
    previous = reference / paths.database.name
    before = previous.read_bytes()
    for action, args in ((rehearse_restore, ()), (restore_snapshot, (paths.root,))):
        with pytest.raises(SnapshotCheckError) as error:
            action(stale["archive"], *args, sha256=stale["sha256"], compare_data_root=reference)
        assert error.value.code == "student_publication_mismatch"
        assert all(value not in str(error.value) for value in (COURSE, TITLE, cid, "exercise.py", "990001"))
        assert not paths.root.exists()
    result = restore_snapshot(fresh["archive"], paths.root, sha256=fresh["sha256"], compare_data_root=reference)
    assert result["restored"] and previous.read_bytes() == before
    restored = ContentService(PlatformStateStore(paths.database), paths.root / "content", clock=lambda: NOW)
    current = restored.list_for_student(COURSE, students[1], subject_scope=SUBJECT)
    if change in {"withdraw", "audience"}:
        assert current == []
    else:
        assert current[0]["release_id"] != released["current_release_id"]
    assert bool(restored.list_for_student(COURSE, students[0], subject_scope=SUBJECT)) == (change != "withdraw")


def _save(path):
    destination = path.with_name("staged.sqlite3")
    with closing(sqlite3.connect(path)) as current, closing(sqlite3.connect(destination)) as saved:
        current.backup(saved)
    return destination


def _compare(snapshot, current, expected=None):
    with _offline(snapshot) as staged, _offline(current) as latest:
        if expected is None:
            check_students(staged, latest)
            return
        with pytest.raises(SnapshotCheckError) as error:
            check_students(staged, latest)
        assert error.value.code == expected
        assert all(v not in str(error.value) for v in (COURSE, TITLE, "exercise.py", "990001", "content_releases"))


def test_unpublished_changes_do_not_implicitly_replace_the_approved_release(cms):
    paths, _, service, students, cid = cms
    staged = _save(paths.database)
    live = service.get(COURSE, cid)
    draft = service.update(COURSE, cid, title="Private draft", instructions="Further edits", opens_at=NOW,
                           closes_at=None, student_ids=[students[0]], revision=live["revision"], actor="teacher")
    service.upload(COURSE, cid, path="exercise.py", data=b"print(99)\n", revision=draft["revision"], actor="teacher")
    visible, = service.list_for_student(COURSE, students[1], subject_scope=SUBJECT)
    assert visible["release_id"] == live["current_release_id"]
    _compare(staged, paths.database)


@pytest.mark.parametrize("change", [
    "UPDATE content_releases SET student_ids_json='[1]'",
    "UPDATE content_releases SET closes_at='2030-11-01T04:20:00Z'",
    "UPDATE content_releases SET opens_at='2030-12-20T04:00:00Z'",
    "UPDATE content_releases SET policy_revision=policy_revision+1",
    "UPDATE content_releases SET tree_sha256=printf('%064d', 0)",
    "UPDATE content_releases SET title='Corrected'",
    "UPDATE content_release_files SET size_bytes=size_bytes+1",
    "UPDATE content_release_files SET path='renamed.py'",
    "DELETE FROM content_release_files",
])
def test_id_alone_cannot_prove_the_live_audience_policy_or_files(cms, change):
    paths, state, *_ = cms
    staged = _save(paths.database)
    # A damaged reference can have the same release pointer but different data.
    with state._write() as db:
        db.execute("DROP TRIGGER content_release_no_update")
        db.execute("DROP TRIGGER content_release_file_no_update")
        db.execute("DROP TRIGGER content_release_file_no_delete")
        db.execute(change)
    _compare(staged, paths.database, "student_publication_mismatch")


def test_incomplete_reference_is_not_treated_as_a_legacy_backup(cms):
    paths, state, *_ = cms
    staged = _save(paths.database)
    with state._write() as db:
        db.execute("ALTER TABLE content_releases RENAME COLUMN student_ids_json TO unknown_field")
    _compare(staged, paths.database, "reference_incomplete")


def test_course_cannot_reappear_active_in_the_restored_server(cms):
    paths, state, *_ = cms
    staged = _save(paths.database)
    with state._write() as db:
        db.execute("UPDATE admin_courses SET status='preparation' WHERE course_key=?", (COURSE,))
    _compare(staged, paths.database, "student_authority_mismatch")


def test_pre_content_backup_with_no_publications_remains_usable(tmp_path):
    historical = tmp_path.resolve() / "before.sqlite3"
    with closing(sqlite3.connect(historical)) as db, db:
        db.execute("CREATE TABLE admin_courses (course_key TEXT PRIMARY KEY, status TEXT)")
        db.execute("INSERT INTO admin_courses VALUES (?, 'active')", (COURSE,))
    latest = tmp_path.resolve() / "now.sqlite3"
    CourseAdminService(PlatformStateStore(latest))
    _compare(historical, latest)


@pytest.mark.parametrize("bundle", [True, False])
@pytest.mark.parametrize("availability", [dict(active=False), dict(ready=False)])
def test_restore_does_not_republish_an_archived_assignment(tmp_path, bundle, availability):
    state = PlatformStateStore(tmp_path.resolve() / "state.sqlite3")
    assignment = (BundleFixture if bundle else PlatformFixture)(state).assignment()
    snapshot = _save(state.database)
    update = state.set_bundle_assignment_availability if bundle else state.set_assignment_availability
    update(assignment.assignment_id, course_key=assignment.course_key, **availability)
    _compare(snapshot, state.database, "student_publication_mismatch")
    _compare(state.database, snapshot)  # A less permissive snapshot is safe.


@pytest.mark.parametrize("ready", [True, False])
def test_earlier_grade_publication_deadline_cannot_be_restored_even_if_offline(tmp_path, ready):
    state = PlatformStateStore(tmp_path.resolve() / "state.sqlite3")
    assignment = BundleFixture(state).assignment(ready=ready, result_policy="after_deadline")
    snapshot = _save(state.database)
    state.extend_bundle_deadline(assignment.assignment_id, course_key=assignment.course_key, due_at=NOW,
                                 reason="Exam postponed", actor="teacher", at=NOW - timedelta(days=1))
    _compare(snapshot, state.database, "student_publication_mismatch")
