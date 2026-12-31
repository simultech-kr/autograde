"""Validate .60 installations, backup restoration and .59 → .60 → .59.

Run as a regular user with Python 3.12 -IB on a disposable Apple Silicon host.
The offline Ubuntu guest uses HTTPS and installed files without a browser.
Read the pinned test artifacts from --media, never an existing installation.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from http.client import HTTPSConnection
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / 'src')]

import check_mac_refresh_release as prior_trial
from check_mac_refresh_release import check_student_score
from check_operations_release import (first, account, accounts, seat, board, authenticated, admin_browser,
                                      student_navigation, WIDTHS)
from scripts.portal_update import field_release as current

prior = prior_trial.current
VERSIONS = {59: prior, 60: current}
RESTORE_FILES = ('backup_reports.py', 'restore_counts.py', 'recovery_report.py')
COUNTS = '백업 이후 정식 제출 기록'


def check_backup_baseline(status):
    # Both paths verified a fresh .60 snapshot before reopening. This check
    # is before the third submission. An unknown baseline is not zero.
    rows = status['overview']['health']
    health = dict(rows)
    assert len(health) == len(rows)
    assert health[COUNTS] == '접수 0건 · 채점 0건 · 공개 0건'
    assert health['백업 안내'] == '정식 제출 기록에 변화가 없습니다.'


def check_faculty(teacher, overview, number):
    info = teacher.request('/instructor/api/v1/bootstrap')['principal']
    assert info['mode'] == 'personal' and info['display_name'] == '담당 교수'
    if number == 60:
        assert info['caption'] == '담당 교수 · 담당 교수자'
        assert ('>' + info['caption'] + '</small>').encode() in overview
        assert '<nav class="portal-navigation" aria-label="수업 메뉴">'.encode() in overview
    else:
        assert number == 59 and 'caption' not in info
        assert '>담당 교수 (faculty) · 담당 교수자</small>'.encode() in overview
        assert '<nav class="portal-navigation" aria-label="교수자 메뉴">'.encode() in overview


def probe(root, web, number):
    site = root / '.venv/lib/python3.12/site-packages/autograde'
    source = root / 'source'
    if number == 59:
        for name in RESTORE_FILES:
            assert not (source / 'src/autograde' / name).exists() and not (site / name).exists()
        return prior_trial.probe(root, web, number)
    assert number == 60 and current.VERSION == 'R10.49.60'
    wheel, = (source / 'release').glob('*.whl')
    assert sha256(wheel.read_bytes()).hexdigest() == current.WHEEL
    for name in (*RESTORE_FILES, 'backup_integrity.py', 'backup_health.py', 'operations_readiness.py',
                 'deployment_backup.py', 'operations_cli.py', 'instructor_navigation.py', 'instructor_portal.py',
                 'instructor_seat.js', 'instructor_browser.py', 'instructor_sessions.py',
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
    starts = [60, 60] if fresh else [59, 59, 60, 59]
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
            check_backup_baseline(status)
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
            check_faculty(teacher, overview, 60)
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
            check_faculty(teacher, overview, 59)
            board(teacher.server, teacher.cookie, expected=403)
            # .59 already has the grouped score controls. A rollback must
            # preserve those controls and the third submission made on .60.
            student_navigation(student, course, [60, 100], mac)
            if mac:
                check_student_score(student, course, assignment, [60, 100])
            flow['prior_faculty_menu_restored'] = True
        return report

    with ExitStack() as stack:
        def register(owner, field, value):
            stack.enter_context(patch.object(owner, field, value))

        register(account, 'VERSIONS', VERSIONS)
        register(seat.assets, '_route', seat.seat_route)
        register(upgrade, 'COMPACT_RELEASES', (*upgrade.COMPACT_RELEASES, 59, 60))
        for driver in (install, switch, upgrade):
            register(driver, 'compact_release', VERSIONS.__getitem__)
        for key, fn in (('_proxy', observed_proxy), ('verify_recovered', observed_recovery),
                        ('_portal_navigation', observed_navigation), ('_course', observed_course)):
            register(runner, key, fn)
        if fresh and mac:
            register(first.capacity, '_activate_member', observed_activation)
            register(first.institution, '_submit_with_progress', observed_submit)
        assert upgrade.reviewed_pair(60) == (prior, current) and current.WHEEL != prior.WHEEL
        selected = account.inputs(args.media, work, 60, args.edition, target)
        if fresh:
            stage = work / 'install'
            stage.mkdir()
            report = install.run_trial(stage, selected)
        else:
            account.inputs(args.media, work, 59, args.edition, target)
            update = args.media / f'Autograde-Portal-Update-{current.VERSION}' / current.UPDATE
            options = SimpleNamespace(media=work, release=60, cache_release=59, edition=args.edition,
                                      operator_status=True, interruptions=True, update=update,
                                      sha256=current.DELIVERIES[current.UPDATE])
            report = switch.run(options, work)
    assert [p['release'] for p in checks['starts']] == [VERSIONS[i].VERSION for i in starts]
    assert checks['admin']['grant_from_backup'] and checks['faculty_history_denied'] == 403
    assert flow['after_restore_or_upgrade'] == 1 and guard['stale_session'] == 401
    if not fresh:
        assert flow['prior_faculty_menu_restored']
    elif mac:
        assert flow['receipts'] == [0, 1, 1] and flow['onboarding']['connected'] == 1
    operations = dict(anonymous=401, teacher=403, administrator=200, logged_out=401,
                      no_store=True, read_only=True, session_scope=True, nonrenewing=True,
                      student_navigation=True, student_scores=[60, 100] if fresh else [100, 60],
                      browser=browser_checks if mac else None, verified_backup_baseline=True, faculty_caption=True)
    report.update(account_checks=checks, course_start=flow, faculty_seat=guard, operations_board=operations)
    return report


if __name__ == '__main__':
    with patch.object(account, 'trial', trial), patch.object(account, 'current', current), \
            patch.object(account, '__doc__', __doc__):
        raise SystemExit(account.main())
