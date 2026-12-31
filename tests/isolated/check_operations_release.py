"""Rehearse a .58 install + restore or .57 → .58 → .57 against real loopback HTTPS.

Run under Python 3.12 -IB as a regular user. The same executable serves the
offline Ubuntu trial, which exercises HTTP without the desktop-only browser.
Never point the trial at an existing installation or a school network.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / 'src')]

import check_seat_release as seat
from scripts.portal_update import board_release as current

first, account, accounts, prior = seat.first, seat.account, seat.accounts, seat.current
VERSIONS = {57: prior, 58: current}
PANEL = '/instructor/operations'
BOARD = PANEL + '/status'
WIDTHS = (1366, 1100, 768, 375, 320)
MEMBER = ['내 수업', '수강 선택', '내 계정', '정보 활용 설정']
TASKS = ['실습 과제', '학습 자료', '내 점수']
OPERATIONS = ['채점 현황', '수업 준비', '서버·백업', '실습실 기기']


def board(web, cookie='', *, expected=200):
    dest = accounts._origin(web)
    conn = HTTPSConnection(dest.hostname, dest.port, timeout=20, context=web.demo_tls_context)
    try:
        conn.request('GET', BOARD, headers={'Cookie': cookie} if cookie else {})
        with conn.getresponse() as reply:
            assert reply.status == expected, reply.status
            assert 'Set-Cookie' not in reply.headers and 'Location' not in reply.headers
            if expected == 404:
                return
            assert 'no-store' in reply.headers['Cache-Control']
            assert reply.headers['Content-Type'].startswith('application/json')
            data = json.loads(reply.read())
    finally:
        conn.close()
    if expected != 200:
        assert 'error' in data and not {'scope', 'overview', 'inventory', 'readiness'}.intersection(data)
        return
    assert set(data) == {'schema', 'scope', 'overview', 'inventory', 'readiness'}
    assert data['schema'] == 'autograde-operations-board-v1'
    assert data['inventory']['schema'] == 'autograde-seats-status-v1'
    assert data['readiness']['schema'] == 'autograde-classroom-readiness-v1'
    assert len(data['overview']['metrics']) == 6 and len(data['overview']['listeners']) == 2
    assert data['overview']['health'][0][1] == '4 / 4'
    assert data['overview']['metrics'][4][1] == '2건'
    assert all(token not in json.dumps(data) for token in (cookie.split('=',1)[1], '"csrf"', 'report_token', '990001'))
    return data


def probe(root, web, number):
    if number == 57:
        return seat.probe(root, web, number)
    assert number == 58 and current.VERSION == 'R10.49.58'
    site = root / '.venv/lib/python3.12/site-packages/autograde'
    source = root / 'source'
    wheel, = (source / 'release').glob('*.whl')
    assert sha256(wheel.read_bytes()).hexdigest() == current.WHEEL
    for name in ('instructor_seat.js', 'instructor_browser.py', 'instructor_sessions.py',
                 'instructor_account_web.py', 'instructor_identity.py', 'instructor_web.py',
                 'instructor_web_api.py', 'platform_http.py', 'operations_portal.py', 'web_tokens.css',
                 'operations_web.py', 'operations_live_browser.py', 'operations_live_view.py',
                 'operations.py', 'student_portal_view.py', 'student_registration_web.py', 'student_browser.py'):
        assert (site / name).read_bytes() == (source / 'src/autograde' / name).read_bytes()
    assert seat.STATUS.encode() in (site / 'instructor_seat.js').read_bytes()
    assert b'instructor_seat' in (source / 'web/src/app/useFacultySession.ts').read_bytes()
    dest = accounts._origin(web)
    conn = HTTPSConnection(dest.hostname, dest.port, timeout=20, context=web.demo_tls_context)
    try:
        conn.request('GET', accounts.LOGIN)
        with conn.getresponse() as reply:
            assert reply.status == 200 and b'action="/instructor/login"' in reply.read()
            cookie = accounts._login_cookie(reply.headers, 55)
    finally:
        conn.close()
    seat.session(web, expected=401)
    board(web, expected=401)
    deploy = (source / 'scripts/deploy/deploy.py').read_bytes()
    return dict(release=current.VERSION, deploy_sha256=sha256(deploy).hexdigest(), cookie=cookie,
                installed_sources_matched=True, wheel_sha256=current.WHEEL)


@contextmanager
def page_for(client):
    from playwright.sync_api import sync_playwright

    origin = client.server.public_base_url
    accounts._origin(client.server)
    errors = []

    def local(route):
        req = route.request
        if req.url.startswith(origin + '/') and (req.method == 'GET' or
                (req.method == 'POST' and req.url in (origin + seat.STATUS, origin + '/student/api/privacy/dismiss'))):
            return route.continue_()
        errors.append('out-of-scope request')
        route.abort()

    with sync_playwright() as pw, pw.chromium.launch(channel='chrome', chromium_sandbox=True,
                                                    args=['--no-proxy-server']) as browser:
        with browser.new_context(base_url=origin, service_workers='block', ignore_https_errors=True,
                                 locale='ko-KR', viewport=dict(width=1366, height=940)) as ctx:
            ctx.set_default_timeout(12000)
            ctx.route('**/*', local)
            ctx.on('weberror', lambda _: errors.append('page error'))
            ctx.on('response', lambda r: errors.append('server error') if r.status >= 500 else None)
            key, value = client.cookie.split('=', 1)
            ctx.add_cookies([dict(url=origin, name=key, value=value, secure=True, httpOnly=True)])
            yield ctx.new_page()
            assert not errors


def admin_browser(owner):
    from check_installed_menu import _resize, _layout
    from playwright.sync_api import expect

    with page_for(owner) as page:
        origin = owner.server.public_base_url
        assert page.goto(PANEL).ok
        links = page.locator('.ops-links a')
        expect(links).to_have_text(OPERATIONS)
        reload = page.locator('[data-ops-reload]')
        expect(reload).to_be_visible()
        for width in WIDTHS:
            _resize(page, width)
            rows = _layout(page, width, '.ops-links a')['rows']
            assert max(row[3] for row in rows) - min(row[3] for row in rows) <= 1
        # Require one real scheduled refresh while the page is idle.
        with page.expect_response(lambda r: r.url == origin + BOARD, timeout=20500) as event:
            pass
        assert event.value.status == 200 and event.value.request.method == 'GET'
        expect(page.locator('[data-ops-board]')).to_have_attribute('data-current', 'true')
        for i in (1, 2, 3, 0):
            links.nth(i).click()
            expect(page.locator('.ops-links [aria-current=location]')).to_have_text(OPERATIONS[i])
            expect(page.locator(links.nth(i).get_attribute('href'))).to_be_in_viewport()
        with page.expect_response(lambda r: r.url == origin + BOARD) as event:
            reload.click()
        assert event.value.status == 200
        expect(page.locator('[data-ops-group=metrics] dd').nth(4)).to_have_text('2건')


def student_navigation(student, course, scores, mac):
    results = f'/courses/{course}/results'
    raw = student.request(results).decode()
    assert 'aria-label="학생 메뉴"' in raw and 'aria-label="수업 메뉴"' in raw
    assert 'href="/student/account#account-settings"' in raw and 'href="/student"' in raw
    card = raw.split('<article id="current-', 1)[1].split('</article>', 1)[0]
    assert f'class="portal-score">{scores[0]} / 100점' in card
    assert f'이전 제출 중 최고점</dt><dd>{scores[1]} / 100점' in card
    if not mac:
        return
    from check_installed_menu import _resize, _layout
    from playwright.sync_api import expect

    with page_for(student) as page:
        menus = ['nav[aria-label="학생 메뉴"]', 'nav[aria-label="수업 메뉴"]']
        positions = {}
        for task in ('assignments', 'materials', 'results'):
            assert page.goto(f'/courses/{course}/{task}').ok
            top, tabs = [page.locator(nav + ' a') for nav in menus]
            expect(top).to_have_text(MEMBER)
            assert tabs.all_inner_texts() in (TASKS, TASKS + ['시험지'])
            for width in WIDTHS:
                _resize(page, width)
                layout = [_layout(page, width, nav + ' a')['rows'] for nav in menus]
                assert positions.setdefault(width, layout) == layout
        status = page.locator('article[id^="current-"]')
        expect(status.locator('.portal-score')).to_have_text(f'{scores[0]} / 100점')
        expect(status.locator('div').filter(has_text='이전 제출 중 최고점').locator('dd')).to_have_text(
            f'{scores[1]} / 100점')


def authenticated(owner, csrf):
    web, cookie = owner.server, owner.cookie
    start = seat.session(web, cookie)
    initial = board(web, cookie)
    assert initial['scope'] == start['scope'] != csrf
    # The server only persists touches once per minute. Going past that
    # boundary exposes an accidental renewal by the automatic status read.
    time.sleep(60.25)
    latest = board(web, cookie)
    assert latest['scope'] == start['scope']
    assert initial['readiness']['checked_at'] == latest['readiness']['checked_at']
    for path in ('/bootstrap', '/classroom/bootstrap'):
        data = owner.request(seat.API + path)
        assert data['session_scope'] == start['scope'] != csrf
        assert data['session_remaining_seconds'] <= start['remaining_seconds'] - 60
    seat.session(web, cookie, csrf=start['scope'], expected=403)
    assert seat.session(web, cookie)['remaining_seconds'] <= start['remaining_seconds'] - 60
    renewed = seat.session(web, cookie, csrf=csrf)
    assert renewed['scope'] == start['scope'] and renewed['remaining_seconds'] == 1800
    return cookie, start['scope']


def trial(args, work):
    install, upgrade, switch = account.install, account.upgrade, account.switch
    fresh = args.mode == 'install'
    target = upgrade.host()
    runner = install if fresh else upgrade
    mac = target == 'macos-arm64'
    starts = [58, 58] if fresh else [57, 57, 58, 57]
    checks = {'starts': []}
    flow, guard, browser_checks = {}, {}, {}
    proxy, recover, navigate = runner._proxy, runner.verify_recovered, runner._portal_navigation
    original_course = runner._course
    activate, submit = first.capacity._activate_member, first.institution._submit_with_progress
    assigned = []

    @contextmanager
    def observed_proxy(root, config, env, web):
        number = starts[len(checks['starts'])]
        with proxy(root, config, env, web), ExitStack() as stack:
            checks['starts'].append(probe(root, web, number))
            if mac:
                stack.enter_context(seat.activity_route(web))
            yield

    def observed_course(*a, **kw):
        state = original_course(*a, **kw)
        assigned.append(state.assignment)
        return state

    def observed_activation(demo, teacher, web, course, student, password, csrf):
        assert student == '990001'

        def run(recorder):
            activate(demo, recorder, web, course, student, password, csrf)
        first.enrollment(run, teacher, course, teacher.request, flow)

    def observed_submit(send, client, assignment, bundles, source, teacher, portal, course, phase, *, web=False):
        if phase == 'fresh' and web:
            first.submissions(teacher, course, assignment, 0)
            flow['receipts'] = [0]
        answer = submit(send, client, assignment, bundles, source, teacher, portal, course, phase, web=web)
        if phase == 'fresh':
            assert answer[1]['score'] == (60 if web else 100)
            first.submissions(teacher, course, assignment, 1, None if web else (100, 60))
            flow['receipts'].append(1)
        return answer

    def observed_recovery(state, web, api, *, inspect_admin):
        assert checks['starts'][-1]['release'] == current.VERSION
        active = []

        def inspect(owner, csrf):
            inspect_admin(owner, csrf)
            assert not active
            counter = int(time.time()) // 30
            active.append((*authenticated(owner, csrf), counter))
            if mac:
                admin_browser(owner)
                browser_checks['scheduled_refresh'] = True
            checks['admin'] = accounts.administrator(owner, state)

        result = recover(state, web, api, inspect_admin=inspect)
        (cookie, scope, counter), = active
        seat.session(web, cookie, expected=401)
        board(web, cookie, expected=401)
        browser = seat.browser_trial(web, state, counter, scope) if mac else None
        guard.update(installed_guard_matched=True, anonymous_status=401, authenticated_status=200, no_store=True,
                    nonrenewing_reads=True, renewal_csrf_required=True, stale_session=401, bootstrap_scope_matched=True,
                    old_scope_rejected=True, browser=browser)
        return result

    def observed_navigation(root, teacher, student, course, **kw):
        report = navigate(root, teacher, student, course, **kw)
        overview = teacher.request(f'/courses/{course}/instructor')
        assert b'data-testid="overview-section"' in overview and '접수 1건'.encode() in overview
        assignment, = assigned
        assert f'/submissions?assignment_id={assignment}'.encode() in overview
        if checks['starts'][-1]['release'] == current.VERSION:
            accounts.verify_teacher(teacher)
            checks['faculty_history_denied'] = 403
            flow['after_restore_or_upgrade'] = 1
            assert b'data-faculty-scope=' in overview
            board(teacher.server, teacher.cookie, expected=403)
            scores = [60, 100] if fresh else [100, 60]
            student_navigation(student, course, scores, mac)
            if mac:
                browser_checks.update(widths=list(WIDTHS), admin_layouts=len(WIDTHS),
                                      student_layouts=3*len(WIDTHS), same_student_menu=True)
                first.submissions(teacher, course, assignment, 1, scores)
                flow.update(widths=list(first.WIDTHS), scoped_results=scores)
        else:
            assert b'data-faculty-scope=' in overview
            assert not (root / '.venv/lib/python3.12/site-packages/autograde/operations_live_view.py').exists()
            board(teacher.server, teacher.cookie, expected=404)
            assert b'student-course-nav' not in student.request(f'/courses/{course}/results')
            flow['old_board_behavior_restored'] = True
        return report

    with ExitStack() as stack:
        def register(owner, field, value):
            stack.enter_context(patch.object(owner, field, value))

        register(account, 'VERSIONS', VERSIONS)
        register(seat.assets, '_route', seat.seat_route)
        register(upgrade, 'COMPACT_RELEASES', (*upgrade.COMPACT_RELEASES, 57, 58))
        for driver in (install, switch, upgrade):
            register(driver, 'compact_release', VERSIONS.__getitem__)
        for key, fn in (('_proxy', observed_proxy), ('verify_recovered', observed_recovery),
                        ('_portal_navigation', observed_navigation), ('_course', observed_course)):
            register(runner, key, fn)
        if mac and fresh:
            register(first.capacity, '_activate_member', observed_activation)
            register(first.institution, '_submit_with_progress', observed_submit)
        assert upgrade.reviewed_pair(58) == (prior, current) and current.WHEEL != prior.WHEEL
        selected = account.inputs(args.media, work, 58, args.edition, target)
        if fresh:
            stage = work / 'install'
            stage.mkdir()
            report = install.run_trial(stage, selected)
        else:
            account.inputs(args.media, work, 57, args.edition, target)
            update = args.media / f'Autograde-Portal-Update-{current.VERSION}' / current.UPDATE
            options = SimpleNamespace(media=work, release=58, cache_release=57, edition=args.edition,
                                      operator_status=True, interruptions=True, update=update,
                                      sha256=current.DELIVERIES[current.UPDATE])
            report = switch.run(options, work)
    assert [p['release'] for p in checks['starts']] == [VERSIONS[i].VERSION for i in starts]
    assert checks['admin']['grant_from_backup'] and checks['faculty_history_denied'] == 403
    assert flow['after_restore_or_upgrade'] == 1 and guard['stale_session'] == 401
    if not fresh:
        assert flow['old_board_behavior_restored']
    elif mac:
        assert flow['receipts'] == [0, 1, 1] and flow['onboarding']['connected'] == 1
    operations = dict(anonymous=401, teacher=403, administrator=200, logged_out=401,
                      no_store=True, read_only=True, session_scope=True, nonrenewing=True,
                      student_navigation=True, student_scores=[60, 100] if fresh else [100, 60],
                      browser=browser_checks if mac else None)
    report.update(account_checks=checks, course_start=flow, faculty_seat=guard, operations_board=operations)
    return report


if __name__ == '__main__':
    with patch.object(account, 'trial', trial), patch.object(account, 'current', current), \
            patch.object(account, '__doc__', __doc__):
        raise SystemExit(account.main())
