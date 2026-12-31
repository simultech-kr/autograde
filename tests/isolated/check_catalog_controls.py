"""Exercise the live Python assignment list on the local 'roles' portal fixture.

Use the same fixture as check_portal_navigation.py. No final mutation request
is allowed. A DOM-only long-title sample supplements the real duplicate names.
"""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from check_portal_navigation import BASE, WIDTHS

LIST = BASE + '/assignments'
DUPLICATE = '반복자 실습'
CHECK = '[data-assignment-select]'
ALL = '[data-assignment-select-all]'
FILTERS = '[data-catalog-filters]'
CLEAR = '[data-assignment-clear]'
TABLE = '.assignment-catalog .result-table'


def context(browser, url, javascript):
    ctx = browser.new_context(java_script_enabled=javascript, http_credentials={
        'origin': url, 'username': 'reviewer', 'password': 'synthetic-next-pilot-password'})
    blocked = []

    def route(request):
        req = request.request
        if req.url.startswith(url + '/') and (
                req.method in ('GET', 'HEAD') or
                (req.method == 'POST' and req.url == url + LIST + '/bulk/preview')):
            request.continue_()
        else:
            blocked.append((req.method, urlsplit(req.url).path))
            request.abort()
    ctx.route('**/*', route)
    page = ctx.new_page()
    page.set_default_timeout(5000)
    page.on('pageerror', lambda error: blocked.append(str(error)))
    assert page.goto(url + LIST).ok
    expect(page.locator(TABLE + ' tbody tr')).to_have_count(7)
    return page, blocked


def measure(page, width):
    report = page.locator(TABLE).evaluate("""table => {
      const box = el => el.getBoundingClientRect();
      const rows = [...table.tBodies[0].rows];
      const ordered = rows.map(row => {
        const hit = box(row.querySelector('.assignment-selection'));
        const title = box(row.querySelector('.catalog-title'));
        return [Math.round(title.x-box(row).x), Math.round(hit.x-box(row).x), Math.round(hit.y-title.y),
                Math.round(title.x-hit.right), Math.round(hit.width), Math.round(hit.height)];
      });
      const links = [...document.querySelectorAll('.assignment-catalog a, .assignment-catalog button')];
      const bad = links.filter(el => box(el).width && (box(el).height<43.9 ||
         el.scrollWidth > el.clientWidth+1 || box(el).right > innerWidth+1 || box(el).left < -1));
      return {rows:rows.length, alignments:[...new Set(ordered.map(row=>row.join(',')))],
        overflow:document.documentElement.scrollWidth-innerWidth, bad:bad.map(el=>el.className),
        firstTitle: Math.round(box(rows[0].querySelector('.catalog-title')).y)};
    }""")
    assert not report['bad'] and report['overflow'] <= 1, (width, report)
    assert len(report['alignments']) == 1, (width, report)
    _, _, dy, gap, w, h = map(int, report['alignments'][0].split(','))
    assert abs(dy) <= 1 and gap >= 0 and min(w, h) >= 44, (width, report)
    return report


