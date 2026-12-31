"""Review one section before allowing students to join. Never put roster identifiers in the form."""
from contextlib import contextmanager
from dataclasses import dataclass
import hmac
from html import escape
import json
import re

from .course_admin import _course
from .course_labels import course_location_label, google_join_hint
from .institution_plugins import enabled_plugins, persisted_flags
from .instructor_page import InstructorPageFragment
from .platform_auth import secret_digest
from .platform_state import PlatformAccessDenied, PlatformConflict
from .student_registration import StudentRegistration, course_roster_query


class _ReviewChanged(PlatformConflict):
    pass


@dataclass(frozen=True)
class Opening:
    receipt: str
    managed: bool
    linked: bool
    suspended: bool
    google_login: bool
    classroom_enabled: bool
    listed: int
    matched: int
    needs_check: int


def _review(web, course, session, db):
    """Read both the display counts and the comparison value from one SQLite snapshot."""
    key = course['course_key']
    flags = persisted_flags(db) or enabled_plugins(web)
    installed = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='student_accounts'").fetchone()
    managed = bool(installed and StudentRegistration._google_section(db, key))
    classroom = db.execute('SELECT classroom_id FROM google_classrooms WHERE course_key=?',
                           (key,)).fetchone() if managed else None
    linked = classroom is not None
    suspended = managed and not (flags.classroom if linked else flags.google_login)
    local_classroom = flags.classroom and not flags.google_login
    rows = []
    if installed:
        roster = course_roster_query(managed=managed, classroom_only=linked and local_classroom,
                                     include_external=True)
        # Compare every effective student and email, including equal-sized replacements.
        # A sync of the same Classroom data must not invalidate the confirmation.
        names = ("g.email, m.email IS NOT NULL" if managed else "NULL, 0")
        joins = ("""LEFT JOIN google_roster_students g ON g.course_key=:course AND g.student_key=q.student_key
                    LEFT JOIN google_classroom_students m ON m.course_key=g.course_key AND m.email=g.email"""
                 if managed else "")
        rows = [tuple(r) for r in db.execute(
            f"SELECT q.student_key,q.admission,{names} FROM ({roster}) q {joins} ORDER BY q.student_key",
            dict(course=key, classroom_only=local_classroom))]
    matched = sum(row[3] for row in rows)
    issues = sum(row[1] in ('account_method', 'conflict', 'blocked', 'missing_classroom') for row in rows)
    payload = [session['sid'], course, managed, classroom[0] if linked else None,
               flags.google_login, flags.classroom, flags.revision, rows]
    receipt = secret_digest(web.secret, 'course-opening', json.dumps(payload, sort_keys=True, separators=(',', ':')))
    return Opening(receipt, managed, linked, suspended, managed and flags.google_login, flags.classroom,
                   len(rows), matched, issues)


def _snapshot(web, course, session):
    with web.students.state._connection() as db:
        db.execute('BEGIN')
        if _course(db, course['course_key']) != course:
            raise _ReviewChanged('수업 정보가 변경되었습니다. 수업 설정을 다시 열어 주세요.')
        return _review(web, course, session, db)


