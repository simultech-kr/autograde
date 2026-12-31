"""One-time browser-bound Google login and temporary instructor Classroom grants."""
from __future__ import annotations

from dataclasses import dataclass
from html import escape
import hmac
import json
import re
import secrets
import threading
from urllib.parse import urlencode

from .google_provider import GoogleProvider, GoogleProviderError
from .google_classroom_plugin import GoogleClassroomPlugin
from .google_login_plugin import GoogleLoginPlugin
from .institution_plugins import enabled_plugins
from .platform_service import PlatformResponse
from .platform_state import PlatformAccessDenied
from .student_registration import RegistrationError

CALLBACK = '/auth/google/callback'
LOGIN = '/student/google/login'
_COOKIE = 'autograde_google_flow'
_RENEW = 'autograde_google_renewal_flow'
_CLASSROOM = 'autograde_google_classroom_flow'
# Unrelated to OAuth state and binding. A portal login or logout can cancel
# an unfinished student sign-in without receiving the callback credential.
_SIGNIN = 'autograde_student_transition'
_STUDENT = '/app/student'
_TEACHER = '/instructor/google'
_EXPIRED = 'Google 연결 시간이 지났습니다. 연결을 시작한 브라우저에서 다시 시도하세요.'


def configured_provider(config):
    """Use a downloaded Web client file. Never configure endpoints from its contents."""
    if not (config.values.get('google_client_enabled') or config.values.get('google_oauth_enabled')):
        return None
    from .pilot_config import GoogleConfigError, _read_regular_utf8_file
    try:
        import google.oauth2.id_token  # noqa: F401
        import google.auth.transport.requests  # noqa: F401
    except ImportError:
        raise GoogleConfigError("Google 연동 패키지를 설치하세요. python -m pip install -e '.[google]'") from None
    path = config.source.parent / 'google-oauth.local.json'
    redirect = config.values['web_public_base_url'].rstrip('/') + CALLBACK
    try:
        data = json.loads(_read_regular_utf8_file(path, private=True))['web']
        if (not all(isinstance(data[key], str) and data[key].strip() for key in ('client_id', 'client_secret'))
                or not isinstance(data['redirect_uris'], list) or redirect not in data['redirect_uris']):
            raise ValueError
        return GoogleProvider(data['client_id'], data['client_secret'], redirect)
    except (OSError, TypeError, ValueError, KeyError, RecursionError, GoogleProviderError):
        raise GoogleConfigError(
            f'google-oauth.local.json 파일과 접근 권한(600), 웹 클라이언트 리디렉션 URI {redirect} 를 확인하세요.'
        ) from None


@dataclass(frozen=True, repr=False)
class _Flow:
    expires: float
    binding: str
    verifier: str
    nonce: str
    teacher: str | None
    destination: str
    plugin_id: str
    generation: int
    renewing: tuple[str, str] | None = None
    marker: str | None = None
    member_digest: str | None = None

    @property
    def slot(self) -> tuple[str, str]:
        # Choose both the callback cookie and the cancellation scope from
        # the server's authorization record, never from callback parameters.
        if self.teacher is not None:
            return _CLASSROOM, self.teacher
        if self.renewing is not None:
            return _RENEW, self.renewing[0]
        assert self.marker
        return _COOKIE, self.marker


def _destination(form):
    # Allow only local portal coordinates, never a caller-provided URL.
    patterns = {'course_key': r'[a-z0-9_-]{1,96}', 'assignment': r'[A-Za-z0-9_-]{1,256}',
                'view': r'home|catalog|course|scores|materials|account|privacy'}
    if not form or any(key not in patterns or not re.fullmatch(patterns[key], value)
                       for key, value in form.items()):
        return _STUDENT
    return _STUDENT + '?' + urlencode(form)


