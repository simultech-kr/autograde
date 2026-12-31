"""Exercise the instructor's server-side copy in Chrome on a disposable local Python classroom."""
import argparse
from base64 import b64encode
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts'), str(Path(__file__).resolve().parent)]
from section_lesson import NEXT_YEAR, PRIVATE, TITLE, prepare, verify_copy
from autograde.instructor_identity import InstructorIdentityStore
from demo_python_class import classroom
from faculty_live import IMAGE, certificate_flag


CATALOG = {'q': '자전거', 'visibility': 'draft', 'page': '1'}


def check_url(page, path, **extra):
    url = urlsplit(page.url)
    assert url.path == path
    params = parse_qs(url.query)
    for key, value in (CATALOG | extra).items():
        assert params.get(key) == [value], key


def check_privacy(page):
    html = page.content()
    assert not any(value in html for value in PRIVATE)
    assert not page.locator('input[type=file]').count()


def capture(page, output, name):
    check_privacy(page)
    for width, height, theme in ((1366, 900, 'light'), (320, 760, 'dark')):
        page.set_viewport_size({'width': width, 'height': height})
        page.emulate_media(color_scheme=theme, reduced_motion='reduce')
        page.evaluate('document.fonts.ready')
        # Reset the interaction viewport before capturing a single full-height frame. Chrome
        # can otherwise repeat a tile after focusing a date input on the narrow viewport.
        page.mouse.move(0, 0)
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (name, width)
        panel = page.locator('.course-transfer')
        assert panel.evaluate("""el => [el, ...el.querySelectorAll(
          'section, form, button, .transfer-route > div, .transfer-item, a.ui-action'
        )].every(n => n.scrollWidth <= n.clientWidth + 1)"""), (name, width)
        page.set_viewport_size({'width': width, 'height': page.evaluate('document.documentElement.scrollHeight')})
        page.screenshot(path=output / f'{name}-{width}.png', animations='disabled')
        page.set_viewport_size({'width': width, 'height': height})


def sign_in(page, origin, password):
    from autograde.instructor_sessions import COOKIE

    assert page.goto(origin + '/instructor/login').ok
    login = page.locator('form[action="/instructor/login"]')
    login.locator('[name=username]').fill('teacher')
    login.locator('[name=password]').fill(password)
    login.locator('button').click()
    page.wait_for_url(origin + '/instructor')
    session, = [c for c in page.context.cookies(origin) if c['name'] == COOKIE]
    assert session['secure'] and session['httpOnly'] and session['sameSite'] == 'Strict'


def exercise(page, session, accounts, output, password):
    web, _, source, _, _, admin, _ = session
    origin = web.public_base_url
    target, other, original = prepare(admin, source, accounts)
    if accounts.browser_auth:
        sign_in(page, origin, password)
        assert page.goto(origin + '/app?course_key=' + source).ok
        expect(page.get_by_test_id('course-select')).to_have_value(source)
        assert other not in page.content()
    base = f'/courses/{target}/instructor'
    catalog = base + '/assignments'
    transfer = catalog + '/from-course'
    assert page.goto(origin + catalog + '?' + urlencode(CATALOG)).ok
    page.get_by_role('link', name='이전 과제 가져오기', exact=True).first.click()
    check_url(page, catalog + '/import')
    tabs = page.get_by_role('navigation', name='과제 가져오기 방법')
    tabs.get_by_role('link', name='다른 수업에서 가져오기').click()
    check_url(page, transfer)
    select = page.locator('select[name=source]')
    assert select.locator('option').evaluate_all('nodes => nodes.map(n => n.value)') == ['', source]
    assert other not in page.content()
    select.select_option(source)
    page.get_by_role('button', name='과제 보기', exact=True).click()
    check_url(page, transfer, source=source)
    rows = page.locator('[data-source-item]')
    expect(rows).to_have_count(2)
    capture(page, output, 'choose')

    def search(keyword):
        page.locator('input[name=keyword]').fill(keyword)
        page.locator('.transfer-picker').get_by_role('button', name='검색', exact=True).click()
        check_url(page, transfer, source=source, keyword=keyword)

    search('일치하지 않음')
    expect(rows).to_have_count(0)
    expect(page.locator('.course-transfer')).to_contain_text('일치하는 과제가 없습니다.')
    search('대여료')
    expect(rows).to_have_count(1)
    review = rows.get_by_role('link', name='내용 확인 · ' + TITLE)
    review.click()
    check_url(page, transfer, source=source, keyword='대여료', item=original['draft_id'])
    panel = page.locator('.course-transfer')
    form = page.locator('form[data-form-kind=course-transfer]')
    due = form.locator('[name=due_at]')
    confirm = form.locator('[name=confirm]')
    submit = form.get_by_role('button', name='비공개 초안으로 가져오기')
    expect(due).to_have_value('')
    expect(confirm).not_to_be_checked()
    for label in (TITLE, '01분반', '02분반', '테스트 5개', '공개 3개 · 비공개 2개 · 연습 3개', '마감 후', '100점'):
        expect(panel).to_contain_text(label)
    description = panel.locator('.transfer-description')
    expect(description).not_to_be_visible()
    panel.get_by_text('학생용 문제 설명 확인', exact=True).click()
    expect(description).to_be_visible()
    assert description.text_content() == original['description']
    assert not admin.list_drafts(target)
    check_privacy(page)
    panel.get_by_role('link', name='원본 과제 목록으로').click()
    check_url(page, transfer, source=source, keyword='대여료')
    expect(rows).to_have_count(1)
    review.click()
    preview_url = page.url

    deadline = f'{NEXT_YEAR}-03-17T13:50'
    due.fill(deadline)
    confirm.check()
    capture(page, output, 'review')
    # The server must also enforce the deadline when native browser checks are unavailable.
    due.fill('2024-03-17T13:50')
    form.evaluate('f => f.noValidate = true')
    with page.expect_response(lambda r: r.request.method == 'POST') as failed:
        submit.click()
    assert failed.value.status == 400
    assert not admin.list_drafts(target)
    assert urlsplit(page.url).path == transfer
    expect(panel.get_by_role('alert')).to_contain_text('현재 시각 이후')
    expect(due).to_have_value('2024-03-17T13:50')
    for name, value in CATALOG.items():
        expect(form.locator(f'input[name={name}]')).to_have_value(value)
    check_privacy(page)
    expect(confirm).not_to_be_checked()
    due.fill(deadline)
    confirm.check()
    with page.expect_response(lambda r: r.request.method == 'POST') as success:
        submit.click()
    assert success.value.status == 303
    page.wait_for_url('**/drafts/**')
    copied = verify_copy(admin, original, target)
    check_url(page, base + '/drafts/' + copied['draft_id'])
    assert not {'source', 'item', 'keyword'} & parse_qs(urlsplit(page.url).query).keys()
    assert page.reload().ok and len(admin.list_drafts(target)) == 1

    # A bookmarked review must not outlive its source course grant.
    accounts.set_grant('teacher', source, allowed=False)
    denied = page.goto(preview_url)
    if accounts.browser_auth:
        # A grant change revokes existing sessions. Try the same bookmark once authenticated again.
        assert page.url == origin + '/instructor/login'
        sign_in(page, origin, password)
        denied = page.goto(preview_url)
    assert denied.status in (403, 404)
    expect(form).to_have_count(0)
    assert TITLE not in page.content()
    check_privacy(page)
    return {'scoped_courses': True, 'source_candidates': 2, 'tests': len(copied['tests']),
            'points': sum(t['weight'] for t in copied['tests']), 'new_private_drafts': 1,
            'invalid_date_status': failed.value.status, 'redirect': success.value.status,
            'revoked_review_status': denied.status,
            'new_enrollments': 0, 'desktop': '1366 light', 'mobile': '320 dark'}


