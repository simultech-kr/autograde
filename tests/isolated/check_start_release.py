"""Exercise .56 fresh installation and replacement, or .55 → .56 → .55.

Use python3.12 -IB with the same prerequisites as check_account_release.
Keep the .55 QA modules sealed. All hooks below are local to this runner.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from http.client import HTTPSConnection
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / 'src')]

import check_account_release as account
import check_installed_accounts as accounts
import institution_capacity as capacity
import test_python_institution_install as institution
from scripts.portal_update import account_release as prior, start_release as current

VERSIONS = {55: prior, 56: current}
WIDTHS = (320, 375, 600, 601, 768, 800, 801, 1100, 1101, 1366)


def probe(root, web, number):
    if number == 55:
        return accounts.probes(root, web, number, prior)
    assert number == 56 and current.VERSION == 'R10.49.56'
    source = root / 'source'
    site = root / '.venv/lib/python3.12/site-packages/autograde'
    wheel, = (source / 'release').glob('*.whl')
    assert sha256(wheel.read_bytes()).hexdigest() == current.WHEEL
    for module in ('instructor_account_web', 'instructor_sessions', 'instructor_account_history',
                   'operations_portal', 'platform_http', 'instructor_course_start', 'instructor_web',
                   'instructor_assignment_catalog', 'student_registration', 'student_membership_api',
                   'student_registration_web'):
        name = module + '.py'
        assert (site / name).read_bytes() == (source / 'src/autograde' / name).read_bytes()
    deploy = (source / 'scripts/deploy/deploy.py').read_bytes()
    fragment = f"'{accounts.ENTRY}', '{accounts.LOGIN}', 'strict')".encode()
    assert b'_login_cookie(headers, ' + fragment in deploy
    assert b'_cookie(headers, secure, ' + fragment in (site / 'operations_portal.py').read_bytes()
    url = accounts._origin(web)
    conn = HTTPSConnection(url.hostname, url.port, timeout=20, context=web.demo_tls_context)
    try:
        conn.request('GET', accounts.LOGIN)
        with conn.getresponse() as reply:
            assert reply.status == 200 and b'action="/instructor/login"' in reply.read()
            # Keep the complete entry-cookie contract introduced in .55.
            cookie = accounts._login_cookie(reply.headers, 55)
    finally:
        conn.close()
    return dict(release=current.VERSION, deploy_sha256=sha256(deploy).hexdigest(), cookie=cookie,
                installed_sources_matched=True, wheel_sha256=current.WHEEL)


@contextmanager
def instructor_page(teacher, course):
    """Observe through the installed proxy, never inject a script or emulate a response."""
    from playwright.sync_api import sync_playwright
    accounts._origin(teacher.server)
    origin = teacher.server.public_base_url
    name, value = teacher.cookie.split('=', 1)
    assert name == accounts.SESSION and re.fullmatch(r'[A-Za-z0-9_-]{43}', value)
    errors = []

    def restrict(route):
        if route.request.url.startswith(origin + '/') and route.request.method == 'GET':
            route.continue_()
        else:
            errors.append('unexpected request')
            route.abort()

    with sync_playwright() as pw, pw.chromium.launch(channel='chrome', chromium_sandbox=True) as browser:
        with browser.new_context(service_workers='block', ignore_https_errors=True, locale='ko-KR',
                                 base_url=origin, viewport=dict(width=1366, height=1000)) as ctx:
            ctx.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True, sameSite='Strict')])
            ctx.set_default_timeout(12_000)
            ctx.route('**/*', restrict)
            ctx.on('weberror', lambda _: errors.append('page error'))
            ctx.on('response', lambda r: errors.append('server error') if r.status >= 500 else None)
            page = ctx.new_page()
            assert page.goto(f'/courses/{course}/instructor').ok
            yield page
            assert not errors


def panel_at(page, step):
    from playwright.sync_api import expect
    label = page.get_by_test_id('overview-section')
    for text in ('Python 입문', '01분반', 'py101'):
        expect(label).to_contain_text(text)
    panel = page.get_by_test_id('course-start')
    expect(panel.locator('li')).to_have_count(5)
    expect(panel.locator('.primary:visible')).to_have_count(1)
    if step:
        expect(panel.locator('li[aria-current=step]')).to_contain_text(step)
    else:
        expect(panel.locator('li[aria-current=step]')).to_have_count(0)
    expect(panel).not_to_contain_text('990001')
    assert 'ACT1-' not in panel.inner_text()
    return panel


def enrollment(activate, teacher, course, issue, evidence):
    """Observe real signup, enrollment and code redemption in the existing HTTP scenario."""
    from playwright.sync_api import expect
    with instructor_page(teacher, course) as page:
        panel = panel_at(page, '수강 연결')
        expect(panel.locator('[data-course-invitation][open]')).to_be_visible()
        expect(panel.locator('[data-copy-notice].primary')).to_be_visible()
        link = panel.locator('[data-handoff-url]').input_value()
        assert link == teacher.server.public_base_url + '/app/student?course_key=' + course
        assert link in panel.locator('[data-handoff-notice]').input_value()
        states = []

        def checkpoint():
            assert page.reload().ok
            check = panel_at(page, '수강 연결').get_by_test_id('course-verification')
            states.append(check.locator('.primary').inner_text())

        def observe(path, **kwargs):
            assert path == f'/courses/{course}/instructor/registrations/code'
            checkpoint()
            response = issue(path, **kwargs)
            checkpoint()
            return response

        activate(SimpleNamespace(request=observe))
        assert states == ['발급 대기 1명', '입력 대기 1명']
        assert page.reload().ok
        expect(panel_at(page, '과제 공개')).to_contain_text('이용 가능 1명')
        evidence['onboarding'] = dict(invitation=True, individual_activation=True, pending=states, connected=1)


def submissions(teacher, course, assignment, count, scores=None):
    from playwright.sync_api import expect
    from check_installed_menu import _resize
    base = f'/courses/{course}/instructor'
    with instructor_page(teacher, course) as page:
        panel = panel_at(page, None if count else '공식 제출')
        expect(panel.locator('li').last).to_contain_text(f'접수 {count}건')
        for width in WIDTHS:
            _resize(page, width)
            assert panel.evaluate("""el => {
              const rows = [...el.querySelectorAll('li')].map(step => step.getBoundingClientRect());
              const column = innerWidth <= 800;
              return document.documentElement.scrollWidth <= innerWidth && rows.every((r,i) =>
                 Math.abs(r.width - rows[0].width) < 1 &&
                 Math.abs(column ? r.x - rows[0].x : r.y - rows[0].y) < 1 &&
                 (!i || (column ? r.top >= rows[i-1].bottom : r.left >= rows[i-1].right)));
            }"""), width
        link = panel.locator('a.primary:visible')
        if not count:
            expect(link).to_have_text('과제 수령 안내 열기')
            expect(link).to_have_attribute('href', base + f'/assignments/{assignment}#student-handoff')
            link.click()
            expect(page.locator('#student-handoff')).to_be_visible()
        else:
            expect(link).to_have_text('최근 제출 결과 확인')
            expect(link).to_have_attribute('href', base + f'/submissions?assignment_id={assignment}')
            if scores:
                link.click()
                row = page.get_by_test_id('result-row').filter(has_text=assignment)
                expect(row).to_have_count(1)
                for field, score in zip(('current-score', 'previous-best'), scores, strict=True):
                    expect(row.get_by_test_id(field).locator('strong')).to_have_text(str(score))


def trial(args, work):
    install, upgrade, switch = account.install, account.upgrade, account.switch
    fresh = args.mode == 'install'
    target = upgrade.host()
    runner = install if fresh else upgrade
    mac = target == 'macos-arm64'
    starts = [56, 56] if fresh else [55, 55, 56, 55]
    checks = {'starts': []}
    flow = {}
    proxy, recover, navigate = runner._proxy, runner.verify_recovered, runner._portal_navigation
    original_course = runner._course
    activate, submit = capacity._activate_member, institution._submit_with_progress
    assigned = []

    @contextmanager
    def observed_proxy(root, config, env, web):
        number = starts[len(checks['starts'])]
        with proxy(root, config, env, web):
            checks['starts'].append(probe(root, web, number))
            yield

    def observed_course(*a, **kw):
        state = original_course(*a, **kw)
        assigned.append(state.assignment)
        return state

    def observed_activation(demo, teacher, web, course, student, password, csrf):
        assert student == '990001'
        def run(recorder):
            activate(demo, recorder, web, course, student, password, csrf)
        enrollment(run, teacher, course, teacher.request, flow)

    def observed_submit(send, client, assignment, bundles, source, teacher, portal, course, phase, *, web=False):
        if phase == 'fresh' and web:
            submissions(teacher, course, assignment, 0)
            flow['receipts'] = [0]
        answer = submit(send, client, assignment, bundles, source, teacher, portal, course, phase, web=web)
        if phase == 'fresh':
            assert answer[1]['score'] == (60 if web else 100)
            submissions(teacher, course, assignment, 1, None if web else (100, 60))
            flow['receipts'].append(1)
        return answer

    def observed_recovery(state, web, api, *, inspect_admin):
        def inspect(owner, csrf):
            inspect_admin(owner, csrf)
            assert 'admin' not in checks
            checks['admin'] = accounts.administrator(owner, state)
        return recover(state, web, api, inspect_admin=inspect)

    def observed_navigation(root, teacher, student, course, **kw):
        report = navigate(root, teacher, student, course, **kw)
        if checks['starts'][-1]['release'] == current.VERSION:
            accounts.verify_teacher(teacher)
            checks['faculty_history_denied'] = 403
            assignment, = assigned
            overview = teacher.request(f'/courses/{course}/instructor')
            assert b'data-testid="overview-section"' in overview and '접수 1건'.encode() in overview
            assert f'/submissions?assignment_id={assignment}'.encode() in overview
            flow['after_restore_or_upgrade'] = 1
            if mac:
                scores = [60, 100] if fresh else [100, 60]
                submissions(teacher, course, assignment, 1, scores)
                flow.update(widths=list(WIDTHS), scoped_results=scores)
        else:
            assert b'data-testid="overview-section"' not in teacher.request(f'/courses/{course}/instructor')
            flow['old_overview_restored'] = True
        return report

    with ExitStack() as stack:
        def register(owner, field, value):
            stack.enter_context(patch.object(owner, field, value))

        register(account, 'VERSIONS', VERSIONS)
        register(upgrade, 'COMPACT_RELEASES', (*upgrade.COMPACT_RELEASES, 55, 56))
        for driver in (install, switch, upgrade):
            register(driver, 'compact_release', VERSIONS.__getitem__)
        for key, fn in (('_proxy', observed_proxy), ('verify_recovered', observed_recovery),
                        ('_portal_navigation', observed_navigation), ('_course', observed_course)):
            register(runner, key, fn)
        if mac and fresh:
            register(capacity, '_activate_member', observed_activation)
            register(institution, '_submit_with_progress', observed_submit)
        assert upgrade.reviewed_pair(56) == (prior, current) and current.WHEEL != prior.WHEEL
        selected = account.inputs(args.media, work, 56, args.edition, target)
        if fresh:
            stage = work / 'install'
            stage.mkdir()
            report = install.run_trial(stage, selected)
        else:
            account.inputs(args.media, work, 55, args.edition, target)
            update = args.media / f'Autograde-Portal-Update-{current.VERSION}' / current.UPDATE
            options = SimpleNamespace(media=work, release=56, cache_release=55, edition=args.edition,
                                      operator_status=True, interruptions=True, update=update,
                                      sha256=current.DELIVERIES[current.UPDATE])
            report = switch.run(options, work)
    assert [p['release'] for p in checks['starts']] == [VERSIONS[i].VERSION for i in starts]
    assert checks['admin']['grant_from_backup'] and checks['faculty_history_denied'] == 403
    assert flow['after_restore_or_upgrade'] == 1
    if not fresh:
        assert flow['old_overview_restored']
    elif mac:
        assert flow['receipts'] == [0, 1, 1] and flow['onboarding']['connected'] == 1
    report.update(account_checks=checks, course_start=flow)
    return report


if __name__ == '__main__':
    # Inherit the exclusive rehearsal lease, private temporary directories,
    # isolated interpreter checks and redacted error output from the .55 runner.
    with patch.object(account, 'trial', trial), patch.object(account, 'current', current), \
            patch.object(account, '__doc__', __doc__):
        raise SystemExit(account.main())
