"""Check the offline first-class tour, including menu alignment and saved handouts."""
import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from check_start_handbook import INVITE, METHODS, ROLES, handout
from scripts.build_portal_walkthrough import BOARD_PAGES, CLASS_PAGES, check, files, repository_pages

WIDTHS = [320, 375, 640, 641, 768, 810, 811, 920, 921, 1000, 1001, 1100, 1366]


def check_bar(page, current, number):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.url
    links = page.locator('.reviewer-bar a')
    assert links.all_text_contents() == list((BOARD_PAGES if number >= 58 else CLASS_PAGES).values())
    assert page.locator('.reviewer-bar a[aria-current="page"]').get_attribute('href') == current
    rects = [link.bounding_box() for link in links.all()]
    rows = 2 if number >= 58 and page.viewport_size['width'] <= 640 else 1
    assert len({r['y'] for r in rects}) == rows and min(r['height'] for r in rects) >= 44, rects
    for a, b in zip(rects, rects[1:]):
        assert a['x'] + a['width'] <= b['x'] + .1 or a['y'] + a['height'] <= b['y'] + .1
    return rects


def tour(page, number, repository=False):
    seen = set()
    for mode in ('results', 'assignments', 'classroom', 'course'):
        page.select_option('#course select', mode)
        for i, img in enumerate(page.locator('#course img').all()):
            name = mode + ('-1366.png', '-375.png')[i]
            if repository:
                name = '../../first-course-portal/' + name
            img.scroll_into_view_if_needed()
            img.evaluate('async el => await el.decode()')
            assert img.get_attribute('src') == img.locator('..').get_attribute('href') == name
            seen.add(name)
    steps = page.locator("nav a").all()
    assert len(steps) == (10 if number >= 57 else 9)
    if number >= 57:
        grid = page.locator("main>nav a").evaluate_all(
            "els => els.map(el => {const {x,y,width,height}=el.getBoundingClientRect();return [x,y,width,height]})")
        cols = 2 if page.viewport_size["width"] <= 920 else 5
        assert len(set(row[1] for row in grid)) == 10 // cols
        assert len(set(row[3] for row in grid)) == 1 and grid[0][3] >= 44
        for i, row in enumerate(grid):
            assert (row[0], row[2]) == (grid[i%cols][0], grid[i%cols][2])
    for link in steps:
        link.press("Enter")
        expect(link).to_have_attribute('aria-current', 'step')
        assert link.get_attribute('href') == '#' + page.locator('article:visible').get_attribute('id')
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        if link.get_attribute('href') == '#seat':
            expect(page.locator('#seat details')).to_have_count(4)
            for trigger in page.locator('#seat details summary').all()[1:]:
                trigger.press('Enter')
            expect(page.locator('#seat details[open]')).to_have_count(4)
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        for img in page.locator("article:visible img").all():
            img.scroll_into_view_if_needed()
            img.evaluate('async el => await el.decode()')
            seen.add(img.get_attribute('src'))
    page.go_back()
    expect(page.locator('article:visible')).to_have_attribute('id', 'latest-submit' if number >= 57 else 'result')
    assert len(seen) == (32 if number >= 57 else 24)


