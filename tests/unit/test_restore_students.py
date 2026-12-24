"""Restores must not roll back access restrictions or student consent."""
from contextlib import closing
import json
import sqlite3

import pytest

from autograde import operations_cli
from autograde.backup_integrity import SnapshotCheckError, _offline
from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.deployment_backup import create_snapshot
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.restore_students import check_students
from autograde.settings import AppPaths
from autograde.student_privacy import POLICY_VERSION, StudentPrivacy
from autograde.student_registration import StudentRegistration


COURSE = "come2201"
STUDENT = "990001"
NAME = "Synthetic student"
PASSWORD = "private synthetic member password"


def _copy(source, destination):
    with closing(sqlite3.connect(source)) as db, closing(sqlite3.connect(destination)) as copy:
        db.backup(copy)
    return destination


def _check(saved, current):
    with _offline(saved) as staged, _offline(current) as previous:
        check_students(staged, previous)


def _expect(saved, current, code):
    before = saved.read_bytes(), current.read_bytes()
    with pytest.raises(SnapshotCheckError) as exc:
        _check(saved, current)
    assert exc.value.code == code
    for sensitive in (NAME, STUDENT, COURSE, PASSWORD, "password_hash", "changed-secret"):
        assert sensitive not in str(exc.value)
    assert (saved.read_bytes(), current.read_bytes()) == before


@pytest.fixture(scope="module")
def portal(tmp_path_factory):
    source = tmp_path_factory.mktemp("portal") / "state.sqlite3"
    state = PlatformStateStore(source)
    CourseAdminService(state)
    members = StudentRegistration(state)
    account = members.register(STUDENT, PASSWORD, course=COURSE)
    members.upload_eligibility(COURSE, b"student_key\n990001\n")
    token = members.issue_token(COURSE, STUDENT, "activate", actor="teacher", reason="Synthetic verification")
    members.activate_token(account, token["token"])
    EnrollmentAdminService(state, b"x" * 32).update_name(
        COURSE, STUDENT, name=NAME, expected_name="", reason="Synthetic student")
    credential = state.get_student_password_credential(student_key=STUDENT, course_key=COURSE)
    StudentPrivacy(state).record(credential, decision="granted", policy_version=POLICY_VERSION, revision=0)
    return _copy(source, source.with_name("saved.sqlite3"))


@pytest.mark.parametrize("change", [
    "UPDATE platform_students SET active=0",
    "UPDATE platform_students SET auth_subject='other'",
    "UPDATE platform_students SET student_key='990002'",
    "UPDATE platform_students SET github_user_id=github_user_id+1",
    "DELETE FROM admin_student_profiles",
    "UPDATE admin_student_profiles SET name='New name'",
    "UPDATE platform_enrollments SET active=0",
    "UPDATE platform_enrollments SET course_key='come3105'",
    "DELETE FROM platform_student_passwords",
    "UPDATE platform_student_passwords SET password_hash='changed-secret'",
    "UPDATE platform_student_passwords SET locked_until='2999-01-01T00:00:00Z'",
    "UPDATE student_accounts SET active=0",
    "UPDATE student_accounts SET verified=0",
    "UPDATE student_accounts SET student_id=NULL",
    "UPDATE student_accounts SET password_hash='changed-secret'",
    "UPDATE student_course_registrations SET status='pending'",
    "DELETE FROM student_course_registrations",
    "DELETE FROM student_course_eligibility",
    "UPDATE student_course_eligibility SET course_key='come3105'",
])
def test_old_account_or_course_access_must_not_return(portal, tmp_path, change):
    current = _copy(portal, tmp_path / "previous.sqlite3")
    with closing(sqlite3.connect(current)) as db, db:
        assert db.execute(change).rowcount == 1
    _expect(portal, current, "student_authority_mismatch")


@pytest.mark.parametrize("change", [
    "UPDATE student_privacy_consents SET decision='declined',revision=2",
    "UPDATE student_privacy_consents SET policy_version='superseded'",
    "UPDATE student_privacy_consents SET revision=3",
    "DELETE FROM student_privacy_consents",
    "DROP TABLE student_privacy_consents",
])
def test_consent_revocation_or_lost_proof_is_never_replaced_by_an_old_grant(portal, tmp_path, change):
    current = _copy(portal, tmp_path / "previous.sqlite3")
    with closing(sqlite3.connect(current)) as db, db:
        db.execute(change)
    _expect(portal, current, "consent_history_mismatch")


def test_new_students_and_login_activity_alone_allow_recovery(portal, tmp_path):
    current = _copy(portal, tmp_path / "previous.sqlite3")
    state = PlatformStateStore(current)
    EnrollmentAdminService(state, b"x" * 32).add_student(
        COURSE, student_key="990002", name="New student", password="724913")
    with state._write() as db:
        db.execute("UPDATE platform_student_passwords SET failed_attempts=2,updated_at='later',"
                   "locked_until='2001-01-01T00:00:00Z'")
        db.execute("UPDATE platform_students SET updated_at='later'")
        db.execute("INSERT INTO student_course_eligibility VALUES('come3105','990001','later')")
    _check(portal, current)


