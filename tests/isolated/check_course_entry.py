"""Check instructor entry points against a synthetic, loopback Python portal."""
from argparse import ArgumentParser
from contextlib import contextmanager
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'tests/integration')]

from autograde import course_admin, instructor_assignment_catalog
from autograde.operations import OperationsService
from autograde.operations_readiness import ClassroomReadiness
from autograde.platform_state import utc_iso
from autograde.student_registration import StudentRegistration
import test_assignment_participation as ledger
from test_assignment_participation import COURSE, NOW, enrolled, participation
from test_course_portal import cookie, request
from test_instructor_browser_auth import browser_http, login
from test_instructor_ux import release
from test_instructor_web import BASE, WEB, setup

WIDTHS = (320, 390, 640, 768, 1024, 1121, 1280, 1366)
ROOM = BASE + '/classroom'
API = '/instructor/api/v1/courses/' + COURSE + '/classroom'
BOARD = BASE + '?view=board'
SERVICE = '[data-testid=course-service-check]'
LESSONS = '[data-testid=course-lessons]'
TASKS = ('participation_a', 'participation_b')
NAMES = ('정수의 합과 조건문', '공공 자전거 대여 기록에서 출퇴근 시간대의 평균 이용 시간 계산하기')
PRIVATE = 'synthetic-internal.invalid'


@contextmanager
def portal(scratch):
    data = setup.__wrapped__(scratch)
    _, state, *_ = data
    store = StudentRegistration(state)
    students = ('20260001', '20260002', '20260003')
    store.upload_eligibility(COURSE, ('student_key\n' + '\n'.join(students) + '\n').encode())
    for key in students:
        account = store.register(key, 'synthetic-passphrase')
        store.request_course(account, COURSE)
        code = store.issue_token(COURSE, key, 'activate', actor='teacher', reason='Synthetic identity check')
        store.activate_token(account, code['token'])
    register = state.register_bundle_assignment_release

    def titled(**kw):
        kw['title'] = dict(zip(TASKS, NAMES, strict=True))[kw['assignment_id']]
        return register(**kw)

    with patch.object(state, 'register_bundle_assignment_release', titled), \
            patch.object(ledger, 'enrolled', lambda state, key: enrolled(state, '20260' + key)):
        _, _, service, _, _, latest, _ = participation.__wrapped__(data)
    # The synthetic IDE enrollment fixture resets the course password on import.
    for key in students:
        store.change_password(store.account(key), 'synthetic-passphrase', 'synthetic-password-2')
    state.transition_bundle_submission(latest.submission_id, 'queued', at=NOW)
    state.transition_bundle_submission(latest.submission_id, 'infra_failed', at=NOW,
                                       failure_code='synthetic', failure_message='Synthetic test')
    fixed = NOW + timedelta(minutes=30)
    calls = []

    def probe(url, expected, *, timeout):
        calls.append(expected)
        raise ConnectionError(PRIVATE)

    with contextmanager(browser_http.__wrapped__)(data, scratch) as (server, web, _), \
            patch.object(instructor_assignment_catalog, 'utc_iso', return_value=utc_iso(fixed)), \
            patch.object(course_admin, 'utc_iso', return_value=utc_iso(fixed)):
        web.dashboard_service = lambda key: service
        readiness = ClassroomReadiness(public_web_url=WEB, public_api_url='https://' + PRIVATE,
                                       probe=probe, now=lambda: fixed)
        web.operations = OperationsService(web.assignments.paths, workers=[SimpleNamespace(healthy=True)],
                                           readiness=readiness)
        status, headers, _ = login(server, 'teacher')
        assert status == 303
        yield server, cookie(headers), web, state, readiness, calls


