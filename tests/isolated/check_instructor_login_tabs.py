"""Exercise the current faculty login page in a clean local Chrome profile.

Use a QA Python with pytest and Playwright. All accounts and sessions are synthetic.
"""
from contextlib import closing
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'tests/integration')]

from autograde.instructor_account_web import LOGIN_COOKIE, LOGIN_PATH
from autograde.instructor_sessions import COOKIE
from test_instructor_browser_auth import browser_http, PASSWORD
from test_instructor_web import setup


def exercise(browser, base, username):
    target = '/instructor/account' if username == 'owner' else '/instructor'
    with browser.new_context(service_workers='block') as ctx:
        ctx.route('**/*', lambda route: route.continue_() if route.request.url.startswith(base + '/') else route.abort())
        first, second = ctx.new_page(), ctx.new_page()
        first.goto(base + LOGIN_PATH)
        second.goto(base + LOGIN_PATH)
        assert not ctx.cookies(base + '/instructor')
        entry, = ctx.cookies(base + LOGIN_PATH)
        assert entry['name'] == LOGIN_COOKIE and entry['path'] == LOGIN_PATH
        assert entry['httpOnly'] and entry['sameSite'] == 'Strict'
        for page, name in ((first, username), (second, 'reader')):
            page.locator('input[name=username]').fill(name)
            page.locator('input[name=password]').fill(PASSWORD)
        first.get_by_role('button', name='로그인').click()
        expect(first).to_have_url(base + target)
        session, = ctx.cookies(base + LOGIN_PATH)
        assert session['name'] == COOKIE and session['path'] == '/'
        # The stale tab lost its entry cookie when the other login succeeded.
        with second.expect_response(lambda res: res.url == base + LOGIN_PATH) as response:
            second.get_by_role('button', name='로그인').click()
        assert response.value.status == 403
        expect(second.get_by_role('alert')).to_contain_text('다른 탭')
        expect(second.locator('form')).to_have_count(0)
        second.get_by_role('link', name='로그인 상태 확인하기').click()
        expect(second).to_have_url(base + target)
        first.reload()
        expect(first).to_have_url(base + target)
        assert ctx.cookies(base + LOGIN_PATH) == [session]
        return {'stale_post_status': 403, 'login_reopened': target, 'original_tab_preserved': True}


def main():
    if not __debug__:
        raise RuntimeError('Run with assertions enabled')
    with TemporaryDirectory() as temp:
        with closing(browser_http.__wrapped__(setup.__wrapped__(Path(temp)), Path(temp))) as fixture:
            server, web, _ = next(fixture)
            base = f'http://127.0.0.1:{server.server_port}'
            server.public_base_url = server.facade.web_url = web.web_url = base
            with sync_playwright() as kit:
                with kit.chromium.launch(channel='chrome', chromium_sandbox=True) as browser:
                    print(json.dumps({u: exercise(browser, base, u) for u in ('teacher', 'owner')}))


if __name__ == '__main__':
    main()
