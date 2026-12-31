"""Check the live Next and Python navigation with the loopback roles fixture only.

Serve built Next, then scripts/check_student_portal_fixture.py --scenario roles.
Run with --port matching the fixture and --output a new directory.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


WIDTHS = (1366, 1920, 1101, 1100, 768, 640, 375, 320)
BASE = '/courses/come2201/instructor'


def measure(page, output, name, student=False):
    sizes = {}
    if not student:
        rail = page.locator("nav.portal-navigation")
        expect(rail).to_have_attribute("aria-label", "수업 메뉴")
        # Check the labelled headings even when the narrow menu is collapsed.
        groups = rail.locator(":scope > .portal-nav-group").evaluate_all("""items => items.map(item => {
          const title = item.querySelector('h2.portal-nav-label');
          return item.getAttribute('role') === 'group' && title?.id &&
            document.getElementById(item.getAttribute('aria-labelledby')) === title
            ? [title.textContent.trim(), ...Array.from(item.querySelectorAll('[data-task]'), a => a.dataset.task)] : null;
        })""")
        assert groups and all(group and group[0] and len(group) > 1 for group in groups), (name, groups)
    for width in WIDTHS:
        page.set_viewport_size({'width': width, 'height': 920})
        page.emulate_media(color_scheme='dark' if width in (768, 320) else 'light',
                           forced_colors='active' if width in (1100, 1920) else 'none')
        if not student:
            expect(page.locator('.ag-task-menu>summary')).to_be_visible(visible=width <= 1100)
            expect(page.locator('[data-task=home]')).to_be_visible(visible=width > 1100)
        state = page.evaluate("""() => {
          const box = q => {
            const el = document.querySelector(q);
            if (!el) return null;
            const {x,y,width,height} = el.getBoundingClientRect();
            return [x,y,width,height].map(Math.round);
          };
          const controls = [...document.querySelectorAll(
            'header a,header summary,header button,header select,.portal-navigation a,main nav[aria-label="수업 메뉴"] a')];
          const bad = controls.filter(el => {
            if (!el.checkVisibility()) return false;
            const rect = el.getBoundingClientRect();
            return rect.left < -1 || rect.right > innerWidth + 1 || rect.height < 43.9;
          });
          return {overflow: document.documentElement.scrollWidth - innerWidth,
            bad:bad.map(el => [el.tagName,el.className,el.getBoundingClientRect().height]), header:box('header'), back:box('main [data-parent-link]'),
            switch:box('.course-switch select'), utility:box('.ag-utility summary'),
            identity:document.querySelector('.instructor-brand small')?.textContent,
            title:box('main .page-heading h2, main h1'),
            crumbs:box('main nav[aria-label="현재 위치"]'),
            tasks:[...document.querySelectorAll('nav.portal-navigation a')].map(el=>el.dataset.task),
            rows:[...document.querySelectorAll('nav.portal-navigation a')].map(el=>[
              el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight,
              el.querySelector('span').offsetLeft, el.querySelector('span').offsetTop]),
            rail:box('nav.portal-navigation [data-task=assignments]'),
            student:box('nav[aria-label="학생 메뉴"]'), tabs:box('main nav[aria-label="수업 메뉴"]')};
        }""")
        assert state['overflow'] <= 1 and not state['bad'], (name, width, state)
        if width > 1100 and not student:
            assert state['switch'][1] == state['utility'][1], (name, width, state)
            assert state['back'][0] == (width - min(width, 1600)) // 2 + 248 + 24
        if not student:
            state['groups'] = groups
        sizes[width] = state
        if width in (1366, 375, 320):
            page.screenshot(path=output / f'{name}-{width}.png', animations='disabled')
    page.set_viewport_size({'width': 1366, 'height': 920})
    page.emulate_media(color_scheme='light')
    return sizes


def keyboard(page):
    page.set_viewport_size({'width': 375, 'height': 840})
    for selector in ('.ag-task-menu', '.ag-utility'):
        menu = page.locator(selector)
        button = menu.locator('summary').first
        expect(menu.locator('a').first).to_be_hidden()
        button.focus()
        page.keyboard.press('Enter')
        # Let pending breakpoint changes run. A late resize must not close
        # the menu again after the user has explicitly opened it.
        page.evaluate('() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))')
        link = menu.locator('a').first
        expect(link).to_be_visible()
        link.focus()
        page.keyboard.press('Escape')
        expect(link).to_be_hidden()
        expect(button).to_be_focused()
    page.set_viewport_size({'width': 1366, 'height': 920})


def instructor(page, url, output, results):
    page.goto(url + '/instructor')
    results['home'] = measure(page, output, 'home')
    keyboard(page)
    page.locator('[data-task=assignments]').click()
    expect(page.locator('[data-course-choices] a')).to_have_count(2)
    results['chooser'] = measure(page, output, 'chooser')
    page.locator(f'[data-course-choices] a[href="{BASE}/assignments"]').click()
    expect(page).to_have_url(url + BASE + '/assignments')
    results['assignments'] = measure(page, output, 'assignments')
    page.locator('[data-task=results]').click()
    expect(page.locator('[data-task=results]')).to_have_attribute('aria-current', 'page')
    expect(page.get_by_test_id('result-row').first).to_be_visible()
    results['results'] = measure(page, output, 'results')
    keyboard(page)
    page.get_by_test_id('course-select').select_option('come3105')
    expect(page.locator('[data-task=home]')).to_have_attribute('href', BASE)
    page.get_by_test_id('course-switch').click()
    expect(page.locator('[data-task=home]')).to_have_attribute('href', '/courses/come3105/instructor')
    page.get_by_test_id('course-select').select_option('come2201')
    page.get_by_test_id('course-switch').click()
    expect(page.locator('[data-task=home]')).to_have_attribute('href', BASE)
    page.locator('[data-task=classroom]').click()
    expect(page.locator('[data-task=classroom]')).to_have_attribute('aria-current', 'page')
    expect(page.locator('[data-stream=live]')).to_be_visible()
    expect(page.locator('a[href="/instructor/account"]')).to_have_count(0)
    results['classroom'] = measure(page, output, 'classroom')
    page.locator('[data-task=home]').click()
    expect(page).to_have_url(url + BASE)
    results['course'] = measure(page, output, 'course')
    for name, sizes in results.items():
        for width, state in sizes.items():
            original = results['home'][width]
            for field in ['tasks', 'groups', 'identity', 'header', 'switch', 'utility']:
                assert state[field] == original[field], (name, width, field, state[field], original[field])
            assert state['identity']
            assert state['title'][:2] == original['title'][:2], (name, width, state['title'], original['title'])
            assert state['back'][:2] == original['back'][:2], (name, width, state['back'], original['back'])
            if width <= 640:
                assert state['back'] == original['back'], (name, width, state['back'], original['back'])
            if width > 1100:
                assert state['rail'] == original['rail']
                assert state['rows'] == original['rows'], (name, width, state['rows'], original['rows'])
    page.locator('.course-switch select').select_option('come3105')
    page.locator('.course-switch button').click()
    expect(page).to_have_url(url + '/courses/come3105/instructor')


def student(page, url, output, results):
    page.goto(url + '/app/student')
    form = page.locator('form:has(input[name=student_key])')
    form.locator('input[name=student_key]').fill('20260001')
    form.locator('input[name=password]').fill('synthetic portal password 1')
    form.locator('button').first.click()
    page.get_by_role('button', name='나중에 선택하고 닫기').click()
    page.get_by_role('button', name='수업 열기').first.click()
    tabs = page.locator('main nav[aria-label="수업 메뉴"]')
    labels = ['실습 과제', '학습 자료', '내 점수']
    for index, name in enumerate(('student-practice', 'student-materials', 'student-scores')):
        expect(tabs.locator('a')).to_have_text(labels)
        tabs.locator('a').nth(index).click()
        expect(tabs.locator('a[aria-current=page]')).to_have_text(labels[index])
        expect(page.locator('nav[aria-label="학생 메뉴"] a')).to_have_count(4)
        page.evaluate('window.scrollTo(0,0)')
        results[name] = measure(page, output, name, student=True)
        for width, state in results[name].items():
            for field in ('student', 'tabs'):
                expected = results['student-practice'][width][field]
                assert state[field] == expected, (name, width, field, state[field], expected)


def archived_peer(page, url, output, results):
    """Compare every item, including those after the longest alternate-course link."""
    reference = {}
    for mode in ('course', 'next'):
        for key in ('come2201', 'come3105'):
            archived = key == 'come3105'
            page.goto(url + (f'/courses/{key}/instructor' if mode == 'course' else f'/app?course_key={key}'))
            current = 'home' if mode == 'course' else 'results'
            nav = page.locator('.ag-task-menu')
            expect(nav.locator(f'[data-task={current}]')).to_have_attribute('aria-current', 'page')
            link = nav.locator('[data-task=semester-results]')
            expect(link.locator('small')).to_have_count(int(archived))
            if archived:
                expect(link).to_have_attribute('href', '/instructor?task=semester-results')
                expect(link.locator('small')).to_have_text('다른 수업')
            name = mode + ('-archived' if archived else '-active')
            results[name] = {}
            for width in WIDTHS:
                page.set_viewport_size({'width': width, 'height': 920})
                page.emulate_media(color_scheme='dark' if width in (320, 1101) else 'light',
                                   forced_colors='active' if width in (1100, 1920) else 'none')
                summary = nav.locator('summary')
                expect(summary).to_be_visible(visible=width <= 1100)
                if width == 1100:
                    # Wait for matchMedia's change event after crossing the breakpoint.
                    expect(link).to_be_hidden()
                    summary.click()
                expect(link).to_be_visible()
                rows = nav.locator('a[data-task]').evaluate_all("""links => links.map(el => {
                    const label = el.querySelector('span');
                    const origin = el.closest('nav').getBoundingClientRect();
                    const rect = el.getBoundingClientRect(), text = label.getBoundingClientRect();
                    return [el.dataset.task, Math.round(rect.x-origin.x), Math.round(rect.y-origin.y),
                            rect.width, rect.height, Math.round(text.x-origin.x), Math.round(text.y-origin.y),
                            el.scrollWidth - el.clientWidth];
                })""")
                assert len(rows) >= 10 and all(row[4] == 44 and row[-1] <= 1 for row in rows), (name, width, rows)
                assert rows == reference.setdefault(width, rows), (name, width, rows, reference[width])
                results[name][width] = rows
                if width in (1366, 1101):
                    nav.locator('nav').screenshot(path=output / f'{name}-{width}.png', animations='disabled')
            page.set_viewport_size({'width': 1366, 'height': 920})
            expect(nav.locator('summary')).to_be_hidden()
            expect(link).to_be_visible()
            if archived:
                link.click()
                expect(page).to_have_url(url + '/instructor?task=semester-results')
                expect(page.locator('[data-course-choices] a[href*="come2201"]')).to_have_count(1)
                expect(page.locator('[data-course-choices] a[href*="come3105"]')).to_have_count(0)


def fractional_desktop(page, url):
    # Chrome's emulated viewport accepts integer sizes. Model the media query
    # answers at 1100.5px while keeping the actual desktop stylesheet active.
    page.set_viewport_size({'width': 1101, 'height': 920})
    page.add_init_script(r"""(() => {
      const original = window.matchMedia.bind(window);
      window.matchMedia = q => {
        const range = /^\((min|max)-width:\s*(\d+)px\)$/.exec(q);
        if (!range) return original(q);
        const [, type, width] = range;
        const matches = type === 'min' ? 1100.5 >= Number(width) : 1100.5 <= Number(width);
        return original(matches ? 'all' : 'not all');
      };
    })()""")
    for path in (BASE, '/app?course_key=come2201'):
        page.goto(url + path)
        menu = page.locator('.ag-task-menu')
        expect(menu.locator('summary')).to_be_hidden()
        assignment = menu.locator('[data-task=assignments]')
        expect(assignment).to_be_visible()
        assignment.focus()
        page.keyboard.press('Escape')
        expect(assignment).to_be_visible()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=18186)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--archived-peer', action='store_true', help='Use the roles fixture with --archived-peer')
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Invalid fixture port')
    args.output.mkdir()
    url = f'http://127.0.0.1:{args.port}'
    results, errors = {}, []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome', chromium_sandbox=True)
        for role in ((archived_peer,) if args.archived_peer else (instructor, student)):
            client = browser.new_context(http_credentials={
                'origin': url, 'username': 'reviewer', 'password': 'synthetic-next-pilot-password'
            } if role is not student else None)
            client.route('**/*', lambda route: route.continue_() if route.request.url.startswith(url+'/') else route.abort())
            page = client.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('requestfailed', lambda req: errors.append(urlsplit(req.url).path)
                    if req.resource_type in ('stylesheet', 'script') else None)
            page.set_default_timeout(8000)
            role(page, url, args.output, results)
            if role is archived_peer:
                fractional_desktop(page, url)
            client.close()
        browser.close()
    assert not errors, errors
    (args.output / 'geometry.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    print(f'{len(results)} screens × {len(WIDTHS)} widths verified')


if __name__ == '__main__':
    main()