def run(base, out, number=56, repository=False):
    items = files(number)
    guide = f'first-class-{number}.html'
    check(base, repository_pages(items, number) if repository else items)
    out.mkdir(parents=True, exist_ok=False)
    errors = []
    with sync_playwright() as pw, TemporaryDirectory() as folder:
        with pw.chromium.launch(channel='chrome', chromium_sandbox=True) as browser:
            ctx = browser.new_context(locale='ko-KR', offline=True, accept_downloads=True)
            ctx.on('request', lambda r: errors.append(r.url) if not r.url.startswith(('file:', 'blob:', 'data:')) else None)
            page, tab = ctx.new_page(), ctx.new_page()
            for view in (page, tab):
                view.on('pageerror', lambda error: errors.append(str(error)))
                view.set_default_timeout(4000)
            for width, theme in product(WIDTHS, ('light', 'dark')):
                page.set_viewport_size({'width': width, 'height': 980})
                page.emulate_media(color_scheme=theme)
                page.goto((base / 'START.html').as_uri())
                bar = check_bar(page, 'START.html', number)
                if (width, theme) in ((1366, 'light'), (375, 'dark')):
                    page.locator('#course img').first.evaluate('async el => await el.decode()')
                    page.evaluate('window.scrollTo(0, 0)')
                    page.screenshot(path=out / f'course-{width}.png')
                tour(page, number, repository)
                if number >= 57 and (width, theme) in ((1366, 'light'), (375, 'dark')):
                    page.goto((base / "START.html").as_uri() + '#seat')
                    page.reload()
                    expect(page.locator('#seat details[open]')).to_have_count(1)
                    for pic in page.locator('#seat details[open] img').all():
                        pic.evaluate('async el => {el.loading = "eager"; await el.decode()}')
                    page.evaluate('window.scrollTo(0, 0)')
                    page.screenshot(path=out / f'seat-{width}.png')
                extra = ('operations.html',) if number >= 58 else ()
                for name in (*extra, 'portal-accounts.html', guide, 'START.html'):
                    page.locator(f'.reviewer-bar a[href="{name}"]').press('Enter')
                    page.wait_for_url((base / name).as_uri() + '*')
                    positions = check_bar(page, name, number)
                    assert positions == bar, (width, name, bar, positions)
                    if name == 'operations.html':
                        sections = ['faculty', 'student', 'operations']
                        if number == 59:
                            sections.insert(2, 'scores')
                        assert page.locator("header nav a").evaluate_all("els => els.map(a => a.hash.slice(1))") == (
                            sections if number == 59 else sections + ['small'])
                        for section in sections:
                            page.locator(f'header a[href="#{section}"]').press('Enter')
                            group = page.locator(f'#{section} fieldset')
                            expect(group.locator('figure:visible')).to_have_count(1)
                            group.locator('input:checked').press('ArrowRight')
                            expect(group.locator('figure').last).to_be_visible()
                            if section == 'scores':
                                expect(group.locator('figure:visible img')).to_have_count(2)
                                assert '6점' in group.locator('figure:visible').inner_text()
                                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                            group.locator('input:checked').press('ArrowLeft')
                            expect(group.locator('figure').first).to_be_visible()
                        assert page.locator('img').count() == (14 if number == 59 else 10)
                        for pic in page.locator('img').all():
                            pic.evaluate('async el => await el.decode()')
                        if (width, theme) in ((1366, 'light'), (375, 'dark')):
                            page.evaluate('window.scrollTo(0, 0)')
                            page.screenshot(path=out / f'menu-{width}.png')
                    if name == 'portal-accounts.html':
                        choices = page.locator('[data-view]').all()
                        assert len(choices) == 8
                        for link in choices:
                            step = link.locator('..').get_attribute('data-section')
                            if not link.is_visible():
                                page.locator(f'.steps a[href="#{step}"]').press('Enter')
                                expect(link).to_be_visible()
                            link.press('Enter')
                            photo = page.locator('#capture')
                            expect(photo).to_have_attribute('src', link.get_attribute('data-image'))
                            photo.evaluate('async el => await el.decode()')
                    if name == guide and width == 375:
                        page.fill('#portal', INVITE)
                        page.press('#portal', 'Enter')
                        for method, role in product(METHODS, ROLES):
                            handout(page, tab, role, method, INVITE, Path(folder), number)
                            assert 'reviewer-bar' not in tab.content()
                            assert tab.locator('header').is_visible()
            assert not errors, errors
            return dict(release=f'R10.49.{number}', chrome=browser.version, widths=WIDTHS, repository=repository,
                        archive_sha256=sha256(items[f'Autograde-Walkthrough-R10.49.{number}.zip']).hexdigest(),
                        screens=sum(k.endswith('.png') for k in items),
                        menu_shifts=0, steps=10 if number >= 57 else 9, keyboard=True, offline=True, errors=0,
                        handouts=2*len(METHODS)*len(ROLES), themes=['light', 'dark'],
                        synthetic=True, production_approved=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--release', type=int, choices=(56, 57, 58, 59), default=56)
    parser.add_argument('--doc-pages', action='store_true')
    args = parser.parse_args()
    if args.doc_pages and args.release not in (57, 58, 59):
        parser.error('--doc-pages requires --release 57, 58 or 59')
    report = run(args.input.resolve(), args.output, args.release, args.doc_pages)
    data = json.dumps(report, indent=2, sort_keys=True)
    (args.output / 'report.json').write_text(data + '\n')
    print(data)
