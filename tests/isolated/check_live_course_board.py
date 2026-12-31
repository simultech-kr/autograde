"""Observe a local instructor board through real HTTP. Synthetic records only."""
from argparse import ArgumentParser
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'src'), str(ROOT/'tests/integration')]

from autograde.assignment_admin import AssignmentAdminService, initialize_assignment_admin
from autograde.course_admin import CourseAdminService, EnrollmentAdminService, initialize_course_admin
from autograde.instructor_web import InstructorWeb
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require
from test_course_portal import (portal, WEB, SECRET, register_member, request, claim, connect,
                               PilotLocalGrader, BundleSubmissionProcessor, WorkspaceBuilder)
from test_instructor_submission_review import AUTH
from test_instructor_ux import release

COURSE = 'come2201'
BASE = '/courses/' + COURSE + '/instructor'
KEY = 'asn_' + COURSE
API = '/v1/assignments/' + KEY
WIDTHS = (320, 375, 600, 768, 1024, 1121, 1280, 1440)

# The test grader is trusted local code. Read the synthetic answer as text, never execute it.
GRADER = """import json, os
from pathlib import Path
answer = (Path(os.environ['AUTOGRADE_SUBMISSION_DIR']) / 'answer.txt').read_text()
score = {'correct': 100, 'partial': 60}.get(answer, 0)
print(json.dumps(dict(score=score,max_score=100,rubric={},diagnostics=[])))
"""


@contextmanager
def test_server(work):
    register = PlatformStateStore.register_bundle_assignment_release

    def install(self, **kw):
        if kw["assignment_id"] == KEY:
            path = Path(kw['assessment_path'])
            assert path.resolve() == work / 'assessment'
            (path/'grade.py').write_text(GRADER)
            kw.update(title='01. 정수의 합과 조건문', max_score=100,
                      assessment_digest=WorkspaceBuilder(work/'hashes').digest_instructor_tree(path).sha256)
        return register(self, **kw)

    with patch.object(PlatformStateStore, "register_bundle_assignment_release", install), \
            contextmanager(portal.__wrapped__)(work, SimpleNamespace()) as environment:
        server, api, services, facade, store = environment
        state = services[COURSE].state
        initialize_course_admin(state)
        initialize_assignment_admin(state)
        register_member(state, '20260002', [COURSE])
        courses = CourseAdminService(state)
        admin = AssignmentAdminService(state, AppPaths.from_value(work/'data').ensure(), course_status=courses.get_course)
        facade.instructor = InstructorWeb(courses, EnrollmentAdminService(state, SECRET), admin,
            authorize=services[COURSE]._authorize_instructor, secret=SECRET, web_url=WEB,
            dashboard_service=services.__getitem__)
        yield server, api, state, store


