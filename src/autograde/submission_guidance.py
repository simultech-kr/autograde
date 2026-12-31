"""Private teacher guidance on an exact, already released, student-visible receipt.

The instructor route establishes the course grant. Each mutation resolves the
receipt and publication again under the SQLite writer lock. A withdrawal leaves
only an empty revision so a stale browser cannot recreate the removed message.
"""
from __future__ import annotations

from .platform_state import PlatformConflict, PlatformNotFound, utc_iso
from .student_portal_data import _receipt_query, validate_credential


def _target(db, course, sid, now, *, owner=None):
    target = db.execute('''SELECT c.student_id,c.assignment_id,p.student_key
        FROM bundle_submission_receipts c
        JOIN admin_courses a ON a.course_key=c.course_key AND a.status='active'
        JOIN platform_students p ON p.id=c.student_id AND p.active=1
        JOIN platform_enrollments e ON e.student_id=c.student_id AND e.course_key=c.course_key AND e.active=1
        WHERE c.course_key=? AND c.submission_id=?''', (course, sid)).fetchone()
    if not target or (owner is not None and target['student_id'] != owner):
        return None
    student, assignment = target['student_id'], target['assignment_id']
    base, params, _ = _receipt_query(db, student, course, now, assignment)
    row = db.execute(base + '''
        SELECT o.title,o.version,o.received_at,n.message,n.actor,n.revision,n.updated_at,n.acknowledged_at,
          (SELECT r.submission_id FROM bundle_submission_requests r
           WHERE r.student_id=? AND r.assignment_id=? ORDER BY r.received_at DESC,r.rowid DESC LIMIT 1
          )=o.submission_id AS can_write
        FROM owned o LEFT JOIN submission_guidance n ON n.submission_id=o.submission_id
          AND n.course_key=? AND n.assignment_id=o.assignment_id AND n.student_id=?
        WHERE o.submission_id=? AND o.feedback_policy='details_allowed' AND o.score IS NOT NULL
        ''', (*params, student, assignment, course, student, sid)).fetchone()
    if not row:
        return None
    return {**dict(target), **dict(row), 'message': row['message'] or '', 'revision': row['revision'] or 0,
            'can_write': bool(row['can_write'])}


def _instructor(row):
    if not row or not (row['can_write'] or row['message']):
        return None
    return {key: row[key] for key in ('student_key', 'title', 'assignment_id', 'received_at', 'version',
                                     'can_write', 'message', 'revision', 'updated_at', 'acknowledged_at')}


def instructor_guidance(state, course_key, submission_id):
    with state._connection() as db:
        db.execute('BEGIN')
        return _instructor(_target(db, course_key, submission_id, utc_iso()))


def validate_guidance_actor(actor):
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 128:
        raise ValueError('교수자 계정을 확인하세요.')


def normalize_guidance_message(message, *, withdraw=False):
    if not isinstance(message, str):
        raise ValueError('피드백을 확인하세요.')
    message = message.replace('\r\n', '\n').replace('\r', '\n').strip()
    if (withdraw != (not message) or len(message) > 1000 or
            any(ord(char) < 32 and char not in '\n\t' for char in message)):
        raise ValueError('피드백은 공백을 제외하고 1자 이상, 전체 1,000자 이내로 입력하세요.')
    return message


def save_guidance(state, course_key, submission_id, *, revision, message, actor, withdraw=False):
    if type(revision) is not int or revision < 0 or type(withdraw) is not bool:
        raise ValueError('피드백 버전을 확인하세요.')
    validate_guidance_actor(actor)
    message = normalize_guidance_message(message, withdraw=withdraw)
    with state._write() as db:
        now = utc_iso()
        target = _target(db, course_key, submission_id, now)
        if not target:
            raise PlatformNotFound('현재 피드백을 남길 수 없는 제출입니다.')
        if (target['revision'] == revision + 1 and target['actor'] == actor and target['message'] == message):
            # A lost response followed by a retry must not clear the student's ack.
            return _instructor(target)
        if target['revision'] != revision:
            raise PlatformConflict('다른 창에서 피드백을 변경했습니다. 최신 내용을 확인하세요.')
        if withdraw:
            if not target['message']:
                raise PlatformConflict('철회할 피드백이 없습니다.')
        elif not target['can_write']:
            raise PlatformConflict('학생이 다시 제출했습니다. 최신 제출을 확인하세요.')
        if target['message'] != message:
            db.execute('''INSERT INTO submission_guidance
                (submission_id,course_key,assignment_id,student_id,actor,revision,message,updated_at)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(submission_id) DO UPDATE SET
                    actor=excluded.actor,revision=excluded.revision,message=excluded.message,
                    updated_at=excluded.updated_at,acknowledged_at=NULL''',
                (submission_id, course_key, target['assignment_id'], target['student_id'], actor,
                 revision + 1, message, now))
            target.update(revision=revision+1, message=message, updated_at=now, acknowledged_at=None)
        return _instructor(target)


def _comment(row):
    return {field: row[field] for field in ('message', 'revision', 'updated_at', 'acknowledged_at',
                                            'version', 'received_at')}


def student_comment(db, credential, receipt):
    """Read text only for the already authenticated and projected detail page."""
    if receipt['feedback_policy'] != 'details_allowed':
        return None
    row = db.execute('''SELECT message,revision,updated_at,acknowledged_at FROM submission_guidance
        WHERE submission_id=? AND course_key=? AND student_id=? AND assignment_id=? AND message<>'' ''',
        (receipt['submission_id'], credential.course_key, credential.student_id,
         receipt['assignment_id'])).fetchone()
    if row is not None:
        return _comment(dict(row, version=receipt['version'], received_at=receipt['received_at']))
    return None


def acknowledge_guidance(state, credential, submission_id, revision):
    if type(revision) is not int or revision < 1:
        raise ValueError('피드백 버전을 확인하세요.')
    with state._write() as db:
        validate_credential(db, credential)
        now = utc_iso()
        target = _target(db, credential.course_key, submission_id, now, owner=credential.student_id)
        if not target or not target['revision']:
            raise PlatformNotFound('공개된 피드백을 확인할 수 없습니다.')
        if not target['message'] or target['revision'] != revision:
            raise PlatformConflict('피드백이 바뀌었습니다. 다시 확인하세요.')
        if not target['acknowledged_at']:
            db.execute('''UPDATE submission_guidance SET acknowledged_at=?
                           WHERE submission_id=? AND revision=? AND acknowledged_at IS NULL''',
                       (now, submission_id, revision))
            target['acknowledged_at'] = now
        return dict(course_key=credential.course_key, student_key=credential.student_key,
                    assignment_id=target['assignment_id'], submission_id=submission_id,
                    instructor_guidance=_comment(target))