class GoogleAuth:
    """Process-local like the portal sessions. No Google refresh tokens or browser API tokens."""

    def __init__(self, portal, provider):
        self.portal = portal
        self.provider = provider
        self.clock = portal.clock
        self._lock = threading.RLock()
        self._flows: dict[str, _Flow] = {}
        self._exchanging: dict[tuple[str, str], _Flow] = {}
        student, teacher = GoogleLoginPlugin(), GoogleClassroomPlugin(self)
        self.adapters = {item.plugin_id: item for item in (student, teacher)}

    def _prune(self):
        now = self.clock()
        for key in [key for key, item in self._flows.items() if item.expires <= now]:
            del self._flows[key]

    def _cookie(self, flow, value=''):
        secure = '; Secure' if self.portal.web_url.startswith('https://') else ''
        return (f'{flow.slot[0]}={value}; Path={CALLBACK}; Max-Age={300 if value else 0}; '
                f'HttpOnly; SameSite=Lax{secure}')

    def _marker_cookie(self, value=''):
        secure = '; Secure' if self.portal.web_url.startswith('https://') else ''
        return (f'{_SIGNIN}={value}; Path=/; Max-Age={300 if value else 0}; '
                f'HttpOnly; SameSite=Lax{secure}')

    def _cancel_locked(self, slot):
        self._exchanging.pop(slot, None)
        for key in [k for k, pending in self._flows.items() if pending.slot == slot]:
            del self._flows[key]

    def cancel_student_login(self, cookies):
        marker = cookies.get(_SIGNIN)
        if marker:
            with self._lock:
                self._cancel_locked((_COOKIE, marker))

    def disconnect(self, sid, *, reference=None):
        """A stale web form must not interrupt a subsequent connection or exchange."""
        with self._lock:
            plugin = self.adapters[GoogleClassroomPlugin.plugin_id]
            if not plugin.disconnect(sid, reference=reference):
                return False
            self._cancel_locked((_CLASSROOM, sid))
            return True

    def classroom_connection(self, session):
        return self.adapters[GoogleClassroomPlugin.plugin_id].connection(session)

    def teacher_active(self, sid):
        # Strict instructor cookies need not accompany the provider redirect.
        # Check the original server-side session without extending its lifetime.
        identities = getattr(getattr(self.portal, 'instructor', None), 'identities', None)
        if sid is None or identities is None or not identities.browser_auth:
            return True
        return identities.prepare_browser_auth().active_session_id(sid)

    def _member(self, cookies):
        try:
            return self.portal.members.session(cookies)[0]
        except PlatformAccessDenied:
            # An expired member cookie grants no identity. A new sign-in may
            # start as a guest, including after a server restart.
            return None

    def _current(self, flow):
        with self._lock:
            return self._exchanging.get(flow.slot) is flow and flow.expires > self.clock()

    def finish_signin(self, flow, cookies, account):
        # The provider and the membership store were read outside these locks.
        # Login replacement, logout and this final authorization serialize on
        # the portal lock. Only short in-memory operations run in this section.
        members = self.portal.members
        # members.open also drops the marker, hence the reentrant flow lock.
        with self.portal.lock, members.lock, self._lock:
            if flow.member_digest is not None:
                previous = members.sessions.get(flow.member_digest)
                if not previous or previous.expires <= self.clock():
                    return self.notice(_EXPIRED, status=403)
            if not self._current(flow):
                return self.notice(_EXPIRED, status=403)
            response = members.open(account, cookies)
        return PlatformResponse(303, None, {'Location': flow.destination, 'Set-Cookie': (
            self.clear_cookie(flow), self._marker_cookie(), *response.headers['Set-Cookie'])})

    def clear_cookie(self, flow):
        return self._cookie(flow)

    def notice(self, message, *, teacher=False, status=400, flow=None):
        link, label = (_TEACHER, 'Google Classroom 관리 열기') if teacher else (_STUDENT, '학생 포털로 돌아가기')
        return self.portal._page('Google 계정 연결' if teacher else 'Google 로그인',
            f'<p role="status">{escape(message)}</p><nav class="assignment-links">'
            f'<a href="{link}">{label}</a></nav>', status=status, audience='public',
            cookie=self.clear_cookie(flow) if flow and self._current(flow) else None)

    def connect(self, session):
        # The instructor controller has already checked the session, origin and CSRF.
        return self._start(GoogleClassroomPlugin.plugin_id, _TEACHER, teacher=session['sid'])

    def courses(self, session):
        return self.adapters[GoogleClassroomPlugin.plugin_id].courses(session)

    def classroom(self, session, course_id):
        return self.adapters[GoogleClassroomPlugin.plugin_id].classroom(session, course_id)

    def login(self, form, cookies=None):
        if 'renew' in form:
            if set(form) != {'renew'} or not re.fullmatch(r'[a-f0-9]{32}', form['renew']):
                return self.notice('실습 창에서 다시 시작하세요.')
            return self.adapters[GoogleLoginPlugin.plugin_id].begin_renewal(self, cookies or {}, form['renew'])
        return self._start(GoogleLoginPlugin.plugin_id, _destination(form), login_cookies=cookies or {})

    def renew_student(self, cookies, request_id, receipt):
        if not re.fullmatch('[a-f0-9]{32}', receipt) or receipt == request_id:
            raise RegistrationError('실습 탭에서 다시 시도하세요.', 403)
        return self.adapters[GoogleLoginPlugin.plugin_id].renew(self, cookies, request_id, receipt)

    def _disabled(self, teacher, flow=None):
        link = '/instructor' if teacher else _STUDENT
        return self.portal._page('기관 설정을 확인하세요',
            f'<p role="alert">이 기능은 현재 사용할 수 없습니다. 포털에서 로그인 방법을 확인하세요.</p>'
            f'<p><a href="{link}">포털로 돌아가기</a></p>', status=403, audience='public',
            cookie=self.clear_cookie(flow) if flow and self._current(flow) else None)

    def _start(self, plugin_id, destination, *, teacher=None, renewing=None, login_cookies=None):
        flags = enabled_plugins(self.portal)
        if plugin_id not in flags.ids:
            return self._disabled(teacher)
        plugin = self.adapters[plugin_id]
        state = secrets.token_urlsafe(32)
        flow = _Flow(self.clock() + 300, secrets.token_urlsafe(32), secrets.token_urlsafe(64),
                     secrets.token_urlsafe(32), teacher, destination, plugin_id, plugin.generation(flags), renewing,
                     secrets.token_urlsafe(32) if login_cookies is not None else None,
                     self._member(login_cookies) if login_cookies is not None else None)
        url = self.provider.authorization_url(role=plugin.role,
            state=state, verifier=flow.verifier, nonce=flow.nonce)
        with self._lock:
            self._prune()
            if len(self._flows) + len(self._exchanging) >= 512:
                return self.notice('연결 요청이 많습니다. 잠시 후 다시 시도하세요.',
                                    teacher=bool(teacher), status=503)
            if teacher is not None:
                self.disconnect(teacher)
            elif renewing is not None:
                self._cancel_locked(flow.slot)
            elif login_cookies is not None:
                self.cancel_student_login(login_cookies)
            self._flows[state] = flow
        cookie = self._cookie(flow, flow.binding)
        if flow.marker:
            cookie = (self._marker_cookie(flow.marker), cookie)
        return PlatformResponse(303, None, {'Location': url, 'Set-Cookie': cookie})

    def callback(self, form, cookies):
        state = form.get('state', '')
        with self._lock:
            self._prune()
            flow = self._flows.get(state)
            if not flow:
                return self.notice(_EXPIRED, status=403)
            binding = cookies.get(flow.slot[0], '')
            if not isinstance(binding, str) or not binding.isascii() or not hmac.compare_digest(flow.binding, binding):
                return self.notice(_EXPIRED, status=403)
            if flow.marker and flow.marker != cookies.get(_SIGNIN):
                return self.notice(_EXPIRED, status=403)
            del self._flows[state]
            self._exchanging[flow.slot] = flow
        try:
            if not self.teacher_active(flow.teacher) or (flow.marker and flow.member_digest != self._member(cookies)):
                return self.notice(_EXPIRED, status=403, teacher=bool(flow.teacher))
            return self._complete(flow, form, cookies)
        finally:
            # A replacement callback may already be using this slot.
            with self._lock:
                if self._exchanging.get(flow.slot) is flow:
                    del self._exchanging[flow.slot]

    def _complete(self, flow, form, cookies):
        teacher = flow.teacher
        plugin = self.adapters[flow.plugin_id]
        flags = enabled_plugins(self.portal)
        if flow.plugin_id not in flags.ids or flow.generation != plugin.generation(flags):
            return self._disabled(teacher, flow)
        if ('error' in form or not form.get('code')
                or form.get('iss', 'https://accounts.google.com') != 'https://accounts.google.com'):
            return self.notice('Google 인증이 완료되지 않았습니다. 계정과 요청 권한을 확인하세요.',
                                teacher=bool(teacher), status=403, flow=flow)
        try:
            identity = self.provider.exchange(code=form['code'], nonce=flow.nonce,
                verifier=flow.verifier, role=plugin.role)
            if (not self._current(flow) or not self.teacher_active(flow.teacher)
                    or (flow.marker and flow.member_digest != self._member(cookies))):
                return self.notice(_EXPIRED, status=403, teacher=bool(teacher))
            # OAuth network I/O must not hold a database transaction. Resolve
            # the capability again before any session or grant can be issued.
            flags = enabled_plugins(self.portal)
            if flow.plugin_id not in flags.ids or flow.generation != plugin.generation(flags):
                return self._disabled(teacher, flow)
            return plugin.complete(self, flow, identity, cookies, flags)
        except GoogleProviderError as exc:
            return self.notice(str(exc), teacher=bool(teacher), status=403, flow=flow)
        except RegistrationError as exc:
            return self.notice(str(exc), status=exc.status, flow=flow)
