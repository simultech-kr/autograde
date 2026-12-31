"""Offline teacher checklist, both editions, including keyboard, reset, print and error recovery."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read


def check(source, output):
    path=source.as_uri()
    raw=_read(source, 65536)
    requests=[]
    errors=[]
    views=0
    images=output.with_name(output.name+"-pages")
    assert not os.path.lexists(images)
    with stable_run.attempt(output,source.parent) as (scratch,record):
        with sync_playwright() as pw, pw.chromium.launch(channel='chrome',chromium_sandbox=True) as browser:
            ctx=browser.new_context(offline=True,locale='ko-KR',accept_downloads=False,
                                    reduced_motion='reduce',service_workers='block')
            ctx.route('**/*', lambda r: r.continue_() if r.request.url==path else r.abort())
            ctx.on('request',lambda r:requests.append(r.url) if r.url!=path else None)
            page=ctx.new_page()
            page.on('pageerror',lambda e:errors.append(type(e).__name__))
            page.on('console',lambda msg:errors.append(msg.type) if msg.type=='error' else None)
            page.set_default_timeout(4500)
            page.goto(path)
            select=page.locator('#edition')
            rows=page.locator('li')
            status=page.locator('#status')
            expect(select).to_be_enabled()
            expect(rows).to_have_count(7)
            expect(page.locator('input,textarea,form,iframe,[contenteditable]')).to_have_count(0)
            expect(page.locator('li button:enabled')).to_have_count(0)

            def choose(i, mark='ok'):
                rows.nth(i).locator(f'button[value="{mark}"]').click()
                expect(rows.nth(i)).to_have_attribute('data-mark',mark)

            for variant in ('일반판','Google 연동판'):
                select.select_option(variant)
                page.locator('#resume').press('Enter')
                expect(rows.first.locator('h2')).to_be_focused()
                page.keyboard.press('Tab')
                page.keyboard.press('Enter')
                expect(rows.first).to_have_attribute('data-mark','ok')
                expect(select).to_be_disabled()
                for n in range(1,4):
                    choose(n)
                choose(4,'issue')
                expect(rows.nth(4).locator('.help')).to_be_visible()
                expect(page.locator('#hint')).to_contain_text('점검 중단')
                expect(rows.nth(5).locator('button').first).to_be_disabled()
                page.locator('#clear').click()
                page.locator('#cancel').click()
                expect(status).to_have_text(variant+' · 4 / 7 확인')
                page.emulate_media(media='print')
                assert not page.locator('button:visible,select:visible').count()
                expect(rows.nth(4).locator('.help')).to_be_visible()
                expect(page.locator('li .result:visible')).to_have_count(7)
                page.emulate_media(media='screen')
                if variant=='일반판':
                    for theme in ('light','dark'):
                        page.emulate_media(color_scheme=theme)
                        for width in (320,375,530,640,860,861,1024,1440):
                            page.set_viewport_size({'width':width,'height':900})
                            checks=page.evaluate("""() => [...document.querySelectorAll(
                                'body,main,aside,li,button,select,h1,h2,p'
                              )].every(el => !el.clientWidth ||
                                (el.getBoundingClientRect().left >= -1 &&
                                 el.getBoundingClientRect().right <= innerWidth+1 &&
                                 el.scrollWidth <= el.clientWidth+1 &&
                                 (!el.matches('select,button') || el.getBoundingClientRect().height>=44)))""")
                            assert checks,(theme,width)
                            views+=1
                            if (theme,width) in {('light',1440),('dark',375)}:
                                page.evaluate('scrollTo(0,0)')
                                page.screenshot(path=scratch/f'guide-{width}.png')
                for n in range(4,7):
                    choose(n)
                expect(status).to_have_text(variant+' · 7 / 7 확인')
                expect(page.locator('#print')).to_be_focused()
                choose(2,'issue')
                expect(status).to_have_text(variant+' · 2 / 7 확인')
                expect(page.locator('li[data-mark=ok]')).to_have_count(2)
                expect(page.locator('li[data-mark=issue]')).to_have_count(1)
                expect(page.locator('li[data-mark=""]')).to_have_count(4)
                page.locator('#clear').click()
                page.locator('#confirm').click()
                expect(status).to_have_text('0 / 7 확인')
                expect(select).to_be_enabled()
            select.select_option('일반판')
            choose(0)
            page.reload()
            expect(select).to_have_value('')
            expect(status).to_have_text('0 / 7 확인')
            assert not requests and not errors,(len(requests),errors)
            assert raw==_read(source,65536)
            images.mkdir(mode=0o700)
            for width in (1440,375):
                (scratch/f'guide-{width}.png').rename(images/f'guide-{width}.png')
            record.update(passed=True,production_approved=False,guide_sha256=sha256(raw).hexdigest(),
                          views=views,variants=2,steps=7,offline=True,keyboard=True,cleared_on_reload=True,
                          printer_layout=True,invalidated_later_steps=True,external_requests=0,chrome=browser.version)
    assert json.loads(_read(output/'summary.json',4096))==dict(record,scratch_removed=True)
    print('PASS · offline guide, two editions, 16 layouts, 7 checks')


if __name__=='__main__':
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise SystemExit('Run using python3.12 -IB')
    os.umask(0o077)
    parser=ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--output',type=_cli_path,required=True)
    check(ROOT/'docs/guide/mac-course-board.html',parser.parse_args().output)
