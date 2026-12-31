"""Render synthetic student login totals in the live administrator board. Chrome stays offline."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / 'src')]
import check_backup_readiness_ui as ui
from autograde.operations import _http_overview
from autograde.platform_http import HTTPActivity
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require


def samples():
    web = ui.instructor()
    ui.observed(web, 'current')
    state = web.operations.snapshot()
    web_totals = HTTPActivity(32, 32).snapshot()
    web_totals.pop('student_login_requests', None)
    api = HTTPActivity(32, 32).snapshot()
    cases = []
    for step in range(3):
        if step:
            web_totals['student_login_requests'] = dict(
                succeeded=36 + step, rejected=2, limited=1, auth_busy=step, service_busy=0, failed=0)
            web_totals['completed'] = sum(web_totals['student_login_requests'].values())
        state['http'] = _http_overview(lambda: dict(transport='uvicorn-asgi', web=web_totals, api=api))
        title, content = ui.operations_web.request(web, 'GET', ui.PATH, {}, {'csrf': 'synthetic'})
        body = ui.InstructorWeb._page(web, title, content, current_path=ui.PATH).body
        status = ui.operations_web.request(web, 'GET', ui.PATH + '/status', {}, {}).body
        assert all(token not in str(body) and token not in str(status) for token in ui.SENSITIVE)
        cases.append((body, json.loads(status)))
    return cases


def check(output):
    cases = samples()
    errors, calls, pictures = [], [], {}
    base = ui.ORIGIN + ui.PATH
    widths = (320, 390, 680, 681, 768, 900, 1366)
    step = 0

    def serve(route):
        req = route.request
        if req.method == 'GET' and req.url == base:
            return route.fulfill(body=cases[step][0], content_type='text/html; charset=utf-8')
        if req.method == 'GET' and req.url == base + '/status':
            calls.append(step)
            return route.fulfill(json=cases[step][1])
        errors.append('unexpected request')
        route.abort()

    with sync_playwright() as engine, engine.chromium.launch(channel='chrome', chromium_sandbox=True) as chrome:
        ctx = chrome.new_context(offline=True, locale='ko-KR', service_workers='block')
        ctx.route('**/*', serve)
        ctx.add_init_script("Object.defineProperty(navigator,'onLine',{value:true})")
        page = ctx.new_page()
        page.set_default_timeout(5000)
        page.on('pageerror', lambda _: errors.append('script'))
        page.on('websocket', lambda _: errors.append('socket'))
        page.goto(base)
        panel = page.locator('[data-ops-logins]')
        refresh = page.locator('[data-ops-reload]')
        expect(panel).to_be_hidden()
        for step in (1, 2):
            refresh.click()
            expect(panel.locator('dd')).to_have_text([f'{36 + step}건', '2건', '1건', f'{step}건', '0건', '0건'])
            if step == 1:
                panel.locator('summary').click()
            expect(panel.locator('ul')).to_be_visible()
        for width in widths:
            for scheme in ('light', 'dark'):
                page.emulate_media(color_scheme=scheme)
                page.set_viewport_size(dict(width=width, height=880))
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, scheme)
                assert panel.locator('dt, dd, p, li, summary').evaluate_all(
                    'els=>els.every(el=>el.scrollWidth<=el.clientWidth+1 && el.getBoundingClientRect().right<=innerWidth+1)')
                positions = panel.locator('dd').evaluate_all(
                    'els=>els.map(el=>Math.round(el.getBoundingClientRect().top))')
                assert len(set(positions)) == (3 if width <= 680 else 2), (width, scheme, positions)
                if output and (width, scheme) in ((390, 'dark'), (1366, 'light')):
                    name = f'logins-{width}.png'
                    image = panel.screenshot(animations='disabled')
                    _write(output / name, image)
                    assert image == _read(output / name, 1 << 20)
                    pictures[name] = sha256(image).hexdigest()
        step = 0
        refresh.click()
        expect(panel).to_be_hidden()
        expect(panel.locator('dd')).to_have_count(0)
        expect(page.locator('[data-ops-http]')).to_be_visible()
        ctx.close()
        step = 1
        ctx = chrome.new_context(offline=True, java_script_enabled=False, service_workers='block')
        ctx.route('**/*', serve)
        page = ctx.new_page()
        page.goto(base)
        expect(page.locator('[data-ops-logins] dd')).to_have_text(['37건', '2건', '1건', '1건', '0건', '0건'])
        ctx.close()
        assert not errors and 1 in calls and 2 in calls and calls[-1] == 0
        return dict(passed=True, production_approved=False, synthetic=True, chrome=chrome.version, widths=widths,
                    themes=['light', 'dark'], refreshed=True, empty_hidden=True, no_script=True,
                    external_requests=0, images=pictures)


if __name__ == '__main__':
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--output', type=_cli_path, help='New private directory for screenshots and summary')
    args = parser.parse_args()
    _require(__debug__ and sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0,
             'Run as an ordinary user with python3.12 -IB')
    if args.output:
        _require(args.output.parent.resolve(strict=True) == args.output.parent, 'Choose a real directory')
        args.output.mkdir(mode=0o700)
    result = json.dumps(check(args.output), indent=2, sort_keys=True)
    if args.output:
        _write(args.output / 'summary.json', (result + '\n').encode())
    print(result)
