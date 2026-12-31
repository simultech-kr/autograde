"""Check the pinned first-class handbook and its offline role-specific handouts."""
import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_portal_handbook import BAD, METHODS, ORIGIN, ROLES, WIDTHS, fits

GUIDE = Path(__file__).resolve().parents[2] / 'docs/guide/first-class-56.html'
PIN = '72e20a1bc0d01c3d445cf13355f017bc8f54cebee649bcee85d683ad05e7e249'
PINS = {PIN: 56, '1c899fa7e054a9216480d7cceecfd3337b33253449a729235bb9b7671da156bf': 57,
        '742e8766e4f9ed3a9a4226a2ec917e3a411af9e9a5488a6ae0254b8369a7a7fc': 58,
        '4bf52c643c8de8ea8c9803f6bae3e26aedec4f914e55979a5e24d77eff4e0de1': 59,
        'c01285f0ac69ff72f152300670003d37a2e6c60b208007828127c8ba925e5110': 60}
INVITE = ORIGIN + '/app/student?course_key=cs127-2027-1_02'
INVALID = [*BAD, 'https://localhost', 'https://127.0.0.1:10000', 'https://a.localhost',
           INVITE + '#student', INVITE + '&course_key=cs128', INVITE + '&student_key=dummy',
           INVITE + '&token=dummy', INVITE + '/path', INVITE + '%0a', INVITE + 'X',
           INVITE + 'x' * 96, INVITE.replace(ORIGIN, 'https://name@host'),
           INVITE.replace('course_key', 'token'), INVITE.split('=')[0] + '=']


def layout(page, out):
    for width, mode in product(WIDTHS, ('dark', 'light')):
        page.set_viewport_size({'width': width, 'height': 940})
        page.emulate_media(color_scheme=mode)
        baseline = None
        for method, role in product(METHODS, ROLES):
            page.select_option('#method', method)
            page.click(f'nav a[href="#{role}"]')
            assert page.locator('nav [aria-current]').get_attribute('href') == '#' + role
            assert page.locator('article:visible').get_attribute('id') == role
            fits(page)
            pos = page.evaluate("""() => Array.from(document.querySelectorAll(
                    'nav a, article:not([hidden]) h2, article:not([hidden]) button, article:not([hidden]) li:first-child'),
                    el => {const r = el.getBoundingClientRect(); return [r.x,r.y]})""")
            assert len(pos) == 7 and (baseline is None or pos == baseline), (width, method, role, pos, baseline)
            baseline = pos
            if (width, mode, role) in [(1366, 'light', 'teacher'), (375, 'dark', 'student')]:
                page.screenshot(full_page=True, path=out / f'{role}-{method}.png')
    page.go_back()
    assert page.locator('article:visible').get_attribute('id') == 'student'


def sheet(page):
    return len(re.findall(rb'/Type\s*/Page\b', page.pdf(prefer_css_page_size=True, format='A4'))) == 1


def handout(page, tab, role, method, value, tmp, number):
    page.click(f'nav a[href="#{role}"]')
    page.select_option('#method', method)
    with page.expect_download() as received:
        page.click('button.primary')
    download = received.value
    name = f'Autograde-{role}-{method}-R10.49.{number}.html'
    assert download.suggested_filename == name
    target = tmp / name
    download.save_as(target)
    raw = target.read_text()
    assert "script-src 'none'" in raw
    tab.goto(target.as_uri())
    assert tab.locator('article').get_attribute('id') == role
    assert tab.locator('article li:visible').count() == 6
    assert tab.locator('script,template,select,input,form,button,nav,iframe,img,link').count() == 0
    fits(tab)
    if role == 'student':
        assert all(word not in raw for word in ('/instructor', 'student_key', 'classroom.json',
                                               '오답 60점', '담당 분반 추가', '발급 대기', '학번,이메일'))
        assert all(word in raw for word in ('내 점수', '이전 최고점', '평가 항목·수정 힌트 보기', '이 코드로 공식 제출'))
        if number >= 59:
            assert all(word in raw for word in ('점수 미확정은 0점이 아닙니다', '접수번호', '공개 시점'))
            if method == 'portal':
                assert '30초마다 확인' in raw
    if role == 'teacher':
        if number >= 57:
            assert '계정·포털 → 로그아웃' in raw and '학생 정보가 사라졌는지' in raw
        for word in ('수업 메뉴', '수강 안내 복사', '최근 제출 결과 확인', '과제 수령 안내 열기', '공식 제출'):
            assert word in raw
    if role == 'operator':
        if number >= 58 and method == 'google':
            assert '명단을 확인하세요' in raw and '재제출' in raw and '별도 장비 복구' in raw
        assert all(word in raw for word in (f'R10.49.{number-1}에서 갱신', '복구 코드', '담당 분반 추가', '관리 이력'))
    for phrase in {'student': ['Google 계정으로 계속', '수업 연결'],
                   'teacher': ['학번,이메일', 'Google 명단·연결 상태'],
                   'operator': ['Google 연동판', 'Classroom']}[role]:
        assert (phrase in raw) == (method == 'google')
    for phrase in {'student': ['회원가입', '수강 상태 다시 확인', '명단 확인 대기', '계정 활성화 대기'],
                   'teacher': ['발급 대기', '입력 대기', '활성화 코드'],
                   'operator': ['채점 현황', '대기와 진행 시간', '서버·실습실 운영'] if number >= 58 else ['명단 정정']}[role]:
        assert (phrase in raw) == (method == 'portal')
    assert tab.locator('a').count() == int(bool(value))
    if value:
        dest = INVITE if role == 'student' and value == INVITE else value.split('/app/')[0] + ROLES[role]
        assert tab.locator('a').get_attribute('href') == dest
        assert tab.locator('a').get_attribute('rel') == 'noopener noreferrer'
    if value == INVITE:
        assert ('course_key=' in raw) == (role == 'student')
        assert sheet(page) and sheet(tab), (role, method)
        return {'sha256': sha256(target.read_bytes()).hexdigest(), 'one_page': True}


