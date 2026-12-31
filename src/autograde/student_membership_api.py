"""Same-origin JSON membership interface for the Next.js student portal.

The Python server remains the sole authentication and enrollment authority.
No browser storage or IDE bearer token is used for the web session.
"""
from datetime import datetime, timezone, timedelta
import json

from .institution_plugins import enabled_plugins
from .platform_auth import InvalidSignedValue, new_api_token, secret_digest, sign_browser_value, verify_browser_value
from .platform_service import PlatformAPIError, PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformNotFound
from .student_registration import (
    InvalidMembershipCode, InvalidStudentCredentials, MembershipEligibilityChanged, RegistrationError,
    StudentAuthBusy, confirm_password,
)

PREFIX = '/student/api/'
ACTIONS = {'bootstrap', 'session', 'register', 'login', 'renew-google', 'logout', 'enroll', 'withdraw', 'password', 'reset', 'activate'}


def _json(body, *, status=200, cookies=(), retry_after=None):
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    if retry_after is not None:
        headers['Retry-After'] = str(retry_after)
    if cookies:
        headers['Set-Cookie'] = tuple(cookies)
    return PlatformResponse(status, body, headers)


def navigation_scope(members, session):
    """Non-authorizing, per-login identifier shared by HTML and the student app."""
    return secret_digest(members.portal.secret, 'student-view-history', session.csrf)


def course_scope(members, session, course, enrollment_id, revision):
    """An old tab must stay closed after a section or enrollment is replaced."""
    identity = json.dumps([session.csrf, course, enrollment_id, revision], separators=(',', ':'))
    return secret_digest(members.portal.secret, 'student-course-view', identity)


def _payload(members, session, account):
    """Authenticated snapshot. Returning values never leaks verifiers or grants."""
    courses = []
    for row in members.store.summary(account):
        if row['course_key'] not in members.portal.services:
            continue
        enrolled = bool(row['enrolled'] and account['verified'])
        requested = row['request_status']
        state = 'matched' if enrolled else 'suspended' if requested == 'matched' else 'pending' if requested else 'available'
        semester = row.get('semester')
        semester_label = {'summer': '여름학기', 'winter': '겨울학기'}.get(str(semester), f'{semester}학기' if semester else '')
        term = ' '.join(part for part in (f'{row["year"]}학년도' if row.get('year') else '', semester_label) if part)
        courses.append({
            'course_key': row['course_key'], 'code': row.get('code') or row['course_key'],
            'name': row.get('name') or row['course_key'], 'year': row.get('year'),
            'semester': row.get('semester'), 'section': row.get('section') or '',
            'term': term,
            'status': state, 'request_status': requested, 'enrolled': enrolled,
            # The catalog is for choosing an offering. Only return a roster
            # hint for a requested course, never for unrelated candidates.
            'eligible': bool(requested and row['eligible']), 'can_withdraw': requested == 'pending' and not row['enrolled'],
        })
    now = datetime.now(timezone.utc)
    proof = session.google_renewal
    renewal = {}
    if session.renewal_receipt:
        renewal['renewal_receipt'] = session.renewal_receipt
    if proof and account.get('login_provider') == 'google' and proof.expires > members.portal.clock():
        flags = enabled_plugins(members.portal)
        if flags.google_login and proof.generation == flags.login_generation:
            expiry = now + timedelta(seconds=max(0, proof.expires - members.portal.clock()))
            renewal['google_renewal'] = {'request_id': proof.request_id, 'expires_at': expiry.isoformat()}
    return {
        'authenticated': True, 'csrf': session.csrf,
        'navigation_scope': navigation_scope(members, session),
        'server_time': now.isoformat(),
        'expires_at': (now + timedelta(seconds=max(0, session.expires - members.portal.clock()))).isoformat(),
        'student': {'student_key': account['student_key'], 'verified': bool(account['verified']),
                    **({'login_provider': 'google'} if account.get('login_provider') == 'google' else {})},
        'courses': courses, 'api_base_url': members.portal.api_url,
        **renewal,
    }