def screens(page, output):
    geometry = {}
    for width in WIDTHS:
        page.set_viewport_size({'width': width, 'height': 920})
        page.emulate_media(color_scheme='dark' if width in (768, 320) else 'light',
                           forced_colors='active' if width == 1100 else 'none')
        page.evaluate('window.scrollTo(0,0)')
        expect(page.locator(FILTERS)).to_be_visible(visible=width <= 740)
        expect(page.locator('#q')).to_be_visible(visible=width > 740)
        report = measure(page, width)
        if width in (1366, 375, 320):
            page.screenshot(path=output / f'catalog-{width}.png')
        original = page.locator(ALL).bounding_box()
        page.locator(CHECK).first.focus()
        page.keyboard.press('Space')
        expect(page.locator('[data-assignment-selection-status]')).to_have_text('1개 선택됨')
        expect(page.locator('[value=delete]')).to_be_disabled()
        assert page.locator(ALL).evaluate('el => el.indeterminate')
        active = page.locator(ALL).bounding_box()
        report['selectAllShift'] = max(abs(original[k] - active[k]) for k in ('x', 'y'))
        assert report['selectAllShift'] <= 1, (width, report)
        measure(page, width)
        page.locator(ALL).check()
        expect(page.locator(CHECK + ':checked')).to_have_count(7)
        page.locator(CHECK).last.focus()
        page.locator(CHECK).last.scroll_into_view_if_needed()
        tools = page.locator('.catalog-batch').bounding_box()
        report['toolbarHeight'] = tools['height']
        assert tools['y'] >= 0 and tools['height'] <= 124
        assert page.locator(CHECK).last.bounding_box()['y'] > tools['y'] + tools['height']
        if width in (375, 1366):
            page.screenshot(path=output / f'selected-{width}.png')
        page.locator(CLEAR).click()
        expect(page.locator(ALL)).to_be_focused()
        expect(page.locator(CHECK + ':checked')).to_have_count(0)
        page.evaluate('window.scrollTo(0,0)')
        link = page.locator('a.catalog-title').first
        name = link.inner_text()
        link.evaluate('(el, text) => el.textContent=text', '한글과제명' * 12 + 'Cplusplus' * 12)
        measure(page, width)
        link.evaluate('(el, text) => el.textContent=text', name)
        geometry[width] = report
    return geometry


def preview(page, javascript):
    page.set_viewport_size({'width': 375, 'height': 860})
    if javascript:
        page.locator(FILTERS).focus()
        page.keyboard.press('Enter')
        expect(page.locator('#q')).to_be_focused()
    expect(page.locator('#q')).to_be_visible()
    page.locator('#q').fill(DUPLICATE)
    page.locator('#visibility').select_option('open')
    page.locator('.catalog-tools button').click()
    expect(page.locator('a.catalog-title')).to_have_count(2)
    expect(page.locator('#q')).to_have_value(DUPLICATE)
    expect(page.locator('#visibility')).to_have_value('open')
    for suffix, number in (('score_only', '06'), ('feedback', '03')):
        expect(page.locator(f'[name=selected_qa_{suffix}]')).to_have_accessible_name(
            re.compile(f'^과제 {number} · 반복자 실습 · 마감 .* KST 선택$'))
    page.locator('[name=selected_qa_feedback]').check()
    if not javascript:
        page.locator('.assignment-bulk-panel summary').click()
    page.locator('[data-assignment-bulk-action][value=archive]').click()
    assert urlsplit(page.url).path == LIST + '/bulk/preview'
    expect(page.locator('main')).to_contain_text('아직 변경하지 않았습니다.')
    expect(page.locator('main')).to_contain_text('과제 03 · 반복자 실습')
    expect(page.locator('main')).not_to_contain_text('qa_feedback')
    expect(page.locator('main')).not_to_contain_text('과제 06 · 반복자 실습')
    expect(page.locator('main')).not_to_contain_text('qa_score_only')
    page.get_by_role('link', name='취소 · 과제 목록으로').click()
    query = parse_qs(urlsplit(page.url).query)
    assert query['q'] == [DUPLICATE] and query['visibility'] == ['open']
    expect(page.locator('a.catalog-title')).to_have_count(2)
    expect(page.locator(CHECK + ':checked')).to_have_count(0)
    expect(page.locator('#q')).to_be_visible()
    page.locator('a.catalog-title').first.click()
    page.get_by_role('link', name='과제 목록으로', exact=True).last.click()
    expect(page.locator('a.catalog-title')).to_have_count(2)
    expect(page.locator('#q')).to_have_value(DUPLICATE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Invalid local test port')
    args.output.mkdir()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', chromium_sandbox=True)
        result = {}
        for js in (True, False):
            page, blocked = context(browser, 'http://127.0.0.1:' + str(args.port), js)
            if js:
                result['widths'] = screens(page, args.output)
            preview(page, js)
            assert not blocked, blocked
            result['interactive' if js else 'script_disabled'] = 'search, select, preview, cancel, detail, return'
            page.context.close()
        browser.close()
    (args.output / 'geometry.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(len(result['widths']), 'widths, both preview paths verified')


if __name__ == '__main__':
    main()