def run(source, out):
    pin = sha256(source.read_bytes()).hexdigest()
    if not __debug__ or pin not in PINS:
        raise ValueError('Use a pinned classroom handbook with assertions enabled.')
    number = PINS[pin]
    out.mkdir(mode=0o700)
    external, errors, examples = [], [], {}
    with TemporaryDirectory() as tmp, sync_playwright() as engine, engine.chromium.launch(
            channel='chrome', chromium_sandbox=True) as browser:
        context = browser.new_context(locale='ko-KR', offline=True, accept_downloads=True)
        context.set_default_timeout(5000)
        context.on('request', lambda r: external.append(r.resource_type) if not r.url.startswith(('file:', 'blob:')) else None)
        context.on('weberror', lambda _: errors.append('script'))
        page = context.new_page()
        page.goto(source.as_uri() + '#student')
        assert page.evaluate('scrollY') == 0
        layout(page, out)
        for value in INVALID:
            page.fill('#portal', INVITE)
            page.press('#portal', 'Enter')
            assert page.locator('#student a').get_attribute('href') == INVITE
            page.fill('#portal', value)
            assert page.locator('.route a').count() == 0
            page.click('#apply')
            assert page.locator('#portal').get_attribute('aria-invalid') == 'true'
            assert page.locator('.route a').count() == 0
        page.fill('#portal', INVITE)
        page.click('button.primary')
        assert '다시 눌러' in page.locator('#status').inner_text()
        page.reload()
        assert page.input_value('#method') == 'portal' and page.input_value('#portal') == ''
        assert page.locator('.route a').count() == 0
        page.close()
        for i, value in enumerate(('', ORIGIN, 'https://10.21.2.10', INVITE)):
            print('Testing handout set', i + 1, flush=True)
            page, tab = context.new_page(), context.new_page()
            page.goto(source.as_uri())
            tab.set_viewport_size({'width': 320, 'height': 900})
            folder = Path(tmp) / str(i)
            folder.mkdir()
            page.fill('#portal', value)
            page.click('#apply')
            assert page.locator('#portal').get_attribute('aria-invalid') == 'false'
            for role, method in product(ROLES, METHODS):
                item = handout(page, tab, role, method, value, folder, number)
                if item:
                    examples[f'{role}-{method}'] = item
            assert page.evaluate('localStorage.length + sessionStorage.length') == 0 and not context.cookies()
            tab.close()
            page.close()
        static = browser.new_page(java_script_enabled=False, offline=True)
        static.goto(source.as_uri())
        assert static.locator('article:visible').count() == 3 and not static.locator('button:visible').count()
        assert not errors and not external and len(examples) == 6
        report = {'release': f'R10.49.{number}', 'chrome': browser.version, 'sha256': pin, 'passed': True,
                  'widths': WIDTHS, 'views': 2 * len(WIDTHS) * len(ROLES) * len(METHODS),
                  'invalid_addresses_rejected': len(INVALID), 'external_requests': len(external),
                  'export_checks': 4 * len(ROLES) * len(METHODS), 'invitation_handouts': examples}
        (out / 'report.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
        print(f"Verified {report['views']} views, {report['export_checks']} exports and {len(INVALID)} rejected links.")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--page', type=Path, default=GUIDE)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.page.resolve(strict=True), args.output.absolute())
