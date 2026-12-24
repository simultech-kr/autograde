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
from .student_registration import RegistrationError

CALLBACK = '/auth/google/callback'
LOGIN = '/student/google/login'
_COOKIE = 'autograde_google_flow'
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
        self._lock = threading.Lock()
        self._flows: dict[str, _Flow] = {}
        student, teacher = GoogleLoginPlugin(), GoogleClassroomPlugin(self)
        self.adapters = {item.plugin_id: item for item in (student, teacher)}

    def _prune(self):
        now = self.clock()
        for key in [key for key, item in self._flows.items() if item.expires <= now]:
            del self._flows[key]

    def _cookie(self, value=''):
        secure = '; Secure' if self.portal.web_url.startswith('https://') else ''
        return (f'{_COOKIE}={value}; Path={CALLBACK}; Max-Age={300 if value else 0}; '
                f'HttpOnly; SameSite=Lax{secure}')

    def clear_cookie(self):
        return self._cookie()

    def notice(self, message, *, teacher=False, status=400, clear=True):
        link, label = (_TEACHER, 'Google Classroom 관리 열기') if teacher else (_STUDENT, '학생 포털로 돌아가기')
        return self.portal._page('Google 계정 연결' if teacher else 'Google 로그인',
            f'<p role="status">{escape(message)}</p><nav class="assignment-links">'
            f'<a href="{link}">{label}</a></nav>', status=status, audience='public',
            cookie=self._cookie() if clear else None)

    def connect(self, session):
        # The instructor controller has already checked the session, origin and CSRF.
        return self._start(GoogleClassroomPlugin.plugin_id, _TEACHER, teacher=session['sid'])

    def courses(self, session):
        return self.adapters[GoogleClassroomPlugin.plugin_id].courses(session)

    def classroom(self, session, course_id):
        return self.adapters[GoogleClassroomPlugin.plugin_id].classroom(session, course_id)

    def login(self, form):
        return self._start(GoogleLoginPlugin.plugin_id, _destination(form))

    def _disabled(self, teacher):
        link = '/instructor' if teacher else _STUDENT
        return self.portal._page('기관 설정을 확인하세요',
            f'<p role="alert">이 기능은 현재 사용할 수 없습니다. 포털에서 로그인 방법을 확인하세요.</p>'
            f'<p><a href="{link}">포털로 돌아가기</a></p>', status=403, audience='public',
            cookie=self.clear_cookie())

    def _start(self, plugin_id, destination, *, teacher=None):
        flags = enabled_plugins(self.portal)
        if plugin_id not in flags.ids:
            return self._disabled(teacher)
        plugin = self.adapters[plugin_id]
        state = secrets.token_urlsafe(32)
        flow = _Flow(self.clock() + 300, secrets.token_urlsafe(32), secrets.token_urlsafe(64),
                     secrets.token_urlsafe(32), teacher, destination, plugin_id, plugin.generation(flags))
        url = self.provider.authorization_url(role=plugin.role,
            state=state, verifier=flow.verifier, nonce=flow.nonce)
        with self._lock:
            self._prune()
            if len(self._flows) >= 512:
                return self.notice('연결 요청이 많습니다. 잠시 후 다시 시도하세요.',
                                    teacher=bool(teacher), status=503, clear=False)
            if teacher:
                plugin.disconnect(teacher)
                for key in [k for k, item in self._flows.items() if item.teacher == teacher]:
                    del self._flows[key]
            self._flows[state] = flow
        return PlatformResponse(303, None, {'Location': url, 'Set-Cookie': self._cookie(flow.binding)})

    def callback(self, form, cookies):
        state = form.get('state', '')
        binding = cookies.get(_COOKIE, '')
        with self._lock:
            self._prune()
            flow = self._flows.get(state)
            if not flow or not binding.isascii() or not hmac.compare_digest(flow.binding, binding):
                return self.notice(_EXPIRED, status=403, clear=False)
            del self._flows[state]
        teacher = flow.teacher
        plugin = self.adapters[flow.plugin_id]
        flags = enabled_plugins(self.portal)
        if flow.plugin_id not in flags.ids or flow.generation != plugin.generation(flags):
            return self._disabled(teacher)
        if ('error' in form or not form.get('code')
                or form.get('iss', 'https://accounts.google.com') != 'https://accounts.google.com'):
            return self.notice('Google 인증이 완료되지 않았습니다. 계정과 요청 권한을 확인하세요.',
                                teacher=bool(teacher), status=403)
        try:
            identity = self.provider.exchange(code=form['code'], nonce=flow.nonce,
                verifier=flow.verifier, role=plugin.role)
            # OAuth network I/O must not hold a database transaction. Resolve
            # the capability again before any session or grant can be issued.
            flags = enabled_plugins(self.portal)
            if flow.plugin_id not in flags.ids or flow.generation != plugin.generation(flags):
                return self._disabled(teacher)
            return plugin.complete(self, flow, identity, cookies, flags)
        except GoogleProviderError as exc:
            return self.notice(str(exc), teacher=bool(teacher), status=403)
        except RegistrationError as exc:
            return self.notice(str(exc), status=exc.status)