def test_pending_signup_becomes_verified_and_enrolled_without_revocation(portal, tmp_path):
    prior = _copy(portal, tmp_path / "prior.sqlite3")
    with closing(sqlite3.connect(prior)) as db, db:
        db.execute("UPDATE student_accounts SET student_id=NULL,verified=0")
        db.execute("UPDATE student_course_registrations SET status='pending'")
        db.execute("DELETE FROM student_course_eligibility")
        db.execute("DELETE FROM student_privacy_consents")
    _check(prior, portal)


def test_unbound_signup_cannot_reopen_login_for_a_later_suspended_student(tmp_path):
    current = tmp_path / "current.sqlite3"
    state = PlatformStateStore(current)
    CourseAdminService(state)
    registration = StudentRegistration(state)
    registration.register(STUDENT, PASSWORD, course=COURSE)
    prior = _copy(current, tmp_path / "pending.sqlite3")
    with state._write() as db:
        db.execute("UPDATE student_accounts SET verified=1")
    assert registration.upload_eligibility(COURSE, b"student_key\n990001\n")["matched"] == 1
    _check(prior, current)
    state.set_student_active(state.get_student_by_key(STUDENT).id, False)
    _expect(prior, current, "student_authority_mismatch")


def test_completed_archive_and_an_unrelated_student_allow_recovery(portal, tmp_path):
    archived = _copy(portal, tmp_path / "archived.sqlite3")
    state = PlatformStateStore(archived)
    courses = CourseAdminService(state)
    courses.set_status(COURSE, "archived")
    assert courses.archive_status(COURSE)["cleanup_status"] == "complete"
    saved = _copy(archived, tmp_path / "snapshot.sqlite3")
    EnrollmentAdminService(state, b"x" * 32).add_student("come3105", student_key="990004", password="734519")
    _check(saved, archived)


def test_cli_without_portal_tables_still_detects_individual_identity_erasure(tmp_path):
    current = tmp_path / "current.sqlite3"
    state = PlatformStateStore(current)
    state.upsert_local_student(student_key=STUDENT, auth_subject="local:" + STUDENT)
    saved = _copy(current, tmp_path / "snapshot.sqlite3")
    _check(saved, current)
    with state._write() as db:
        db.execute("DELETE FROM platform_students")
    _expect(saved, current, "student_authority_mismatch")


def test_legacy_members_are_verified_by_migration_and_cannot_override_new_restrictions(portal, tmp_path):
    saved = _copy(portal, tmp_path / "prior.sqlite3")
    with closing(sqlite3.connect(saved)) as db, db:
        db.execute("ALTER TABLE student_accounts DROP COLUMN verified")
    _check(saved, portal)
    current = _copy(portal, tmp_path / "current.sqlite3")
    with closing(sqlite3.connect(current)) as db, db:
        db.execute("UPDATE student_accounts SET verified=0")
    _expect(saved, current, "student_authority_mismatch")


def test_incomplete_reference_does_not_disclose_query_details(portal, tmp_path):
    current = _copy(portal, tmp_path / "current.sqlite3")
    with closing(sqlite3.connect(current)) as db, db:
        db.execute("ALTER TABLE student_accounts RENAME COLUMN password_hash TO private_verifier")
    _expect(portal, current, "reference_incomplete")


@pytest.mark.parametrize("change", ["suspend", "withdraw", "new-password", "opt-out"])
def test_cli_requires_a_post_change_snapshot_to_restore_student_access(portal, tmp_path, capsys, change):
    paths = AppPaths(tmp_path.resolve() / "data").ensure()
    secret = create_or_load_auth_secret(paths.platform_auth_secret)
    backups = tmp_path / "backups"
    backups.mkdir(mode=0o700)
    state = PlatformStateStore(_copy(portal, paths.database))
    stale = create_snapshot(paths, backups)
    credential = state.get_student_password_credential(student_key=STUDENT, course_key=COURSE)
    expected = "student_authority_mismatch"
    if change == "suspend":
        state.set_student_active(credential.student_id, False)
    elif change == "withdraw":
        EnrollmentAdminService(state, secret).set_active(COURSE, STUDENT, False)
    elif change == "new-password":
        members = StudentRegistration(state)
        members.change_password(members.account(STUDENT), PASSWORD, "changed-secret for new credentials")
    else:
        StudentPrivacy(state).record(credential, decision="declined", policy_version=POLICY_VERSION, revision=1)
        expected = "consent_history_mismatch"
    current = create_snapshot(paths, backups)
    reference = tmp_path / "preserved"
    paths.root.rename(reference)
    before = (reference / paths.database.name).read_bytes()
    for command in ("rehearse-restore", "restore"):
        args = [command, stale["archive"], "--sha256", stale["sha256"], "--compare-data-root", str(reference)]
        if command == "restore":
            args.extend(["--target", str(paths.root)])
        assert operations_cli.main(args) == 1
        output = capsys.readouterr().out
        assert json.loads(output)["error"] == expected
        assert all(value not in output for value in (STUDENT, COURSE, NAME, PASSWORD, "changed-secret", str(reference)))
        assert not paths.root.exists()
    assert operations_cli.main(["restore", current["archive"], "--sha256", current["sha256"],
                                "--compare-data-root", str(reference), "--target", str(paths.root)]) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["restored"] and result["checks"]["closure_history_compared"]
    assert (reference / paths.database.name).read_bytes() == before
    _check(paths.database, reference / paths.database.name)
