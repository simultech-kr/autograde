"""Validate .59 packages, backup restore and .58 → .59 → .58.

Use Python 3.12 -IB with the desktop QA prerequisites or in the offline
Ubuntu arm64 trial VM. Browser checks only run on Mac. The release module's
fixed checksums select package inputs. Use a disposable class.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from http.client import HTTPSConnection
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / 'src')]

import check_operations_release as old
from check_operations_release import (first, account, accounts, seat, board, authenticated, admin_browser,
                                      student_navigation, WIDTHS)
from scripts.portal_update import refresh_release as current

prior = old.current
VERSIONS = {58: prior, 59: current}


def check_student_score(student, course, assignment, scores, *, rollback=False):
    from playwright.sync_api import expect
    from check_installed_menu import _resize

    with old.page_for(student) as page:
        dismiss = page.get_by_role("button", name="나중에 선택하고 닫기")
        page.add_locator_handler(dismiss, lambda: dismiss.click())
        query = urlencode(dict(course_key=course, view="scores", assignment=assignment))
        assert page.goto('/app/student?' + query).ok
        card = page.locator(f'article[data-score-assignment="{assignment}"]')
        expect(card.locator("dl dd")).to_have_text([f"{n} / 100점" for n in scores])
        controls = page.get_by_role('group', name='수업 조회', exact=True)
        if rollback:
            expect(controls).to_have_count(0)
            expect(page.get_by_role('button', name='상태 새로고침')).to_be_visible()
            return
        action = controls.get_by_role('button', name='상태 새로고침')
        expect(action).to_be_visible()
        expect(controls.get_by_role('link', name='이 수업 전체 점수 보기')).to_be_visible()
        for width in WIDTHS:
            _resize(page, width)
            assert controls.evaluate("""element => {
                const [link, refresh] = [...element.children].map(c => c.getBoundingClientRect());
                return document.documentElement.scrollWidth <= innerWidth &&
                    Math.abs(link.y - refresh.y) <= 1 && link.right < refresh.left &&
                    Math.min(link.height, refresh.height) >= 44;
            }""")
        with page.expect_response(lambda r: r.url.endswith(f'/assignments/{assignment}') and
                                  r.request.method == "GET") as event:
            action.click()
        assert event.value.status == 200
        expect(card.locator("dl dd")).to_have_text([f"{n} / 100점" for n in scores])


def probe(root, web, number):
    if number == 58:
        return old.probe(root, web, number)
    assert number == 59 and current.VERSION == 'R10.49.59'
    site = root / '.venv/lib/python3.12/site-packages/autograde'
    source = root / 'source'
    wheel, = (source / 'release').glob('*.whl')
    assert sha256(wheel.read_bytes()).hexdigest() == current.WHEEL
    for name in ('instructor_seat.js', 'instructor_browser.py', 'instructor_sessions.py',
                 'instructor_account_web.py', 'instructor_identity.py', 'instructor_web.py',
                 'instructor_web_api.py', 'platform_http.py', 'operations_portal.py', 'web_tokens.css',
                 'operations_web.py', 'operations_live_browser.py', 'operations_live_view.py',
                 'operations.py', 'student_portal_data.py', 'student_portal_view.py', 'student_registration_web.py', 'student_browser.py'):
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


def trial(args, work):
    install, upgrade, switch = account.install, account.upgrade, account.switch
    fresh = args.mode == 'install'
    target = upgrade.host()
    runner = install if fresh else upgrade
    mac = target == 'macos-arm64'
    assert mac or target == 'ubuntu-arm64'
    starts = [59, 59] if fresh else [58, 58, 59, 58]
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
            status = board(owner.server, owner.cookie)
            assert status['overview']['flow']['label'] == '대기 없음'
            assert status['overview']['request_wait'] == ''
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
                check_student_score(student, course, assignment, scores)
                browser_checks.update(grouped_controls=True, score_refresh=True, flow_status=True)
                browser_checks.update(widths=list(WIDTHS), admin_layouts=len(WIDTHS),
                                      student_layouts=3*len(WIDTHS), same_student_menu=True)
                first.submissions(teacher, course, assignment, 1, scores)
                flow.update(widths=list(first.WIDTHS), scoped_results=scores)
        else:
            assert b'data-faculty-scope=' in overview
            assert checks['starts'][-1]['release'] == prior.VERSION
            assert (root / '.venv/lib/python3.12/site-packages/autograde/operations_live_view.py').is_file()
            board(teacher.server, teacher.cookie, expected=403)
            assert b'student-course-nav' in student.request(f'/courses/{course}/results')
            if mac:
                check_student_score(student, course, assignment, [60, 100], rollback=True)
            else:
                source = root / 'source/web/src/features/student'
                assert '수업 조회' not in (source / 'StudentPortal.tsx').read_text(encoding='utf-8')
                student_navigation(student, course, [60, 100], False)
            flow['old_score_controls_restored'] = True
        return report

    with ExitStack() as stack:
        def register(owner, field, value):
            stack.enter_context(patch.object(owner, field, value))

        register(account, 'VERSIONS', VERSIONS)
        register(seat.assets, '_route', seat.seat_route)
        register(upgrade, 'COMPACT_RELEASES', (*upgrade.COMPACT_RELEASES, 58, 59))
        for driver in (install, switch, upgrade):
            register(driver, 'compact_release', VERSIONS.__getitem__)
        for key, fn in (('_proxy', observed_proxy), ('verify_recovered', observed_recovery),
                        ('_portal_navigation', observed_navigation), ('_course', observed_course)):
            register(runner, key, fn)
        if mac and fresh:
            register(first.capacity, '_activate_member', observed_activation)
            register(first.institution, '_submit_with_progress', observed_submit)
        assert upgrade.reviewed_pair(59) == (prior, current) and current.WHEEL != prior.WHEEL
        selected = account.inputs(args.media, work, 59, args.edition, target)
        if fresh:
            stage = work / 'install'
            stage.mkdir()
            report = install.run_trial(stage, selected)
        else:
            account.inputs(args.media, work, 58, args.edition, target)
            update = args.media / f'Autograde-Portal-Update-{current.VERSION}' / current.UPDATE
            options = SimpleNamespace(media=work, release=59, cache_release=58, edition=args.edition,
                                      operator_status=True, interruptions=True, update=update,
                                      sha256=current.DELIVERIES[current.UPDATE])
            report = switch.run(options, work)
    assert [p['release'] for p in checks['starts']] == [VERSIONS[i].VERSION for i in starts]
    assert checks['admin']['grant_from_backup'] and checks['faculty_history_denied'] == 403
    assert flow['after_restore_or_upgrade'] == 1 and guard['stale_session'] == 401
    if not fresh:
        assert flow['old_score_controls_restored']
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