def _enrollment_message(result, course_keys):
    if not result['authenticated']:
        return '다시 로그인한 뒤 내 수업에서 수강 신청 상태를 확인하세요.'
    requested = set(course_keys)
    courses = [course for course in result['courses'] if course['course_key'] in requested]
    connected = sum(course['enrolled'] for course in courses)
    pending = [course for course in courses if course['status'] == 'pending']
    roster = sum(not course['eligible'] for course in pending)
    confirmation = len(pending) - roster
    if connected == len(requested):
        return f'신청한 수업 {connected}개가 연결되었습니다. 내 수업에서 바로 열 수 있습니다.'
    parts = ['수강 신청을 접수했습니다.']
    if connected:
        parts.append(f'{connected}개 수업은 내 수업에서 바로 열 수 있습니다.')
    if roster:
        parts.append(f'{roster}개 수업은 교수자 명단 확인을 기다리고 있습니다.')
    if confirmation:
        if result['student']['verified']:
            parts.append(f'{confirmation}개 수업은 연결 상태 확인이 필요합니다. 교수자에게 문의하세요.')
        else:
            parts.append(f'{confirmation}개 수업은 계정 활성화 대기 중입니다. 교수자에게 본인 확인을 받고 활성화 코드를 입력하세요.')
    remaining = len(requested) - connected - len(pending)
    if remaining:
        parts.append(f'{remaining}개 수업은 수강 상태를 다시 확인하세요.')
    return ' '.join(parts)


def _expired():
    # Do not overwrite a replacement login with a stale Set-Cookie response.
    return _json({'ok': False, 'error': {'code': 'login_required',
                  'message': '로그인이 만료되었습니다. 다시 로그인하세요.'}}, status=401)


def _session_status(members, cookies, query, origin):
    """Check a returning tab without issuing cookies, authenticating or extending a grant."""
    portal = members.portal
    if origin is not None and origin != portal.web_url:
        return _json({'ok': False, 'error': {'code': 'origin_denied', 'message': '학생 포털 주소에서 다시 시도하세요.'}}, status=403)
    if query and (set(query) != {'course_key'} or not isinstance(query['course_key'], str) or not query['course_key']):
        return _json({'ok': False, 'error': {'code': 'invalid_request', 'message': '수업 주소를 확인하세요.'}}, status=400)
    try:
        _, session, account = members.session(cookies)
        result = {'navigation_scope': navigation_scope(members, session)}
        if query:
            course = query['course_key']
            # Claim issuance consumes the short-lived course session. Check the
            # underlying enrollment without recreating that session on a GET.
            if course not in portal.services:
                raise PlatformNotFound()
            credential = members.course_credential(account, course)
            revision = None
            if portal.courses is not None:
                details = portal.courses.get_course(course)
                if details['status'] != 'active':
                    raise PlatformNotFound()
                revision = details['auth_revision']
            result['course_scope'] = course_scope(members, session, course, credential.enrollment_id, revision)
            members.confirm_session(cookies, session)
    except PlatformAccessDenied:
        return _expired()
    except (PlatformAPIError, PlatformNotFound):
        return _json({'ok': False, 'error': {'code': 'course_access_denied', 'message': '수강 상태를 확인하세요.'}}, status=403)
    remaining = int(session.expires - portal.clock())
    if remaining <= 0:
        return _expired()
    return _json({'ok': True, 'result': {**result, 'expires_in': remaining}})


