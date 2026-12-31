"""Only one authenticated student's released attempt may carry a private teacher comment."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json

import pytest

from autograde.instructor_results_query import CourseResultsQuery
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformConflict, PlatformNotFound
from autograde.student_portal_data import submission_overview
from autograde.submission_guidance import instructor_guidance, save_guidance
from test_course_portal import claim, connect, portal, register_member
from test_legacy_student_portal_api import COURSE, KEY, OTHER, login, own
from test_student_browser_sessions import CookieBrowser
from test_student_portal_home import submit
from test_student_workbench_api import detail_path, make_result, read

MESSAGE = '반복문의 마지막 값을 확인하세요.\n<script>private-note</script>'
TEACHER = 'synthetic-author'


def send(state, sid, revision=0, message=MESSAGE, **options):
    return save_guidance(state, COURSE, sid, revision=revision, message=message, actor=TEACHER, **options)


def student(web, key=KEY):
    browser = CookieBrowser(web)
    login(browser, key=key)
    return browser, own(browser)['csrf']


def ack(browser, csrf, sid, revision, *, course=COURSE, expected=200, **kwargs):
    data = {'csrf': csrf, 'revision': str(revision)}
    status, headers, raw = browser.request(detail_path(sid, course) + '/guidance/acknowledge', data=data, **kwargs)
    assert status == expected, raw
    assert headers['Cache-Control'] == 'no-store'
    assert TEACHER not in raw.decode()
    if expected != 200:
        assert 'private-note' not in raw.decode()
        return json.loads(raw)['error']
    return json.loads(raw)['result']


def test_ack_is_explicit_revision_bound_idempotent_and_does_not_change_grade(portal, tmp_path):
    web, _, services, _, _ = portal
    state = services[COURSE].state
    sid = make_result(portal, tmp_path)
    browser, csrf = student(web)
    before = read(browser, detail_path(sid))
    assert 'instructor_guidance' not in before
    assert send(state, sid)['revision'] == 1
    for projection in (own(browser)['overview'], read(browser, '/student/api/home')['courses']):
        assert 'private-note' not in json.dumps(projection) and TEACHER not in json.dumps(projection)
    for items in ('latest', 'history'):
        row = own(browser)['overview'][items][0]
        assert row['instructor_guidance']['revision'] == 1
        assert row['instructor_guidance']['acknowledged_at'] is None
    detail = read(browser, detail_path(sid))
    first = detail.pop('instructor_guidance')
    assert detail == before and first['message'] == MESSAGE and first['version'] == 1
    assert instructor_guidance(state, COURSE, sid)['acknowledged_at'] is None
    receipt = ack(browser, csrf, sid, 1)
    assert receipt['course_key'] == COURSE and receipt['student_key'] == KEY and receipt['submission_id'] == sid
    confirmed = receipt['instructor_guidance']['acknowledged_at']
    assert confirmed and ack(browser, csrf, sid, 1) == receipt
    assert send(state, sid)['acknowledged_at'] == confirmed
    assert send(state, sid, 1, MESSAGE)['acknowledged_at'] == confirmed
    assert send(state, sid, 1, '변경한 안내')['acknowledged_at'] is None
    assert ack(browser, csrf, sid, 1, expected=409)['code'] == 'guidance_changed'
    with pytest.raises(PlatformConflict):
        send(state, sid, 1, '다른 창의 내용')
    revised = ack(browser, csrf, sid, 2)['instructor_guidance']
    assert revised['message'] == '변경한 안내' and revised['acknowledged_at']
    assert send(state, sid, 2, '', withdraw=True)['revision'] == 3
    ack(browser, csrf, sid, 2, expected=409)
    assert read(browser, detail_path(sid)) == before
    assert 'instructor_guidance' not in own(browser)['overview']['latest'][0]
    with state._connection() as db:
        row = db.execute('SELECT * FROM submission_guidance WHERE submission_id=?', (sid,)).fetchone()
        assert row['message'] == '' and row['acknowledged_at'] is None


def test_ack_requires_logged_in_owner_course_origin_and_valid_form(portal, tmp_path):
    web, _, services, _, _ = portal
    state = services[COURSE].state
    sid = make_result(portal, tmp_path)
    send(state, sid)
    browser, csrf = student(web)
    register_member(state, '20261111', [COURSE])
    stranger, other_csrf = student(web, '20261111')
    assert stranger.request(detail_path(sid))[0] == 404
    assert 'instructor_guidance' not in json.dumps(own(stranger))
    ack(stranger, other_csrf, sid, 1, expected=404)
    status, _, body = stranger.request(f'/courses/{COURSE}/results/{sid}/guidance/acknowledge',
                                      data={'csrf': other_csrf, 'revision': '1'})
    assert status == 404
    assert all(value not in body.decode() for value in (
        sid, KEY, 'private-note', other_csrf, 'aria-label="수업 메뉴"', 'action="/student/logout"'))
    ack(browser, own(browser, OTHER)['csrf'], sid, 1, course=OTHER, expected=404)
    ack(browser, 'bad', sid, 1, expected=403)
    ack(browser, csrf, sid, 1, origin='https://other.invalid', expected=403)
    ack(CookieBrowser(web), csrf, sid, 1, expected=401)
    url = detail_path(sid) + '/guidance/acknowledge'
    assert browser.request(url)[0] == 405
    assert browser.request(url, data={'csrf': csrf, 'revision': '1', 'student_id': '2'})[0] == 400
    for invalid in ('-1', '01', 0, '1.0', '9' * 17):
        ack(browser, csrf, sid, invalid, expected=400)
    assert instructor_guidance(state, COURSE, sid)['acknowledged_at'] is None
    assert instructor_guidance(state, OTHER, sid) is None


@pytest.mark.parametrize('policy,published', [('score_only', True), ('immediate', False)])
def test_private_or_score_only_grade_never_accepts_teacher_message(portal, tmp_path, policy, published):
    state = portal[2][COURSE].state
    sid = make_result(portal, tmp_path, policy=policy, published=published)
    assert instructor_guidance(state, COURSE, sid) is None
    with pytest.raises(PlatformNotFound):
        send(state, sid)
    results = CourseResultsQuery(state, can_write_guidance=True)
    assert 'can_write_guidance' not in results.read(COURSE, {'status': 'submitted'})['rows'][0]
    browser, csrf = student(portal[0])
    ack(browser, csrf, sid, 1, expected=404)
    assert 'instructor_guidance' not in json.dumps(own(browser))


def test_old_guidance_has_separate_link_across_history_limit_and_cannot_be_overwritten(portal, tmp_path):
    web, api, services, _, _ = portal
    state = services[COURSE].state
    first = make_result(portal, tmp_path)
    token = connect(api, claim(web, COURSE))[1]['access_token']
    send(state, first)
    second = submit(portal, tmp_path, number=2, token=token, score=6, published=True)
    send(state, second, message='두 번째 제출에 대한 안내')
    current = submit(portal, tmp_path, number=3, token=token)
    assert CourseResultsQuery(state).read(COURSE, {'status': 'guidance_pending'})['total'] == 0
    assert not instructor_guidance(state, COURSE, first)['can_write']
    with pytest.raises(PlatformConflict):
        send(state, first, 1, '잘못된 댓글')
    browser, csrf = student(web)
    credential = state.get_student_password_credential(student_key=KEY, course_key=COURSE)
    bounded = submission_overview(state, credential, limit=1)
    latest, = bounded['latest']
    assert latest['submission_id'] == current and 'instructor_guidance' not in latest
    assert bounded['history_truncated'] and 'instructor_guidance' not in bounded['history'][0]
    assert latest['previous_guidance_pending'] == {'count': 2, 'submission_id': second, 'revision': 1}
    assert read(browser, detail_path(second))['instructor_guidance']['version'] == 2
    ack(browser, csrf, second, 1)
    assert own(browser)['overview']['latest'][0]['previous_guidance_pending']['submission_id'] == first
    send(state, first, 1, '', withdraw=True)
    assert 'previous_guidance_pending' not in own(browser)['overview']['latest'][0]
    assert 'instructor_guidance' not in read(browser, detail_path(first))


def test_racing_edits_commit_once_and_inactive_release_is_inaccessible(portal, tmp_path):
    state = portal[2][COURSE].state
    sid = make_result(portal, tmp_path)
    for invalid in ('  ', 'a' * 1001, 'a\x00b'):
        with pytest.raises(ValueError):
            send(state, sid, message=invalid)

    def edit(i):
        try:
            return send(state, sid, message=f'편집 {i}')
        except PlatformConflict:
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        winners = [result for result in pool.map(edit, range(4)) if result is not None]
    assert len(winners) == 1 and winners[0]['revision'] == 1
    browser, csrf = student(portal[0])
    with state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET active=0 WHERE course_key=?', (COURSE,))
    assert instructor_guidance(state, COURSE, sid) is None
    ack(browser, csrf, sid, 1, expected=404)
    assert browser.request(detail_path(sid))[0] == 404
    assert 'instructor_guidance' not in json.dumps(own(browser))


def test_privacy_archive_purges_comment_and_confirmation_preserving_another_course(portal, tmp_path):
    from autograde.course_admin import CourseAdminService
    from autograde.course_deletion_runtime import configure_course_deletion
    from autograde.settings import AppPaths

    web, api, services, _, _ = portal
    state = services[COURSE].state
    courses = CourseAdminService(state)

    class Registry:
        def invalidate(self, course):
            assert course == COURSE

    configure_course_deletion(AppPaths.from_value(tmp_path).ensure(), courses, Registry())
    sid = make_result(portal, tmp_path)
    send(state, sid)
    browser, csrf = student(web)
    ack(browser, csrf, sid, 1)
    token = connect(api, claim(web, OTHER))[1]['access_token']
    other = submit(portal, tmp_path, number=2, token=token, course=OTHER, score=7, published=True)
    save_guidance(state, OTHER, other, revision=0, actor=TEACHER, message='다른 수업 기록')
    courses.set_status(COURSE, 'archived')
    assert instructor_guidance(state, COURSE, sid) is None
    assert instructor_guidance(state, OTHER, other)['message'] == '다른 수업 기록'
    with state._connection() as db:
        assert not db.execute('SELECT 1 FROM submission_guidance WHERE course_key=?', (COURSE,)).fetchone()
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        stored = dict(db.execute('SELECT * FROM admin_course_privacy_archives WHERE course_key=?', (COURSE,)).fetchone())
        assert 'private-note' not in json.dumps(stored) and sid not in json.dumps(stored)


def test_classic_result_ack_requires_same_revision_and_csrf(portal, tmp_path):
    web, _, services, _, _ = portal
    state = services[COURSE].state
    sid = make_result(portal, tmp_path)
    send(state, sid)
    browser, csrf = student(web)
    detail = f'/courses/{COURSE}/results/{sid}'
    status, headers, raw = browser.request(detail)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    html = raw.decode()
    assert '&lt;script&gt;private-note&lt;/script&gt;' in html and '<script>private-note' not in html
    action = detail + '/guidance/acknowledge'
    assert action in html and '확인했어요' in html and TEACHER not in html
    assert browser.request(action)[0] == 405
    status, _, rejected = browser.request(action, data={'csrf': 'invalid', 'revision': '1'})
    assert status == 403
    assert all(value not in rejected.decode() for value in (
        csrf, sid, KEY, 'aria-label="학생 메뉴"', 'aria-label="수업 메뉴"', 'action="/student/logout"'))
    send(state, sid, 1, '새로운 내용')
    status, headers, raw = browser.request(action, data={'csrf': csrf, 'revision': '1'})
    assert status == 409 and headers['Cache-Control'] == 'no-store'
    conflict = raw.decode()
    assert 'class="portal-wide"' in conflict and 'role="alert"' in conflict
    assert 'aria-label="학생 메뉴"' in conflict and 'aria-label="수업 메뉴"' in conflict
    assert f'href="/courses/{COURSE}/results" aria-current="page"' in conflict
    assert f'data-parent-link href="/courses/{COURSE}/results"' in conflict
    assert f'class="portal-action" href="{detail}#guidance"' in conflict
    assert 'action="/student/logout"' in conflict
    assert all(value not in conflict for value in (KEY, 'private-note', '새로운 내용', TEACHER, action))
    assert '새로운 내용' in browser.request(detail)[2].decode()
    assert instructor_guidance(state, COURSE, sid)['acknowledged_at'] is None
    status, headers, _ = browser.request(action, data={'csrf': csrf, 'revision': '2'})
    assert status == 303 and headers['Location'] == detail + '#guidance'
    assert instructor_guidance(state, COURSE, sid)['acknowledged_at']
    assert action not in browser.request(detail)[2].decode()


def test_teacher_pending_filter_and_snapshot_exclude_text_and_older_attempts(portal, tmp_path):
    web, _, services, _, _ = portal
    state = services[COURSE].state
    sid = make_result(portal, tmp_path)
    results = CourseResultsQuery(state, can_write_guidance=True)
    waiting = {'status': 'guidance_pending'}
    initial = results.read(COURSE, waiting)
    assert initial['total'] == 0
    assert results.read(COURSE, {'status': 'published'})['rows'][0]['can_write_guidance']
    send(state, sid)
    sent = results.read(COURSE, waiting)
    assert sent['total'] == 1 and sent['version'] != initial['version']
    assert sent['rows'][0]['instructor_guidance']['acknowledged_at'] is None
    assert 'private-note' not in json.dumps(sent) and TEACHER not in json.dumps(sent)
    assert 'can_write_guidance' not in CourseResultsQuery(state).read(COURSE, waiting)['rows'][0]
    assert results.read(OTHER, waiting)['total'] == 0
    browser, csrf = student(web)
    receipt = ack(browser, csrf, sid, 1)
    with pytest.raises(PlatformAPIError) as stale:
        results.read(COURSE, {**waiting, 'version': sent['version']})
    assert stale.value.status == 409
    assert results.read(COURSE, waiting)['total'] == 0
    reviewed = results.read(COURSE, {'status': 'published'})['rows'][0]['instructor_guidance']
    assert reviewed['acknowledged_at'] == receipt['instructor_guidance']['acknowledged_at']
    send(state, sid, 1, '다시 확인해 주세요.')
    assert results.read(COURSE, waiting)['total'] == 1
    send(state, sid, 2, '', withdraw=True)
    assert results.read(COURSE, waiting)['total'] == 0
    assert 'instructor_guidance' not in results.read(COURSE, {'status': 'published'})['rows'][0]


def test_future_publication_is_not_an_ide_previous_best_or_a_feedback_target(portal, tmp_path):
    web, api, services, _, _ = portal
    state = services[COURSE].state
    token = connect(api, claim(web, COURSE))[1]['access_token']
    first = submit(portal, tmp_path, number=1, token=token, score=5, published=True)
    second = submit(portal, tmp_path, number=2, token=token, score=10)
    state.publish_bundle_result(second, at=datetime.now(timezone.utc) + timedelta(days=1))
    assert instructor_guidance(state, COURSE, second) is None
    row = CourseResultsQuery(state, can_write_guidance=True).read(COURSE, {'status': 'submitted'})['rows'][0]
    assert 'can_write_guidance' not in row
    third = submit(portal, tmp_path, number=3, token=token)
    assert state.get_bundle_previous_best(third)['submission_id'] == first
    service = services[COURSE]
    assert service.get_submission(token, third)['submission']['previous_best']['submission_id'] == first
    assert service.get_submission(token, second)['submission']['state'] == 'graded'
    with pytest.raises(PlatformAPIError) as denied:
        service.get_result(token, second)
    assert denied.value.status == 404
    assert own(student(web)[0])['overview']['latest'][0]['previous_best_id'] == first


def test_ack_refreshes_badges_but_does_not_invalidate_unfiltered_pages(portal, tmp_path):
    web, api, services, _, _ = portal
    state = services[COURSE].state
    sid = make_result(portal, tmp_path)
    results = CourseResultsQuery(state, can_write_guidance=True)
    initial = results.read(COURSE, {})
    assert 'guidance_version' not in initial
    query = {'assignment_id': initial['rows'][0]['assignment_id']}
    full = results.read(COURSE, query)
    send(state, sid)
    first = results.read(COURSE, {**query, 'version': full['version']})
    watch = results.read(COURSE, {**query, 'progress_only': '1'})
    assert first['guidance_version'] == watch['guidance_version']
    assert watch['version'] == full['version']
    waiting = {**query, 'status': 'guidance_pending'}
    outstanding = results.read(COURSE, waiting)
    assert outstanding['version'] == results.read(COURSE, {**waiting, 'progress_only': '1'})['version']
    assert outstanding['version'] != watch['version']
    send(state, sid, 1, '힌트 수정')
    edited = results.read(COURSE, {**waiting, 'version': outstanding['version']})
    assert edited['guidance_version'] != first['guidance_version']
    browser, csrf = student(web)
    ack(browser, csrf, sid, 2)
    checked = results.read(COURSE, {**query, 'version': full['version']})
    assert checked['version'] == full['version'] and checked['guidance_version'] != edited['guidance_version']
    assert checked['rows'][0]['instructor_guidance']['acknowledged_at']
    assert results.read(COURSE, {**waiting, 'progress_only': '1'})['version'] != outstanding['version']
    with pytest.raises(PlatformAPIError) as stale:
        results.read(COURSE, {**waiting, 'version': outstanding['version']})
    assert stale.value.status == 409
    token = connect(api, claim(web, COURSE))[1]['access_token']
    submit(portal, tmp_path, number=2, token=token, score=6, published=True)
    newer = results.read(COURSE, query)
    assert 'guidance_version' not in newer
    assert newer['version'] != full['version']
    send(state, sid, 2, '', withdraw=True)
    assert results.read(COURSE, query)['version'] == newer['version']