def panel(web, course, session):
    review = _snapshot(web, course, session)
    label = escape(course_location_label(course))
    base = escape(web._base(course))
    method = 'Google 계정' if review.google_login else '학번·비밀번호'
    source = '학번·이메일' if review.managed else '학번'
    if review.linked:
        source += f' · Classroom 일치 {review.matched}명'
    if review.suspended:
        method = '외부 명단 연동 중지'
    target = '/students' if review.suspended or (not review.managed and review.listed) else (
        '/registrations/google' if review.managed else '/registrations#roster-management')
    body = (f'<div data-testid="course-opening-review"><div class="opening-heading"><h4>{label}</h4>'
            f'<a class="ui-action secondary" href="{base}{target}">수강 명단 확인</a></div>'
            '<dl class="opening-facts">'
            f'<div><dt>학생 로그인</dt><dd>{method}</dd></div>'
            f'<div><dt>수강 명단</dt><dd>등록 {review.listed}명</dd></div>'
            f'<div><dt>명단 기준</dt><dd>{source}</dd></div></dl>')
    if review.suspended:
        message = '기관의 연동 설정이 중지되어 신규 연결이 어렵습니다. 관리자에게 설정 확인을 요청하세요.'
    elif not review.listed:
        message = '명단이 비어 있습니다. 지금 시작해도 명단과 일치하기 전에는 학생이 실습에 참여할 수 없습니다.'
    elif review.needs_check == review.listed:
        reason = ('Classroom 명단과 일치하는 이메일이 없습니다. 명단과 동기화 상태를 확인하세요.'
                  if review.linked and not review.matched else '등록한 계정과 학생 로그인 방식을 확인하세요.')
        message = f'명단 확인 필요 {review.needs_check}명 · 지금 시작해도 새로 참여할 수 있는 학생이 없습니다. {reason}'
    elif review.needs_check:
        message = (f'명단 확인 필요 {review.needs_check}명 · 계정 방식이나 등록 정보를 확인한 후 '
                   '해당 학생에게 수강 안내를 보내세요.')
    else:
        message = ''
    if message:
        body += f'<p class="notice warning">{message}</p>'
    if review.google_login and review.classroom_enabled and not review.linked:
        body += ('<p class="notice warning">Classroom 미연결 · CSV만으로 수강이 승인될 수 있습니다. '
                 '두 명단을 대조하려면 운영을 시작하기 전에 Classroom을 연결하세요.</p>')
    can_join = not review.suspended and review.listed > review.needs_check
    if can_join and review.google_login:
        body += f'<p>{google_join_hint(review.linked)} 활성화 코드는 필요 없습니다.</p>'
    elif can_join:
        if review.linked:
            body += '<p>CSV와 마지막으로 동기화한 Classroom 명단에 이메일이 모두 있어야 이 분반을 찾아 수강 신청할 수 있습니다.</p>'
        else:
            body += '<p>학생이 이 분반을 찾아 수강 신청할 수 있습니다.</p>'
        body += '<p>처음 가입한 학생은 본인 확인이 필요합니다.</p>'
    body += '<p>운영을 시작하면 <strong>준비 상태로 되돌릴 수 없습니다.</strong> 과제는 별도로 공개합니다.</p></div>'
    fields = ('<input type="hidden" name="status" value="active">'
              f'<input type="hidden" name="opening_review" value="{review.receipt}">'
              '<label><input type="checkbox" name="confirm" value="yes" required> 이 분반과 명단을 확인했습니다.</label>'
              '<button type="submit">수업 운영 시작</button>')
    return body + web._form(base + '/status', session, fields)


def _changed(web, course):
    base = escape(web._base(course))
    return InstructorPageFragment('운영 시작 전 다시 확인',
        '<div role="alert" class="notice warning">이 요청으로 수업을 시작하지 않았습니다. '
        '확인한 분반, 수강 명단 또는 로그인 설정이 달라졌거나 이전 화면에서 보낸 요청입니다.</div>'
        '<p>등록 인원이 같아도 명단의 학생이 바뀔 수 있습니다. 현재 분반과 명단을 다시 확인하세요.</p>'
        f'<a class="ui-action primary" href="{base}/settings#course-status">운영 상태 다시 확인</a>', 409)


@contextmanager
def _authorized(web, key, authorization):
    if web.identities is None:
        web.authorize(authorization)
        yield
        return
    # Keep account changes and logout from racing the platform commit. Both stores
    # acquire the platform write lock first, as in instructor_results_settings.
    with web.identities._connect() as accounts:
        accounts.execute('BEGIN IMMEDIATE')
        if web.identities.browser_auth:
            auth = web.identities.prepare_browser_auth()
            actor = auth._session(accounts, authorization.removeprefix('InstructorSession '), touch=False)['principal']
        else:
            actor = web.identities.authenticate(authorization, touch_session=False)
        if actor.read_only or actor.session_binding != web.principal.session_binding or not actor.allows(key):
            raise PlatformAccessDenied()
        yield


def activate(web, course, form, session, authorization):
    key = course['course_key']
    receipt = form.get('opening_review')
    if (set(form) != {'csrf', 'opening_review', 'status', 'confirm'} or not isinstance(receipt, str)
            or not re.fullmatch('[a-f0-9]{64}', receipt) or course['status'] != 'preparation'):
        return _changed(web, course)

    @contextmanager
    def guard(db, current):
        if current['status'] != 'preparation' or not hmac.compare_digest(receipt, _review(web, current, session, db).receipt):
            raise _ReviewChanged('수업 정보가 변경되었습니다.')
        with _authorized(web, key, authorization):
            yield

    try:
        # Avoid starting a runtime for a request already known to be stale.
        if not hmac.compare_digest(receipt, _snapshot(web, course, session).receipt):
            return _changed(web, course)
        web.courses.set_status(key, 'active', opening_guard=guard)
    except _ReviewChanged:
        return _changed(web, course)
    return web._redirect(web._base(course))