def layout(page, selector, width, theme):
    page.set_viewport_size(dict(width=width, height=940))
    page.emulate_media(color_scheme=theme)
    problems = page.evaluate("""selector => {
        const errors = [];
        if (document.documentElement.scrollWidth > innerWidth + 1) errors.push('page width');
        for (const el of document.querySelectorAll(selector)) {
            const parts = [el, ...el.querySelectorAll('a,button,h3,h4,p')].filter(e => e.offsetWidth);
            for (const part of parts) {
                const r = part.getBoundingClientRect();
                if ((part.clientWidth && part.scrollWidth > part.clientWidth + 1) ||
                    r.right > innerWidth + 1 || r.left < -1) errors.push(part.tagName);
            }
            const links = [...el.querySelectorAll('a,button')].filter(e => e.offsetWidth);
            const boxes = links.map(a => a.getBoundingClientRect());
            for (const [i, b] of boxes.entries()) {
                if (Math.min(b.height, b.width) < 43.9) errors.push('target size ' + i);
                if (boxes.slice(i + 1).some(q => Math.min(q.right,b.right)-Math.max(b.left,q.left)>1 &&
                        Math.min(q.bottom,b.bottom)-Math.max(q.top,b.top)>1)) errors.push('overlap ' + i);
            }
        }
        const luminance = value => {
            const [r,g,b] = value.match(/[0-9.]+/g).slice(0,3).map(c => c/255)
                 .map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
            return .2126*r + .7152*g + .0722*b;
        };
        for (const el of document.querySelectorAll('[data-testid=course-service-check] :is(strong,time,p)')) {
            let parent = el;
            while (parent && getComputedStyle(parent).backgroundColor === 'rgba(0, 0, 0, 0)')
                parent=parent.parentElement;
            const bg = luminance(parent ? getComputedStyle(parent).backgroundColor : 'rgb(255,255,255)');
            const fg = luminance(getComputedStyle(el).color);
            const ratio = (Math.max(bg,fg) + .05) / (Math.min(bg,fg) + .05);
            if (!(ratio >= 4.5)) errors.push([el.tagName, 'contrast', ratio]);
        }
        return errors;
    }""", selector)
    assert not problems, (selector, width, theme, problems)


def capture(page):
    # Keep the full inspection area in one viewport to avoid scroll stitching.
    page.set_viewport_size(dict(width=page.viewport_size['width'], height=3200))
    page.evaluate('scrollTo(0,0)')
    bounds = page.evaluate("""selectors => {
        const rects = selectors.map(s => document.querySelector(s).getBoundingClientRect());
        const l = Math.max(0, Math.floor(Math.min(...rects.map(b => b.left))) - 10);
        const r = Math.min(innerWidth, Math.ceil(Math.max(...rects.map(b => b.right))) + 10);
        const t = Math.floor(Math.min(...rects.map(b => b.top))) - 6;
        return { x: l, y: t + scrollY, width: r-l, height: Math.ceil(Math.max(...rects.map(b => b.bottom))) - t + 8 };
    }""", [SERVICE, LESSONS])
    assert bounds['y'] + bounds['height'] <= page.viewport_size['height']
    return page.screenshot(clip=bounds, animations='disabled')


