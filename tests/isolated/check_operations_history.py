"""Use the administrator's actual server templates offline, without accounts or persistent browser state."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_operations_support as support
from autograde import operations_history as history, operations_web
from autograde.instructor_web import InstructorWeb


ORIGIN = 'https://portal.example'
HISTORY = ORIGIN + history.PATH
URL = support.URL
NOW = datetime(2026, 12, 30, 0, 1, 30, tzinfo=timezone.utc)


def check_record(issue):
    def card(key, state='ok', *codes):
        return dict(id=key, state=state, reasons=list(codes), summary='PRIVATE_DATA')

    cards = [
        card('next'), card('workers'), card('backup'), card('exports'),
        card('validation', 'ok', 'python_passed'),
        card('portal', 'error', 'javascript.timeout') if issue else card('portal'),
        card('external', 'error', 'submission_initial.tls_name_mismatch') if issue else card('external'),
    ]
    return history.completed(cards, finished=NOW - timedelta(minutes=4 if issue else 0),
                             elapsed=13.6 if issue else 5.7, with_python=True,
                             durations=dict(next=34, external=446, portal=8000 if issue else 100,
                                            engine=100, image=100, python=4712, exports=30, local=178))


def views(records, checking=False):
    web = SimpleNamespace(
        principal=SimpleNamespace(role='admin', username='demo', display_name='시연 관리자', read_only=False),
        identities=SimpleNamespace(browser_auth=True), assignments=SimpleNamespace(grading_runtime='docker'),
        courses=SimpleNamespace(list_courses=lambda: []),
        operations=SimpleNamespace(readiness=SimpleNamespace(recent_checks=lambda: (records, checking))))
    title, body = operations_web.request(web, 'GET', history.PATH, {}, {})
    document = InstructorWeb._page(web, title, body, current_path=history.PATH).body
    attachment = operations_web.request(web, 'GET', history.PATH + '.txt', {}, {})
    assert 'PRIVATE_DATA' not in document + attachment.body
    return document, attachment


def layout(page, theme, width):
    assert page.evaluate('getComputedStyle(document.documentElement).colorScheme') == theme
    wide = page.evaluate("""() => {
        const list = [document.documentElement, ...document.querySelectorAll(
          '.check-history, .check-history *, .readiness-status-line, .readiness-status-line *')];
        return list.filter(el => el.clientWidth && (el.scrollWidth > el.clientWidth + 1 ||
          el.getBoundingClientRect().left < -1 || el.getBoundingClientRect().right > innerWidth + 1))
          .map(el => [el.tagName, el.className, el.clientWidth, el.scrollWidth])
    }""")
    assert not wide, (theme, width, wide)


def exercise(page, width, theme, shots):
    board, _, _ = support.fixture()
    document, attachment = views((check_record(False), check_record(True)))
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))

    def respond(route):
        req = route.request
        if req.method == 'GET':
            if req.url == HISTORY:
                return route.fulfill(content_type='text/html; charset=utf-8', body=document)
            if req.url == URL:
                return route.fulfill(content_type='text/html; charset=utf-8', body=board)
            if req.url == HISTORY + '.txt':
                return route.fulfill(headers=attachment.headers, body=attachment.body)
        errors.append(req.url)
        route.abort()

    page.route('**/*', respond)
    page.goto(URL)
    link = page.locator('[data-readiness-panel] a', has_text='점검 이력')
    expect(link).to_be_visible()
    layout(page, theme, width)
    link.press('Enter')
    expect(page).to_have_url(HISTORY)
    expect(page.get_by_role('heading', name=history.TITLE, exact=True)).to_be_visible()
    expect(page.locator('a[aria-current="page"][href="/instructor/operations"]')).to_have_count(1)
    expect(page.locator('section.check-history')).to_contain_text('포털 · 정상으로 변경')
    expect(page.locator('a[data-parent-link]')).to_have_attribute('href', support.workers.PATH)
    rows = page.locator('details.check-history')
    expect(rows).to_have_count(2)
    expect(rows.first).to_have_js_property('open', True)
    expect(rows.first).to_contain_text('Python 예제 실채점 통과')
    expect(rows.last).to_have_js_property('open', False)
    layout(page, theme, width)
    if shots and (theme, width) in [('dark', 375), ('light', 1366)]:
        page.screenshot(path=shots / f'checks-{width}.png', full_page=True, animations='disabled')
    rows.last.locator('summary').press('Enter')
    expect(rows.last).to_have_js_property('open', True)
    expect(rows.last.locator('code', has_text='portal.javascript.timeout')).to_be_visible()
    expect(rows.last).to_contain_text('포털 8,000 ms')
    layout(page, theme, width)
    with page.expect_download() as event:
        page.get_by_role('link', name='점검 이력 저장 (TXT)').click()
    item = event.value
    try:
        assert item.suggested_filename == 'autograde-readiness.txt'
        assert item.path().read_bytes() == attachment.body.encode('utf-8')
    finally:
        item.delete()
    document, _ = views([], checking=True)
    page.get_by_role('link', name='이력 새로고침').click()
    expect(page.locator('section.check-history')).to_contain_text('진행 중')
    expect(page.locator('a[href$="history.txt"]')).to_have_count(0)
    layout(page, theme, width)
    page.get_by_role('link', name='수업 준비로 돌아가기').click()
    expect(page).to_have_url(URL + '#classroom-readiness')
    assert not errors, errors


def run(shots=None):
    if not __debug__:
        raise RuntimeError('Run without Python optimization')
    if shots:
        shots.mkdir(mode=0o700, exist_ok=False)
    with sync_playwright() as pw, pw.chromium.launch(channel='chrome', chromium_sandbox=True) as browser:
        for theme in support.THEMES:
            for width in support.WIDTHS:
                page = browser.new_page(offline=True, locale='ko-KR', color_scheme=theme, service_workers='block',
                                        viewport={'width': width, 'height': 1000}, accept_downloads=True)
                try:
                    page.set_default_timeout(4500)
                    exercise(page, width, theme, shots)
                finally:
                    page.close()
        count = len(support.THEMES) * len(support.WIDTHS)
        return dict(passed=True, chrome=browser.version, offline=True, synthetic=True, views=count,
                    widths=support.WIDTHS, themes=support.THEMES, downloads=count, keyboard=True,
                    recovery=True, in_progress=True, production_approved=False)


if __name__ == '__main__':
    print(json.dumps(run(Path(sys.argv[1]) if len(sys.argv) > 1 else None), sort_keys=True, indent=2))
