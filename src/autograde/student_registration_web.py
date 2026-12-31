"""Student membership pages and instructor roster-matching controllers."""
from dataclasses import dataclass, field
from html import escape
import hmac
import threading

from .platform_auth import InvalidSignedValue, new_api_token, secret_digest, sign_browser_value, verify_browser_value
from .platform_service import PlatformAPIError, PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from .student_registration import (
    InvalidMembershipCode, MembershipEligibilityChanged, RegistrationError,
    StudentRegistration, confirm_password,
)
from .student_portal_view import account_navigation, deadline
from .student_browser import StudentNavigation

COOKIE = 'autograde_member'
ENTRY_COOKIE = 'autograde_member_entry'
_PATHS = {'/student/register', '/student/login', '/student/account', '/student/enroll', '/student/logout',
          '/student/activate', '/student/password', '/student/reset', '/student/withdraw'}


@dataclass(frozen=True)
class GoogleRenewal:
    request_id: str
    expires: float = 0
    generation: int = 0


@dataclass(frozen=True)
class MemberSession:
    student_key: str
    password_hash: str
    csrf: str
    expires: float
    privacy_prompt_dismissed: dict[str, str] = field(default_factory=dict, compare=False, repr=False)

    google_renewal: GoogleRenewal | None = field(default=None, compare=False, repr=False)
    # Correlate a dropped renewal response, never a credential or an auth grant.
    renewal_receipt: str = field(default="", compare=False, repr=False)

    @property
    def member_verifier(self):
        return self.student_key, self.password_hash