def bootstrap(members, cookies, *, message='', extra_cookies=(), enrollment_keys=()):
    from .student_registration_web import ENTRY_COOKIE
    session = None
    try:
        _, session, account = members.session(cookies)
        result = _payload(members, session, account)
        response_cookies = extra_cookies
    except PlatformAccessDenied:
        if session is not None or (extra_cookies and cookies):
            return _expired()
        csrf = new_api_token()
        entry = sign_browser_value(members.portal.secret, 'member-entry', {'action': 'api', 'csrf': csrf}, lifetime_seconds=600)
        result = {'authenticated': False, 'csrf': csrf, 'expires_at': None, 'server_time': datetime.now(timezone.utc).isoformat(), 'student': None,
                  'courses': [], 'api_base_url': members.portal.api_url}
        response_cookies = (*extra_cookies, members.cookie(entry, name=ENTRY_COOKIE))
    if getattr(members.portal, 'google', None) is not None:
        flags = enabled_plugins(members.portal)
        if flags.google_login:
            result['google_login_enabled'] = True
            result['google_classroom_enabled'] = flags.classroom
    if enrollment_keys:
        message = _enrollment_message(result, enrollment_keys)
    if message:
        result['message'] = message
    if session is not None:
        try:
            members.confirm_session(cookies, session)
        except PlatformAccessDenied:
            return _expired()
    return _json({'ok': True, 'result': result}, cookies=response_cookies)


def _fields(form, expected):
    if set(form) != set(expected) | {'csrf'} or not all(isinstance(value, str) for value in form.values()):
        raise RegistrationError('입력 형식을 확인하세요.')


def _authenticate_csrf(members, cookies, form, *, required=False):
    from .student_registration_web import ENTRY_COOKIE
    try:
        _digest, session, account = members.session(cookies)
    except PlatformAccessDenied:
        if required:
            raise
        entry = verify_browser_value(members.portal.secret, 'member-entry', cookies.get(ENTRY_COOKIE, ''))
        if entry.get('action') != 'api':
            raise RegistrationError('화면을 새로 열고 다시 시도하세요.', 403)
        members._csrf(form, entry.get('csrf', ''))
        return None
    members._csrf(form, session.csrf)
    return account


def _open(members, account, cookies, message):
    return _opened(members, members.open(account, cookies), message)


def _opened(members, response, message):
    from .student_registration_web import COOKIE
    values = response.headers['Set-Cookie']
    raw = values[-1].split(';', 1)[0].split('=', 1)[1]
    return bootstrap(members, {COOKIE: raw}, message=message, extra_cookies=values)


def _clear(members, cookies, *, key=None, message='로그아웃되었습니다.'):
    from .student_registration_web import ENTRY_COOKIE
    members.portal._revoke_browser_sessions(cookies)
    if key is not None:
        with members.portal.lock:
            for digest, session in list(members.portal.sessions.items()):
                if session.credential.student_key == key:
                    members.portal.sessions.pop(digest, None)
            with members.lock:
                for digest, session in list(members.sessions.items()):
                    if session.student_key == key:
                        members.sessions.pop(digest, None)
    return bootstrap(members, {}, message=message, extra_cookies=(members.cookie('', clear=True), members.cookie('', clear=True, name=ENTRY_COOKIE)))


