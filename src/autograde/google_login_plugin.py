"""Student sign-in plugin. It has no Classroom grant or roster API client."""
from dataclasses import replace

from .institution_plugins import PLUGIN_IDS, enabled_plugins
from .platform_state import PlatformAccessDenied
from .student_registration import RegistrationError


_RETRY = '실습 탭에서 남은 로그인 시간을 확인하고 같은 Google 계정으로 다시 시도하세요.'


class GoogleLoginPlugin:
    plugin_id = PLUGIN_IDS['google_login']
    role = 'student'

    @staticmethod
    def generation(flags):
        return flags.login_generation

    @staticmethod
    def _current(host, cookies):
        try:
            digest, session, account = host.portal.members.session(cookies)
        except PlatformAccessDenied:
            raise RegistrationError(_RETRY, 403) from None
        if account.get('login_provider') != 'google' or not 0 < session.expires - host.portal.clock() <= 180:
            raise RegistrationError(_RETRY, 403)
        return digest, session, account

    def begin_renewal(self, host, cookies, request_id):
        from .student_registration_web import GoogleRenewal
        members = host.portal.members
        try:
            digest, session, _ = self._current(host, cookies)
        except RegistrationError:
            return host.notice(_RETRY, status=403)
        with members.lock:
            if members.sessions.get(digest) is not session:
                return host.notice(_RETRY, status=403)
            members.sessions[digest] = replace(session, google_renewal=GoogleRenewal(request_id))
        return host._start(self.plugin_id, '', renewing=(digest, request_id))

    def renew(self, host, cookies, request_id, receipt):
        # Only called by the original same-origin POST after its CSRF check.
        digest, session, account = self._current(host, cookies)
        flags = enabled_plugins(host.portal)
        members = host.portal.members
        with host.portal.lock, members.lock:
            now = host.portal.clock()
            proof = session.google_renewal
            if (members.sessions.get(digest) is not session or not flags.google_login
                    or proof is None or proof.request_id != request_id or proof.generation != self.generation(flags)
                    or now >= min(session.expires, proof.expires)):
                raise RegistrationError(_RETRY, 403)
            return members.open(account, cookies, renewal_receipt=receipt)

    def complete(self, host, flow, identity, cookies, flags):
        from .google_membership import GoogleMembership
        members = host.portal.members
        if flow.renewing is not None:
            digest, session, _ = self._current(host, cookies)
            pending = session.google_renewal
            if not pending or pending.expires or (digest, pending.request_id) != flow.renewing:
                raise RegistrationError(_RETRY, 403)
            GoogleMembership(members.store.state).check_renewal(
                session.student_key, identity, expected_revision=flags.revision)
            # Keep the existing cookie and CSRF valid while the editor is
            # hidden. The callback itself cannot extend or switch sessions.
            with members.lock, host._lock:
                now = host.portal.clock()
                if not host._current(flow) or members.sessions.get(digest) is not session or session.expires <= now:
                    raise RegistrationError(_RETRY, 403)
                proof = replace(pending, generation=flow.generation, expires=min(session.expires, now + 90))
                members.sessions[digest] = replace(session, google_renewal=proof)
            return host.portal._page('Google 계정을 확인했습니다',
                '<p role="status">이 탭을 닫고 원래 Python 실습 탭으로 돌아가세요.</p>'
                f'<p>지금부터 {max(1, int(proof.expires - now))}초 안에 <strong>로그인 연장 완료</strong> 또는 '
                '<strong>확인 후 연장</strong>을 누르세요. '
                '과제 마감 시간은 바뀌지 않습니다.</p>', cookie=host.clear_cookie(flow) if host._current(flow) else None, audience='public')
        account = GoogleMembership(members.store.state).authenticate(
            sub=identity.sub, email=identity.email, email_verified=identity.email_verified,
            hd=identity.hd, expected_revision=flags.revision)
        return host.finish_signin(flow, cookies, account)
