"""Instructor-only Classroom adapter with temporary, session-bound read access."""
from dataclasses import dataclass
import secrets
import threading
import time

from .google_provider import GoogleProviderError
from .institution_plugins import PLUGIN_IDS, enabled_plugins

_EXPIRED = 'Classroom 연결이 만료되었습니다. Google 계정을 다시 연결하세요.'


@dataclass(frozen=True, repr=False)
class _Grant:
    expires: float
    token: str
    generation: int
    reference: str


class GoogleClassroomPlugin:
    plugin_id = PLUGIN_IDS['classroom']
    role = 'teacher'

    def __init__(self, host):
        self.host = host
        self._lock = threading.Lock()
        self._grants: dict[str, _Grant] = {}

    @staticmethod
    def generation(flags):
        return flags.classroom_generation

    def disconnect(self, sid, *, reference=None):
        with self._lock:
            if reference is not None:
                current = self._grants.get(sid)
                if not current or current.expires <= self.host.clock() or current.reference != reference:
                    return False
            self._grants.pop(sid, None)
            return True

    def connection(self, session):
        # Display only an opaque version and expiry, never a token, email or sid.
        grant = self._grant(session)
        if grant:
            # The access check uses a monotonic deadline, not a Unix timestamp.
            # Translate only the remaining duration to a wall time for display.
            remaining = grant.expires - self.host.clock()
            if remaining > 0:
                return {'reference': grant.reference, 'expires': time.time() + remaining}
        return None

    def _prune(self, flags):
        now = self.host.clock()
        for sid, grant in list(self._grants.items()):
            if not flags.classroom or grant.generation != self.generation(flags) or grant.expires <= now:
                del self._grants[sid]

    def complete(self, host, flow, identity, cookies, flags):
        if not identity.access_token:
            raise GoogleProviderError('Classroom 조회 권한을 확인하세요.')
        # Google redirects may omit the Strict cookie. Only the instructor
        # session initiating this request can subsequently use the grant.
        # Reconnect and logout use the same lock order. No provider I/O here.
        with host._lock, self._lock:
            if not host._current(flow):
                return host.notice('이전 연결 요청이 종료되었습니다. 교수자 화면에서 현재 연결을 확인하세요.',
                                   teacher=True, status=403)
            self._prune(flags)
            if len(self._grants) >= 200:
                return host.notice('잠시 후 다시 연결하세요.', teacher=True, status=503, flow=flow)
            self._grants[flow.teacher] = _Grant(host.clock() + 600, identity.access_token, flow.generation,
                                                secrets.token_hex(16))
        return host.notice('Google Classroom에 연결했습니다. 10분 안에 수업을 선택하고 명단을 확인하세요.',
                           teacher=True, status=200, flow=flow)

    def _grant(self, session):
        if not self.host.teacher_active(session['sid']):
            self.host.disconnect(session['sid'])
            return None
        flags = enabled_plugins(self.host.portal)
        with self._lock:
            self._prune(flags)
            return self._grants.get(session['sid'])

    def _check(self, session, grant):
        if self._grant(session) is not grant:
            raise ValueError(_EXPIRED)

    def courses(self, session):
        grant = self._grant(session)
        if not grant:
            return None
        try:
            courses = self.host.provider.courses(grant.token)
            self._check(session, grant)
            return courses
        except GoogleProviderError as exc:
            raise ValueError(str(exc)) from None

    def classroom(self, session, course_id):
        grant = self._grant(session)
        if not grant:
            raise ValueError(_EXPIRED)
        try:
            for row in self.host.provider.courses(grant.token):
                if row['id'] == course_id:
                    self._check(session, grant)
                    students = self.host.provider.students(grant.token, course_id)
                    self._check(session, grant)
                    return row, students
            raise ValueError('현재 Google 계정으로 관리하는 수업을 선택하세요.')
        except GoogleProviderError as exc:
            raise ValueError(str(exc)) from None
