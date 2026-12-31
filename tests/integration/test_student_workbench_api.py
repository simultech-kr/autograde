"""Student task home, direct files and public feedback over real HTTP."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from test_course_portal import portal, connect, claim
from test_student_browser_sessions import CookieBrowser
from test_legacy_student_portal_api import login, own, KEY, COURSE, OTHER
from test_student_membership_api import api
from test_student_portal_home import submit
from test_student_material_http import material_http, publish_material, PDF, ZIP, assert_file
from test_exam_paper_http import exam_http, publish_paper, assert_pdf


def read(browser, path):
    status, headers, raw = browser.request(path)
    assert status == 200, raw
    assert headers['Cache-Control'] == 'no-store'
    return json.loads(raw)['result']


def detail_path(sid, course=COURSE):
    return f'/student/api/course/{course}/submissions/{sid}'


def pin(material, csrf):
    return {'csrf': csrf, 'revision': str(material['revision']), 'file_revision': str(material['file_revision'])}


def make_result(env, tmp_path, *, policy='immediate', published=True):
    web, ide, services, _, _ = env
    state = services[COURSE].state
    assignment_id = 'asn_' + COURSE
    if policy != 'immediate':
        source = state.get_bundle_assignment(assignment_id)
        assignment_id = 'asn_workbench_' + policy
        fields = ('course_key', 'starter_path', 'starter_digest', 'starter_size_bytes', 'assessment_path',
                  'assessment_digest', 'runner_image', 'rubric_version', 'max_score', 'opens_at', 'due_at')
        state.register_bundle_assignment_release(assignment_id=assignment_id, assignment_key='workbench', release_id='v1',
            title='Public feedback exercise', result_policy=policy, ready=True,
            **{key: getattr(source, key) for key in fields})
    credential = state.get_student_password_credential(student_key=KEY, course_key=COURSE)
    _, code = services[COURSE].create_authenticated_assignment_claim(credential, assignment_id)
    token = connect(ide, code)[1]['access_token']
    sid = submit(env, tmp_path, number=1, token=token, assignment_id=assignment_id)
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='workbench-result', score=3, max_score=10,
        rubric={'output': {'title': '출력 형식', 'score': 3, 'max_score': 10, 'status': 'partial',
                          'feedback': '출력 마지막 줄을 확인하세요.', 'hint': '줄바꿈과 공백을 비교하세요.',
                          'path': 'main.cpp', 'line': 3, 'hidden_input': 'NOT_PUBLIC_INPUT'},
                'api_key': {'feedback': 'NOT_PUBLIC_SECRET'}},
        diagnostics=[{'message': '공개 테스트를 다시 실행하세요.', 'severity': 'info',
                      'path': '/private/grader/path', 'raw_stdout': 'NOT_PUBLIC_STDOUT'}])
    if published:
        state.publish_bundle_result(sid)
    return sid


def test_assignment_link_returns_only_its_own_public_receipts_or_an_indistinguishable_empty_view(portal, tmp_path):
    from autograde.assignment_admin import initialize_assignment_admin
    from autograde.platform_state import utc_iso

    web, ide, services, _, _ = portal
    state = services[COURSE].state
    target = 'asn_' + COURSE
    prefix = f'/student/api/course/{COURSE}/assignments/'
    browser = CookieBrowser(web)
    assert browser.request(prefix + target)[0] == 401
    published = make_result(portal, tmp_path)
    _, auth = connect(ide, claim(web, COURSE))
    login(browser)
    queued = submit(portal, tmp_path, number=2, token=auth['access_token'])
    selected = read(browser, prefix + target)
    assert selected['assignment_scope'] == target
    assert selected['gradebook'] is None and selected['materials'] is None
    overview = selected['overview']
    assert [row['assignment_id'] for row in overview['assignments']] == [target]
    item, = overview['assignments']
    assert item['remote_practice_enabled'] is False and item['environment_package'] is None
    latest, = overview['latest']
    assert latest['submission_id'] == queued and latest['score'] is None
    assert (latest['previous_best_id'], latest['previous_best_score']) == (published, 3)
    assert [row['submission_id'] for row in overview['history']] == [queued, published]
    # Both courses are enrolled, but an assignment from another course has no visible results.
    cross = read(browser, f'/student/api/course/{OTHER}/assignments/{target}')
    assert all(cross['overview'][field] == [] for field in ('assignments', 'latest', 'history'))
    assert published not in json.dumps(cross) and queued not in json.dumps(cross)

    def empty(key):
        result = read(browser, prefix + key)
        assert result['assignment_scope'] == key
        assert result['gradebook'] is None and result['materials'] is None
        projection = result['overview']
        assert all(projection[field] == [] for field in ('assignments', 'latest', 'history'))
        assert published not in json.dumps(result) and queued not in json.dumps(result)
        return projection

    missing = empty('unknown')
    assert empty('asn_' + OTHER) == missing
    template = state.get_bundle_assignment(target)
    fields = {key: getattr(template, key) for key in ('course_key', 'starter_path', 'starter_digest',
        'starter_size_bytes', 'assessment_path', 'assessment_digest', 'runner_image', 'rubric_version', 'max_score')}
    now = datetime.now(timezone.utc)
    state.register_bundle_assignment_release(**fields, assignment_id='upcoming', assignment_key='upcoming',
        title='Upcoming', release_id='v1', result_policy='immediate', ready=True,
        opens_at=now + timedelta(days=1), due_at=now + timedelta(days=3))
    assert empty('upcoming') == missing
    initialize_assignment_admin(state)
    with state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET active=0, ready=0 WHERE assignment_id=?', (target,))
        db.execute('INSERT INTO instructor_assignment_deletions VALUES (?,?,?)', (target, COURSE, utc_iso()))
    assert empty(target) == missing


def test_home_and_course_keep_current_work_and_resolve_links_beyond_overview_cutoff(portal, tmp_path):
    web, ide, services, _, _ = portal
    state = services[COURSE].state
    target = 'asn_' + COURSE
    published = make_result(portal, tmp_path)
    template = state.get_bundle_assignment(target)
    fields = {key: getattr(template, key) for key in ('course_key', 'starter_path', 'starter_digest',
        'starter_size_bytes', 'assessment_path', 'assessment_digest', 'runner_image', 'rubric_version', 'max_score')}
    now = datetime.now(timezone.utc)
    state.register_bundle_assignment_release(**fields, assignment_id='accepted_lab', assignment_key='accepted_lab',
        title='Current lab', release_id='v1', result_policy='immediate', ready=True,
        opens_at=now - timedelta(days=2), due_at=now + timedelta(days=7))
    credential = state.get_student_password_credential(student_key=KEY, course_key=COURSE)
    _, code = services[COURSE].create_authenticated_assignment_claim(credential, 'accepted_lab')
    connect(ide, code)
    for index in range(101):
        key = f'archived_week_{index:03d}'
        state.register_bundle_assignment_release(**fields, assignment_id=key, assignment_key=key,
            title=template.title if index == 0 else key, release_id='v1', result_policy='immediate', ready=True,
            opens_at=now - timedelta(days=120), due_at=now - timedelta(days=index + 1))
    browser = CookieBrowser(web)
    login(browser)
    detail = own(browser)['overview']
    assert detail['assignments_truncated'] and len(detail['assignments']) == 100
    home = next(row['overview'] for row in read(browser, '/student/api/home')['courses'] if row['course_key'] == COURSE)
    for overview in (home, detail):
        current, evaluated = overview['assignments'][:2]
        assert current['assignment_id'] == 'accepted_lab' and current['accepted_at'] and not current['has_submission']
        assert evaluated['assignment_id'] == target and evaluated['has_submission']
        assert not any(row['assignment_id'] == 'archived_week_100' for row in overview['assignments'])
    focused = read(browser, f'/student/api/course/{COURSE}/assignments/{target}')['overview']
    item, = focused['assignments']
    assert item['assignment_id'] == target and item['title_context']
    assert '과제 구분' not in item['title_context']
    for view in (home, detail, focused):
        assert view['latest'][0]['title_context'] == item['title_context']
    assert focused['history'][0]['title_context'] == item['title_context']
    assert [row['submission_id'] for row in focused['history']] == [published]
    status, _, page = browser.request(f'/courses/{COURSE}/portal')
    assert status == 200 and b'data-accepted-assignment="accepted_lab"' in page
    older = read(browser, f'/student/api/course/{COURSE}/assignments/archived_week_100')['overview']
    assert [row['assignment_id'] for row in older['assignments']] == ['archived_week_100']


def test_focused_result_uses_visible_title_peers_in_the_same_course_only(portal):
    web, _, services, _, _ = portal
    state = services[COURSE].state
    template = state.get_bundle_assignment('asn_' + COURSE)
    fields = {key: getattr(template, key) for key in ('starter_path', 'starter_digest', 'starter_size_bytes',
        'assessment_path', 'assessment_digest', 'runner_image', 'rubric_version', 'max_score')}
    for key, title, due, course in (
        ('first', 'Python 실습', '2035-04-03T04:50:01Z', COURSE),
        ('second', 'PYTHON 실습', '2035-04-03T04:50:59Z', COURSE),
        ('later', 'python 실습', '2035-04-03T04:51:00Z', COURSE),
        ('foreign', 'Python 실습', '2035-04-03T04:51:00Z', OTHER),
        ('unrelated', 'Python 실습 2', '2035-04-03T04:51:00Z', COURSE),
    ):
        state.register_bundle_assignment_release(**fields, course_key=course, assignment_id=key, assignment_key=key,
            title=title, release_id='v1', result_policy='immediate', ready=True, due_at=due)
    browser = CookieBrowser(web)
    login(browser)
    full = {row['assignment_id']: row for row in own(browser)['overview']['assignments']}
    prefix = f'/student/api/course/{COURSE}/assignments/'
    for key, expected in (
        ('first', '과제 02 · 마감 2035-04-03 13:50 KST'),
        ('second', '과제 03 · 마감 2035-04-03 13:50 KST'),
        ('later', '과제 04 · 마감 2035-04-03 13:51 KST'),
        ('unrelated', None),
    ):
        row, = read(browser, prefix + key)['overview']['assignments']
        assert row == full[key]
        assert row.get('title_context') == expected
    assert read(browser, prefix + 'foreign')['overview']['assignments'] == []


def test_a_receipt_is_hidden_everywhere_before_the_assignment_opens(portal, tmp_path, monkeypatch):
    import autograde.student_workbench_api as workbench
    import autograde.student_portal_data as projection
    from autograde.platform_state import utc_iso

    sid = make_result(portal, tmp_path)
    state = portal[2][COURSE].state
    target = 'asn_' + COURSE
    open_at = state.get_bundle_assignment(target).opens_at
    with state._connection() as db:
        published_at = db.execute('SELECT published_at FROM bundle_submission_results WHERE submission_id=?',
                                  (sid,)).fetchone()[0]
    before = utc_iso(datetime.fromisoformat(open_at.replace('Z', '+00:00')) - timedelta(seconds=1))
    browser = CookieBrowser(portal[0])
    login(browser)
    detail_url = f'/student/api/course/{COURSE}/assignments/{target}'

    def check_visible(visible, *, published=False):
        home = next(item['overview'] for item in read(browser, '/student/api/home')['courses']
                    if item['course_key'] == COURSE)
        for view in [home, own(browser)['overview'], read(browser, detail_url)['overview']]:
            assert any(row['assignment_id'] == target for row in view['assignments']) == visible
            for section in ('latest', 'history'):
                if section not in view:
                    continue
                matching = [row for row in view[section] if row['submission_id'] == sid]
                assert bool(matching) == visible
                for row in matching:
                    assert row['score'] == (3 if published else None)
                    assert row['published_at'] == (published_at if published else None)
                    assert row['feedback_policy'] == ('details_allowed' if published else None)
        assert browser.request(detail_path(sid))[0] == (200 if published else 404)

    clock = before
    monkeypatch.setattr(projection, 'utc_iso', lambda: clock)
    monkeypatch.setattr(workbench, 'utc_iso', lambda: clock)
    check_visible(False)
    clock = open_at
    check_visible(True)
    clock = published_at
    check_visible(True, published=True)


def test_home_has_only_proven_courses_and_current_receipts_without_heavy_private_payload(portal, tmp_path):
    browser = CookieBrowser(portal[0])
    _, auth = connect(portal[1], claim(portal[0], COURSE))
    login(browser)
    previous = submit(portal, tmp_path, number=1, token=auth['access_token'], score=9, published=True)
    current = submit(portal, tmp_path, number=2, token=auth['access_token'])
    result = read(browser, '/student/api/home')
    assert result['student_key'] == KEY and not result['courses_truncated']
    assert {row['course_key'] for row in result['courses']} == {COURSE, OTHER}
    overview = next(row['overview'] for row in result['courses'] if row['course_key'] == COURSE)
    assert set(overview) == {'assignments', 'latest', 'assignments_truncated', 'latest_truncated', 'limit'}
    assert overview['latest'][0]['submission_id'] == current
    assert overview['latest'][0]['score'] is None
    assert overview['latest'][0]['previous_best_id'] == previous
    assert overview['latest'][0]['previous_best_score'] == 9
    assert all(word not in json.dumps(result) for word in ('PRIVATE_GRADER', 'gradebook', 'diagnostics', 'rubric', 'history'))
    assert browser.request('/student/api/home?student_key=20269999')[0] == 400


def test_home_never_falls_back_to_an_old_course_cookie_and_rechecks_authority(portal):
    browser = CookieBrowser(portal[0])
    assert browser.course_login()[0] == 200
    assert browser.request('/student/api/home')[0] == 200
    members = portal[3].members.store
    members.change_password(members.account(KEY), 'student-pass-2026', 'new-member-password')
    assert browser.request('/student/api/home')[0] == 401


def test_home_is_bounded_and_marks_omitted_courses(portal, monkeypatch):
    browser = CookieBrowser(portal[0])
    login(browser)
    import autograde.student_workbench_api as workbench
    monkeypatch.setattr(workbench, 'MAX_HOME_COURSES', 1)
    login(browser)
    result = read(browser, '/student/api/home')
    assert len(result['courses']) == 1 and result['courses_truncated']


def test_home_limits_per_course_assignments_and_exposes_truncation(portal, tmp_path, monkeypatch):
    make_result(portal, tmp_path, policy='score_only')
    import autograde.student_workbench_api as workbench
    monkeypatch.setattr(workbench, 'MAX_HOME_ASSIGNMENTS', 1)
    browser = CookieBrowser(portal[0])
    login(browser)
    overview = next(row['overview'] for row in read(browser, '/student/api/home')['courses'] if row['course_key'] == COURSE)
    assert len(overview['assignments']) == 1 and overview['assignments_truncated']
    assert overview['limit'] == 1


def test_home_reserves_room_for_current_unsubmitted_work_before_cutoff(portal, tmp_path, monkeypatch):
    web, _, services, facade, _ = portal
    state = services[COURSE].state
    submitted = make_result(portal, tmp_path)
    template = state.get_bundle_assignment('asn_' + COURSE)
    fields = {key: getattr(template, key) for key in ('course_key', 'starter_path', 'starter_digest',
        'starter_size_bytes', 'assessment_path', 'assessment_digest', 'runner_image', 'rubric_version', 'max_score')}
    now = datetime.now(timezone.utc)

    def release(key, *, due, opens=-30):
        state.register_bundle_assignment_release(**fields, assignment_id=key, assignment_key=key,
            title=key, release_id='v1', result_policy='immediate', ready=True,
            opens_at=now + timedelta(days=opens), due_at=None if due is None else now + timedelta(days=due))

    for number in range(1, 22):
        release(f'old_{number:02d}', due=-number)
    release('in_two_days', due=2)
    release('unlimited', due=None)
    release('future', due=4, opens=3)
    browser = CookieBrowser(web)
    login(browser)
    overview = next(course['overview'] for course in read(browser, '/student/api/home')['courses']
                    if course['course_key'] == COURSE)
    choices = overview['assignments']
    assert overview['assignments_truncated'] and len(choices) == 20
    assert [(row['assignment_id'], row['has_submission']) for row in choices[:4]] == [
        ('in_two_days', False), ('unlimited', False), (template.assignment_id, True), ('old_01', False)]
    assert all(row['assignment_id'] != 'future' for row in choices)
    assert overview['latest'][0]['submission_id'] == submitted
    detail = own(browser)['overview']
    assert len(detail['assignments']) == 24
    assert detail['assignments'][:4] == choices[:4]

    # A new submission pushes the first result out of the independent receipt
    # window. The open-ended, untouched lab is still known to be unsubmitted.
    credential = state.get_student_password_credential(student_key=KEY, course_key=COURSE)
    _, code = services[COURSE].create_authenticated_assignment_claim(credential, 'in_two_days')
    _, auth = connect(portal[1], code)
    latest = submit(portal, tmp_path, number=2, token=auth['access_token'], assignment_id='in_two_days')
    import autograde.student_workbench_api as workbench
    monkeypatch.setattr(workbench, 'MAX_HOME_ASSIGNMENTS', 1)
    bounded = next(row['overview'] for row in read(browser, '/student/api/home')['courses']
                   if row['course_key'] == COURSE)
    assert bounded['latest_truncated'] and bounded['latest'][0]['submission_id'] == latest
    single, = bounded['assignments']
    assert single['assignment_id'] == 'unlimited' and single['has_submission'] is False


@pytest.mark.parametrize(('filename', 'content', 'mime'), [(KEY + '.pdf', PDF, 'application/pdf'), (KEY + '.zip', ZIP, 'application/zip')])
def test_material_catalog_downloads_actual_own_file_without_html_handoff(material_http, filename, content, mime):
    env = material_http
    publish_material(env, filename=filename, content=content)
    browser = CookieBrowser(env.server)
    login(browser)
    result = own(browser, OTHER)
    item, = result['materials']['items']
    assert not result['materials']['truncated']
    assert item['filename'] == filename and item['size_bytes'] == len(content)
    assert item['availability'] == 'open' and item['kind'] == 'material'
    assert item['download_path'].startswith('/student/api/course/come2201/materials/mat_')
    assert all(key not in item for key in ('sha256', 'student_id', 'storage_path', 'password_hash'))
    assert_file(browser.request(item['download_path'], data=pin(item, result['csrf'])),
                content=content, content_type=mime, extension='.' + item['format'])
    other = CookieBrowser(env.server)
    other_login, _ = login(other, key='20260002')
    assert read(other, '/student/api/course/' + OTHER)['materials']['items'] == []
    assert other.request(item['download_path'], data=pin(item, other_login['csrf']))[0] == 404


def test_material_metadata_has_only_schedule_before_open_and_after_close(material_http):
    env = material_http
    publish_material(env)
    browser = CookieBrowser(env.server)
    login(browser)
    for delta, expected in ((-timedelta(seconds=1), 'scheduled'), (timedelta(hours=1), 'closed')):
        from test_student_material_http import NOW
        env.clock[0] = NOW + delta
        item, = own(browser, OTHER)['materials']['items']
        assert item['availability'] == expected
        assert item['filename'] is None and item['size_bytes'] is None and item['download_path'] is None
        assert not item['instructions'] and not item['change_note']


def test_material_download_rejects_csrf_origin_stale_revision_and_revoked_session(material_http):
    env = material_http
    publish_material(env)
    browser = CookieBrowser(env.server)
    login(browser)
    course = own(browser, OTHER)
    item, = course['materials']['items']
    payload = pin(item, course['csrf'])
    path = item['download_path']
    assert browser.request(path)[0] == 405
    for fields, origin in (({**payload, 'csrf': 'wrong'}, None), (payload, 'https://other.invalid'),
                           ({**payload, 'student_key': '20260002'}, None)):
        options = {'origin': origin} if origin else {}
        status, headers, body = browser.request(path, data=fields, **options)
        assert status == 403 and headers['Content-Type'].startswith('application/json')
        assert b'%PDF' not in body
    for key in ('revision', 'file_revision'):
        status, _, raw = browser.request(path, data={**payload, key: str(int(payload[key]) + 1)})
        assert status == 409 and json.loads(raw)['error']['code'] == 'material_changed'
    assert env.materials.receipts(OTHER, item['id'])[0]['request_count'] == 0
    api(browser, 'logout', {'csrf': course['csrf']})
    assert browser.request(path, data=payload)[0] == 401


def test_material_search_across_pages_keeps_all_visible_personal_and_common_files(material_http, tmp_path):
    from autograde.exam_papers import ExamPaperService
    from test_student_material_http import NOW
    env = material_http
    target = publish_material(env, title="이전 학습 100%_ZIP", filename=KEY + '.zip', content=ZIP).split('/')[-1]
    publish_material(env, title="타인에게만", filename="20260002.pdf")
    papers = ExamPaperService(env.state, tmp_path / 'papers', clock=lambda: env.clock[0])
    env.portal.exam_papers = papers
    env.clock[0] += timedelta(seconds=1)
    # Exercise real SQLite and both publication services. The target predates every common paper.
    for number in range(201):
        item = papers.create(OTHER, title=f"공통 자료 {number:03}", instructions="가" * 5000,
                             opens_at=NOW, closes_at=NOW + timedelta(hours=1), actor="teacher")
        key = item['paper_id']
        uploaded = papers.upload(OTHER, key, revision=item['revision'], data=PDF, actor="teacher")
        papers.publish(OTHER, key, revision=uploaded['revision'], actor="teacher")
    browser = CookieBrowser(env.server)
    login(browser)
    course = own(browser, OTHER)
    initial = course['materials']
    assert initial['total'] == 202 and len(initial['items']) == initial['page_size'] == 10
    assert initial['truncated'] and all(item['kind'] == 'exam' for item in initial['items'])
    assert all(item['instructions'] == '가' * 5000 for item in initial['items'])
    assert len(json.dumps(initial, ensure_ascii=False).encode()) < 512 * 1024
    path = f'/student/api/course/{OTHER}/materials/search'
    fields = {'csrf':course['csrf'], 'page':'1', 'query':'', 'format':'all'}

    def search(**changes):
        status, headers, raw = browser.request(path, data={**fields, **changes})
        assert status == 200 and headers['Cache-Control'] == 'no-store', raw
        return json.loads(raw)['result']

    pages = [search(page=str(number)) for number in range(1, 22)]
    ids = [item['id'] for page in pages for item in page['items']]
    assert len(set(ids)) == len(ids) == 202
    assert ids[-1] == target and not pages[-1]['truncated']
    assert search(page='99')['page'] == 21
    item, = search(query='100%_zip', format='zip')['items']
    assert item['id'] == target
    assert_file(browser.request(item['download_path'], data=pin(item, course['csrf'])),
                content=ZIP, content_type='application/zip', extension='.zip')
    assert search(query='100%_zip', format='pdf')['total'] == 0
    assert search(query='타인에게만')['total'] == 0
    assert search(query=KEY + '.zip')['total'] == 1
    env.clock[0] += timedelta(hours=1)
    assert search(query=KEY + '.zip')['total'] == 0
    sealed, = search(query='100%_zip')['items']
    assert sealed['availability'] == 'closed' and sealed['filename'] is None and not sealed['download_path']
    for edits, expected in [({'page':'0'}, 400), ({'format':'exe'}, 400), ({'query':'x'*201}, 400),
                            ({'student_key':'20260002'}, 400), ({'csrf':'stale'}, 403)]:
        assert browser.request(path, data={**fields, **edits})[0] == expected
    assert browser.request(path, data=fields, origin='https://outside.test')[0] == 403
    assert browser.request(path)[0] == 405
    assert CookieBrowser(env.server).request(path, data=fields)[0] == 401
    env.services[OTHER].set_student_password(student_key=KEY, password='654321')
    assert browser.request(path, data=fields)[0] in (401, 403)


def test_material_download_rechecks_password_after_file_verification(material_http, monkeypatch):
    env = material_http
    publish_material(env)
    browser = CookieBrowser(env.server)
    login(browser)
    course = own(browser, OTHER)
    item, = course['materials']['items']
    original = env.materials.download_snapshot
    def rotated(*args, **kwargs):
        response = original(*args, **kwargs)
        env.services[OTHER].set_student_password(student_key=KEY, password='654321')
        return response
    monkeypatch.setattr(env.materials, 'download_snapshot', rotated)
    status, _, raw = browser.request(item['download_path'], data=pin(item, course['csrf']))
    assert status == 403 and b'%PDF' not in raw


def test_home_pending_signup_has_no_course_activity(portal):
    browser = CookieBrowser(portal[0])
    assert browser.signup()[0] == 303
    result = read(browser, '/student/api/home')
    assert result['courses'] == [] and not result['courses_truncated']


def test_exam_files_use_same_inline_download_contract(exam_http):
    env = exam_http
    publish_paper(env)
    browser = CookieBrowser(env.server)
    login(browser)
    course = own(browser, OTHER)
    item, = course['materials']['items']
    assert item['kind'] == 'exam' and item['filename'] == item['id'] + '.pdf'
    assert item['size_bytes'] > 0 and item['format'] == 'pdf'
    assert_pdf(browser.request(item['download_path'], data=pin(item, course['csrf'])))
    assert browser.request(item['download_path'], data={**pin(item, course['csrf']), 'file_revision': '2'})[0] == 409


def test_published_feedback_uses_public_allowlist_and_exact_submission(portal, tmp_path):
    sid = make_result(portal, tmp_path)
    browser = CookieBrowser(portal[0])
    login(browser)
    body = read(browser, detail_path(sid))
    assert body['student_key'] == KEY and body['course_key'] == COURSE and body['submission_id'] == sid
    assert body['feedback_available'] and body['result']['score'] == 3
    latest = read(browser, f'/student/api/course/{COURSE}')['overview']['latest']
    assert next(row for row in latest if row['submission_id'] == sid)['feedback_policy'] == 'details_allowed'
    row = body['result']['rubric']['output']
    assert row['hint'] == '줄바꿈과 공백을 비교하세요.' and row['status'] == 'partial'
    assert row['path'] == 'main.cpp' and row['line'] == 3
    assert 'NOT_PUBLIC' not in json.dumps(body) and '/private/grader' not in json.dumps(body)
    assert 'path' not in body['result']['diagnostics'][0]
    assert browser.request(detail_path(sid) + '?student_key=20269999')[0] == 400
    login(browser)
    assert browser.request(detail_path(sid, OTHER))[0] == 404


@pytest.mark.parametrize('published', [False, True])
def test_feedback_never_exposes_unpublished_or_score_only_rubric(portal, tmp_path, published):
    sid = make_result(portal, tmp_path, policy='score_only', published=published)
    browser = CookieBrowser(portal[0])
    login(browser)
    latest = read(browser, f'/student/api/course/{COURSE}')['overview']['latest']
    row = next(row for row in latest if row['submission_id'] == sid)
    assert row['feedback_policy'] == ('score_only' if published else None)
    assert 'rubric' not in row and 'diagnostics' not in row
    status, _, raw = browser.request(detail_path(sid))
    assert b'\xec\xa4\x84\xeb\xb0\x94\xea\xbf\x88' not in raw
    if not published:
        assert status == 404 and json.loads(raw)['error']['code'] == 'result_not_available'
        assert b'score' not in raw
    else:
        result = json.loads(raw)['result']
        assert status == 200 and not result['feedback_available']
        assert result['result']['score'] == 3 and result['result']['rubric'] == {} and result['result']['diagnostics'] == []


def test_feedback_blocks_other_students_archived_assignments_and_revoked_password(portal, tmp_path):
    sid = make_result(portal, tmp_path)
    state = portal[2][COURSE].state
    from test_course_portal import register_member
    register_member(state, '20269999', [COURSE])
    other_browser = CookieBrowser(portal[0])
    login(other_browser, key='20269999')
    assert other_browser.request(detail_path(sid))[0] == 404
    browser = CookieBrowser(portal[0])
    login(browser)
    with state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET active=0 WHERE assignment_id=?', ('asn_' + COURSE,))
    assert browser.request(detail_path(sid))[0] == 404
    members = portal[3].members.store
    members.change_password(members.account(KEY), 'student-pass-2026', 'changed-password')
    assert browser.request(detail_path(sid))[0] == 401