class StudentMembership:
    def __init__(self, portal):
        self.portal = portal
        self.store = StudentRegistration(portal.courses.state if portal.courses is not None else next(iter(portal.services.values())).state)
        self.sessions = {}
        self.lock = threading.RLock()

    def cookie(self, raw, *, clear=False, name=COOKIE):
        if name not in {COOKIE, ENTRY_COOKIE}:
            raise ValueError('unknown student cookie')
        secure = '; Secure' if self.portal.web_url.startswith('https://') else ''
        path = '/student' if name == ENTRY_COOKIE else '/'
        return f'{name}={raw}; Path={path}; Max-Age={0 if clear else 600}; HttpOnly; SameSite=Lax{secure}'

    def session(self, cookies):
        raw = cookies.get(COOKIE, '')
        digest = secret_digest(self.portal.secret, 'member-session', raw) if isinstance(raw, str) and raw and len(raw) <= 1024 else ''
        with self.lock:
            for key in [key for key, session in self.sessions.items() if session.expires <= self.portal.clock()]:
                self.sessions.pop(key, None)
            session = self.sessions.get(digest)
        if session is None:
            raise PlatformAccessDenied('로그인이 만료되었습니다. 다시 로그인하세요.')
        try:
            account = self.store.account(session.student_key)
            if not hmac.compare_digest(session.password_hash, account['password_hash']):
                raise PlatformAccessDenied('회원 인증 상태가 변경되었습니다.')
        except PlatformAccessDenied:
            with self.lock:
                self.sessions.pop(digest, None)
            raise
        # A shared seat may have signed out while the account was read.
        with self.lock:
            if self.sessions.get(digest) != session or session.expires <= self.portal.clock():
                raise PlatformAccessDenied('로그인이 만료되었습니다. 다시 로그인하세요.')
        return digest, session, account

    def confirm_session(self, cookies, expected):
        """Check both the browser grant and the current account before returning private data."""
        _, current, _ = self.session(cookies)
        if current != expected:
            raise PlatformAccessDenied('회원 인증 상태가 변경되었습니다.')

    @staticmethod
    def proved_identity(account):
        return bool(account['verified'] and account['student_id'] is not None)

    def change_password(self, account, current_password, password, confirmation):
        confirm_password(password, confirmation)
        self.store.change_password(account, current_password, password)

    def start(self, account, cookies, *, renewal_receipt=''):
        self.portal._revoke_browser_sessions(cookies)
        with self.lock:
            for key in [k for k, value in self.sessions.items()
                        if value.expires <= self.portal.clock() or
                        value.student_key == account['student_key']]:
                self.sessions.pop(key, None)
            if len(self.sessions) >= 200:
                raise RegistrationError('접속이 많습니다. 잠시 후 다시 로그인하세요.', 503)
            raw = new_api_token()
            self.sessions[secret_digest(self.portal.secret, 'member-session', raw)] = MemberSession(
                account['student_key'], account['password_hash'], new_api_token(), self.portal.clock() + 600,
                renewal_receipt=renewal_receipt)
        return raw

    def open(self, account, cookies, *, renewal_receipt=''):
        raw = self.start(account, cookies, renewal_receipt=renewal_receipt)
        return PlatformResponse(303, None, {'Location': '/student/account', 'Set-Cookie': (
            self.cookie('', clear=True, name=ENTRY_COOKIE), self.cookie(raw))})

    def form(self, action, message='', *, status=200):
        csrf = new_api_token()
        entry = sign_browser_value(self.portal.secret, 'member-entry', {'action': action, 'csrf': csrf}, lifetime_seconds=600)
        registering = action == 'register'
        body = ('<p>학번·비밀번호로 먼저 가입합니다. 다음 화면에서 수강할 수업을 선택하고 교수자가 제공한 본인 확인 코드를 입력하세요.</p>'
                if registering else '<p>회원가입 때 설정한 개인 비밀번호로 로그인하세요.</p>')
        from .institution_plugins import enabled_plugins
        if self.portal.google and enabled_plugins(self.portal).google_login:
            body = ('<nav class="assignment-links"><a href="/student/google/login">Google 계정으로 계속</a></nav>'
                    '<p>교수자에게 제출한 Google 계정을 선택하세요. 수강 명단과 일치하면 별도 가입 없이 연결됩니다.</p>'
                    '<h2>포털 계정 이용</h2>' + body)
        if message:
            body += f'<p class="error" role="alert">{escape(message)}</p>'
        body += (f'<form method="post" action="/student/{action}"><input type="hidden" name="csrf" value="{csrf}">'
            '<label>학번<input name="student_key" inputmode="numeric" pattern="[0-9]{4,20}" minlength="4" maxlength="20" autocomplete="off" required></label>'
            '<label>비밀번호<input name="password" type="password" minlength="8" maxlength="128" autocomplete="off" required></label>'
            '<p><small>비밀번호는 8~128자입니다. 공용 PC에는 비밀번호를 저장하지 마세요.</small></p>'
            f'<button>{"회원가입" if registering else "로그인"}</button></form>'
            '<nav class="assignment-links"><a href="/student/login">학생 로그인</a><a href="/student/register">회원가입</a>'
            '<a href="/student/reset">회원 비밀번호 찾기</a></nav>')
        return self.portal._page('학생 회원가입' if registering else '학생 로그인', body, status=status,
                                 cookie=self.cookie(entry, name=ENTRY_COOKIE))

    def account_page(self, cookies, message='', *, status=200, retry_code=False):
        _key, session, account = self.session(cookies)
        rows = self.store.summary(account)
        body = f'<p>학번 <strong>{escape(account["student_key"])}</strong> · 로그인 후 10분 동안 이용할 수 있습니다.</p>'
        if message:
            role = 'alert' if status >= 400 else 'status'
            body += f'<p role="{role}">{escape(message)}</p>'
        google = account.get('login_provider') == 'google'
        privacy_links = []
        body += '<section id="course-catalog" class="student-destination" tabindex="-1">'
        if google:
            body += ('<h2>Google 계정으로 연결된 수업</h2><p>빠진 분반이 있으면 교수자에게 이메일과 명단을 확인한 뒤 다시 로그인하세요.</p>'
                     '<p>공용 PC에서는 포털과 Google에서 모두 로그아웃하세요.</p>')
        else:
            body += '<h2>현재 운영 중인 수업 · 수강 선택</h2>'
        body += '<div class="portal-grid">'
        count = 0
        can_activate = False
        for row in rows:
            key = row['course_key']
            if key not in self.portal.services:
                continue
            count += 1
            course_label = escape(self.portal._course_label(key))
            body += f'<section class="portal-card"><h2>{course_label}</h2>'
            if row['enrolled'] and account['verified']:
                body += f'<p>수강 중</p><a href="/courses/{key}/portal">내 수업 열기</a>'
                privacy_links.append(f'<a href="/courses/{key}/privacy">{course_label}</a>')
            elif row['request_status']:
                if row['request_status'] == 'pending':
                    if not row['eligible']:
                        body += ('<p role="status">수강 명단 확인 대기 · 이 분반 교수자에게 학번 확인을 요청하세요.</p>'
                                 '<a href="/student/account">수강 상태 다시 확인</a>')
                    elif not account['verified']:
                        can_activate = True
                        body += ('<p role="status">계정 활성화 대기 · 교수자에게 본인 확인을 받고 개인별로 전달받은 코드를 입력하세요.</p>'
                                 '<a href="#account-activation">활성화 코드 입력</a>')
                    else:
                        body += '<p role="status">연결 상태 확인 필요 · 교수자에게 이 분반의 수강 상태를 확인하세요.</p>'
                    body += (f'<form method="post" action="/student/withdraw"><input type="hidden" name="csrf" value="{session.csrf}">'
                             f'<input type="hidden" name="course_key" value="{key}"><button class="secondary">수강 신청 취소</button></form>')
                else:
                    body += '<p role="status">현재 수강이 중지되었습니다. 교수자에게 문의하세요.</p>'
            else:
                body += (f'<form method="post" action="/student/enroll"><input type="hidden" name="csrf" value="{session.csrf}">'
                    f'<input type="hidden" name="course_key" value="{key}"><button>수강 신청</button></form>')
            body += '</section>'
        body += '</div>'
        if not count:
            body += '<p role="status">현재 운영 중인 교과목이 없습니다.</p>'
        if not account['verified']:
            # Codes verify the account. A code from another authorized section
            # must stay usable without prompting every applicant to request one.
            body += (f'<details id="account-activation"{" open" if can_activate or retry_code else ""}>'
                     '<summary>교수자에게 받은 활성화 코드가 있나요?</summary>'
                     '<p>본인 확인을 마친 후 받은 코드만 입력하세요. IDE에 입력하는 과제 수령 코드와 다릅니다.</p>'
                     f'<form method="post" action="/student/activate"><input type="hidden" name="csrf" value="{session.csrf}">'
                     '<label>본인 확인 코드<input name="token" maxlength="128" autocomplete="off" required></label><button>계정 활성화</button></form></details>')
        body += ('</section><section id="privacy-settings" class="student-destination" tabindex="-1">'
                 '<h2>정보 활용 설정</h2>')
        if privacy_links:
            body += ('<p>연구·수업 개선을 위한 정보 활용 여부를 선택할 수업을 열어 주세요.</p><ul>' +
                     ''.join(f'<li>{link}</li>' for link in privacy_links) + '</ul>')
        else:
            body += '<p>수강이 확인되면 이곳에서 수업별로 정보 활용 여부를 선택할 수 있습니다.</p>'
        body += '</section><section id="account-settings" class="student-destination" tabindex="-1"><h2>내 계정</h2>'
        security = ('Google에서 비밀번호 관리' if google
                    else '<a href="/student/password">회원 비밀번호 변경</a>')
        body += (f'<p><a href="/app/student">학생 포털 열기</a> · <a href="/student/account">명단 연결 상태 새로고침</a> · {security}</p><form method="post" action="/student/logout">'
                 f'<input type="hidden" name="csrf" value="{session.csrf}"><button class="secondary">로그아웃</button></form>')
        response = self.portal._page('내 수강 교과목', body + '</section>', wide=True, enhanced=True, status=status,
                                     navigation=StudentNavigation.for_session(account_navigation(google=google), self, session))
        self.confirm_session(cookies, session)
        return response

    def course_credential(self, account, course):
        if not account['verified']:
            raise PlatformAPIError(403, 'identity_verification_required', '교수자가 제공한 코드로 본인 확인을 완료하세요.')
        if account['student_id'] is None:
            raise PlatformAPIError(403, 'login_required', '수강 명단과 학번이 일치해야 합니다.')
        try:
            credential = self.store.state.get_student_password_credential(student_key=account['student_key'], course_key=course)
        except PlatformNotFound as exc:
            raise PlatformAPIError(403, 'login_required', '수강 명단과 학번이 일치해야 합니다.') from exc
        if (credential.student_id != account['student_id']
                or not hmac.compare_digest(credential.password_hash, account['password_hash'])):
            raise PlatformAPIError(403, 'login_required', '회원 인증 상태를 확인하세요.')
        if credential.locked_until and credential.locked_until > utc_iso():
            raise PlatformAPIError(403, 'login_required', '인증 시도가 잠시 제한되었습니다.')
        return credential

    def course_session_key(self, course, cookies):
        return secret_digest(self.portal.secret, 'member-course', cookies[COOKIE] + ':' + course)

    def course_session(self, course, cookies):
        """A common login grants no course access until active enrollment exists."""
        try:
            _digest, member, account = self.session(cookies)
        except PlatformAccessDenied as exc:
            raise PlatformAPIError(403, 'login_required', '학생 로그인이 만료되었습니다. 다시 로그인하세요.') from exc
        credential = self.course_credential(account, course)
        from .platform_portal import WebSession
        key = self.course_session_key(course, cookies)
        session = self.portal.sessions.get(key)
        revision = self.portal.courses.get_course(course)['auth_revision'] if self.portal.courses else None
        if (session is None or session.expires != member.expires or session.course_revision != revision
                or session.credential.student_id != credential.student_id
                or session.credential.enrollment_id != credential.enrollment_id
                or session.credential.password_hash != credential.password_hash):
            session = WebSession(credential, member.csrf, member.expires, revision)
            self.portal.sessions[key] = session
        # Claim-code issuance consumes the short course session, but not the
        # member login. Keep its reminder choice across that reconstruction.
        session.member_provider = 'google' if account.get('login_provider') == 'google' else 'password'
        session.privacy_prompt_dismissed = member.privacy_prompt_dismissed.get(course)
        return key, session

    def _csrf(self, form, expected):
        if not isinstance(form.get('csrf'), str) or not hmac.compare_digest(form['csrf'].encode(), expected.encode()):
            raise RegistrationError('화면을 새로 열고 다시 시도하세요.', 403)

    def password_form(self, cookies, message='', *, status=200):
        _key, session, _account = self.session(cookies)
        if _account.get('login_provider') == 'google':
            return self.account_page(cookies, '비밀번호는 Google 계정에서 변경하세요.')
        body = '<p>개인 비밀번호는 수강 중인 교과목에서 함께 사용합니다. 8~128자로 설정하세요.</p>'
        if message:
            body += '<p class="error" role="alert">' + escape(message) + '</p>'
        body += (f'<form method="post" action="/student/password"><input type="hidden" name="csrf" value="{session.csrf}">'
            '<label>현재 비밀번호<input type="password" name="current_password" maxlength="128" autocomplete="off" required></label>'
            '<label>새 비밀번호<input type="password" name="new_password" minlength="8" maxlength="128" autocomplete="new-password" required></label>'
            '<label>새 비밀번호 확인<input type="password" name="confirm_password" minlength="8" maxlength="128" autocomplete="new-password" required></label>'
            '<p>변경하면 기존 웹 로그인·수령 코드·IDE 인증이 종료됩니다. 새 비밀번호로 로그인하고 새 수령 코드로 IDE를 연결하세요. 제출한 코드와 점수는 유지됩니다.</p>'
            '<p>공용 PC의 브라우저에 비밀번호를 저장하지 마세요.</p><button>비밀번호 변경</button></form>'
            '<a href="/student/account">내 수업으로 돌아가기</a>')
        return self.portal._page('내 비밀번호 변경', body, status=status, wide=True,
                                 navigation=StudentNavigation.for_session(account_navigation(password=True), self, session))

    def request(self, method, path, form, cookies, origin):
        from .student_membership_api import request as api_request
        response = api_request(self, method, path, form, cookies, origin)
        if response is not None:
            return response
        if method == 'GET' and (path in {'/student', '/courses'} or path == '/app/student' and not form):
            try:
                return self.account_page(cookies)
            except PlatformAccessDenied:
                return self.form('login')
        if path not in _PATHS:
            return None
        if method not in {'GET', 'POST'}:
            raise PlatformAPIError(405, 'method_not_allowed', '지원하지 않는 요청입니다.')
        try:
            if method == 'POST' and origin != self.portal.web_url:
                raise RegistrationError('학생 포털 주소에서 다시 시도하세요.', 403)
            if path in {'/student/login', '/student/register'}:
                action = path.rsplit('/', 1)[1]
                if method == 'GET':
                    return self.form(action)
                if set(form) != {'csrf', 'student_key', 'password'} or not all(isinstance(v, str) for v in form.values()):
                    raise RegistrationError('입력 형식을 확인하세요.')
                entry = verify_browser_value(self.portal.secret, 'member-entry', cookies.get(ENTRY_COOKIE, ''))
                if entry.get('action') != action:
                    raise RegistrationError('화면을 새로 열고 다시 시도하세요.', 403)
                self._csrf(form, entry.get('csrf', ''))
                account = self.store.register(form['student_key'], form['password']) if action == 'register' else self.store.authenticate(form['student_key'], form['password'])
                return self.open(account, cookies)
            if path == '/student/reset':
                return self.reset_form(method, form, cookies)
            if path == '/student/account' and method == 'GET':
                return self.account_page(cookies)
            if path == '/student/password' and method == 'GET':
                return self.password_form(cookies)
            if method != 'POST':
                raise PlatformAPIError(405, 'method_not_allowed', '요청 버튼을 사용하세요.')
            key, session, account = self.session(cookies)
            confirm_logout = path == '/student/logout' and form.get('reply') == 'confirmed'
            expected = {'csrf', 'course_key'} if path in {'/student/enroll', '/student/withdraw'} else {'csrf', 'token'} if path == '/student/activate' else {'csrf', 'current_password', 'new_password', 'confirm_password'} if path == '/student/password' else {'csrf'}
            if confirm_logout:
                expected.add('reply')
            if set(form) != expected:
                raise RegistrationError('입력 형식을 확인하세요.')
            self._csrf(form, session.csrf)
            if path == '/student/activate':
                self.store.activate_token(account, form['token'].strip())
                return self.account_page(cookies, '본인 확인이 완료되었습니다. 신청한 수업의 명단을 확인했습니다.')
            if path == '/student/withdraw':
                self.store.withdraw_course(account, form['course_key'])
                return self.account_page(cookies, '확인 대기 중인 수강 신청을 취소했습니다.')
            if path == '/student/password':
                self.change_password(account, form['current_password'], form['new_password'], form['confirm_password'])
                from .student_membership_api import _clear
                cleared = _clear(self, cookies, key=account['student_key'] if self.proved_identity(account) else None)
                return PlatformResponse(303, None, {'Location': '/student/login', 'Set-Cookie': cleared.headers['Set-Cookie']})
            if path == '/student/enroll':
                if form['course_key'] not in self.portal.services:
                    raise PlatformNotFound()
                self.store.request_course(account, form['course_key'])
                return self.account_page(cookies, '수강 신청을 접수했습니다. 신청한 분반의 상태와 다음 할 일을 확인하세요.')
            if path == '/student/logout':
                self.portal._revoke_browser_sessions(cookies)
                if self.proved_identity(account):
                    with self.portal.lock:
                        for course_key in [k for k, value in self.portal.sessions.items() if value.credential.student_key == account['student_key']]:
                            self.portal.sessions.pop(course_key, None)
                cleared = (self.cookie('', clear=True, name=ENTRY_COOKIE), self.cookie('', clear=True))
                if confirm_logout:
                    return PlatformResponse(200, {'ok': True, 'signed_out': True},
                                            {'Content-Type': 'application/json; charset=utf-8', 'Set-Cookie': cleared})
                return PlatformResponse(303, None, {'Location': '/student', 'Set-Cookie': cleared})
            raise PlatformNotFound()
        except (RegistrationError, PlatformAccessDenied, InvalidSignedValue, PlatformNotFound) as exc:
            status = getattr(exc, 'status', 403 if isinstance(exc, (PlatformAccessDenied, InvalidSignedValue)) else 404)
            message = str(exc) if isinstance(exc, RegistrationError) else '로그인 또는 수강 상태를 확인하고 다시 시도하세요.'
            if path in {'/student/login', '/student/register'}:
                page = self.form(path.rsplit('/', 1)[1], message, status=status)
                delay = getattr(exc, 'retry_after', None) or (5 if status == 503 else None)
                if delay:
                    return PlatformResponse(status, page.body, {**page.headers, 'Retry-After': str(delay)})
                return page
            if path == '/student/activate' and isinstance(exc, (InvalidMembershipCode, MembershipEligibilityChanged)):
                changed = isinstance(exc, MembershipEligibilityChanged)
                text = ('계정 활성화를 완료하지 못했습니다. 해당 분반의 수강 상태를 확인하세요.' if changed
                        else '교수자가 제공한 활성화 코드를 다시 입력하세요. 계속 사용할 수 없으면 새 코드를 요청하세요.')
                try:
                    return self.account_page(cookies, text, status=status, retry_code=not changed)
                except PlatformAccessDenied:
                    pass
            if path == '/student/password' and isinstance(exc, RegistrationError):
                try:
                    return self.password_form(cookies, message, status=status)
                except PlatformAccessDenied:
                    pass
            return self.portal._page('학생 이용 안내', f'<p class="error" role="alert">{escape(message)}</p>'
                '<p><a href="/student/login">회원 로그인</a> · <a href="/student/account">내 수강 교과목</a> · '
                '<a href="/student/reset">비밀번호 찾기</a></p>', status=status)

    def reset_form(self, method, form, cookies):
        if method == 'GET':
            csrf = new_api_token()
            entry = sign_browser_value(self.portal.secret, 'member-entry', {'action': 'reset', 'csrf': csrf}, lifetime_seconds=600)
            return self.portal._page('회원 비밀번호 재설정', '<p>관리자에게 본인 확인 후 일회용 재설정 코드를 요청하세요. 코드는 15분 후 만료되며 한 번만 사용할 수 있습니다.</p>'
                f'<form method="post" action="/student/reset"><input type="hidden" name="csrf" value="{csrf}">'
                '<label>학번<input name="student_key" inputmode="numeric" pattern="[0-9]{4,20}" required></label>'
                '<label>재설정 코드<input name="token" maxlength="128" autocomplete="off" required></label>'
                '<label>새 회원 비밀번호<input type="password" name="new_password" minlength="8" maxlength="128" autocomplete="off" required></label>'
                '<label>새 비밀번호 확인<input type="password" name="confirm_password" minlength="8" maxlength="128" autocomplete="new-password" required></label>'
                '<p>재설정하면 기존 웹 로그인·수령 코드·IDE 인증이 종료됩니다. 공용 PC에는 비밀번호를 저장하지 마세요.</p>'
                '<button>비밀번호 재설정</button></form><a href="/student/login">로그인으로 돌아가기</a>', cookie=self.cookie(entry, name=ENTRY_COOKIE))
        if set(form) != {'csrf', 'student_key', 'token', 'new_password', 'confirm_password'}:
            raise RegistrationError('입력 형식을 확인하세요.')
        entry = verify_browser_value(self.portal.secret, 'member-entry', cookies.get(ENTRY_COOKIE, ''))
        if entry.get('action') != 'reset':
            raise RegistrationError('화면을 새로 열고 다시 시도하세요.', 403)
        self._csrf(form, entry.get('csrf', ''))
        confirm_password(form['new_password'], form['confirm_password'])
        self.store.reset_password(form['student_key'], form['token'].strip(), form['new_password'])
        from .student_membership_api import _clear
        cleared = _clear(self, cookies, key=form['student_key'].strip())
        return PlatformResponse(303, None, {'Location': '/student/login', 'Set-Cookie': cleared.headers['Set-Cookie']})


