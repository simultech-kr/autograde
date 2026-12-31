"""Additional HTTPS assertions for the .55 account trial. Only the disposable class is used."""
from hashlib import sha256
from http.client import HTTPSConnection
from http.cookies import SimpleCookie
from pathlib import Path
import re
from urllib.parse import urlsplit

LOGIN = '/instructor/login'
SESSION = 'autograde_instructor_session'
ENTRY = 'autograde_instructor_entry'
ACCOUNTS = '/instructor/accounts'
HISTORY = ACCOUNTS + '?view=history'
WIDTHS = (1366, 1101, 1100, 768, 390, 320)
TABS = ['계정 생성', '담당 분반 관리', '계정별 담당 분반', '계정 변경', '관리 이력']


def _origin(web):
    url = urlsplit(web.public_base_url)
    assert url.scheme == 'https' and url.netloc == f'127.0.0.1:{url.port}' and url.port
    assert not (url.path or url.query or url.fragment)
    return url


def _login_cookie(headers, number):
    # Require exactly the anonymous form cookie, no session cookie on .55.
    raw, = headers.get_all('Set-Cookie', [])
    jar = SimpleCookie(raw)
    expected, path = (ENTRY, LOGIN) if number == 55 else (SESSION, '/')
    assert list(jar) == [expected]
    token = jar[expected]
    assert token.value and token['path'] == path and not token['domain']
    assert token['secure'] and token['httponly'] and token['samesite'].lower() == 'strict'
    if number == 55:
        assert token['max-age'] == '600'
    return dict(path=path, split=number == 55, strict=True, secure=True, http_only=True)


def probes(root, web, number, spec):
    """Compare deployed code, installed wheel and an anonymous response during each live start."""
    assert number in (54, 55) and spec.VERSION == f'R10.49.{number}'
    root = Path(root)
    source = root / 'source'
    site = root / '.venv/lib/python3.12/site-packages/autograde'
    wheel, = (source / 'release').glob('*.whl')
    assert sha256(wheel.read_bytes()).hexdigest() == spec.WHEEL
    deploy = (source / 'scripts/deploy/deploy.py').read_bytes()
    for module in ('instructor_account_web', 'instructor_sessions', 'operations_portal', 'platform_http'):
        name = module + '.py'
        assert (site / name).read_bytes() == (source / 'src/autograde' / name).read_bytes()
    history = site / 'instructor_account_history.py'
    assert history.exists() == (number == 55)
    if number == 55:
        assert history.read_bytes() == (source / 'src/autograde' / history.name).read_bytes()
    name, path = (ENTRY, LOGIN) if number == 55 else (SESSION, '/')
    fragment = f"'{name}', '{path}', 'strict')".encode()
    assert b'_login_cookie(headers, ' + fragment in deploy
    assert b'_cookie(headers, secure, ' + fragment in (site / 'operations_portal.py').read_bytes()
    url = _origin(web)
    conn = HTTPSConnection(url.hostname, url.port, timeout=20, context=web.demo_tls_context)
    try:
        conn.request('GET', LOGIN)
        with conn.getresponse() as reply:
            assert reply.status == 200 and b'action="/instructor/login"' in reply.read()
            cookie = _login_cookie(reply.headers, number)
    finally:
        conn.close()
    return dict(release=spec.VERSION, deploy_sha256=sha256(deploy).hexdigest(), cookie=cookie,
                installed_sources_matched=True, wheel_sha256=spec.WHEEL)


def verify_teacher(teacher):
    html = teacher.request('/instructor/account')
    assert b'class="ag-primary"' in html and b'/instructor/accounts' not in html
    denied = teacher.request(HISTORY, expected=(403,))
    assert b'id="account-history"' not in denied and b'role="table"' not in denied


def _measure(page):
    from check_installed_menu import _layout, _resize
    from playwright.sync_api import expect

    expect(page.locator('.account-tabs a')).to_have_text(TABS)
    frames = []
    for width in WIDTHS:
        _resize(page, width)
        compact = width <= 1100
        toggle = page.locator('.ag-task-menu summary')
        if compact:
            expect(toggle).to_be_visible()
            toggle.click()
        nav = _layout(page, width, 'header .ag-primary a, header .course-switch select, '
                      'header .course-switch button, header .ag-utility summary')
        side = _layout(page, width, '.ag-task-menu nav a[data-task]')
        assert len(side['rows']) >= 10
        if compact:
            toggle.click()
        tabs = _layout(page, width, '.account-tabs a')
        frames.append((nav, side, tabs))
    _resize(page, WIDTHS[0])
    return frames


