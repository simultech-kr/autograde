"""One private, replaceable Python working copy per enrollment and release.

The caller authorizes each operation and supplies its transaction. A practice
save never creates a receipt, version history, download event or file artifact.
"""
from __future__ import annotations

import hashlib
import json
import secrets

from .platform_state import PlatformConflict, utc_iso


def initialize(db):
    # Keep a rowid and explicit course_key for both course privacy erasure
    # and permanent deletion. A draft must not outlive its enrollment.
    db.execute("""CREATE TABLE IF NOT EXISTS python_practice_drafts (
        course_key TEXT NOT NULL,
        student_id INTEGER NOT NULL,
        assignment_id TEXT NOT NULL REFERENCES bundle_assignment_releases(assignment_id),
        revision TEXT NOT NULL CHECK(length(revision)=64 AND revision NOT GLOB '*[^a-f0-9]*'),
        version TEXT NOT NULL CHECK(length(version)=32 AND version NOT GLOB '*[^a-f0-9]*'),
        saved_at TEXT NOT NULL CHECK(length(saved_at)=27),
        source BLOB NOT NULL CHECK(typeof(source)='blob' AND length(source) BETWEEN 1 AND 32768),
        checksum BLOB NOT NULL CHECK(typeof(checksum)='blob' AND length(checksum)=32),
        PRIMARY KEY(course_key,student_id,assignment_id),
        FOREIGN KEY(student_id,course_key) REFERENCES platform_enrollments(student_id,course_key)
    )""")
    # Merely archiving an assignment preserves the copy. Explicit deletion
    # discards private scratch work, including on the bulk-delete path.
    db.execute("""CREATE TRIGGER IF NOT EXISTS erase_deleted_python_practice
        AFTER INSERT ON instructor_assignment_deletions
        BEGIN
          DELETE FROM python_practice_drafts
          WHERE course_key=NEW.course_key AND assignment_id=NEW.assignment_id;
        END""")


def metadata(db, course, student_id, revisions):
    """Project only the current student's visible versions, never their code."""
    if not revisions:
        return {}
    rows = db.execute("""SELECT assignment_id,revision,version,saved_at FROM python_practice_drafts
                         WHERE course_key=? AND student_id=?""", (course, student_id))
    return {row['assignment_id']: dict(version=row['version'], saved_at=row['saved_at'])
            for row in rows if revisions.get(row['assignment_id']) == row['revision']}


def _checksum(scope, source):
    # Include identity and version so a misplaced payload is rejected even
    # if its contents and checksum were copied together.
    return hashlib.sha256(json.dumps(scope, separators=(',', ':')).encode() + b'\0' + source).digest()


def _changed():
    return PlatformConflict('실습 임시본이 변경되었거나 삭제되었습니다. 최신 상태를 확인하세요.')


def save(db, course, student_id, assignment, revision, version, source):
    from .python_web_submission import _validate_answer
    if not isinstance(source, bytes):
        raise ValueError('Python 코드 형식을 확인하세요.')
    _validate_answer(source)
    token, now = secrets.token_hex(16), utc_iso()
    scope = course, student_id, assignment, revision, token, now
    payload = source, _checksum(scope, source)
    if version == 'none':
        # A new, explicitly authorized release supersedes an inaccessible
        # copy. Within a revision, two simultaneous first saves cannot race.
        result = db.execute("""INSERT INTO python_practice_drafts
            (course_key,student_id,assignment_id,revision,version,saved_at,source,checksum)
            SELECT ?,?,?,?,?,?,?,? FROM bundle_assignment_releases
            WHERE course_key=? AND assignment_id=?
            ON CONFLICT(course_key,student_id,assignment_id) DO UPDATE SET
                revision=excluded.revision,version=excluded.version,saved_at=excluded.saved_at,
                source=excluded.source,checksum=excluded.checksum
            WHERE python_practice_drafts.revision<>excluded.revision""",
            (*scope, *payload, course, assignment))
    else:
        # Never re-create a deleted copy from a stale editor tab.
        result = db.execute("""UPDATE python_practice_drafts SET version=?,saved_at=?,source=?,checksum=?
            WHERE course_key=? AND student_id=? AND assignment_id=? AND revision=? AND version=?""",
            (token, now, *payload, course, student_id, assignment, revision, version))
    if result.rowcount != 1:
        raise _changed()
    return dict(version=token, saved_at=now)


def restore(db, course, student_id, assignment, revision, version):
    scope = course, student_id, assignment, revision, version
    row = db.execute("""SELECT saved_at,source,checksum FROM python_practice_drafts
        WHERE course_key=? AND student_id=? AND assignment_id=? AND revision=? AND version=?""",
        scope).fetchone()
    if row is None:
        raise _changed()
    source = row['source']
    if _checksum((*scope, row['saved_at']), source) != row['checksum']:
        raise PlatformConflict('저장된 실습 임시본을 확인하지 못했습니다.')
    return dict(version=version, saved_at=row['saved_at']), source


def delete(db, course, student_id, assignment, revision, version):
    result = db.execute("""DELETE FROM python_practice_drafts
        WHERE course_key=? AND student_id=? AND assignment_id=? AND revision=? AND version=?""",
        (course, student_id, assignment, revision, version))
    if result.rowcount != 1:
        raise _changed()
