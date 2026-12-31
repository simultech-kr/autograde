"""Synthetic, stopped trees only. No installed service or student data."""
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from scripts.portal_installer.transfer_content import audit


STATE = """
CREATE TABLE admin_courses(course_key TEXT PRIMARY KEY, name TEXT);
INSERT INTO admin_courses VALUES ('a','기초'),('b','심화');
CREATE TABLE platform_students(id INTEGER PRIMARY KEY, student_key TEXT);
INSERT INTO platform_students VALUES (3,'synthetic-private');
CREATE TABLE platform_enrollments(id INTEGER PRIMARY KEY, student_id INTEGER, course_key TEXT);
INSERT INTO platform_enrollments VALUES (1,3,'b');
CREATE TABLE bundle_assignment_releases(assignment_id TEXT PRIMARY KEY, ready INTEGER);
INSERT INTO bundle_assignment_releases VALUES ('a',1);
CREATE TABLE instructor_assignment_uploads(draft TEXT, role TEXT, archive BLOB, PRIMARY KEY(draft,role));
INSERT INTO instructor_assignment_uploads VALUES ('x','solution',x'feff'),('x','starter',x'ff');
CREATE TABLE bundle_submission_results(id TEXT PRIMARY KEY, score REAL);
INSERT INTO bundle_submission_results VALUES ('result',60.0);
CREATE TABLE platform_sessions(revoked_at TEXT);
CREATE TABLE platform_token_families(revoked_at TEXT);
CREATE TABLE platform_refresh_tokens(state TEXT);
CREATE TABLE device_authorizations(state TEXT);
CREATE TABLE platform_student_activations(state TEXT);
CREATE TABLE platform_assignment_grants(state TEXT);
CREATE TABLE student_membership_tokens(used_at TEXT);
"""
IDENTITY = """
CREATE TABLE instructor_browser_sessions(digest TEXT);
CREATE TABLE instructor_mfa(pending TEXT, pending_expires REAL, last_counter INTEGER);
INSERT INTO instructor_mfa VALUES(NULL,NULL,3);
"""
ACCESS = (
    "INSERT INTO platform_sessions VALUES(NULL)",
    "INSERT INTO platform_token_families VALUES(NULL)",
    "INSERT INTO platform_refresh_tokens VALUES('active')",
    "INSERT INTO device_authorizations VALUES('pending')",
    "INSERT INTO device_authorizations VALUES('approved')",
    "INSERT INTO platform_student_activations VALUES('issued')",
    "INSERT INTO platform_assignment_grants VALUES('issued')",
    "INSERT INTO student_membership_tokens VALUES(NULL)",
)
INSTRUCTOR = (
    "INSERT INTO instructor_browser_sessions VALUES('synthetic-private')",
    "UPDATE instructor_mfa SET pending='synthetic-private'",
    "UPDATE instructor_mfa SET pending_expires=1",
)


def write(root, sql, instructor=False):
    name = "instructor-identities.sqlite3" if instructor else "state.sqlite3"
    with closing(sqlite3.connect(root / name)) as db:
        db.executescript(sql)