def request(members, method, path, form, cookies, origin):
    action = path[len(PREFIX):] if path.startswith(PREFIX) else ''
    if action not in ACTIONS:
        return None
    if action in {'bootstrap', 'session'}:
        if method != 'GET':
            return _json({'ok': False, 'error': {'code': 'method_not_allowed', 'message': '지원하지 않는 요청입니다.'}}, status=405)
        if action == 'session':
            return _session_status(members, cookies, form, origin)
        return bootstrap(members, cookies)
    if method != 'POST':
        return _json({'ok': False, 'error': {'code': 'method_not_allowed', 'message': '요청 버튼을 사용하세요.'}}, status=405)
    # Never rotate cookies on a rejected cross-origin request.
    if origin != members.portal.web_url:
        return _json({'ok': False, 'error': {'code': 'origin_denied', 'message': '학생 포털 주소에서 다시 시도하세요.'}}, status=403)
    try:
        fields = {
            'register': {'student_key', 'password'}, 'login': {'student_key', 'password'},
            'logout': set(), 'renew-google': {'request_id', 'receipt'}, 'enroll': {'course_keys'}, 'withdraw': {'course_key'},
            'activate': {'token'}, 'password': {'current_password', 'new_password', 'confirm_password'},
            'reset': {'student_key', 'token', 'new_password', 'confirm_password'},
        }
        _fields(form, fields[action])
        account = _authenticate_csrf(members, cookies, form, required=action not in {'login', 'register', 'reset'})
        if action == 'register':
            account = members.store.register(form['student_key'], form['password'])
            return _open(members, account, cookies, '가입되었습니다. 수업명과 분반을 확인하고 수강 신청하세요.')
        if action == 'login':
            return _open(members, members.store.authenticate(form['student_key'], form['password']), cookies, '로그인되었습니다.')
        if action == 'renew-google':
            if not members.portal.google or account.get('login_provider') != 'google':
                raise RegistrationError('Google 계정으로 다시 로그인하세요.', 403)
            response = members.portal.google.renew_student(cookies, form['request_id'], form['receipt'])
            return _opened(members, response, '로그인 시간을 연장했습니다.')
        if action == 'enroll':
            try:
                courses = json.loads(form['course_keys'])
            except (TypeError, ValueError) as exc:
                raise RegistrationError('수강할 수업을 다시 선택하세요.') from exc
            if not isinstance(courses, list) or any(not isinstance(key, str) or key not in members.portal.services for key in courses):
                raise RegistrationError('신청할 수 있는 수업을 확인하세요.')
            members.store.request_courses(account, courses)
            return bootstrap(members, cookies, enrollment_keys=courses)
        if action == 'withdraw':
            members.store.withdraw_course(account, form['course_key'])
            return bootstrap(members, cookies, message='확인 대기 중인 수강 신청을 취소했습니다.')
        if action == 'activate':
            members.store.activate_token(account, form['token'].strip())
            return bootstrap(members, cookies, message='계정 활성화가 완료되었습니다. 신청한 분반별 수강 상태를 확인하세요.')
        if action == 'password':
            try:
                members.change_password(account, form['current_password'], form['new_password'], form['confirm_password'])
            except InvalidStudentCredentials:
                members.session(cookies)
                return _json({'ok': False, 'error': {'code': 'invalid_current_password',
                              'message': '현재 비밀번호가 일치하지 않습니다. 다시 입력하세요.'}}, status=403)
            return _clear(members, cookies, key=account['student_key'] if members.proved_identity(account) else None, message='비밀번호가 변경되어 기존 웹·IDE 인증이 종료되었습니다. 새 비밀번호로 로그인하고 새 수령 코드로 IDE를 연결하세요.')
        if action == 'reset':
            confirm_password(form['new_password'], form['confirm_password'])
            members.store.reset_password(form['student_key'], form['token'].strip(), form['new_password'])
            return _clear(members, cookies, key=form['student_key'].strip(), message='회원 비밀번호를 재설정했습니다. 새 비밀번호로 로그인하세요.')
        return _clear(members, cookies, key=account['student_key'] if members.proved_identity(account) else None)
    except (RegistrationError, PlatformAccessDenied, InvalidSignedValue, PlatformNotFound) as exc:
        status = getattr(exc, 'status', 401 if isinstance(exc, PlatformAccessDenied) else 403 if isinstance(exc, InvalidSignedValue) else 404)
        code = 'login_required' if status == 401 else 'rate_limited' if status == 429 else 'membership_conflict' if status == 409 else 'invalid_request'
        message = str(exc) if isinstance(exc, RegistrationError) else '로그인 또는 수강 상태를 확인하고 다시 시도하세요.'
        if isinstance(exc, StudentAuthBusy):
            code = 'student_auth_busy'
        elif status == 503:
            code = 'temporarily_unavailable'
        elif action == 'activate' and isinstance(exc, InvalidMembershipCode):
            code = 'invalid_activation_code'
            message = '교수자가 제공한 활성화 코드를 다시 입력하세요. 계속 사용할 수 없으면 교수자에게 새 코드를 요청하세요.'
        elif action == 'activate' and isinstance(exc, MembershipEligibilityChanged):
            code = 'activation_status_changed'
            message = '계정 활성화를 완료하지 못했습니다. 내 수업에서 해당 분반의 수강 상태를 확인하세요.'
        return _json({'ok': False, 'error': {'code': code, 'message': message}}, status=status,
                     retry_after=getattr(exc, 'retry_after', None) or (5 if status == 503 else None))