def _steps(page, origin, course, password):
    from playwright.sync_api import expect

    assert page.goto(origin + ACCOUNTS).ok
    expect(page.locator('.ag-primary a')).to_have_text(['담당 수업', '교과목·분반 관리', '서버·실습실 운영'])
    before = _measure(page)
    # The synthetic grant was issued by CLI before the backup or upgrade.
    # Reauthentication must fail before any grant mutation is attempted.
    grant = page.locator('#grant-course form')
    grant.locator('[name=username]').select_option('faculty')
    grant.locator('[name=course_key]').select_option(course)
    grant.locator('[name=current_password]').fill(password)
    grant.locator('[name=factor]').fill('invalid')
    with page.expect_response(lambda r: r.request.method == 'POST' and r.url == origin + ACCOUNTS) as result:
        grant.locator('button').click()
    assert result.value.status == 401
    expect(page.locator('main [role=alert]')).to_be_visible()
    assert grant.locator('[name=username]').input_value() == 'faculty'
    assert grant.locator('[name=course_key]').input_value() == course
    for name in ('current_password', 'factor'):
        assert not grant.locator(f'[name={name}]').input_value()
    assert password not in page.content()
    assert _measure(page) == before
    page.get_by_role('link', name='담당 분반 관리 다시 시도').click()
    expect(page.locator('#course-grants h2')).to_be_in_viewport()
    page.get_by_role('link', name='faculty 계정 이력 보기').click()
    expect(page.locator('#history-results')).to_contain_text('담당 교수 (faculty)')
    assert _measure(page) == before
    form = page.locator('#account-history form')
    form.locator('[name=group]').select_option('grants')
    form.locator('button').click()
    rows = page.locator('#account-history tbody tr')
    expect(rows).to_have_count(1)
    for text in ('담당 분반 추가', '서버 운영자', '담당 교수', 'Python 입문', '01분반'):
        expect(rows).to_contain_text(text)
    assert 'group=grants' in page.url and 'faculty' not in page.url
    assert _measure(page) == before
    tab = page.context.new_page()
    try:
        assert tab.goto(origin + LOGIN).ok
        expect(tab).to_have_url(origin + '/instructor')
    finally:
        tab.close()
    assert page.reload().ok
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text('담당 분반 추가')
    page.locator('[data-parent-link]').first.click()
    expect(page).to_have_url(origin + ACCOUNTS)
    assert _measure(page) == before


def administrator(teacher, state):
    """Use the administrator authenticated by the ordinary restored-class test."""
    assert _origin(teacher.server)
    html = teacher.request(HISTORY + '&group=grants')
    assert b'id="account-history"' in html and '담당 분반 추가'.encode() in html
    assert b'<small>faculty</small>' in html
    assert 'Python 입문'.encode() in html and b'+09:00' in html
    result = dict(grant_from_backup=True, local_time_verified=True)
    import sys
    if sys.platform != 'darwin':
        return result
    from playwright.sync_api import sync_playwright
    origin = teacher.server.public_base_url
    key, value = teacher.cookie.split('=', 1)
    assert key == SESSION and re.fullmatch('[a-zA-Z0-9_-]{43}', value)
    errors = []

    def restrict(route):
        request = route.request
        if request.url.startswith(origin + '/') and (request.method == 'GET' or
                (request.method == 'POST' and request.url == origin + ACCOUNTS)):
            route.continue_()
        else:
            errors.append('unexpected request')
            route.abort()

    with sync_playwright() as pw, pw.chromium.launch(channel='chrome', chromium_sandbox=True) as browser:
        with browser.new_context(service_workers='block', ignore_https_errors=True, locale='ko-KR') as ctx:
            ctx.set_default_timeout(12000)
            ctx.route('**/*', restrict)
            ctx.on('weberror', lambda _: errors.append('page error'))
            ctx.on('response', lambda r: errors.append('server error') if r.status >= 500 else None)
            ctx.add_cookies([dict(url=origin, name=key, value=value, secure=True, httpOnly=True, sameSite='Strict')])
            _steps(ctx.new_page(), origin, state.course, state.owner)
            assert not errors
            result['browser'] = dict(chrome=browser.version, widths=list(WIDTHS), layouts=5 * len(WIDTHS),
                                     stable_menu=True, reauth_error=401, selected_fields_preserved=True,
                                     secrets_cleared=True, history_filtered=True, login_tab_preserved=True)
    return result
