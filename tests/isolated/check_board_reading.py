"""Offline guide must reproduce every saved observation, including out-of-order score changes."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path,_read

GUIDE=ROOT/'docs/guide/board-capacity.html'


def check(media,output):
    raw=_read(GUIDE,1<<16)
    records=ROOT/'docs/testing/assets/seat137'
    violations=[]
    total=views=0
    with stable_run.attempt(output,media) as (work,report):
        local=work/'guide.html'
        local.write_bytes(raw)
        with sync_playwright() as engine, engine.chromium.launch(channel='chrome',chromium_sandbox=True) as chrome:
            ctx=chrome.new_context(offline=True,locale='ko-KR',service_workers='block')
            page=ctx.new_page()
            page.on('request',lambda r:violations.append('network') if r.url!=local.as_uri() else None)
            page.on('console',lambda m:violations.append('console') if m.type=='error' else None)
            page.on('pageerror',lambda err:violations.append('script'))
            page.set_default_timeout(4000)
            page.goto(local.as_uri())
            assert page.locator('section').is_visible() and page.locator('#waiting').inner_text()=='40명'
            for edition in ('standard','google'):
                rows=json.loads(_read(records/edition/'summary.json',65536))['samples']
                page.select_option('#edition',edition)
                thumb=page.locator('#sample')
                thumb.press('Home')
                for index,r in enumerate(rows):
                    if index:
                        thumb.press('ArrowRight')
                    assert int(thumb.input_value())==index
                    assert page.locator('dd').all_text_contents()==[str(r[k])+'명' for k in
                            ('submitted','resubmitted','waiting','published')]
                    assert page.locator('.bar span').evaluate_all('(s)=>s.map(x=>parseFloat(x.style.width))')==[
                        2.5*r[k] for k in ('published','waiting')]
                    total+=1
                for theme in ('light','dark'):
                    page.emulate_media(color_scheme=theme)
                    for width in (320,375,600,768,1366):
                        page.set_viewport_size({'width':width,'height':840})
                        for i in (0,1,2,3):
                            button=page.locator('button').nth(i)
                            button.click()
                            assert button.get_attribute('aria-pressed')=='true'
                            assert page.locator('#waiting').inner_text()==('40명' if i%2==0 else '0명')
                            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                        views+=1
            assert not violations
            report.update(guide=sha256(raw).hexdigest(),samples=total,views=views,chrome=chrome.version,
                          offline=True,keyboard=True,external_requests=0,passed=True,production_approved=False)
        assert raw==_read(GUIDE,1<<16)
    assert json.loads(_read(output/'summary.json',4096))==dict(report,scratch_removed=True)
    print('PASS',total,'samples,',views,'views')


if __name__=='__main__':
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit('Use python3.12 -IB')
    os.umask(0o077)
    parser=ArgumentParser(allow_abbrev=False)
    for arg in ('media','output'):
        parser.add_argument('--'+arg,type=_cli_path,required=True)
    check(**vars(parser.parse_args()))
