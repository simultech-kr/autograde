"""Explicit, per-release permission to give enrolled students an offline lab.

The assignment event log is append-only. A hidden, archived or deleted
release loses its grant. A copy has a different ID and starts private.
"""
from __future__ import annotations

import hmac
import re
from html import escape

from . import python_lab_browser as lab
from .instructor_assignment_downloads import AssignmentDownloadUnavailable
from .platform_service import PlatformAPIError
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from .student_portal_data import validate_credential


_ALLOW = 'student_practice_zip_on'
_DENY = 'student_practice_zip_off'
_EVENTS = "action IN ('student_practice_zip_on','student_practice_zip_off','hidden','archived','release_deleted')"
API = re.compile(r'/student/api/course/([a-z0-9_-]{1,96})/assignments/([A-Za-z0-9_-]{1,256})/practice\.zip')
DIRECT = re.compile(r'/courses/([a-z0-9_-]{1,96})/assignments/([A-Za-z0-9_-]{1,256})/practice\.zip')


def _status(db, course, assignment):
    row = db.execute(f"""SELECT id, action FROM instructor_assignment_events
        WHERE course_key=? AND assignment_id=? AND {_EVENTS} ORDER BY id DESC LIMIT 1""",
        (course, assignment)).fetchone()
    return (str(row[0]), row[1] == _ALLOW) if row else ('0', False)


def status(admin, course, assignment):
    with admin.state._connection() as db:
        return _status(db, course, assignment)


def change(admin, store, course, assignment, form):
    from .instructor_assignment_handoff import _practice_snapshot

    enable = form.get('state') == 'on'
    if (set(form) - {'csrf', 'state', 'revision', 'confirm', 'q', 'visibility', 'page'}
            or form.get('state') not in ('on', 'off') or enable and form.get('confirm') != 'yes'):
        raise ValueError('학생에게 배포할 연습 ZIP과 공개 범위를 확인해 주세요.')
    if enable and lab.availability(admin, store, course, assignment) != 'available':
        raise PlatformConflict('수령 기간과 공개 연습 예제, 실습실 설치 파일을 확인하세요.')
    with admin.state._write() as db:
        admin._course_transaction(db, course, publishing=enable)
        admin._release(db, course, assignment)
        revision, enabled = _status(db, course, assignment)
        if revision != form.get('revision') or enabled == enable:
            raise PlatformConflict('배포 설정이 변경되었습니다. 과제 화면을 새로 열어 현재 상태를 확인하세요.')
        if enable and not _practice_snapshot(db, course, assignment):
            raise PlatformConflict('현재 학생이 수령할 수 없는 과제입니다.')
        admin._event(db, course, None, _ALLOW if enable else _DENY, assignment)


def _admin(portal):
    return getattr(portal.instructor, 'assignments', None)


def shared_ids(portal, course, items):
    """One scoped lookup per visible list. Never build ZIPs on a dashboard read."""
    admin = _admin(portal)
    now = utc_iso()
    if admin is None or not any(item.get('environment_package') == 'python-3.12'
                                and (not item.get('due_at') or item['due_at'] > now) for item in items):
        return set()
    with admin.state._connection() as db:
        rows = db.execute(f"""WITH recent AS (
                SELECT assignment_id, MAX(id) AS id FROM instructor_assignment_events
                WHERE course_key=? AND {_EVENTS} GROUP BY assignment_id
            )
            SELECT recent.assignment_id FROM recent JOIN instructor_assignment_events e USING(id)
            WHERE e.action=?""", (course, _ALLOW)).fetchall()
    if rows:
        try:
            lab._template(admin)
        except lab.LabUnavailable:
            return set()
    allowed = {row[0] for row in rows}
    return {item['assignment_id'] for item in items if item['assignment_id'] in allowed
            and item.get('environment_package') == 'python-3.12'
            and (not item.get('due_at') or item['due_at'] > now)}


def direct_forms(portal, course, session, items):
    from .python_web_policy import available_revisions

    shared = shared_ids(portal, course, items)
    if not shared:
        return ''
    web = available_revisions(portal, course, [item for item in items if item['assignment_id'] in shared])
    body = ('<section class="portal-card"><h2>설치 없이 Python 연습하기</h2>'
            '<p>ZIP 압축을 풀고 HTML을 Chrome에서 여세요. 연습은 수락이나 제출로 기록되지 않습니다.</p>')
    for item in items:
        assignment = item['assignment_id']
        if assignment in shared and re.fullmatch(r'[A-Za-z0-9_-]{1,256}', assignment):
            title = ' · '.join(filter(None, (item['title'], item.get('title_context'))))
            method = ('학생 포털에서 ‘브라우저에서 실습’을 열어 제출하거나 저장한 main.py를 웹 또는 IDE에서 공식 제출하세요.'
                      if assignment in web else '저장한 main.py를 IDE의 같은 과제로 옮겨 공식 제출하세요.')
            body += (f'<form method="post" action="/courses/{course}/assignments/{assignment}/practice.zip">'
                     f'<input type="hidden" name="csrf" value="{escape(session.csrf)}">'
                     f'<button class="secondary">{escape(title)} · 연습 ZIP 받기</button><p>{method}</p></form>')
    return body + '</section>'


def download(portal, course, assignment, cookies, form, *, member_only):
    """Check exact proof and grant again after compression, without holding the portal lock."""
    admin = _admin(portal)
    if admin is None or course not in portal.services:
        raise PlatformNotFound()

    def authorize():
        with portal.lock:
            if member_only:
                if portal.members is None:
                    raise PlatformNotFound()
                try:
                    portal.members.session(cookies)
                except PlatformAccessDenied as exc:
                    raise PlatformAPIError(401, 'login_required', '로그인이 만료되었습니다. 다시 로그인하세요.') from exc
            if portal.courses and not portal.courses.is_active(course):
                raise PlatformNotFound()
            key, session = portal._session(course, cookies)
            if (set(form) != {'csrf'} or not isinstance(form['csrf'], str)
                    or not hmac.compare_digest(session.csrf.encode(), form['csrf'].encode())):
                raise PlatformAPIError(403, 'invalid_csrf', '과제 화면을 새로 열고 다시 시도하세요.')
            with admin.state._connection() as db:
                db.execute('BEGIN')
                validate_credential(db, session.credential)
                revision, enabled = _status(db, course, assignment)
                if not enabled:
                    raise PlatformNotFound()
                return key, session.credential.enrollment_id, session.course_revision, revision

    proof = authorize()

    def recheck():
        if authorize() != proof:
            raise PlatformAccessDenied()

    try:
        return lab.attachment(admin, portal.instructor.bundle_store, course, assignment, recheck, classroom=True)
    except (lab.LabUnavailable, AssignmentDownloadUnavailable):
        raise PlatformAPIError(503, 'practice_unavailable', '실습 파일을 준비하지 못했습니다. 교수자에게 알려 주세요.') from None
