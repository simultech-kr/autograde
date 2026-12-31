"""Exercise a real authenticated operations page on a disposable loopback server."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'src'), str(ROOT/'tests/unit')]
import test_bundle_platform_state as bundle
from autograde.course_runtime import SharedCourseWorker
from autograde.platform_http import create_server
from autograde.platform_state import PlatformStateStore, ResultPolicy
from scripts.check_operations_fixture import build_fixture


@contextmanager
def classroom():
    with TemporaryDirectory(prefix='operations-loopback-') as root:
        with socket.socket() as port:
            port.bind(('127.0.0.1', 0))
            address = port.getsockname()
        origin = 'http://%s:%d' % address
        facade = build_fixture(Path(root).resolve(), origin)
        ops = facade.instructor.operations
        store = PlatformStateStore(ops.paths.database)
        worker = SharedCourseWorker(store, {}, worker_count=4)
        worker.pool_status = lambda: (True, 4, 4)
        ops.workers = [worker, SimpleNamespace(healthy=True)]
        bundle.NOW = datetime.now(timezone.utc) - timedelta(minutes=12)
        student = bundle.BundleFixture(store, student_key='private-student')
        student.assignment(opens_at=bundle.NOW, due_at=None, result_policy=ResultPolicy.MANUAL)
        for i in (1, 2):
            at = bundle.NOW + timedelta(minutes=i)
            sid = f'private-sub-{i}'
            student.submit(submission_id=sid, receipt_id=f'private-rcpt-{i}', key=f'private-id-{i}',
                           source_digest=str(i)*64, at=at)
            store.transition_bundle_submission(sid, 'queued', at=at)
        store.transition_bundle_submission('private-sub-2', 'running', at=at)
        server = create_server(address, facade, public_base_url=origin)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield origin + '/student/fixture-login', store, ops
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


STATUS = '/instructor/operations/status'
METRICS = '[data-ops-group=metrics] dd'
LINKS = '.ops-links a'


def layouts(page, out):
    widths = (320, 360, 375, 390, 600, 680, 681, 768, 900, 1024, 1050, 1051, 1080, 1280, 1366, 1440, 1920)
    for theme in ('dark', 'light'):
        page.emulate_media(color_scheme=theme)
        for width in widths:
            page.set_viewport_size({'width': width, 'height': 940})
            errors = page.evaluate('''() => {
                const issues = [];
                if (document.documentElement.scrollWidth > innerWidth) issues.push('page width');
                const section = document.querySelector('[data-ops-board]').getBoundingClientRect();
                const buttons = document.querySelectorAll('.ops-links a');
                if (Math.abs(buttons[0].getBoundingClientRect().left - section.left) > 1 ||
                    Math.abs(buttons[buttons.length-1].getBoundingClientRect().right - section.right) > 1) issues.push('menu edges');
                for (const group of ['.ops-links a', '.ops-metrics > div']) {
                  const nodes = [...document.querySelectorAll(group)];
                  const first = nodes[0].getBoundingClientRect();
                  for (const node of nodes) {
                    const box = node.getBoundingClientRect();
                    if (Math.abs(box.width - first.width) > 1 || box.left < 0 || box.right > innerWidth ||
                        box.height < 44 || node.scrollWidth > node.clientWidth + 1) issues.push(group);
                  }
                }
                return issues;
            }''')
            assert not errors, (width, theme, errors)
            if (theme, width) in (('light', 1366), ('dark', 375)):
                page.screenshot(path=out/('desktop.png' if width == 1366 else 'mobile.png'))
    page.set_viewport_size({'width': 1366, 'height': 940})
    return len(widths) * 2


def exercise(page, store, ops, out):
    board = page.locator('[data-ops-board]')
    reload = page.locator('[data-ops-reload]')
    more = page.locator('[data-ops-more]')
    metrics = page.locator(METRICS)
    flow = page.locator('[data-ops-flow]')
    state = page.locator('[data-ops-state]')
    search = page.locator('input[data-seat-search]')
    policy = page.locator('[data-result-key=fixture-seat-02] [data-seat-policy-select]')
    details = page.locator('[data-readiness-card=workers] details')
    active = page.locator('.ops-links [aria-current=location]')
    menu = page.locator('.portal-navigation').text_content()
    labels = page.locator(LINKS).all_inner_texts()
    assert labels == ['채점 현황', '수업 준비', '처리 시간', '서버·백업', '실습실 기기', '설치·지원']
    expect(reload).to_be_visible()
    expect(metrics.nth(0)).to_have_text('1건')
    expect(metrics.nth(2)).to_have_text('1건')
    expect(flow).to_have_text('대기·실행 지연')
    expect(flow).to_have_attribute('data-tone', 'warning')
    expect(page.locator('[data-ops-issue]:visible')).to_have_count(2)
    expect(page.locator('[data-ops-issue=grading_running_long]')).to_be_visible()
    more.click()
    expect(page.locator('[data-ops-issue]:visible')).to_have_count(6)
    for n in (2, 1, 3, 4, 5, 0):
        page.locator(LINKS).nth(n).click()
        expect(active).to_have_text(labels[n])
        anchor = active.get_attribute('href')
        expect(page.locator(anchor)).to_be_in_viewport()
        assert page.locator('.portal-navigation').text_content() == menu
        if anchor == '#operations-support':
            preview = page.locator('details[data-support-preview]')
            preview.locator('summary').press('Enter')
            text = page.locator('#support-summary').input_value()
            assert text.startswith('Autograde 운영 지원 요약') and '설치 기록 없음' in text
            assert 'private-' not in text and 'fixture-' not in text
            with page.expect_download() as event:
                preview.locator('[data-support-save]').click()
            item = event.value
            try:
                assert item.suggested_filename == 'autograde-support.txt'
                assert item.path().read_bytes() == text.encode('utf-8')
            finally:
                item.delete()
            preview.locator('summary').press('Enter')

    page.locator('[data-readiness-card=workers] summary').click()
    search.fill('fixture-seat-02')
    mode = 'next_start' if policy.input_value() == 'on_exit' else 'on_exit'
    policy.select_option(mode)
    policy.focus()
    # A real 15-second interval and real SQLite mutations. No refresh click.
    store.record_bundle_graded_result('private-sub-2', result_id='private-grade-2', score=9, max_score=10,
                                     at=datetime.now(timezone.utc))
    with page.expect_response(lambda r: r.url.endswith(STATUS), timeout=20000) as event:
        store.transition_bundle_submission('private-sub-1', 'running', at=datetime.now(timezone.utc))
    response = event.value
    assert response.ok and 'no-store' in response.headers['cache-control']
    assert all(secret not in response.text() for secret in ('private-', 'report_token', 'csrf', 'fixture_owner'))
    expect(metrics.nth(0)).to_have_text('0건')
    expect(metrics.nth(2)).to_have_text('1건')
    expect(flow).to_have_text('채점 진행 중')
    expect(flow).to_have_attribute('data-tone', 'info')
    expect(page.locator('[data-ops-issue=grading_running_long]')).to_have_count(0)
    expect(page.locator('[data-ops-group=latency] dd').last).to_have_text('1건')
    expect(policy).to_be_focused()
    expect(policy).to_have_value(mode)
    expect(search).to_have_value('fixture-seat-02')
    expect(details).to_have_js_property('open', True)
    expect(more).to_have_attribute('aria-expanded', 'true')
    expect(page.locator('[data-ops-issue]:visible')).to_have_count(4)
    assert page.locator(LINKS).all_inner_texts() == labels
    assert page.locator('.portal-navigation').text_content() == menu
    more.click()
    store.record_bundle_graded_result('private-sub-1', result_id='private-grade-1', score=8, max_score=10,
                                     at=datetime.now(timezone.utc))
    registry, ops.seats = ops.seats, None
    reload.click()
    expect(state).to_contain_text('기기 보고 미확인')
    expect(policy).to_be_disabled()
    expect(metrics.nth(2)).to_have_text('0건')
    expect(flow).to_have_text('결과 공개 대기')
    expect(page.locator('[data-ops-group=latency] dd').last).to_have_text('2건')
    ops.seats = registry
    reload.click()
    expect(policy).to_be_enabled()
    expect(policy).to_have_value(mode)
    page.evaluate('window.scrollTo(0,0)')
    page.screenshot(path=out/'completed.png')

    page.context.set_offline(True)
    expect(state).to_contain_text('오프라인')
    expect(policy).to_be_disabled()
    expect(board).to_have_attribute('data-current', 'false')
    page.context.set_offline(False)
    expect(policy).to_be_enabled()
    expect(policy).to_have_value(mode)
    expect(board).to_have_attribute('data-current', 'true')

    def altered(route, *, actor=False):
        data = route.fetch().json()
        data['inventory']['seats'][0]['label'] = 'untrusted-change'
        data['overview']['metrics'][0][1] = '99건'
        if actor:
            data['scope'] = '0' * 64
        else:
            data['overview']['alerts'][0]['target'] = 'https://invalid.example/'
        route.fulfill(json=data)

    page.route('**' + STATUS, altered, times=1)
    reload.click()
    expect(state).to_contain_text('서버 응답 미확인')
    expect(metrics.nth(0)).to_have_text('0건')
    expect(policy).to_be_disabled()
    reload.click()
    expect(policy).to_be_enabled()
    expect(policy).to_have_value(mode)
    page.route('**' + STATUS, lambda route: altered(route, actor=True), times=1)
    reload.click()
    expect(page.locator('[data-faculty-entry]')).to_be_visible()
    expect(board).to_have_count(0)
    expect(page.locator('#support-summary')).to_have_count(0)
    expect(policy).to_have_count(0)
    assert 'untrusted-change' not in page.locator('body').text_content()


def run(out):
    with classroom() as (login, store, ops), sync_playwright() as pw, pw.chromium.launch(
            channel='chrome', chromium_sandbox=True) as browser:
        origin = urlsplit(login).netloc
        def local_only(route):
            url = urlsplit(route.request.url)
            if url.scheme == 'http' and url.netloc == origin:
                route.continue_()
            else:
                route.abort()

        ctx = browser.new_context(viewport={'width': 1366, 'height': 940}, color_scheme='light',
                                  service_workers='block')
        ctx.route('**/*', local_only)
        page = ctx.new_page()
        page.set_default_timeout(4500)
        errors, requests = [], []
        page.on('pageerror', lambda ex: errors.append(type(ex).__name__))
        page.on('request', lambda req: requests.append((req.method, req.url.split('/', 3)[-1])))
        response = page.goto(login)
        assert response.status == 200 and 'no-store' in response.headers['cache-control']
        count = layouts(page, out)
        exercise(page, store, ops, out)
        assert not errors, errors
        calls = [(m, p) for m, p in requests if p.startswith('instructor/operations')]
        assert calls.count(('GET', 'instructor/operations')) == 1
        assert all(m == 'GET' and p in {'instructor/operations', STATUS[1:], 'instructor/operations/readiness/status'}
                   for m, p in calls), calls
        ctx.close()
        static = browser.new_page(java_script_enabled=False)
        static.route('**/*', local_only)
        static.goto(login)
        expect(static.locator('[data-ops-reload]')).to_be_hidden()
        expect(static.locator('[data-ops-more]')).to_be_hidden()
        expect(static.locator('[data-ops-issue]:visible')).to_have_count(4)
        expect(static.locator('noscript a[href="/instructor/operations"]')).to_be_visible()
        expect(static.locator(METRICS).nth(2)).to_have_text('0건')
        static.locator('details[data-support-preview] summary').click()
        expect(static.locator('#support-summary')).to_be_visible()
        expect(static.locator('[data-support-save]')).to_be_hidden()
        result = dict(schema='operations-chrome-loopback-v1', chrome=browser.version, layouts=count,
                      seats=8, submissions=2, admin_page_loads=1, operations_writes=0, page_errors=0,
                      passed=['navigation', 'support_download', 'idle_refresh', 'alerts', 'selection_and_focus', 'graded_pending_publication',
                              'registry_outage', 'offline_return', 'invalid_response', 'login_change', 'no_js'])
        (out/'report.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result))


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable assertions to run the browser checks.')
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=False)
    run(destination)
