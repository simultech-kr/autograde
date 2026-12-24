"""Synthetic instructor → student → IDE handoff on both portal deployments."""
import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import runpy
from urllib.parse import urlsplit
import zipfile

import pytest

from classroom_https import ROOT
from test_python_https_classroom import _export, classroom_tls, faculty  # noqa: F401


def test_announcement_next(classroom_tls, request):
    demo, _, session, teacher, base = classroom_tls
    _exercise(request, demo, session, teacher, base, next_portal=True)


def test_announcement_standalone(isolated_image, isolated_runtime, request):
    demo = runpy.run_path(str(ROOT / 'scripts/demo_python_class.py'))
    with demo['classroom'](isolated_image, isolated_runtime) as session:
        web, _, key, password, *_ = session
        auth = 'Basic ' + base64.b64encode(('instructor:' + password).encode()).decode()
        _exercise(request, demo, session, demo['Browser'](web, auth), f'/courses/{key}/instructor',
                  next_portal=False)


def _exercise(request, demo, session, teacher, base, *, next_portal):
    channel = request.config.getoption('--python-editor-browser')
    if not channel:
        pytest.skip('Requires local Chrome and Playwright')
    from playwright.sync_api import sync_playwright, expect

    web, api, course, _, pins, admin, bundles = session
    due = (datetime.now(timezone.utc) + timedelta(days=2)).replace(second=0, microsecond=0)
    assignment = demo['publish'](teacher, base, course, admin, due_at=due.isoformat().replace('+00:00', 'Z'))
    title = admin.state.get_bundle_assignment(assignment).title
    origin = web.public_base_url
    assert urlsplit(origin).hostname == '127.0.0.1'
    release = base + '/assignments/' + assignment
    expected = f'{origin}/app/student?course_key={course}&assignment={assignment}'
    capture = os.environ.get('AUTOGRADE_HANDOFF_PREVIEW')
    errors = []

    def capture_panel(page, panel, name):
        if not capture:
            return
        for width, scheme in [(375, 'dark'), (1280, 'light')]:
            page.set_viewport_size({'width': width, 'height': 920})
            page.emulate_media(color_scheme=scheme)
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            assert panel.evaluate('el => el.scrollWidth <= el.clientWidth + 1')
            panel.screenshot(path=Path(capture) / f'{name}-{width}.png')

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, headless=True)

        def portal():
            context = browser.new_context(locale='ko-KR', ignore_https_errors=next_portal,
                                          viewport={'width': 1280, 'height': 920}, service_workers='block')
            context.route(re.compile('^(?!' + re.escape(origin + '/') + ')'), lambda route: route.abort())
            context.on('weberror', lambda _: errors.append('script'))
            context.on('response', lambda r: errors.append(r.status) if r.status >= 500 else None)
            context.set_default_timeout(11000)
            return context

        try:
            instructor = portal()
            if next_portal:
                name, value = teacher.cookie.split('=', 1)
                instructor.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
            else:
                instructor.route(origin + '/**', lambda r: r.continue_(headers={
                    **r.request.headers, 'Authorization': teacher.authorization}))
            # Exercise success and denial without inspecting or changing the system clipboard.
            page = instructor.new_page()
            page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
              value: {writeText: async text => {
                if (window.deny) throw new Error('permission denied');
                window.written = text;
              }}
            });""")
            assert page.goto(origin + base + '/assignments?visibility=open').ok
            page.locator('a[href$="#student-handoff"]').click()
            page.wait_for_url('**#student-handoff')
            assert urlsplit(page.url).path == release
            panel = page.locator('#student-handoff')
            expect(panel).to_be_in_viewport()
            expect(page.get_by_test_id('case-teach')).to_have_count(0)
            launch = page.get_by_test_id('practice-teach')
            with page.expect_popup() as popup:
                launch.click()
            practice = popup.value
            try:
                expect(practice.get_by_role('link')).to_have_count(3)
                expect(practice.get_by_test_id('lesson-topic')).to_have_text('무료 이용 마지막 분')
                practice.get_by_role('link', name='연습 예제 3').click()
                assert practice.url == origin + release + '/practice/3'
                expect(practice.get_by_test_id('lesson-input')).to_have_text('31')
                expect(practice.get_by_test_id('lesson-output').locator('pre')).to_be_hidden()
                expect(practice.get_by_test_id('lesson-hint')).to_have_count(0)
                assert not any(k in practice.content() for k in (
                    '990001', '세 구간을 채운 뒤 남은 시간', '40분과 41분', '1 // 10', '무료 이용 마지막 분',
                    'csrf', 'secret', 'AK1-', '부호 확인'))
                for width, scheme in [(375, 'dark'), (1280, 'light')]:
                    practice.set_viewport_size({'width': width, 'height': 840})
                    practice.emulate_media(color_scheme=scheme)
                    assert practice.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    if capture and next_portal:
                        practice.screenshot(path=Path(capture) / f'practice-{width}.png')
                practice.get_by_text('예상 출력 보기').click()
                expect(practice.get_by_test_id('lesson-output').locator('pre')).to_have_text('500')
                practice.get_by_role('link', name='연습 예제 2').click()
                expect(practice.get_by_test_id('lesson-output').locator('pre')).to_be_hidden()
            finally:
                practice.close()
            assert not errors
            expect(panel.locator('[data-handoff-url]')).to_have_value(expected)
            expect(panel).to_contain_text('현재 컴퓨터에서만')
            page.locator('[data-copy-notice]').click()
            expect(panel.get_by_role('status')).to_have_text('수령 안내 복사 완료')
            message = page.evaluate('window.written')
            assert message == panel.locator('textarea').input_value()
            assert title in message and 'KST' in message and message.count(expected) == 1
            assert not any(s in message for s in ('/instructor', 'AK1-', 'visibility=', 'csrf', '990001'))
            page.locator('[data-copy-url]').click()
            expect(panel.get_by_role('status')).to_have_text('링크 복사 완료')
            copied = page.evaluate('window.written')
            assert copied == expected
            page.evaluate('window.deny = true')
            for selector, field in [('notice', 'textarea'), ('url', 'input')]:
                panel.locator('[data-copy-' + selector + ']').click()
                expect(panel.get_by_role('status')).to_contain_text('선택된 내용')
                assert panel.locator(field).evaluate("""el => el === document.activeElement &&
                  el.selectionStart === 0 && el.selectionEnd === el.value.length""")
            panel.locator('summary').click()
            page.reload()
            for width, scheme in [(1280, 'light'), (375, 'dark')]:
                page.set_viewport_size({'width': width, 'height': 920})
                page.emulate_media(color_scheme=scheme)
                expect(panel).to_be_visible()
                assert panel.evaluate('el => el.scrollWidth <= el.clientWidth + 1')
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                if capture and next_portal:
                    panel.screenshot(path=Path(capture) / f'faculty-{width}.png')

            # Independent browser profile, no instructor credentials.
            context = portal()
            student = context.new_page()
            assert student.goto(copied).ok
            student.locator('form input[name=student_key]').fill('990001')
            student.locator('form input[name=password]').fill(pins['990001'])
            student.locator('form:has(input[name=student_key]) button').first.click()
            if next_portal:
                student.get_by_role('button', name='나중에 선택하고 닫기').click()
                card = student.locator(f'article[data-assignment="{assignment}"]')
                expect(student.locator('article[data-assignment]')).to_have_count(1)
                expect(card).to_contain_text('Python 3.12')
                expect(card).to_contain_text('공식 제출')
            else:
                student.locator('[data-privacy-later]').click()
                expect(student.locator('[data-privacy-prompt]')).not_to_be_visible()
                card = student.locator('section:has(form[action$="/claims"])').last
                expect(card.locator('input[name=assignment_id]')).to_have_value(assignment)
            expect(card).to_contain_text(title)
            expect(card).to_be_visible()
            assert 'draft_' not in card.inner_text()
            assert 'AK1-' not in student.locator('body').inner_text()
            for width, scheme in [(375, 'dark'), (1280, 'light')]:
                student.set_viewport_size({'width': width, 'height': 920})
                student.emulate_media(color_scheme=scheme)
                assert student.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                if capture:
                    prefix = 'next' if next_portal else 'standalone'
                    card.screenshot(path=Path(capture) / f'{prefix}-student-{width}.png')
            card.get_by_role('button', name=re.compile('수령 코드 발급$')).click()
            code = student.locator('code').filter(has_text=re.compile('^AK1-')).inner_text()
            client = demo['redeem'](api, code, assignment)
            partial = ROOT / 'src/autograde/workshops/python_bicycle/instructor/partial.py'
            _, result = demo['submit'](client, assignment, bundles, partial.read_bytes())
            assert result['score'] == 60
            if next_portal:
                student.get_by_role('button', name='코드 지우기').click()
                student.get_by_role('button', name='상태 새로고침').first.click()
                card.get_by_role('button', name=re.compile('평가 결과 보기$')).click()
                scores = student.locator(f'article[data-score-assignment="{assignment}"]')
                expect(scores.locator('dd').first).to_have_text('60 / 100점')
                capture_panel(student, scores, 'partial')
                scores.get_by_role('button', name='평가 항목·수정 힌트 보기').click()
                expect(scores).to_contain_text('수정 필요 2')
                example = scores.locator('details[open]').filter(has_text='31분을 이용하면')
                expect(example).to_contain_text('1 // 10')
                expect(scores).to_contain_text('40분과 41분')
                assert '세 구간을 채운 뒤 남은 시간' not in scores.inner_text()
                capture_panel(student, example, 'feedback')
                back = scores.get_by_role('link', name=re.compile('과제로 돌아가기$'))
                expect(back).to_be_visible()
                assert assignment in back.get_attribute('href')
                back.click()
                expect(card).to_be_visible()
                expect(card).to_contain_text(title)
                expect(student.locator('code').filter(has_text=re.compile('^AK1-'))).to_have_count(0)
                card.get_by_role('button', name=re.compile('평가 결과 보기$')).click()
                expect(scores.locator('dd').first).to_have_text('60 / 100점')
            _, result = demo['submit'](client, assignment, bundles, partial.with_name('solution.py').read_bytes())
            assert result['score'] == 100
            if next_portal:
                student.get_by_role('button', name='상태 새로고침').first.click()
                expect(scores.locator('dd').first).to_have_text('100 / 100점')
                expect(scores.locator('dd').nth(1)).to_have_text('60 / 100점')
                expect(scores).to_contain_text('자동채점 만점입니다')
                expect(scores.get_by_role('link', name=re.compile('과제로 돌아가기$'))).to_have_count(0)
                assert 'draft_' not in scores.inner_text()
                for width in (320, 360, 375, 420, 768, 1280):
                    student.set_viewport_size({'width': width, 'height': 920})
                    assert scores.evaluate('el => el.scrollWidth <= el.clientWidth + 1'), width
                    assert scores.locator('dd').evaluate_all('''items => items.length === 2 && items.every(
                        el => el.scrollWidth <= el.clientWidth + 1 &&
                              el.offsetHeight <= parseFloat(getComputedStyle(el).lineHeight) + 1)'''), width
                capture_panel(student, scores, 'next-scores')
            rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=assignment)
            assert sum(row.submission_count for row in rows) == 2
            _export(teacher, base, submitted=1, missing=2)
            if next_portal:
                assert page.goto(origin + base + '/semester-results').ok
                exports = page.locator('section').filter(has=page.get_by_role('heading', name='분반 전체 다운로드')).last
                expect(exports).to_contain_text('정산 범위에 포함한 1개 과제')
                capture_panel(page, exports, 'semester')
                with page.expect_download() as download:
                    exports.get_by_role('link', name='전체 학생 제출물 ZIP').click()
                with zipfile.ZipFile(download.value.path()) as archive:
                    records = json.loads(archive.read('manifest.json'))['students']
                    assert len(records) == 3
                    submitted, = [s['cells'][0] for s in records if s['cells'][0]['has_receipt']]
                    assert submitted['score'] == 100
                    assert archive.read(submitted['directory'] + '/main.py') == partial.with_name('solution.py').read_bytes()
            assert not errors
        finally:
            browser.close()
