"""Run a local Chrome against disposable instructor accounts, including MFA.
Capture only the account menu, a warning and a signed-out screen.
"""
import json
import sys
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'tests/integration'), str(ROOT / 'tests/isolated')]

from check_instructor_account_access import login
from autograde.instructor_sessions import totp
from test_instructor_browser_auth import browser_http
from test_instructor_web import setup


def ended(page, base):
    expect(page.locator('html')).to_have_attribute('data-faculty-guard', 'ended')
    expect(page.locator('[data-faculty-entry]')).to_be_visible()
    expect(page.locator('input,main,code,pre,[href^="otpauth:"]')).to_have_count(0)
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    for _ in range(3):
        page.keyboard.press('Escape')
        expect(page.locator('dialog[data-faculty-curtain]:modal')).to_be_visible()
    expect(page.locator('[data-faculty-entry]')).to_have_attribute('href', '/instructor/login')


def trial(browser, base, store, clock, output):
    errors = []
    with browser.new_context(service_workers='block') as ctx:
        ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith(base + '/') else r.abort())
        ctx.on('weberror', lambda _error: errors.append('page'))
        page = ctx.new_page()
        page.on('console', lambda msg: errors.append('csp') if 'Content Security Policy' in msg.text else None)
        page.clock.install()
        login(page, base, 'teacher')
        expect(page.locator('details.ag-utility')).to_be_visible()
        account = page.locator('.ag-utility')
        account.locator('summary').click()
        menu = account.locator('nav')
        for theme, width in (('light', 1366), ('dark', 375), ('light', 320)):
            page.emulate_media(color_scheme=theme)
            page.set_viewport_size(dict(width=width, height=800))
            bounds = menu.bounding_box()
            assert bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= width
            buttons = menu.locator('a,button').evaluate_all('items=>items.map(x=>x.getBoundingClientRect().toJSON())')
            assert len(buttons) == 4 and all(x['height'] >= 44 for x in buttons)
            assert len({round(x['x']) for x in buttons}) == 1
            assert all(b['top'] >= a['bottom'] for a, b in zip(buttons, buttons[1:]))
            if width != 320:
                menu.screenshot(path=output / f'menu-{width}.png')
        account.locator('summary').click()
        sent = []
        path = base + '/instructor/session/status'
        page.on('request', lambda req: sent.append(req.method) if req.url == path else None)
        # Simulate a suspended machine. The timer and server clock jump together.
        clock[0] += 1690
        with page.expect_response(path) as check:
            page.clock.fast_forward(1690000)
        assert check.value.status == 200 and sent == ['GET']
        warning = page.locator('[data-faculty-idle]')
        expect(warning).to_be_visible()
        for theme, width in (('light', 1366), ('dark', 375), ('light', 320)):
            page.emulate_media(color_scheme=theme)
            page.set_viewport_size(dict(width=width, height=800))
            bounds = warning.bounding_box()
            assert bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= width
            assert warning.locator('button').bounding_box()['height'] >= 44
            # The notification is isolated from any account data.
            warning.screenshot(path=output / f'warning-{width}.png')
        with page.expect_response(path) as activity:
            warning.get_by_role('button', name='계속 사용').click()
        assert sent == ['GET', 'POST'] and activity.value.status == 200
        expect(warning).to_be_hidden()
        clock[0] += 1800
        with page.expect_response(path) as expired:
            page.clock.fast_forward(1800000)
        assert expired.value.status == 401
        ended(page, base)
        page.screenshot(path=output / 'expired-320.png')
        assert sent == ['GET', 'POST', 'GET']
        page.close()

        # A setup key must not be readable after sign-out from another tab.
        mfa = ctx.new_page()
        login(mfa, base, 'owner')
        mfa.get_by_role('button', name='인증 앱 등록 시작').click()
        expect(mfa.locator('code')).to_be_visible()
        peer = ctx.new_page()
        peer.goto(base + '/instructor/account')
        peer.locator('main form[action="/instructor/logout"] button').click()
        expect(peer.locator('form[action="/instructor/login"]')).to_be_visible()
        mfa.bring_to_front()
        ended(mfa, base)
        mfa.close()

        login(peer, base, 'owner')
        peer.get_by_role('button', name='인증 앱 등록 시작').click()
        code = totp(peer.locator('code').inner_text(), int(clock[0]) // 30)
        peer.locator('input[name=factor]').fill(code)
        peer.locator('form[action$="/mfa/confirm"] button').click()
        assert peer.locator('pre').inner_text().count('RC-') == 8
        other = ctx.new_page()
        other.goto(base + '/instructor')
        peer.bring_to_front()
        expect(peer.locator('pre')).to_be_visible()
        other.locator('.ag-utility summary').click()
        other.locator('[data-faculty-logout]').click()
        expect(other.locator('form[action="/instructor/login"]')).to_be_visible()
        peer.bring_to_front()
        ended(peer, base)
        # No navigation or activity after a permission change on the server.
        # The autonomous check must also tear down a read-only user's view.
        reader = ctx.new_page()
        reader.clock.install()
        login(reader, base, 'reader')
        expect(reader.locator('[data-faculty-logout]')).to_have_count(1)
        store.set_grant('reader', 'come2201', allowed=False)
        clock[0] += 61
        with reader.expect_response(path) as revoked:
            reader.clock.fast_forward(61000)
        assert revoked.value.status == 401
        ended(reader, base)
        assert not errors, errors
    return dict(browser=browser.version, mode='loopback-http', clock='simulated',
                menu_widths=[1366, 375, 320], warning_widths=[1366, 375, 320], before_timeout_seconds=110, activity=sent,
                expired_status=401, setup_removed=True, recovery_removed=True, revoked_reader_status=401,
                page_errors=errors)


def main():
    if not __debug__:
        raise RuntimeError('Use assertions')
    parser = ArgumentParser()
    parser.add_argument('out', type=Path)
    out = parser.parse_args().out
    out.mkdir(mode=0o700, parents=False, exist_ok=False)
    with TemporaryDirectory() as tmp:
        with closing(browser_http.__wrapped__(setup.__wrapped__(Path(tmp)), Path(tmp))) as fixture:
            server, web, store = next(fixture)
            base = f'http://127.0.0.1:{server.server_port}'
            server.public_base_url = server.facade.web_url = web.web_url = base
            clock = [int(store.browser.clock())]
            store.browser.clock = lambda: clock[0]
            with sync_playwright() as kit:
                with kit.chromium.launch(channel='chrome', chromium_sandbox=True) as browser:
                    report = trial(browser, base, store, clock, out)
    (out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(report)


if __name__ == '__main__':
    main()
