"""Rehearse the issued .57 installation + restore or .56 → .57 → .56 on loopback.

Run with python3.12 -IB in the desktop QA environment, or from the Ubuntu
guest without browser packages. Earlier installers and their tests stay frozen.
"""
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from hashlib import sha256
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
import runpy
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / 'src')]

import check_start_release as first
import check_menu_fit_assets as assets
from recovered_python_class import _teacher
from scripts.portal_update import session_release as current

account, accounts, prior = first.account, first.accounts, first.current
VERSIONS = {56: prior, 57: current}
STATUS = '/instructor/session/status'
API = '/instructor/api/v1'
legacy_route = assets._route


def seat_route(build, route, component):
    # The client boundary moved to the route page when both dashboards
    # started using the same session hook. Inspect only that route's files.
    boundaries = {'page': 'InstructorDashboard', 'classroom/page': 'ClassroomDashboard'}
    if route not in boundaries or not (build.parent / 'src/app/useFacultySession.ts').is_file():
        return legacy_route(build, route, component)
    assert component == boundaries[route]
    js, css = legacy_route(build, route, 'src/app/' + route)
    assets._contains(js, b'data-faculty-logout', b'/instructor/session/status', b'session_remaining_seconds')
    return js, css


def session(web, cookie='', *, csrf=None, expected=200):
    """Use the installed Nginx, and retain no headers or session identifiers."""
    dest = accounts._origin(web)
    headers = {'Cookie': cookie} if cookie else {}
    payload = None
    if csrf is not None:
        payload = urlencode(dict(csrf=csrf)).encode()
        headers.update({'Origin': web.public_base_url, 'Content-Type': 'application/x-www-form-urlencoded'})
    conn = HTTPSConnection(dest.hostname, dest.port, timeout=20, context=web.demo_tls_context)
    try:
        conn.request('GET' if payload is None else 'POST', STATUS, payload, headers)
        with conn.getresponse() as reply:
            assert reply.status == expected
            assert 'Set-Cookie' not in reply.headers and 'Location' not in reply.headers
            assert 'no-store' in reply.headers['Cache-Control']
            assert reply.headers['Content-Type'].startswith('application/json')
            body = json.loads(reply.read())
    finally:
        conn.close()
    if expected != 200:
        assert 'error' in body and not {'scope', 'remaining_seconds'}.intersection(body)
        return
    assert set(body) == {'scope', 'remaining_seconds'} and re.fullmatch('[a-f0-9]{64}', body['scope'])
    assert type(body['remaining_seconds']) is int and 0 < body['remaining_seconds'] <= 1800
    return body


def probe(root, web, number):
    if number == 56:
        return first.probe(root, web, number)
    assert number == 57 and current.VERSION == 'R10.49.57'
    site = root / '.venv/lib/python3.12/site-packages/autograde'
    source = root / 'source'
    wheel, = (source / 'release').glob('*.whl')
    assert sha256(wheel.read_bytes()).hexdigest() == current.WHEEL
    for name in ('instructor_seat.js', 'instructor_browser.py', 'instructor_sessions.py',
                 'instructor_account_web.py', 'instructor_identity.py', 'instructor_web.py',
                 'instructor_web_api.py', 'platform_http.py', 'operations_portal.py', 'web_tokens.css'):
        assert (site / name).read_bytes() == (source / 'src/autograde' / name).read_bytes()
    assert STATUS.encode() in (site / 'instructor_seat.js').read_bytes()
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
    session(web, expected=401)
    deploy = (source / 'scripts/deploy/deploy.py').read_bytes()
    return dict(release=current.VERSION, deploy_sha256=sha256(deploy).hexdigest(), cookie=cookie,
                installed_sources_matched=True, wheel_sha256=current.WHEEL)


