"""Real Chrome and instructor web server. Interrupt the manual refresh without losing the old counts."""
from argparse import ArgumentParser
from pathlib import Path
import json
import os
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0,str(Path(__file__).resolve().parent))
from check_live_course_board import test_server, AUTH, BASE, _cli_path, stable_run


def run(media,output):
    with stable_run.attempt(output,media) as (work,record):
        with test_server(work) as (server,*_), sync_playwright() as engine, engine.chromium.launch(
                channel='chrome',chromium_sandbox=True) as chrome:
            site='http://127.0.0.1:'+str(server.server_address[1])
            ctx=chrome.new_context(locale='ko-KR',service_workers='block')
            ctx.route('**/*',lambda r:r.continue_(headers={**r.request.headers,'Authorization':AUTH})
                      if r.request.url.startswith(site+'/') else r.abort())
            page=ctx.new_page()
            page.set_default_timeout(5000)
            errors=[]
            page.on('pageerror',lambda _:errors.append(True))
            assert page.goto(site+BASE+'?view=board').ok
            board=page.locator('[data-course-board]')
            board.locator('[data-board-pause]').click()
            mode=board.locator('[data-board-mode]')
            action=board.locator('[data-board-refresh]')
            notice=board.locator('.cb-feedback')
            expect(mode).to_have_text('자동 확인 중지')
            original=board.locator('.cb-lesson').inner_text()
            held=[]
            page.route('**/overview/live', lambda r:held.append(r))
            with page.expect_request('**/overview/live'):
                action.click()
            expect(notice).to_contain_text('확인 중')
            page.evaluate("""() => {
                window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}));
                window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
            }""")
            assert len(held)==1
            held[0].abort()
            page.unroute('**/overview/live')
            expect(action).not_to_have_attribute('aria-disabled','true')
            expect(notice).to_contain_text('지금 확인')
            expect(mode).to_have_text('갱신 필요 · 자동 확인 중지')
            assert board.locator('.cb-lesson').inner_text()==original
            with page.expect_response('**/overview/live') as seen:
                action.click()
            assert seen.value.status==200
            expect(mode).to_have_text('자동 확인 중지')
            expect(notice).not_to_contain_text('이전 집계')
            ctx.set_offline(True)
            expect(mode).to_have_text('오프라인')
            action.click()
            expect(mode).to_have_text('오프라인')
            ctx.set_offline(False)
            expect(mode).to_have_text('갱신 필요 · 자동 확인 중지')
            expect(notice).to_contain_text('지금 확인')
            with page.expect_response('**/overview/live') as seen:
                board.locator('[data-board-pause]').click()
            assert seen.value.status==200
            expect(mode).to_have_text('10초마다 자동 확인')
            assert not errors
            record.update(passed=True,production_approved=False,chrome=chrome.version,
                          paused_request_interrupted=True,offline_recovered=True,stale_marked=True,
                          manual_recovered=True,auto_resumed=True)
    assert json.loads((output/'summary.json').read_bytes())==dict(record,scratch_removed=True)
    print('PASS · paused, interrupted, offline, recovered')


if __name__=='__main__':
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise SystemExit('Use python3.12 -IB')
    os.umask(0o077)
    parser=ArgumentParser(allow_abbrev=False)
    for arg in ('media','output'):
        parser.add_argument('--'+arg,type=_cli_path,required=True)
    run(**vars(parser.parse_args()))