def scenario(browser, env):
    server, session, web, state, readiness, calls = env
    errors, images, snapshots = [], {}, []

    def get(path):
        status, headers, body = request(server, path, cookie=session)
        assert headers['Cache-Control'] == 'no-store'
        return status, headers, body

    def local(route):
        req = route.request
        url = urlsplit(req.url)
        if req.url == WEB + '/instructor/session/status' and req.method in ('GET', 'POST'):
            form = dict(parse_qsl(req.post_data)) if req.method == 'POST' else None
            status, _, body = request(server, url.path, method=req.method, cookie=session, data=form, origin=WEB)
            if status != 200:
                errors.append('session check')
            return route.fulfill(status=status, content_type='application/json', body=body)
        if req.method == 'GET' and req.url.startswith(WEB + '/'):
            if url.path == API + '/events':
                # The first data read is real. Streaming is outside this check.
                return route.fulfill(status=204)
            if url.path in (BASE, ROOM, BASE + '/overview/live', API):
                status, headers, body = get(req.url[len(WEB):])
                if url.path == API:
                    snapshots.append(json.loads(body)['selected_assignment_id'])
                if status == 200:
                    allowed = {k: v for k, v in headers.items() if k.lower() in
                               ('content-type', 'content-security-policy', 'cache-control', 'x-content-type-options')}
                    return route.fulfill(status=status, headers=allowed, body=body)
        errors.append((req.method, url.path))
        return route.abort()

    context = browser.new_context(service_workers='block', reduced_motion='reduce', locale='ko-KR')
    try:
        context.route('**/*', local)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on('pageerror', lambda exc: errors.append(type(exc).__name__))
        page.goto(WEB + BASE)
        panel = page.locator(SERVICE)
        expect(panel).to_be_visible()
        before = panel.inner_text()
        assert not calls and "점검 전" in before
        assert readiness.start()
        deadline = time.monotonic() + 5
        while readiness.snapshot({})['checking']:
            assert time.monotonic() < deadline
            time.sleep(.01)
        probes = list(calls)
        assert probes
        page.reload()
        expect(panel).to_be_visible()
        expect(panel).to_contain_text('확인 필요')
        expect(panel).to_contain_text('기관 관리자에게 서버 점검을 요청')
        assert PRIVATE not in page.content()
        assert not page.locator('a[href^="/instructor/operations"]').count()
        expect(page.get_by_test_id('course-start')).to_contain_text('이용 가능 3명')
        rows = page.locator(LESSONS + ' li')
        expect(rows).to_have_count(2)
        for i, assignment in enumerate(TASKS):
            row = rows.nth(i)
            expect(row.locator('h4')).to_have_text(NAMES[i])
            assert '미제출 2명' in row.inner_text() and '전체 제출 1명' in row.inner_text()
            assert ('처리 오류 1명' if i == 0 else '채점·공개 대기 1명') in row.inner_text()
            link = row.get_by_role('link', name=NAMES[i] + ' 실습 교실 열기', exact=True)
            target = ROOM + '?assignment_id=' + assignment
            expect(link).to_have_attribute('href', target)
            status, headers, _ = get(target)
            assert status == 303 and headers['Location'] == '/app/classroom?course_key=' + COURSE + '&assignment_id=' + assignment
        for theme in ('light', 'dark'):
            for width in WIDTHS:
                layout(page, SERVICE + ',' + LESSONS, width, theme)
                if (width, theme) in ((1366, 'light'), (390, 'dark')):
                    images[f'overview-{width}.png'] = capture(page)

        # Clicking still works if the administrator turns off Next after page load.
        web.next_ui_policy = lambda: frozenset()
        rows.nth(0).locator('.lesson-actions a[href*="/classroom?"]').click()
        expect(page.locator('[data-cr-assignment]')).to_have_value(TASKS[0])
        expect(page.locator('.cr-card')).to_have_count(3)
        expect(page.locator('[data-cr-summary] strong').last).to_have_text('1명')
        page.goto(WEB + BOARD)
        room_links = page.locator('[data-board-list] .cb-room')
        expect(room_links).to_have_count(2)
        page.locator('[data-board-pause]').click()
        release(state, assignment_id='extra_lab', due_at=NOW + timedelta(days=12))
        page.locator('[data-board-refresh]').click()
        expect(room_links).to_have_count(3)
        for i, assignment in enumerate((*TASKS, 'extra_lab')):
            expect(room_links.nth(i)).to_have_attribute('href', ROOM + '?assignment_id=' + assignment)
        for theme in ('light', 'dark'):
            for width in WIDTHS:
                layout(page, '[data-course-board]', width, theme)
        page.locator('[data-board-present]').click()
        expect(page.locator('[data-board-list] .cb-room:visible')).to_have_count(0)
        page.keyboard.press('Escape')
        expect(page.locator('[data-board-list] .cb-room:visible')).to_have_count(3)
        room_links.last.click()
        expect(page.locator('[data-cr-assignment]')).to_have_value('extra_lab')
        expect(page.locator('[data-cr-summary] strong').last).to_have_text('0명')
        assert snapshots == [TASKS[0], 'extra_lab']
        assert probes == calls and not errors, errors
        return images
    finally:
        context.close()


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not __debug__ or args.output.exists() or args.output.is_symlink():
        parser.error('Use assertions and a new output directory.')
    with TemporaryDirectory() as tmp:
        with portal(Path(tmp).resolve()) as env, sync_playwright() as driver:
            browser = driver.chromium.launch(channel='chrome', chromium_sandbox=True)
            try:
                images = scenario(browser, env)
                version = browser.version
            finally:
                browser.close()
    assert not Path(tmp).exists()
    summary = dict(passed=True, browser=version, synthetic=True, production_approved=False,
                   next_redirects=2, next_rendered=False, classic_snapshots=2, streaming_checked=False,
                   overview_links=2, board_after_refresh=3, board_presentation_links=0, role='instructor', service_text_contrast_minimum=4.5,
                   readiness_probe='simulated_failure', additional_probes_on_view=0, external_requests=0,
                   widths=WIDTHS, themes=['light', 'dark'], temporary_removed=True,
                   images={name: sha256(data).hexdigest() for name, data in images.items()})
    args.output.mkdir(mode=0o700)
    for name, body in images.items():
        (args.output / name).write_bytes(body)
    (args.output / 'overview.json').write_text(json.dumps(summary, sort_keys=True, indent=2) + '\n')
    print('Verified instructor entry links, readiness and layout.')


if __name__ == '__main__':
    main()