def inventory(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


@unittest.skipUnless(os.name == "posix", "Ubuntu transfer check")
class TransferContentTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "가상 수업 #1?"
        self.root.mkdir()
        write(self.root, STATE)
        write(self.root, IDENTITY, True)
        (self.root / "제출").mkdir()
        (self.root / "제출/starter.zip").write_bytes(b"synthetic")

    def rejected(self, root):
        with self.assertRaises(ValueError) as error:
            audit(root, True)
        self.assertEqual(str(error.exception), "transfer_content")

    def test_portability_and_read_only(self):
        source = self.root
        (source / ".operations").mkdir()
        (source / ".operations/backup-status.json").write_text("verified")
        (source / "student_roster.csv").write_text("synthetic-private")
        (source / (".autograde-platform-service-" + "a" * 32 + ".lock")).touch()
        write(source, ";".join(ACCESS))
        write(source, ";".join(INSTRUCTOR), True)
        preserved = inventory(source)
        digest = audit(source, False)
        self.assertRegex(digest, r"^[a-f0-9]{64}$")
        copy = shutil.copytree(source, source.parent / "사본")
        self.assertEqual(audit(copy, False), digest)
        self.assertEqual(inventory(source), preserved)
        # Recreate logical rows in a different order and SQLite layout. Session
        # revocation changes database bytes but must not change the result.
        target = self.root.parent / "restored"
        target.mkdir()
        write(target, STATE + """
            DELETE FROM admin_courses;
            INSERT INTO admin_courses VALUES ('b','심화'),('a','기초');
            INSERT INTO platform_sessions VALUES('now');
            INSERT INTO platform_refresh_tokens VALUES('revoked');
            INSERT INTO device_authorizations VALUES('denied');
            INSERT INTO student_membership_tokens VALUES('now');
            VACUUM;
        """)
        write(target, IDENTITY + "UPDATE instructor_mfa SET last_counter=9", True)
        shutil.copytree(source / "제출", target / "제출")
        (target / ".operations").mkdir()
        (target / ".operations/backup-status.json").write_text("restored")
        (target / "state.sqlite3-shm").write_bytes(b"ignored")
        original = inventory(target)
        self.assertEqual(audit(target, True), digest)
        self.assertEqual(inventory(target), original)

    def test_each_remaining_grant_is_rejected_even_if_already_expired(self):
        baseline = audit(self.root, False)
        for instructor, inserts in ((False, ACCESS), (True, INSTRUCTOR)):
            for n, sql in enumerate(inserts):
                with self.subTest(sql=sql):
                    copy = shutil.copytree(self.root, self.root.parent / f"test-{instructor}-{n}")
                    write(copy, sql, instructor)
                    self.assertEqual(audit(copy, False), baseline)
                    self.rejected(copy)

    def test_logical_changes_in_both_directions(self):
        original = audit(self.root, False)
        for n, sql in enumerate((
            "UPDATE admin_courses SET name='other'",
            "UPDATE platform_students SET student_key='replacement'",
            "INSERT INTO platform_enrollments VALUES(2,3,'a')",
            "DELETE FROM bundle_assignment_releases",
            "UPDATE instructor_assignment_uploads SET archive=x'00'",
            "UPDATE bundle_submission_results SET score=100",
        )):
            with self.subTest(sql=sql):
                target = shutil.copytree(self.root, self.root.parent / f"target-{n}")
                write(target, sql)
                self.assertNotEqual(audit(target, True), original)

    def test_similar_student_file_names_are_never_exempt(self):
        baseline = audit(self.root, False)
        for name in ("student_roster.csv", "handout-wal", "not-a-db.sqlite3", "backup-status.json",
                     ".autograde-platform-service-" + "a" * 32 + ".lock"):
            with self.subTest(name=name):
                path = self.root / "제출" / name
                path.touch()
                self.assertNotEqual(audit(self.root, True), baseline)
                path.unlink()
        starter = self.root / "제출/starter.zip"
        starter.write_bytes(b"synthetiC")
        self.assertNotEqual(audit(self.root, True), baseline)
        starter.write_bytes(b"synthetic")
        starter.rename(starter.with_suffix(".copy"))
        self.assertNotEqual(audit(self.root, True), baseline)

    def test_unsafe_or_invalid_inputs_do_not_expose_context(self):
        for suffix in ("-wal", "-journal"):
            path = self.root / ("state.sqlite3" + suffix)
            path.write_bytes(b"synthetic-private")
            self.rejected(self.root)
            path.unlink()
        private = self.root / "synthetic-private"
        private.symlink_to(self.root / "state.sqlite3")
        self.rejected(self.root)
        private.unlink()
        write(self.root, "DROP TABLE platform_sessions")
        self.rejected(self.root)
        (self.root / "state.sqlite3").write_bytes(b"synthetic-private")
        self.rejected(self.root)

    def test_optional_browser_tables_are_checked_together(self):
        write(self.root, "DROP TABLE instructor_mfa", True)
        self.rejected(self.root)
        write(self.root, "DROP TABLE instructor_browser_sessions; CREATE TABLE instructors(id TEXT)", True)
        self.assertEqual(audit(self.root, False), audit(self.root, True))