def check_sizes(page, output):
    views = 0
    for theme in ('light', 'dark'):
        page.emulate_media(color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size(dict(width=width,height=940))
            overflow = page.evaluate("""() => [...document.querySelectorAll(
              'html,main,.course-board,.cb-lesson,.cb-lesson dl>div,.cb-controls button,.cb-nav a,.cb-links a'
            )].filter(el => el.clientWidth && (el.getBoundingClientRect().left < -1 ||
              el.getBoundingClientRect().right > innerWidth+1 || el.scrollWidth > el.clientWidth+1))
              .map(el=>el.tagName + '.' + el.className)""")
            assert not overflow, (width, theme, overflow)
            assert page.locator('.cb-lesson').first.evaluate("""e=>[...e.querySelectorAll('a')].every(
               a=>a.hidden||a.getBoundingClientRect().height>=44)""")
            if (theme,width) in {('light',1440),('dark',375)}:
                page.screenshot(path=output / f'board-{width}.png')
            views += 1
    return views


def exercise(page, origin, server, api, state, store, work, output):
    track = []
    page.on('response',lambda res: track.append(res.status) if '/overview/live' in res.url else None)
    page.set_default_timeout(5000)
    assert page.goto(origin + BASE).ok
    page.get_by_role("link",name="수업 현황판 열기").click()
    board = page.locator('[data-course-board]')
    expect(board).to_be_visible()
    card = board.locator('[data-assignment="' + KEY + '"]')
    mode = board.locator('[data-board-mode]')
    expect(mode).to_have_text('10초마다 자동 확인')
    manual = board.locator('[data-board-refresh]')
    pause = board.locator('[data-board-pause]')
    def verify(submitted, accepted, repeated=0, waiting=0, released=0, errors=0):
        expect(card.locator('.cb-rate strong')).to_have_text(f'전체 제출 {submitted}명 / 2명')
        expect(card.locator('.cb-rate span')).to_have_text(f'미제출 {2-submitted}명')
        for k, v in dict(accepted=accepted, resubmitted=repeated, waiting=waiting,
                         published=released,errors=errors).items():
            expect(card.locator(f'[data-count="{k}"]')).to_have_text(f'{v}명')
        assert not any(word in board.inner_text() for word in ('20260001','20260002','private-diagnostic','bsub_'))
    def refresh():
        with page.expect_response(lambda res:'/overview/live' in res.url) as seen:
            manual.click()
        assert seen.value.status == 200, seen.value.status
        expect(manual).not_to_have_attribute('aria-disabled','true')
        return seen.value.json()

    verify(0,0)
    def card_offset():
        return card.evaluate('e=>e.getBoundingClientRect().top+scrollY')
    card_top = card_offset()
    # A real course login and claim are redeemed through the IDE API while the board stays open.
    _, session = connect(api,claim(server,COURSE))
    token = session['access_token']
    assert request(api, API+'/starter', token=token)[0] == 200
    expect(card.locator('[data-count=accepted]')).to_have_text('1명',timeout=16000)
    assert 200 in track
    assert abs(card_offset() - card_top) < 1, (card_offset(),card_top)
    verify(0,1)
    pause.click()
    expect(mode).to_have_text('자동 확인 중지')
    scores = []
    grader = PilotLocalGrader()
    try:
        processor = BundleSubmissionProcessor(state=state, course_key=COURSE,
            workspace_builder=WorkspaceBuilder(work/'graded'), grader=grader)
        for number, (text, score) in enumerate((('correct',100),('partial',60),('none',0))):
            source = work / ('answer-' + str(number))
            source.mkdir()
            (source/'answer.txt').write_text(text)
            artifact = store.create_from_directory(source,kind='submission')
            status, _, data = request(api, API+'/submissions', method='POST', token=token,
               idempotency_key='board-submit-'+str(number),raw=artifact.path.read_bytes())
            assert status == 202, status
            receipt = json.loads(data)['submission']['submission_id']
            refresh()
            verify(1,1,int(number>0),waiting=1)
            processor.process(receipt)
            status, _, data = request(api, '/v1/submissions/'+receipt+'/result',token=token)
            assert status==200, status
            assert json.loads(data)['result']['score']==score
            scores.append(score)
            refresh()
            verify(1,1,int(number>0),released=1)
            if score == 60:
                page.set_viewport_size(dict(width=1366,height=810))
                with page.expect_response('**/overview/live') as resumed:
                    pause.click()
                assert resumed.value.status == 200
                expect(mode).to_have_text('10초마다 자동 확인')
                board.locator('[data-board-present]').click()
                expect(page.locator('.cb-nav')).to_be_hidden()
                expect(page.locator('.cb-links')).to_be_hidden()
                assert page.locator('header:visible').count()==0
                assert not page.locator('.shell nav:visible').count()
                page.screenshot(path=output/'presentation.png')
                page.keyboard.press('Escape')
                expect(page.locator('.cb-links')).to_be_visible()
                pause.click()
                expect(mode).to_have_text('자동 확인 중지')
    finally:
        grader.close()
    assert track == [200]*8, track
    now = datetime.now(timezone.utc)
    for number in range(7):
        title = '02. 파일을 열고 자료에서 가장 긴 시간대별 평균을 계산하는 연습' if number < 2 else '실습 ' + str(number)
        if number == 2:
            title = '<img src=x onerror=alert(1)>'
        with patch.object(state,'register_bundle_assignment_release',
                          lambda _save=state.register_bundle_assignment_release, **kw: _save(**dict(kw,title=title))):
            release(state,assignment_id='long'+str(number),due_at=now+timedelta(days=number+3))
    refresh()
    expect(board.locator('.cb-lesson')).to_have_count(5)
    assert '진행 중 8개' in board.inner_text() and '과제 02' in board.inner_text()
    assert not board.locator('img').count()
    with page.expect_response('**/overview/live'):
        pause.click()
    expect(mode).to_have_text('10초마다 자동 확인')
    page.evaluate('scrollTo(0,0)')
    views = check_sizes(page,output)
    page.emulate_media(color_scheme='light')
    page.set_viewport_size(dict(width=1366,height=900))
    card.locator('.cb-pin').click()
    assert parse_qs(urlsplit(page.url).query) == {'view':['board'],'assignment_id':[KEY]}
    expect(board.locator('.cb-lesson')).to_have_count(1)
    verify(1,1,1,released=1)
    assert card.locator('.cb-missing').get_attribute('href').endswith('&status=unsubmitted')
    page.route('**/overview/live*',lambda route: route.fulfill(status=503,content_type="application/json",body="{}"))
    manual.click()
    expect(mode).to_have_text('최신 상태 확인 실패')
    verify(1,1,1,released=1)
    page.unroute('**/overview/live*')
    data = refresh()
    expect(mode).to_have_text('10초마다 자동 확인')
    data['rows'][0]['submitted'] = 3
    def inconsistent(route):
        route.fulfill(status=200, json=data)
    page.route('**/overview/live*', inconsistent)
    manual.click()
    expect(mode).to_have_text('최신 상태 확인 실패')
    verify(1,1,1,released=1)
    page.unroute('**/overview/live*')
    page.context.set_offline(True)
    expect(mode).to_have_text('오프라인')
    page.context.set_offline(False)
    expect(mode).to_have_text('10초마다 자동 확인')
    verify(1,1,1,released=1)
    state.set_bundle_assignment_availability(KEY,course_key=COURSE,active=False)
    refresh()
    expect(board.locator('.cb-empty')).to_be_visible()
    expect(board.locator('.cb-lesson')).to_have_count(0)
    assert '선택한 과제' in board.inner_text()
    page.locator('.cb-nav a').last.click()
    expect(page.locator('a[href*="view=board"]').first).to_be_visible()
    page.locator('a[href*="view=board"][href*="long6"]').click()
    expect(board.locator('[data-assignment="long6"]')).to_be_visible()
    page.context.clear_cookies()
    manual.click()
    expect(board).to_have_count(0)
    expect(page.get_by_role('alert')).to_contain_text('현황판을 닫았습니다')
    return dict(scores=scores,roster=2,accepted=1,submitted=1,resubmitted=1,published=1,unsubmitted=1,
                widths=list(WIDTHS),themes=['light','dark'],views=views,real_poll=True,portal_ide_api=True,
                real_ide=False,manual_while_paused=True,session_closed=True,focus_outside_first_five=True,
                stable_refresh_layout=True,inconsistent_counts_rejected=True,offline_recovered=True,
                presentation_exit=True,api_failure_recovered=True,unavailable_fallback=False)


def run(media, output):
    os.umask(0o077)
    with stable_run.attempt(output,media) as (work, report):
        with test_server(work) as (server,api,state,store), sync_playwright() as driver:
            origin = 'http://127.0.0.1:' + str(server.server_address[1])
            chrome = driver.chromium.launch(channel='chrome', chromium_sandbox=True)
            context = chrome.new_context(reduced_motion='reduce',locale='ko-KR')
            errors = []
            def route(r):
                if not r.request.url.startswith(origin+'/'):
                    errors.append('external request')
                    return r.abort()
                r.continue_(headers={**r.request.headers,'Authorization':AUTH})
            context.route('**/*',route)
            page = context.new_page()
            page.on('pageerror',lambda error:errors.append(str(error)[:120]))
            result = exercise(page,origin,server,api,state,store,work,work)
            assert not errors,errors
            report.update(result,chrome=chrome.version,passed=True,production_approved=False,
                          synthetic=True,external_requests=0,grader='pilot-local')
            context.close()
            chrome.close()
        # Keep the three reviewed views outside the disposable scratch directory.
        captures = output.with_name(output.name + '-pages')
        captures.mkdir(mode=0o700)
        for name in ('board-375.png','board-1440.png','presentation.png'):
            (work / name).rename(captures / name)
    _require(json.loads(_read(output/'summary.json',8192))==dict(report,scratch_removed=True),
             '임시 자료의 점유를 확인하세요.')
    print("Course board and cleanup passed.")


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Assertions must be enabled')
    parser=ArgumentParser(allow_abbrev=False)
    for name in ('media','output'):
        parser.add_argument('--'+name,type=_cli_path,required=True)
    run(**vars(parser.parse_args()))
