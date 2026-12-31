"""Exercise the standalone student portal using synthetic data, Chrome and loopback."""
from argparse import ArgumentParser
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import check_nextjs_pilot as pilot
from check_student_portal_fixture import STUDENT_KEY, STUDENT_PASSWORD, seed


def measure(page, output):
    top = page.locator('nav[aria-label="학생 메뉴"]')
    tabs = page.locator('nav[aria-label="수업 메뉴"]')
    expect(top).to_have_count(0)
    form = page.locator('form:has(input[name=student_key])')
    form.locator('input[name=student_key]').fill(STUDENT_KEY)
    form.locator('input[name=password]').fill(STUDENT_PASSWORD)
    form.locator('button').first.click()
    expect(top).to_be_visible()
    records, baseline = [], {}
    paths = ['/student', '/student/account', '/student/password']
    paths.extend('/courses/come2201/' + key for key in ('portal', 'assignments', 'materials', 'results', 'privacy'))
    for path in paths:
        response = page.goto(path)
        assert response.ok, (path, response.status)
        if path == '/courses/come2201/assignments':
            with page.expect_response('**/come2201/privacy/dismiss') as dismissal:
                page.locator('[data-privacy-later]').click()
            assert dismissal.value.ok
        expect(top.locator('a')).to_have_text(['내 수업', '수강 선택', '내 계정', '정보 활용 설정'])
        if path.startswith('/courses/'):
            expect(tabs.locator('a')).to_have_text(['실습 과제', '학습 자료', '내 점수'])
        else:
            expect(tabs).to_have_count(0)
        for width in (1920, 1366, 1100, 768, 641, 620, 375, 320):
            page.set_viewport_size(dict(width=width, height=900))
            page.emulate_media(color_scheme='dark' if width in (768, 320) else 'light',
                               forced_colors='active' if width == 620 else 'none')
            page.evaluate('window.scrollTo(0,0)')
            data = page.evaluate("""() => {
                const box = q => [...document.querySelectorAll(q+' a')].map(e => {
                    const {x,y,width,height} = e.getBoundingClientRect();
                    return [x,y,width,height].map(Math.round);
                });
                return {overflow:document.documentElement.scrollWidth - innerWidth,
                        top:box('nav[aria-label="학생 메뉴"]'), tabs:box('nav[aria-label="수업 메뉴"]')};
            }""")
            assert data['overflow'] == 0, (path, width, data)
            for key in ('top', 'tabs'):
                if not data[key]:
                    continue
                expected = baseline.setdefault((key, width), data[key])
                assert data[key] == expected, (path, width, expected, data)
                assert all(rect[3] >= 44 for rect in data[key])
            if width in (1366, 320) and path.endswith('/assignments'):
                page.screenshot(path=output / f'python-{width}.png')
            records.append(dict(path=path, width=width, **data))
    page.goto('/student')
    selected = top.locator('a[aria-current]')
    for i, anchor in enumerate(('', 'course-catalog', 'account-settings', 'privacy-settings')):
        top.locator('a').nth(i).click()
        expected = ['내 수업', '수강 선택', '내 계정', '정보 활용 설정'][i]
        expect(selected).to_have_text([expected])
        if anchor:
            expect(page.locator('#' + anchor)).to_be_visible()
            assert page.url.endswith('#' + anchor)
            page.reload()
            expect(selected).to_have_text([expected])
    page.go_back()
    expect(selected).to_have_text(['내 계정'])
    return records


def check_deadlines(page, output):
    for width, height in ((320, 900), (320, 480), (640, 640), (768, 480), (1366, 900)):
        page.set_viewport_size(dict(width=width, height=height))
        page.goto('/courses/come2201/assignments')
        choices = page.locator('label.assignment-choice')
        expect(choices.first).to_be_visible()
        assert choices.count() > 1
        for label in (choices.first, choices.last):
            label.evaluate("el => el.scrollIntoView({block:'center'})")
            label.locator('input').check()
            expect(page.locator('.claim-action button')).to_be_enabled()
            deadline = label.locator('small').first
            expect(deadline).to_contain_text('마감:')
            assert deadline.evaluate("""el => {
                const rect = el.getBoundingClientRect();
                const button = document.querySelector('.claim-action').getBoundingClientRect();
                return rect.top >= 0 && rect.bottom <= Math.min(innerHeight, button.top);
            }"""), (width, height)
        if width == 320 and height == 480:
            page.screenshot(path=output / 'last-deadline.png')
    page.locator('.claim-action button').click()
    expect(page.locator('#claim-code')).to_be_visible()
    page.locator('nav[aria-label="수업 메뉴"]').get_by_role('link', name='내 점수').click()
    expect(page.locator('nav[aria-label="수업 메뉴"] a[aria-current]')).to_have_text(['내 점수'])
    page.locator('form[action$="/logout"] button').click()
    expect(page.locator('[name=password]')).to_be_visible()
    page.goto('/courses/come2201/assignments')
    expect(page.locator('.student-nav')).to_have_count(0)


def main():
    parser = ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run with assertions enabled')
    args.output.mkdir(mode=0o700)
    with TemporaryDirectory(prefix='python-menu-') as root, sync_playwright() as pw:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        origin = pilot.WEB_ORIGIN = pilot.API_ORIGIN = f'http://127.0.0.1:{port}'
        fixture = pilot.PilotFixture(Path(root))
        seed(fixture, scenario='roles')
        with pilot.serving(fixture.portal, origin, port), pw.chromium.launch(channel='chrome', chromium_sandbox=True) as browser:
            context = browser.new_context(base_url=origin, service_workers='block')
            context.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin + '/') else r.abort())
            page = context.new_page()
            page.set_default_timeout(5000)
            errors = []
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.goto('/student')
            rows = measure(page, args.output)
            check_deadlines(page, args.output)
            assert not errors, errors
            report = dict(synthetic=True, chrome=browser.version, rows=rows, deadlineChecks=10)
            (args.output / 'student-geometry.json').write_text(json.dumps(report, indent=2) + '\n')
            print(f'{len(rows)} layouts and 10 deadline checks verified')


if __name__ == '__main__':
    main()
