"""Measure the authentication and retry screens on loopback with synthetic users only."""
from argparse import ArgumentParser
from contextlib import closing
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'tests/integration')]
from autograde.instructor_sessions import totp
from test_instructor_browser_auth import browser_http, PASSWORD
from test_instructor_web import setup


WIDTHS = (320, 375, 390, 544, 545, 768, 1100, 1101, 1366, 1920)
ACCOUNT = '/instructor/account'
LAYOUT = """() => {
    const controls = [...document.querySelectorAll('a, button, input:not([type=hidden])')]
        .filter(x => x.getClientRects().length);
    const rects = [...document.querySelectorAll(
        '.access-bar, .ag-primary, .portal-navigation, .instructor-header, .access-bar a, main h1, main h2:first-child'
    )].filter(e => e.closest('section') === null).map(e => {
        const r = e.getBoundingClientRect();
        return [r.x + scrollX, r.y + scrollY, r.width, r.height].map(Math.round);
    });
    return {
        brandX: Math.round(document.querySelector('.access-bar span,.instructor-brand-mark').getBoundingClientRect().left),
        extra: document.documentElement.scrollWidth - innerWidth,
        small: controls.filter(e=>e.closest('main form, .access-bar') && e.getBoundingClientRect().height < 43).length,
        outside: controls.filter(e=>e.closest('main, .access-bar') &&
            (e.getBoundingClientRect().right > innerWidth + 1 || e.getBoundingClientRect().left < -1)).length,
        rects
    };
}"""


def measure(page, name, output, *, capture=False):
    snapshots = {}
    for theme in ('light', 'dark'):
        page.emulate_media(color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size(dict(width=width, height=868))
            state = page.evaluate(LAYOUT)
            assert not any(state[k] for k in ('extra', 'small', 'outside')), (name, theme, width, state)
            gutter = 16 if width <= 640 else 24
            assert state['brandX'] == max(0, (width - 1600) // 2) + gutter, (name, theme, width, state)
            snapshots[theme, width] = state['rects']
            # Never save setup keys, entered credentials or recovery codes.
            if capture and (theme, width) in (('light', 1366), ('dark', 390)):
                assert name in ('login', 'confirm-retry', 'password-retry')
                assert page.locator('code,pre,a[href^="otpauth:"]').count() == 0
                assert page.locator('main form input:not([type=hidden])').evaluate_all(
                    'inputs => inputs.every(input => !input.value)')
                page.screenshot(path=output / f'{name}-{width}.png')
    page.set_viewport_size(dict(width=390, height=868))
    page.emulate_media(color_scheme='light')
    return snapshots


def login(page, base, username):
    page.goto(base + '/instructor/login')
    page.locator('[name=username]').fill(username)
    page.locator('[name=password]').fill(PASSWORD)
    page.get_by_role('button', name='로그인', exact=True).click()


def attempt(page, form, action, code):
    with page.expect_response(lambda r: r.url.endswith(action) and r.request.method == 'POST') as response:
        form.locator('button').click()
    assert response.value.status == code


def run(browser, base, store, out):
    with browser.new_context(service_workers='block') as ctx:
        ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith(base + '/') else r.abort())
        page = ctx.new_page()
        page.goto(base + '/instructor/login')
        start = measure(page, 'login', out, capture=True)
        login(page, base, 'owner')
        expect(page.locator('[data-parent-link]')).to_have_attribute('href', '/')
        measure(page, 'enroll', out)
        page.get_by_role('button', name='인증 앱 등록 시작').click()
        key = page.locator('code').inner_text()
        before = measure(page, 'confirm', out)
        current = int(store.browser.clock()) // 30
        invalid = next(f'{i:06}' for i in range(10) if f'{i:06}' not in
                       {totp(key, t) for t in range(current - 2, current + 3)})
        form = page.locator('form[action="/instructor/account/mfa/confirm"]')
        form.locator('input[name=factor]').fill(invalid)
        attempt(page, form, '/mfa/confirm', 401)
        expect(page.get_by_role('alert')).to_be_visible()
        assert key not in page.content() and invalid not in form.locator('input[name=factor]').input_value()
        assert measure(page, 'confirm-retry', out, capture=True) == before
        form.locator('input[name=factor]').fill(totp(key, int(store.browser.clock()) // 30))
        attempt(page, form, '/mfa/confirm', 200)
        assert page.locator('pre').inner_text().count('RC-') == 8
        measure(page, 'recovery', out)
        page.get_by_role('link', name='수업 관리로 이동').click()
        expect(page).to_have_url(base + '/instructor')
        ctx.clear_cookies()
        login(page, base, 'teacher')
        page.goto(base + ACCOUNT)
        signed_in = measure(page, 'personal', out)
        change = page.locator('form[action="/instructor/account/password"]')
        change.locator('[name=current_password]').fill(PASSWORD)
        change.locator('[name=new_password]').fill(PASSWORD + '1')
        change.locator('[name=confirm_password]').fill(PASSWORD + '2')
        attempt(page, change, '/password', 400)
        expect(page.get_by_role('alert')).to_be_visible()
        assert measure(page, 'password-retry', out, capture=True) == signed_in
        page.get_by_role('link', name='비밀번호 변경 다시 시도').click()
        expect(change.locator('button')).to_be_in_viewport()
        return dict(widths=WIDTHS, themes=['light', 'dark'], screens=7, checks=7*len(start),
                    retry_fields_blank=True, mfa_retry=401, mfa_confirmed=True, brand_aligned=True,
                    password_mismatch=400, nav_changed=False, overflow=False, chrome=browser.version)


def main():
    if not __debug__:
        raise RuntimeError('Enable assertions')
    parser = ArgumentParser()
    parser.add_argument('out', type=Path)
    out = parser.parse_args().out
    out.mkdir(mode=0o700, parents=False, exist_ok=False)
    with TemporaryDirectory() as tmp:
        with closing(browser_http.__wrapped__(setup.__wrapped__(Path(tmp)), Path(tmp))) as fixture:
            server, web, store = next(fixture)
            base = f'http://127.0.0.1:{server.server_port}'
            server.public_base_url = server.facade.web_url = web.web_url = base
            with sync_playwright() as kit:
                with kit.chromium.launch(channel='chrome', chromium_sandbox=True) as browser:
                    result = run(browser, base, store, out)
    (out / 'access.json').write_text(json.dumps(result, indent=2) + '\n')
    print(result)


if __name__ == '__main__':
    main()