def _code_receipt(course_base, issued, purpose):
    """Keep the individual code out of the projected view, including without JavaScript."""
    activate = purpose == 'activate'
    label = '본인 확인' if activate else '회원 비밀번호 재설정'
    guidance = ('수강 신청 화면 또는 내 계정의 본인 확인' if activate else '로그인 화면의 비밀번호 찾기')
    back = (f'<a class="ui-action primary" href="{course_base}/students?status=issue_needed">코드 닫기 · 발급 대기 학생 보기</a>'
            f'<a class="ui-action secondary" href="{course_base}/students?status=awaiting_entry">입력 대기 확인</a>'
            if activate else f'<a class="ui-action primary" href="{course_base}/students">코드 닫기 · 명단으로 돌아가기</a>')
    return label + ' 코드 발급', f"""
<section class="ui-panel registration-complete" data-code-receipt>
<p>학번 <strong>{escape(issued['student_key'])}</strong> · {label}</p>
<p>화면 공유를 멈춘 뒤 이 학생에게만 코드를 전달하세요. 학생은 <strong>{guidance}</strong>에서 입력합니다.</p>
<p>발급 후 15분 이내에 한 번만 사용할 수 있습니다. 같은 용도로 새 코드를 발급하면 기존 코드는 무효가 됩니다.</p>
<details><summary>개인 코드 보기</summary>
<label>한 번만 표시되는 코드<input readonly value="{escape(issued['token'], quote=True)}" autocomplete="off" spellcheck="false" dir="ltr"></label>
<button type="button" class="ui-action secondary" data-select-code hidden>코드 전체 선택</button>
<span class="ui-muted">공용 PC에서는 클립보드에 복사한 내용이 남을 수 있습니다.</span>
</details>
<p role="status" data-code-note></p>
<div class="ui-toolbar">{back}</div></section>"""


