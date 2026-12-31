"""Exercise the actual faculty account pages with synthetic users on loopback only."""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'tests/integration')]
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_sessions import totp
from autograde.platform_portal import CoursePortal
from test_course_portal import serving
from test_instructor_browser_auth import PASSWORD
from test_instructor_web import setup


WIDTHS = (320, 360, 390, 568, 640, 641, 695, 768, 900, 1024, 1100, 1101, 1280, 1366, 1920)
ACCOUNTS = '/instructor/accounts'
TABS = ['계정 생성', '담당 분반 관리', '계정별 담당 분반', '계정 변경', '관리 이력']


@contextmanager
def institution(root):
    browser, _, courses, *_ = setup.__wrapped__(root)
    ui = browser.web
    store = ui.identities = InstructorIdentityStore(root / 'accounts.sqlite3', browser_auth=True)
    store.initialize()
    store.create('operator', '기관 관리자', 'admin', PASSWORD)
    store.create('teacher', '실습 교수자', 'instructor', PASSWORD)
    store.create('assistant', '담당 조교', 'assistant', PASSWORD)
    store.create('instructor_' + 'x' * 52, '아주 긴 표시 이름 ' * 8, 'instructor', PASSWORD)
    store.check_ready()
    auth = store.prepare_browser_auth()
    token, _ = auth.login('operator', PASSWORD)
    secret = auth.begin_enrollment(token)
    full, codes = auth.finish_enrollment(token, totp(secret, int(auth.clock()) // 30))
    actor = auth.session(full)['principal']
    auth.logout(full)
    key = courses.create_course(name='소프트웨어 설계와 데이터베이스 응용 프로젝트 실습', code='cs301', year=2027,
                                 semester='1', section='03')['course_key']
    store.set_grant('teacher', key, allowed=True, actor=actor)
    store.set_grant('assistant', key, allowed=True, actor=actor)
    with store._connect() as db:
        members = {name: store._principal(db, store._user(db, name)) for name in ('teacher', 'assistant')}
        for i in range(111):
            user = members['teacher' if i % 3 else 'assistant']
            store._audit(db, 'web_login', user.user_id, actor=user)
    store.set_grant('assistant', key, allowed=False, actor=actor)
    portal = CoursePortal({}, b'w'*32, 'http://127.0.0.1', 'http://127.0.0.1', instructor=ui)
    with serving(portal, None) as server:
        ui.web_url = portal.web_url = server.public_base_url
        yield server.public_base_url, codes.pop(), key


LAYOUT = """() => {
    function measure(sel) {
        return [...document.querySelectorAll(sel)].map(x => {
            const {x:left,y,width,height} = x.getBoundingClientRect();
            return [x.textContent.trim(), ...[left, y, width, height].map(Math.round)];
        });
    }
    return {
        overflow: document.documentElement.scrollWidth - innerWidth,
        tabs: measure('.account-tabs a'),
        primary: measure('.ag-primary a'),
        side: measure('.portal-navigation a'),
        toolbar: measure('#account-history form :is(select,button,a)'),
        clipped: [...document.querySelectorAll('.account-tabs a, .result-table .cell-value, .history-pages a, #account-history button')]
            .filter(e=>e.scrollWidth > e.clientWidth + 1).length
    };
}"""


def check(browser, origin, recovery, key, out):
    errors = []
    context = browser.new_context(locale='ko-KR', viewport=dict(width=1366, height=768))
    context.set_default_timeout(8000)
    context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
    context.on('page', lambda p: p.on('pageerror', lambda e: errors.append(type(e).__name__)))
    main, second = context.new_page(), context.new_page()
    for tab in (main, second):
        tab.goto(origin + '/instructor/login')
    for name, text in [('username', 'operator'), ('password', PASSWORD), ('factor', recovery)]:
        main.locator(f'input[name={name}]').fill(text)
    main.locator('form button').click()
    expect(main).to_have_url(origin + '/instructor')
    main.goto(origin + ACCOUNTS)
    main.locator('#create-account [name=display_name]').fill('입력 내용 보존 확인')
    second.goto(origin + '/instructor/login')
    expect(second).to_have_url(origin + '/instructor')
    expect(main.locator('#create-account [name=display_name]')).to_have_value('입력 내용 보존 확인')
    second.close()
    main.locator('.account-tabs a').last.click()
    expect(main.locator('#account-history')).to_be_visible()
    form = main.locator('#account-history form')
    form.locator('select[name=account]').select_option(label='실습 교수자 (teacher)')
    form.locator('select[name=group]').select_option('access')
    form.locator('button').click()
    expect(main.locator('#account-history tbody tr')).to_have_count(20)
    expect(main.locator('#history-results')).to_be_in_viewport()
    expect(main.locator('.instructor-header')).to_be_in_viewport(ratio=1)
    main.get_by_role('link', name='더 이전 기록').click()
    expect(main.locator('select[name=group]')).to_have_value('access')
    assert 'before=' in main.url and 'teacher' not in main.url
    main.get_by_role('link', name='더 최근 기록').click()
    assert 'after=' in main.url
    form.locator('select[name=group]').select_option('grants')
    form.locator('button').click()
    expect(main.locator('#account-history tbody tr')).to_have_count(1)
    expect(main.locator('#account-history tbody')).to_contain_text('03분반')
    assert 'after=' not in main.url
    form.locator('a').click()
    expect(main.locator('#account-history tbody')).to_contain_text('복구 코드 사용')
    expect(main.locator('#account-history tbody')).to_contain_text('담당 분반 회수')
    main.locator('.account-tabs a').nth(1).click()
    expect(main).to_have_url(origin + ACCOUNTS + '#course-grants')
    expect(main.locator('#course-grants h2')).to_be_in_viewport()
    main.set_viewport_size(dict(width=390, height=840))
    main.get_by_role('link', name='teacher 계정 이력 보기').click()
    expect(main.locator('#history-results')).to_have_text('실습 교수자 (teacher) · 모든 작업')
    expect(main.locator('#history-results')).to_be_in_viewport()
    expect(main.locator('#account-history tbody tr').first).to_be_in_viewport()
    main.get_by_role('link', name='조회 조건 변경').click()
    expect(main.locator('#account-history form')).to_be_in_viewport()
    layouts = {}
    for route in ('', '?view=history', '?view=history&group=grants', '?view=history&group=settings'):
        main.goto(origin + ACCOUNTS + route)
        expect(main.locator('.account-tabs a')).to_have_text(TABS)
        for scheme in ('light','dark'):
            main.emulate_media(color_scheme=scheme)
            for w in WIDTHS:
                main.set_viewport_size(dict(width=w, height=860 if w < 1101 else 768))
                main.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
                data = main.evaluate(LAYOUT)
                if route == '?view=history' and (w,scheme) in ((1366,'light'),(390,'dark')):
                    main.screenshot(path=out / f'history-{w}.png')
                if scheme == 'light' and w == 1366 and route == '':
                    main.screenshot(path=out / 'accounts.png')
                ident = f'{scheme}-{w}'
                layouts.setdefault(ident,[]).append(data)
    for tail in ('settings','delete','privacy-archive'):
        response = main.goto(origin + '/courses/' + key + '/instructor/' + tail)
        assert response.status == 200, tail
        expect(main.locator('.portal-navigation a[aria-current=page]')).to_have_attribute('data-task', 'settings')
        if tail != 'settings':
            expect(main.locator('[data-parent-link]').first).to_have_attribute('href', '/courses/' + key + '/instructor/settings')
    context.close()
    problems = []
    for ident, cases in layouts.items():
        for index, case in enumerate(cases):
            for block in ('tabs','primary','side'):
                if case[block] != cases[0][block]:
                    problems.append((ident,index,block))
            if case['overflow'] > 0 or case['clipped'] or any(row[-1] < 44 for row in case['tabs']):
                problems.append((ident, index, 'content'))
            if case['toolbar']:
                ends = [y + h for _, _, y, _, h in case['toolbar']]
                if len(set(ends)) not in (1,3) or ends[2] != ends[3] or (len(set(ends)) == 3 and not ends[0] < ends[1] < ends[2]):
                    problems.append((ident,index,'toolbar'))
    if problems:
        (out / 'layout-debug.json').write_text(json.dumps(layouts, ensure_ascii=False))
    assert not errors and not problems, (errors, problems[:24])
    return {'browser': browser.version, 'synthetic': True, 'loopback_http': True,
            'widths': WIDTHS, 'themes': ['light', 'dark'], 'states': ['accounts', 'history', 'grants', 'empty'],
            'layouts': sum(map(len,layouts.values())), 'overflow_or_clipping': 0, 'moved_navigation': 0,
            'account_filter': True, 'older_newer': True, 'changed_filter_resets_position': True,
            'two_login_tabs': True, 'draft_visible': True, 'course_setting_routes': ['settings','delete','privacy-archive']}


def main():
    if not __debug__:
        raise RuntimeError('Enable assertions')
    parser = ArgumentParser()
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    args.out.mkdir(mode=0o700)
    with TemporaryDirectory() as temp, institution(Path(temp)) as (origin, recovery, key), sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', chromium_sandbox=True)
        try:
            report = check(browser, origin, recovery, key, args.out)
        finally:
            browser.close()
    (args.out / 'checks.json').write_text(json.dumps(report, indent=2)+'\n')
    print('Verified', report['layouts'], 'account layouts')


if __name__ == '__main__':
    main()
