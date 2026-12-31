"""Exercise the .57 installed faculty seat using only a synthetic DB and a virtual clock."""
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from autograde import instructor_account_web as controller
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_sessions import IDLE_AGE
from autograde.platform_service import PlatformAPIError


def check(base):
    source = base.parent / 'source/src/autograde'
    package = Path(controller.__file__).resolve().parent
    assert package.is_relative_to(base)
    for name in ('instructor_account_web.py', 'instructor_sessions.py', 'instructor_portal.py',
                 'instructor_browser.py', 'instructor_seat.js'):
        assert (package / name).read_bytes() == (source / name).read_bytes()
    assert b'data-faculty-logout' in (package / 'instructor_portal.py').read_bytes()
    assert controller.SESSION_STATUS_PATH.encode() in (package / 'instructor_seat.js').read_bytes()
    assert IDLE_AGE == 1800
    with TemporaryDirectory() as temp:
        store = InstructorIdentityStore(Path(temp) / 'class.sqlite3', browser_auth=True)
        store.initialize()
        password = secrets.token_urlsafe(24)
        store.create('teacher', 'QA teacher', 'instructor', password)
        store.set_grant('teacher', 'lab57', allowed=True)
        auth = store.prepare_browser_auth()
        now = 1800000000
        auth.clock = lambda: now
        web = SimpleNamespace(identities=store, web_url='https://portal.example.invalid')

        def check_status(token, code, csrf=None):
            try:
                response = controller.request(web, 'GET' if csrf is None else 'POST', controller.SESSION_STATUS_PATH,
                                              {} if csrf is None else {'csrf': csrf},
                                              {controller.COOKIE: token}, web.web_url)
            except PlatformAPIError as exc:
                assert exc.status == code and code in (401, 403)
                return
            assert response.status == code == 200 and set(response.body) == {'scope', 'remaining_seconds'}
            return response.body

        token, level = auth.login('teacher', password)
        assert level == 'full'
        state = auth.session(token, touch=False)
        first = check_status(token, 200)
        assert first == {'scope': state['scope'], 'remaining_seconds': 1800}
        now += 65
        assert check_status(token, 200)['remaining_seconds'] == 1735
        check_status(token, 403, state['scope'])
        assert check_status(token, 200)['remaining_seconds'] == 1735
        assert check_status(token, 200, state['csrf']) == first
        now += 1799
        assert check_status(token, 200)['remaining_seconds'] == 1
        now += 1
        check_status(token, 401)
        next_token, _ = auth.login('teacher', password)
        assert check_status(next_token, 200)['scope'] != state['scope']
        check_status(next_token, 403, state['csrf'])
        store.set_grant('teacher', 'lab57', allowed=False)
        check_status(next_token, 401)


if __name__ == '__main__':
    check(Path(sys.prefix))
