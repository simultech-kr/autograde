"""Check the actual instructor page against concurrent HTTPS clients and independent SQLite reads."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_first_course as first
from board_load_clients import enroll, connect, wave, logout
from python_class_load import _seconds

COUNT = 40
COUNTS = ('accepted','submitted','resubmitted','published','waiting','errors')


def ledger(state, course, assignment):
    rows = state.list_bundle_dashboard_rows(course_key=course,assignment_id=assignment)
    assert len(rows)==COUNT and all(r.submission_count <= 2 for r in rows)
    # Counts are monotonic even across resubmissions if we count both publications.
    # The first round must finish publishing before round two starts.
    return (sum(bool(r.acceptance_count) for r in rows),sum(r.submission_count>0 for r in rows),
            sum(r.submission_count==2 for r in rows),
            sum((r.submission_count==2) + int(r.latest_state=='published') for r in rows))


def check_ledger(state,course,assignment,roster,number):
    rows = state.list_bundle_dashboard_rows(course_key=course,assignment_id=assignment)
    assert len(rows)==COUNT and {r.student_key for r in rows}==set(roster)
    for row in rows:
        history=roster[row.student_key]
        assert row.download_count==row.acceptance_count==1
        assert len(history)==number==row.submission_count
        if number:
            assert row.latest_state=='published'
            assert (row.latest_submission_id,row.latest_score)==history[-1][:2]
    assert len({r[0] for h in roster.values() for r in h})==COUNT*number
    assert len({r[2] for h in roster.values() for r in h})==COUNT*number


class Monitor:
    def __init__(self, teacher, session, base, assignment, output):
        self.page=teacher
        self.state=session.state
        self.base=base
        self.course=base.split('/')[2]
        self.assignment=assignment
        self.output=output
        self.samples=[]
        self.shots=set()
        assert teacher.goto(base).ok
        teacher.locator(f'a[href="{base}?view=board"]').first.click()
        self.board=teacher.locator('[data-course-board]')
        self.lesson=self.board.locator('.cb-lesson')
        expect(self.lesson).to_have_attribute('data-assignment',assignment)
        self.board.locator('[data-board-pause]').click()
        expect(self.board).to_have_attribute('data-state','paused')
        self.page_url=teacher.url
        self.start=time.monotonic()

    def snapshot(self, phase):
        before=ledger(self.state,self.course,self.assignment)
        request=self.board.locator('[data-board-refresh]')
        start=time.monotonic()
        with self.page.expect_response('**'+self.base+'/overview/live') as seen:
            request.click()
        reply=seen.value
        assert reply.status==200 and 'no-store' in reply.headers['cache-control']
        assert not reply.header_value('set-cookie') and reply.request.method=='GET'
        body=reply.json()
        assert body['total']==1 and body['selected'] is None and body['course']==self.course
        row,=body['rows']
        assert set(row)=={'assignment','title','due','enrolled',*COUNTS}
        assert row['assignment']==self.assignment and row['enrolled']==COUNT
        assert all(type(row[k]) is int and 0<=row[k]<=COUNT for k in COUNTS)
        assert row['errors']==0 and row['published']+row['waiting']==row['submitted']
        assert row['resubmitted']<=row['submitted']<=row['accepted']
        after=ledger(self.state,self.course,self.assignment)
        current=(row['accepted'],row['submitted'],row['resubmitted'],row['published']+row['resubmitted'])
        assert all(a<=b<=c for a,b,c in zip(before,current,after,strict=True)),(before,current,after)
        expect(request).not_to_have_attribute('aria-disabled','true')
        expect(self.board).to_have_attribute('data-state','paused')
        expect(self.lesson.locator('.cb-rate strong')).to_have_text(f"전체 제출 {row['submitted']}명 / {COUNT}명")
        for key in COUNTS:
            if key!='submitted':
                expect(self.lesson.locator(f'[data-count="{key}"]')).to_have_text(f'{row[key]}명')
        assert self.page.url==self.page_url
        elapsed=time.monotonic()-start
        self.samples.append(dict(phase=phase,at=round(time.monotonic()-self.start,3),
                                 display_seconds=round(elapsed,3),**{k:row[k] for k in COUNTS}))
        if phase in ('first','second') and row['waiting'] and phase not in self.shots:
            self.lesson.screenshot(path=self.output/f'{phase}.png',animations='disabled')
            self.shots.add(phase)
        return current

    def during(self,phase,operation,*args):
        with ThreadPoolExecutor(max_workers=1) as executor:
            future=executor.submit(operation,*args)
            while not future.done():
                self.snapshot(phase)
                self.page.wait_for_timeout(1000)
            data=future.result()
        final=self.snapshot(phase)
        assert final=={'connect':(40,0,0,0),'first':(40,40,0,40),'second':(40,40,40,80)}[phase]
        return data


def lesson(pw,session,output):
    errors=[]
    with pw.chromium.launch(channel='chrome',headless=True,chromium_sandbox=True,
            args=[first.certificate_flag(session.proxy),'--no-proxy-server']) as browser:
        def page():
            ctx=browser.new_context(base_url=session.origin,locale='ko-KR',service_workers='block',
                                    viewport={'width':1366,'height':960},reduced_motion='reduce')
            ctx.set_default_timeout(15000)
            ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(session.origin+'/') else r.abort())
            ctx.on('weberror',lambda _:errors.append('page error'))
            return ctx.new_page()
        admin,teacher=page(),page()
        with patch.object(first,'capture',lambda *args:None):
            base,codes=first.create_class(admin,session)
            first.permission_setup(admin,session,base,codes,teacher,output)
            first.setup_roster(teacher,base,output,seats=COUNT)
            course=base.split('/')[2]
            print('PASS roster',flush=True)
            pins=enroll(session,teacher,course,count=COUNT)
            assert len(pins)==COUNT and teacher.goto(base).ok
            expect(teacher.get_by_test_id('course-start')).to_contain_text('이용 가능 40명')
            print('PASS enrollment',flush=True)
            assignment=first.publish(teacher,base,output,readiness=True)
        watcher=Monitor(teacher,session,base,assignment,output)
        assert watcher.snapshot('initial')==(0,0,0,0)
        roster={k:[] for k in pins}
        seats,setup=watcher.during('connect',connect,session,course,assignment,pins)
        check_ledger(session.state,course,assignment,roster,0)
        print('PASS connected',flush=True)
        metrics={}
        for i,phase in enumerate(('first','second')):
            metrics[phase]=watcher.during(phase,wave,session,course,assignment,seats,roster,bool(i))
            check_ledger(session.state,course,assignment,roster,i+1)
            print('PASS '+phase,flush=True)
        assert watcher.shots=={'first','second'}
        watcher.lesson.screenshot(path=output/'published.png',animations='disabled')
        assert not watcher.lesson.locator('.cb-missing').is_visible()
        assert logout(seats)==COUNT
        assert not errors
        return dict(login=setup,**metrics,samples=watcher.samples,students=COUNT,official_receipts=2*COUNT,
                    display_seconds=_seconds([r['display_seconds'] for r in watcher.samples]),
                    distinct_versions=2*COUNT,chrome=browser.version,independent_ledger=True,loopback_browser=True,logged_out=COUNT)


def run():
    root=HERE.parents[1]
    assert __debug__ and root==Path.cwd()==first.ROOT and sys.flags.isolated and sys.dont_write_bytecode
    assert not os.environ.get('DOCKER_HOST') and os.getuid()==os.geteuid()!=0
    output=root/'screens'
    output.mkdir(mode=0o700)
    with first.first_course_server(root/'web',first.IMAGE) as session, sync_playwright() as pw:
        report=lesson(pw,session,output)
    assert not session.paths.root.exists()
    with (output/'metrics.json').open('x') as stream:
        json.dump(report,stream,sort_keys=True,allow_nan=False)
    print('PASS complete',flush=True)


if __name__=='__main__':
    try:
        run()
    except BaseException as exc:
        import traceback
        for frame in traceback.extract_tb(exc.__traceback__):
            if Path(frame.filename).parent==HERE:
                print('FAILED',Path(frame.filename).name,frame.lineno,type(exc).__name__,flush=True)
        if type(getattr(exc,'status',None)) is int:
            print('HTTP',exc.status,flush=True)
        sys.exit(1)