@contextmanager
def activity_route(web):
    # Earlier, sealed browser trials permit only GET and their specific test
    # forms. Permit the new same-origin, CSRF-protected activity POST as well.
    from playwright.sync_api import BrowserContext
    original = BrowserContext.route
    origin = web.public_base_url

    def route(ctx, url, handler, **kw):
        if url != '**/*':
            return original(ctx, url, handler, **kw)

        def handle(r):
            req = r.request
            if (req.url == origin + STATUS and req.method == 'POST'
                    and req.headers.get('origin') == origin and re.fullmatch(r'csrf=[A-Za-z0-9_-]{43}', req.post_data or '')):
                return r.continue_()
            return handler(r)
        return original(ctx, url, handle, **kw)

    with patch.object(BrowserContext, 'route', route):
        yield


def browser_trial(web, state, counter, previous_scope):
    """Drive both logout controls and the live classroom on the restored class."""
    from playwright.sync_api import sync_playwright
    from autograde.instructor_sessions import totp
    import check_faculty_turnover as turnover

    demo = runpy.run_path(str(ROOT / 'scripts/demo_python_class.py'))
    owner, _ = _teacher(demo, replace(state, counter=counter), web)
    latest = int(time.time()) // 30
    assert session(web, owner.cookie)['scope'] != previous_scope
    origin = web.public_base_url
    server = SimpleNamespace(origin=origin, admin_user='owner', admin_password=state.owner)
    key, value = owner.cookie.split('=', 1)
    assert key == accounts.SESSION and re.fullmatch('[A-Za-z0-9_-]{43}', value)
    errors = []

    def codes():
        # The preceding login consumed its TOTP. Never replay an MFA value.
        delay = (latest + 1) * 30 - time.time()
        assert delay <= 31
        if delay > 0:
            time.sleep(delay + .1)
        yield totp(state.seed, int(time.time()) // 30)

    def restrict(route):
        req = route.request
        if req.url.startswith(origin + '/') and (req.method == 'GET' or (
                req.method == 'POST' and req.url[len(origin):] in (accounts.LOGIN, STATUS, '/instructor/logout'))):
            return route.continue_()
        errors.append('unexpected request')
        route.abort()

    with TemporaryDirectory() as shots, sync_playwright() as pw, patch.object(turnover, 'NUMBER', '990001'):
        with pw.chromium.launch(channel='chrome', chromium_sandbox=True, args=['--no-proxy-server']) as browser:
            with browser.new_context(base_url=origin, ignore_https_errors=True, service_workers='block',
                                     locale='ko-KR', viewport=dict(width=1366, height=880)) as ctx:
                ctx.set_default_timeout(12_000)
                ctx.route('**/*', restrict)
                ctx.on('weberror', lambda _: errors.append('page error'))
                ctx.on('response', lambda r: errors.append('server error') if r.status >= 500 else None)
                ctx.add_cookies([dict(url=origin, name=key, value=value, secure=True, httpOnly=True, sameSite='Strict')])
                query = '?' + urlencode(dict(course_key=state.course, assignment_id=state.assignment))
                report = turnover.run(turnover.tab(ctx), f'/courses/{state.course}/instructor',
                                      query, server, codes(), Path(shots))
                assert not errors
                report.update(chrome=browser.version)
    session(web, owner.cookie, expected=401)
    return report


def authenticated(owner, csrf):
    """A background read must not keep the installed server alive."""
    web, cookie = owner.server, owner.cookie
    start = session(web, cookie)
    # The installed server throttles the SQLite last-activity write to one
    # per minute. Check on the far side of that boundary with a real clock,
    # otherwise a background touch would be indistinguishable from a read.
    time.sleep(60.25)
    for path in ('/bootstrap', '/classroom/bootstrap'):
        data = owner.request(API + path)
        assert data['session_scope'] == start['scope'] != csrf
        assert data['session_remaining_seconds'] <= start['remaining_seconds'] - 60
    session(web, cookie, csrf=start['scope'], expected=403)
    remaining = session(web, cookie)
    assert remaining['remaining_seconds'] <= start['remaining_seconds'] - 60
    renewed = session(web, cookie, csrf=csrf)
    assert renewed['scope'] == start['scope']
    assert renewed['remaining_seconds'] == 1800
    return cookie, start['scope']


def trial(args, work):
    install, upgrade, switch = account.install, account.upgrade, account.switch
    fresh = args.mode == 'install'
    target = upgrade.host()
    runner = install if fresh else upgrade
    mac = target == 'macos-arm64'
    starts = [57, 57] if fresh else [56, 56, 57, 56]
    checks = {'starts': []}
    flow, seat = {}, {}
    proxy, recover, navigate = runner._proxy, runner.verify_recovered, runner._portal_navigation
    original_course = runner._course
    activate, submit = first.capacity._activate_member, first.institution._submit_with_progress
    assigned = []

    @contextmanager
    def observed_proxy(root, config, env, web):
        number = starts[len(checks['starts'])]
        with proxy(root, config, env, web), ExitStack() as stack:
            checks['starts'].append(probe(root, web, number))
            if mac and number == 57:
                stack.enter_context(activity_route(web))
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
            checks['admin'] = accounts.administrator(owner, state)

        result = recover(state, web, api, inspect_admin=inspect)
        (cookie, scope, counter), = active
        session(web, cookie, expected=401)
        browser = browser_trial(web, state, counter, scope) if mac else None
        seat.update(installed_guard_matched=True, anonymous_status=401, authenticated_status=200, no_store=True,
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
            if mac:
                scores = [60, 100] if fresh else [100, 60]
                first.submissions(teacher, course, assignment, 1, scores)
                flow.update(widths=list(first.WIDTHS), scoped_results=scores)
        else:
            assert b'data-faculty-scope=' not in overview
            assert not (root / '.venv/lib/python3.12/site-packages/autograde/instructor_seat.js').exists()
            flow['old_session_behavior_restored'] = True
        return report

    with ExitStack() as stack:
        def register(owner, field, value):
            stack.enter_context(patch.object(owner, field, value))

        register(account, 'VERSIONS', VERSIONS)
        register(assets, '_route', seat_route)
        register(upgrade, 'COMPACT_RELEASES', (*upgrade.COMPACT_RELEASES, 56, 57))
        for driver in (install, switch, upgrade):
            register(driver, 'compact_release', VERSIONS.__getitem__)
        for key, fn in (('_proxy', observed_proxy), ('verify_recovered', observed_recovery),
                        ('_portal_navigation', observed_navigation), ('_course', observed_course)):
            register(runner, key, fn)
        if mac and fresh:
            register(first.capacity, '_activate_member', observed_activation)
            register(first.institution, '_submit_with_progress', observed_submit)
        assert upgrade.reviewed_pair(57) == (prior, current) and current.WHEEL != prior.WHEEL
        selected = account.inputs(args.media, work, 57, args.edition, target)
        if fresh:
            stage = work / 'install'
            stage.mkdir()
            report = install.run_trial(stage, selected)
        else:
            account.inputs(args.media, work, 56, args.edition, target)
            update = args.media / f'Autograde-Portal-Update-{current.VERSION}' / current.UPDATE
            options = SimpleNamespace(media=work, release=57, cache_release=56, edition=args.edition,
                                      operator_status=True, interruptions=True, update=update,
                                      sha256=current.DELIVERIES[current.UPDATE])
            report = switch.run(options, work)
    assert [p['release'] for p in checks['starts']] == [VERSIONS[i].VERSION for i in starts]
    assert checks['admin']['grant_from_backup'] and checks['faculty_history_denied'] == 403
    assert flow['after_restore_or_upgrade'] == 1 and seat['stale_session'] == 401
    if not fresh:
        assert flow['old_session_behavior_restored']
    elif mac:
        assert flow['receipts'] == [0, 1, 1] and flow['onboarding']['connected'] == 1
    report.update(account_checks=checks, course_start=flow, faculty_seat=seat)
    return report


if __name__ == '__main__':
    with patch.object(account, 'trial', trial), patch.object(account, 'current', current), \
            patch.object(account, '__doc__', __doc__):
        raise SystemExit(account.main())
