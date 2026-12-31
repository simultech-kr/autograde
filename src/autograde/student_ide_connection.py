"""Review and disconnect one student's IDE grants in one course.

Keep the web login and the enrollment. A review never exposes the device label,
grant identifiers or token material, and cannot authorize a different set later.
"""
import hmac
import json
import re
import sqlite3

from .platform_auth import secret_digest
from .platform_service import PlatformAPIError
from .platform_state import PlatformAccessDenied, utc_iso
from .student_portal_data import validate_credential

_REVIEW_SECONDS = 120


def _fields(session, form):
    if not isinstance(form.get('csrf'), str) or not hmac.compare_digest(session.csrf.encode(), form['csrf'].encode()):
        raise PlatformAPIError(403, 'invalid_csrf', '수업 화면을 새로 열고 다시 시도하세요.')
    if set(form) == {'action', 'csrf'} and form['action'] == 'review':
        return None
    if (set(form) == {'action', 'csrf', 'review', 'confirm'} and form['action'] == 'disconnect'
            and form['confirm'] == 'disconnect' and isinstance(form['review'], str)):
        return form['review']
    raise PlatformAPIError(400, 'invalid_request', '연결 상태를 확인한 뒤 해제를 선택하세요.')


def _authorize(db, portal, login, member, session):
    credential = session.credential
    validate_credential(db, credential)
    account = db.execute("""SELECT password_hash FROM student_accounts
        WHERE student_id=? AND student_key=? AND verified=1 AND active=1""",
        (credential.student_id, credential.student_key)).fetchone()
    if (not account or member.student_key != credential.student_key
            or not hmac.compare_digest(account['password_hash'], member.password_hash)
            or not hmac.compare_digest(member.password_hash, credential.password_hash)):
        raise PlatformAccessDenied()
    course = db.execute("""SELECT auth_revision FROM admin_courses WHERE course_key=? AND status='active'""",
                        (credential.course_key,)).fetchone()
    if not course or (portal.courses is not None and course['auth_revision'] != session.course_revision):
        raise PlatformAccessDenied()
    revision = course['auth_revision']
    with portal.members.lock:
        if portal.members.sessions.get(login) != member or member.expires <= portal.clock():
            raise PlatformAccessDenied()
    return revision


def _targets(db, credential, now):
    owner = (credential.student_id, credential.course_key, now)
    # A short-lived access token may have expired while a refresh is still possible.
    sessions = db.execute("""SELECT s.session_id, s.token_family_id, s.created_at, s.last_seen_at
        FROM platform_sessions s JOIN platform_token_families f ON f.token_family_id=s.token_family_id
         AND f.student_id=s.student_id AND f.course_key=s.course_key
        WHERE s.student_id=? AND s.course_key=? AND s.refresh_token_expires_at>?
          AND s.access_token_hash NOT GLOB 'web:*' AND s.revoked_at IS NULL
          AND f.revoked_at IS NULL AND f.compromised_at IS NULL ORDER BY s.session_id""", owner).fetchall()
    approvals = [row[0] for row in db.execute("""SELECT authorization_id FROM device_authorizations
        WHERE student_id=? AND course_key=? AND expires_at>? AND state='approved'
        ORDER BY authorization_id""", owner)]
    claims = [row[0] for row in db.execute("""SELECT assignment_grant_id FROM platform_assignment_grants
        WHERE enrollment_id=? AND expires_at>? AND state='issued' ORDER BY assignment_grant_id""",
        (credential.enrollment_id, now))]
    return sessions, approvals, claims


def _review(secret, login, credential, revision, targets, issued):
    sessions, approvals, claims = targets
    if not any(targets):
        return None
    # Bind stable identities only. Ordinary IDE traffic and refresh-token rotation
    # do not change which session the student agreed to disconnect.
    binding = [issued, login, credential.course_key, revision, credential.student_id,
               credential.enrollment_id, [(s['session_id'], s['token_family_id']) for s in sessions], approvals, claims]
    return f'{issued}.' + secret_digest(secret, 'student-ide-review', json.dumps(binding, separators=(',', ':')))


def _disconnect(db, targets, now):
    # Only the exact rows reviewed under BEGIN IMMEDIATE. The wider credential
    # reset also revokes course activation and must not be used here.
    sessions, approvals, claims = targets
    db.executemany("UPDATE platform_sessions SET revoked_at=?, updated_at=? WHERE session_id=?",
                   [(now, now, row['session_id']) for row in sessions])
    db.executemany("UPDATE platform_token_families SET revoked_at=?, updated_at=? WHERE token_family_id=?",
                   [(now, now, row['token_family_id']) for row in sessions])
    db.executemany("UPDATE platform_refresh_tokens SET state='revoked' WHERE token_family_id=? AND state='active'",
                   [(row['token_family_id'],) for row in sessions])
    db.executemany("UPDATE device_authorizations SET state='denied', denied_at=?, updated_at=? WHERE authorization_id=?",
                   [(now, now, key) for key in approvals])
    db.executemany("""UPDATE platform_assignment_grants SET state='revoked', revoked_at=?, updated_at=?
        WHERE assignment_grant_id=?""", [(now, now, key) for key in claims])


def request(portal, service, login, member, session, form):
    review = _fields(session, form)
    credential = session.credential
    if credential.course_key != service.course_key:
        raise PlatformAccessDenied()
    disconnect = review is not None
    try:
        with (service.state._write() if disconnect else service.state._connection()) as db:
            if not disconnect:
                db.execute('BEGIN')
            revision = _authorize(db, portal, login, member, session)
            now = utc_iso(service._aware_now())
            targets = _targets(db, credential, now)
            tick = int(portal.clock())
            if disconnect:
                match = re.fullmatch(r'([0-9]{1,16})\.[0-9a-f]{64}', review)
                issued = int(match[1]) if match else -1
                if (not match or not 0 <= tick - issued < _REVIEW_SECONDS
                        or not hmac.compare_digest(
                            _review(portal.secret, login, credential, revision, targets, issued) or '', review)):
                    raise PlatformAPIError(409, 'ide_connection_changed',
                                           '연결 상태가 바뀌었거나 확인 시간이 지났습니다. 다시 확인하세요.')
                _disconnect(db, targets, now)
                targets = ([], [], [])
            _authorize(db, portal, login, member, session)
            sessions, approvals, claims = targets
            return {
                'schema_version': 1,
                'course_key': credential.course_key,
                'student_key': credential.student_key,
                'session_count': len(sessions),
                'approval_count': len(approvals),
                'claim_count': len(claims),
                'connected_at': max((s['created_at'] for s in sessions), default=None),
                'last_seen_at': max((s['last_seen_at'] for s in sessions if s['last_seen_at']), default=None),
                'review': _review(portal.secret, login, credential, revision, targets, tick),
                'disconnected': disconnect,
            }
    except sqlite3.OperationalError as exc:
        raise PlatformAPIError(503, 'ide_connection_unavailable',
                               'IDE 연결 상태를 확인할 수 없습니다. 잠시 후 다시 확인하세요.') from exc