def instructor_request(web, method, course, route, form, session, *, reauthorize, reauthorize_reset=None):
    """Authenticated roster upload; matching replaces manual enrollment approval."""
    from .institution_plugins import enabled_plugins
    if route.startswith('registrations/google'):
        from .google_classroom_web import course_request
        return course_request(web, method, course, route, form, session, reauthorize=reauthorize)
    flags = enabled_plugins(web)
    google_enabled = flags.google_login or flags.classroom
    google_managed = (google_enabled or getattr(web, 'plugins', None) is not None) and web._google_managed(course)
    if google_managed and route in {'registrations/roster', 'registrations/roster/confirm'}:
        raise PlatformConflict('Google로 수강하는 분반입니다. Google 수강 명단에서 학번과 이메일을 등록하세요.')
    store = StudentRegistration(web.students.state)
    key = course['course_key']
    base = web._base(course) + '/registrations'
    preparing = course['status'] == 'preparation'
    read_only = bool(web.principal and web.principal.read_only)
    settings = web._base(course) + '/settings#course-status'
    actor = web.principal.username if web.principal else 'legacy-instructor'
    admin = not web.principal or web.principal.role == 'admin'
    if method == 'GET' and route == 'registrations/template.csv':
        return PlatformResponse(200, 'student_key\n20260001\n20260002\n',
            {'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': 'attachment; filename="eligible-students.csv"'})
    if method == 'POST' and route == 'registrations/roster':
        if set(form) not in ({'csrf', 'file'}, {'csrf', 'file', 'mode'}):
            raise ValueError('CSV 파일을 선택하세요.')
        preview = store.preview_eligibility(key, form['file'], form.get('mode', 'add'), actor=actor, reauthorize=reauthorize)
        connection = ('<dt>수강 연결</dt><dd>수업 운영 시작 후 가능</dd>' if preparing else
                      f'<dt>본인 확인된 대기 신청</dt><dd>{preview["pending_verified"]}명 · 계정·수강 상태 재확인 후 연결</dd>')
        body = ('<div class="ui-panel registration-review"><p class="ui-muted">아직 명단을 변경하지 않았습니다. 반영할 내용을 확인하세요.</p><dl>'
                f'<dt>방식</dt><dd>{"명단 추가" if preview["mode"] == "add" else "허용 명단 교체"}</dd>'
                f'<dt>새 학번</dt><dd>{preview["added"]}명</dd><dt>기존 학번</dt><dd>{preview["existing"]}명</dd>'
                f'<dt>파일 내 중복</dt><dd>{preview["duplicates"]}건</dd><dt>허용 명단 제외</dt><dd>{preview["removed"]}명</dd>'
                f'{connection}</dl>'
                '<p>허용 명단에서 제외해도 이미 수강 중인 학생의 접근은 중지하지 않습니다. 수강 중지는 학생 관리에서 별도로 처리하세요.</p>')
        if preview['account_checks']:
            body += (f'<p class="notice warning" role="status">계정 방식 확인 필요 {preview["account_checks"]}명 · '
                     '명단에 추가해도 현재 로그인 방식으로는 수강할 수 없습니다. 반영 후 수강생 관리에서 '
                     '해당 학번을 확인하고, 학생 초대 전에 기관 관리자와 로그인 방식을 확인하세요.</p>')
        if preparing:
            sample = ', '.join(escape(student) for student in preview['sample'])
            body += (f'<details><summary>이번에 입력한 학번 보기 · 총 {preview["total"]}명 중 최대 20명</summary>'
                     f'<p>{sample}</p></details><p>준비 중에는 명단만 저장됩니다. 학생에게 수강 권한이 부여되지 않습니다.</p>')
        body += web._form(base + '/roster/confirm', session,
            f'<input type="hidden" name="change_id" value="{preview["change_id"]}">'
            '<label><input type="checkbox" name="confirm" value="yes" required> 변경 인원과 수강 중지의 분리를 확인했습니다.</label>'
            '<button>검토한 명단 반영</button>')
        return '수강 명단 변경 검토', body + f'<a class="ui-action quiet" href="{base}">취소 · 명단으로 돌아가기</a></div>'
    if method == 'POST' and route == 'registrations/roster/confirm':
        if set(form) != {'csrf', 'change_id', 'confirm'} or form['confirm'] != 'yes':
            raise ValueError('변경 내용을 확인하세요.')
        result = store.apply_eligibility(key, form['change_id'], actor=actor, reauthorize=reauthorize)
        if preparing:
            return '수강 명단 반영 완료', (
                f'<div class="ui-panel registration-complete"><p role="status">추가 {result["added"]}명 · 허용 명단 제외 {result["removed"]}명</p>'
                '<p>수업 준비 명단을 저장했습니다. 학생이 수업을 선택하고 본인 확인을 진행하려면 수업 운영을 시작하세요.</p>'
                f'<div class="ui-toolbar"><a class="ui-action primary" href="{settings}">수업 운영 설정</a>'
                f'<a class="ui-action secondary" href="{web._base(course)}/students">등록 학번 확인</a>'
                f'<a class="ui-action quiet" href="{base}">명단 관리로 돌아가기</a></div></div>')
        return '수강 명단 반영 완료', (f'<div class="ui-panel registration-complete"><p role="status">추가 {result["added"]}명 · 허용 명단 제외 {result["removed"]}명 · 수강 연결 {result["matched"]}명</p>'
            '<p>기존 수강 학생의 접근 권한은 유지됩니다. 미확인 학생은 본인 확인 코드로 계정을 활성화해야 합니다.</p>'
            f'<div class="ui-toolbar"><a class="ui-action primary" href="{web._base(course)}/students">수강생 상태 확인</a><a class="ui-action secondary" href="{base}">명단 관리로 돌아가기</a></div></div>')
    if method == 'POST' and route == 'registrations/code':
        if preparing:
            raise PlatformConflict('수업 운영을 시작한 후 본인 확인 코드를 발급하세요.')
        if set(form) != {'csrf', 'student_key', 'purpose', 'reason', 'confirm'} or form['confirm'] != 'yes':
            raise ValueError('본인 확인과 발급 사유를 입력하세요.')
        purpose = form['purpose']
        if purpose == 'reset' and (not admin or reauthorize_reset is None):
            raise PlatformAccessDenied('회원 비밀번호 복구 코드는 관리자만 발급할 수 있습니다.')
        issued = store.issue_token(key, form['student_key'], purpose, actor=actor, reason=form['reason'],
                                   reauthorize=reauthorize_reset if purpose == 'reset' else reauthorize)
        return _code_receipt(web._base(course), issued, purpose)
    if method != 'GET' or route != 'registrations':
        raise PlatformNotFound()
    selected = form.get('student_key', '')
    if not isinstance(selected, str) or len(selected) > 255:
        raise ValueError('학생 학번을 확인하세요.')
    target = next((row for row in store.roster_overview(key) if row['student_key'] == selected), None) if selected else None
    if selected and target is None:
        raise PlatformNotFound('이 수업의 명단·신청·수강 기록에 없는 학생입니다.')
    if preparing and read_only:
        reauthorize()
        return '수강 명단 준비', (
            '<section class="ui-panel" id="roster-management"><p>명단 등록과 수업 운영 시작은 담당 교수자에게 요청하세요.</p>'
            f'<a class="ui-action secondary" href="{web._base(course)}/students">수강생 관리로 돌아가기</a></section>')
    rows = [] if preparing else store.requests(key)
    eligible = [] if google_managed else store.eligibility(key)
    reauthorize()
    if google_managed:
        body = '<div class="registration-layout"><section class="ui-panel" id="roster-management">'
        if google_enabled:
            from .google_classroom_web import roster_notice
            body += '<h3>학번·이메일 명단</h3>'
            if read_only:
                body += '<p>담당 교수자가 외부 명단 연결 상태를 확인할 수 있습니다.</p>'
            else:
                body += roster_notice(web, course, flags)
        else:
            body += ('<h3>명단 연결 일시 중지</h3><p>기관의 외부 명단 연동이 꺼져 있습니다. '
                     '기존 수강은 유지됩니다. 신규 연결을 위해 기관 관리자에게 설정 확인을 요청하세요.</p>')
        if google_enabled and not (web.principal and web.principal.read_only):
            body += f'<a class="ui-action primary" href="{base}/google">Google 수강 명단 관리</a>'
        body += f'<a class="ui-action secondary" href="{web._base(course)}/students">수강생 관리</a></section>'
    else:
        can_choose_roster = google_enabled and course['status'] != 'archived' and not read_only
        if preparing:
            instruction = '수업에 맞는 명단 방식을 선택하세요.' if can_choose_roster else '개강 전에 학번을 미리 등록하세요.'
            body = (f'<div class="registration-top"><p>{instruction} 수업 운영을 시작하기 전에는 학생에게 보이지 않습니다.</p>'
                    f'<a class="ui-action secondary" href="{web._base(course)}/students">수강생 관리로 돌아가기</a></div>')
        else:
            body = ('<div class="registration-top"><p>명단을 등록한 뒤 수강생 관리에서 학생별 이용 가능 여부를 확인하세요.</p>'
                    f'<div class="ui-toolbar"><a class="ui-action secondary" href="{web._base(course)}/students">수강생 관리로 돌아가기</a>'
                    f'<a class="ui-action quiet" href="{base}#identity-code">본인 확인으로 이동</a></div>'
                    '<ol class="registration-steps" aria-label="수강 연결 절차"><li><strong>01</strong> 명단 준비</li>'
                    '<li><strong>02</strong> 변경 검토·반영</li><li><strong>03</strong> 수강 연결 확인</li></ol></div>')
        body += '<div class="registration-layout"><section class="ui-panel" id="roster-management">'
        if can_choose_roster:
            label = 'Google 계정으로 참여' if flags.google_login else 'Classroom 명단과 학번 대조'
            if flags.google_login:
                note = '학번·이메일 CSV를 등록하면 학생은 Google 로그인으로 참여합니다. 활성화 코드는 필요 없습니다.'
                if flags.classroom:
                    note += ' Classroom 명단도 대조하려면 CSV 반영 전에 분반을 먼저 연결하세요.'
            else:
                note = ('먼저 Classroom 수업을 연결한 뒤 학번·이메일 CSV를 등록하세요. '
                        '두 명단에서 확인된 학생은 학번과 비밀번호로 가입하고 수강 신청과 본인 확인을 진행합니다.')
            body += (f'<div class="notice"><h3>{label}</h3><p>{note}</p>'
                     f'<a class="ui-action primary" href="{base}/google">Google 수강 명단 관리</a></div>'
                     '<p>아래 학번 명단은 학번·비밀번호로 가입하고 외부 명단과 대조하지 않는 분반용입니다. '
                     '한 분반에는 한 가지 명단 방식을 사용하세요.</p>')
        body += (f'<div class="registration-panel-heading"><h3>수강 명단 등록</h3><span class="ui-badge" data-tone="neutral">등록 {len(eligible)}명</span></div>'
                 '<p class="ui-muted">양식의 예시 학번을 지우고 수강생 학번을 한 줄에 하나씩 넣으세요. 첫 자리 0을 유지하려면 학번 열을 텍스트 형식으로 지정하세요.</p>'
                 f'<a class="ui-action secondary" href="{base}/template.csv">CSV 양식 다운로드</a>')
        body += web._form(base + '/roster', session,
            '<label class="registration-file-field">학생 명단 CSV<input type="file" name="file" accept=".csv,text/csv" required></label>'
            '<label>반영 방식<select name="mode"><option value="add">기존 허용 명단에 추가</option><option value="replace">파일로 허용 명단 교체</option></select></label>'
            '<p>UTF-8 CSV · 최대 1 MiB · 10,000명. 첫 열은 student_key 또는 학번이며 비밀번호는 포함하지 않습니다.</p>'
            '<button>명단 변경 미리보기</button>', multipart=True)
        body += ('<details class="registration-format"><summary>파일 형식과 명단 교체 안내</summary>'
                 '<p>이름 열은 선택이며 저장하지 않습니다. 명단에서 제외해도 기존 수강 권한은 유지됩니다. '
                 '수강 중지는 수강생 관리에서 별도로 진행하세요.</p></details>')
        body += f'<details><summary>등록 학번 보기 · {len(eligible)}명</summary><p>' + (', '.join(escape(value) for value in eligible) or '등록된 학번이 없습니다.') + '</p></details></section>'
    if preparing:
        body += ('<section class="ui-panel registration-next"><h3>명단 등록 후 할 일</h3>'
                 '<ol><li>수강생 관리에서 등록한 학번과 인원을 확인합니다.</li>'
                 '<li>수업 설정에서 운영을 시작하면 학생이 수업에 참여할 수 있습니다.</li>'
                 '<li>수강생 관리에서 학생별 수강 연결 상태와 필요한 조치를 확인합니다.</li></ol>'
                 f'<a class="ui-action primary" href="{settings}">수업 운영 설정</a>')
        return '수강 명단 준비', body + '</section></div>'
    purposes = '<option value="activate">신규 계정 본인 확인</option>' + ('<option value="reset">회원 비밀번호 복구 · 모든 수업의 공통 계정</option>' if admin else '')
    if google_managed and flags.google_login:
        body += ('<section class="ui-panel" id="identity-code"><h3>기존 학번·비밀번호 계정 지원</h3>'
                 '<p>Google 계정의 비밀번호는 Google에서 관리합니다. 아래 양식은 기존 일반 계정에만 적용됩니다.</p>')
    else:
        body += '<section class="ui-panel" id="identity-code"><div class="registration-panel-heading"><h3>학생 본인 확인</h3><span class="ui-badge" data-tone="info">일회용 코드</span></div>'
        body += '<p class="ui-muted">학생의 신원을 확인한 뒤 활성화 코드를 발급하세요. 학생이 웹에서 입력하면 본인 확인이 완료됩니다.</p>'
    if target and target['activation_pending']:
        body += ('<p class="notice warning" role="status">이미 발급한 활성화 코드가 있습니다. '
                 '학생이 코드를 받았다면 입력을 기다리세요. 다시 발급하면 이전 코드는 무효가 됩니다.</p>'
                 f'<a class="ui-action secondary" href="{web._base(course)}/students?status=awaiting_entry">입력 대기 명단으로 돌아가기</a>')
    body += web._form(base + '/code', session,
        f'<label>학번<input name="student_key" value="{escape(selected, quote=True)}" pattern="[0-9]{{4,20}}" maxlength="20" inputmode="numeric" required></label>'
        f'<label>발급 목적<select name="purpose">{purposes}</select></label>'
        '<label>본인 확인·발급 사유<input name="reason" minlength="3" maxlength="500" required placeholder="예: 학생증의 이름과 학번 확인"></label>'
        '<label class="registration-confirm"><input type="checkbox" name="confirm" value="yes" required> 학번의 실제 소유자를 별도로 확인했습니다.</label>'
        '<p>허용 명단 또는 현재 수강 명단의 학번만 사용할 수 있습니다. 같은 용도로 재발급하면 이전 코드는 무효가 됩니다. '
        '복구 코드는 관리자만 발급하며 모든 수업의 공통 회원 비밀번호에 적용됩니다.</p>'
        '<button>일회용 코드 발급</button>')
    body += '</section></div>'
    body += '<section class="ui-panel registration-request-list"><div class="registration-panel-heading"><h3>수강 신청 이력</h3>'
    body += f'<span class="ui-badge" data-tone="neutral">{len(rows)}명</span></div>'
    body += '<p class="ui-muted">신청 당시의 연결 기록입니다. 현재 수강·계정 상태는 수강생 관리에서 확인하세요.</p>'
    if not rows:
        body += '<div class="ui-empty"><p role="status">이 수업을 선택한 가입 학생이 없습니다.</p><p>학생에게 회원 가입 후 이 수업을 선택하도록 안내하세요.</p></div>'
    else:
        from .instructor_responsive import result_table
        display = []
        for row in rows:
            label = {'pending': '명단 확인 대기', 'matched': '명단 일치로 연결 처리됨', 'rejected': '수강 상태 확인 필요'}[row['status']]
            verification = '계정 이용 중지' if not row['account_active'] else '본인 확인 완료' if row['verified'] else '본인 확인 코드 입력 필요'
            tone = 'neutral' if row['status'] == 'matched' else 'warning'
            display.append(['<strong>' + escape(row['student_key']) + '</strong>', escape(deadline(row['created_at'])),
                '<span class="ui-badge" data-tone="' + tone + '">' + label + '</span>', verification])
        body += result_table(['학번', '신청 시각', '명단 연결', '회원 확인'], display, '가입 학생 연결 상태')
    return '명단 등록·본인 확인', body + '</section>'