def check(image, evidence, next_dir=None):
    # A local classroom must never accidentally use a configured remote daemon.
    if os.environ.get('DOCKER_HOST') or not subprocess.check_output(
            ['docker', 'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'],
            text=True, timeout=10).startswith('unix:///'):
        raise SystemExit('Use a local Docker Desktop context with its preloaded runner image.')
    evidence.mkdir(mode=0o700, parents=True, exist_ok=False)
    proxy, options = None, {}
    if next_dir:
        from autograde.asgi_server import create_asgi_server
        from classroom_https import ClassroomHTTPS, check_portal

        proxy = ClassroomHTTPS(image, 'native', next_dir, http_server='uvicorn-asgi')
        options = dict(proxy=proxy, server_factory=create_asgi_server)
    with TemporaryDirectory(prefix='transfer-accounts-') as tmp:
        accounts = InstructorIdentityStore(Path(tmp) / 'identities.sqlite', browser_auth=bool(proxy))
        accounts.initialize()
        accounts.create('operator', '운영 담당', 'admin', secrets.token_urlsafe(32))
        password = secrets.token_urlsafe(32)
        accounts.create('teacher', '실습 담당', 'instructor', password)
        accounts.check_ready()
        with classroom(image, identities=accounts, **options) as session, sync_playwright() as pw:
            origin = session[0].public_base_url
            scheme = 'https' if proxy else 'http'
            assert re.fullmatch(scheme + r'://127\.0\.0\.1:[0-9]+', origin)
            flags = ['--no-proxy-server']
            if proxy:
                assert proxy.configured_factory is create_asgi_server
                readiness = check_portal(*session[:2])
                flags.append(certificate_flag(proxy))
            errors = []

            def local(route):
                if not route.request.url.startswith(origin + '/'):
                    errors.append('external')
                    return route.abort()
                if proxy:
                    return route.continue_()
                auth = 'Basic ' + b64encode(('teacher:' + password).encode()).decode()
                return route.continue_(headers={**route.request.headers, 'Authorization': auth})

            with pw.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True, args=flags) as browser:
                context = browser.new_context(locale='ko-KR', timezone_id='Asia/Seoul',
                                              service_workers='block', accept_downloads=False)
                context.route('**/*', local)
                context.on('weberror', lambda _: errors.append('script'))
                context.on('response', lambda r: errors.append(r.status) if r.status >= 500 else None)
                page = context.new_page()
                page.on('download', lambda _: errors.append('download'))
                page.set_default_timeout(9000)
                record = exercise(page, session, accounts, evidence, password)
                assert not errors, errors
                record.update(chrome=browser.version, downloads=0, external_requests=0, server_errors=0,
                              scheme=scheme, browser_auth=accounts.browser_auth)
                if proxy:
                    record.update(nginx=proxy.nginx, transport=proxy.http_server, readiness=readiness)
        assert not session[5].paths.root.exists()
        if proxy:
            assert not proxy.ca_path.exists()
    (evidence / 'result.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    print('Verified private cross-course Python assignment copy, schedule and roster separation.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--image', default=IMAGE, help='Exact local Python grading runner digest')
    parser.add_argument('--evidence', type=Path, required=True, help='New evidence directory')
    parser.add_argument('--https-next-dir', type=Path,
                        help='Exercise native Nginx, ASGI and a disposable built Next.js web directory')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Assertions required')
    check(args.image, args.evidence, args.https_next_dir)
