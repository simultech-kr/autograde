"""The classic receipt view and the student API must disclose the same attempt."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from autograde.assignment_admin import initialize_assignment_admin
from autograde.platform_state import utc_iso
from test_course_portal import claim, connect, portal, request
from test_legacy_student_portal_api import COURSE, KEY, OTHER, login, own
from test_student_browser_sessions import CookieBrowser
from test_student_portal_home import submit
from test_student_workbench_api import detail_path, make_result


def page_path(sid, course=COURSE):
    return f'/courses/{course}/results/{sid}'


def readers(web, *, key=KEY, password='student-pass-2026', course=COURSE):
    browser = CookieBrowser(web)
    login(browser, key=key, password=password)
    token = 'autograde_member=' + browser.cookie('autograde_member')
    return browser, lambda path: request(web, path, cookie=token)


def check(response, expected, content_type):
    status, headers, raw = response
    assert status == expected
    assert headers['Cache-Control'] == 'no-store'
    assert headers['Content-Type'].startswith(content_type)
    text = raw.decode()
    assert 'NOT_PUBLIC' not in text and '/private/grader' not in text
    return text


def details(sessions, sid, *, course=COURSE, expected=200):
    browser, classic = sessions
    payload = json.loads(check(browser.request(detail_path(sid, course)), expected, 'application/json'))
    pages = [check(get(page_path(sid, course)), expected, 'text/html')
             for get in (classic, browser.request)]
    if expected != 200:
        assert 'result' not in payload
        for page in pages:
            assert '3 / 10점' not in page and '출력 마지막 줄' not in page
    return pages, payload


def test_same_title_context_stays_with_public_attempts_across_limits_and_visibility_changes(portal, tmp_path):
    from autograde.assignment_choice import due_label
    from autograde.student_portal_data import submission_overview

    web, api, services, _, _ = portal
    state = services[COURSE].state
    first = make_result(portal, tmp_path)
    token = connect(api, claim(web, COURSE))[1]['access_token']
    pending = submit(portal, tmp_path, number=2, token=token)
    target = 'asn_' + COURSE
    source = state.get_bundle_assignment(target)
    fields = ('course_key', 'starter_path', 'starter_digest', 'starter_size_bytes', 'assessment_path',
              'assessment_digest', 'runner_image', 'rubric_version', 'max_score', 'opens_at', 'due_at')
    state.register_bundle_assignment_release(assignment_id='other_lab', assignment_key='other_lab',
        title=source.title, release_id='v1', result_policy='immediate', ready=True,
        **{field: getattr(source, field) for field in fields})
    expected = f'과제 01 · {due_label(source.due_at)}'
    label = f'과제 01 · {source.title} · {due_label(source.due_at)}'
    credential = state.get_student_password_credential(student_key=KEY, course_key=COURSE)
    limited = submission_overview(state, credential, limit=1)
    assert limited['assignments'][0]['assignment_id'] == 'other_lab'
    assert limited['latest'][0]['title_context'] == limited['history'][0]['title_context'] == expected
    focused = submission_overview(state, credential, assignment_id=target)
    assert focused['assignments'][0]['title_context'] == expected
    assert focused['latest'][0]['submission_id'] == pending
    assert focused['latest'][0]['score'] is None and focused['latest'][0]['previous_best_id'] == first
    assert [row['title_context'] for row in focused['history']] == [expected, expected]
    sessions = readers(web)
    browser, classic = sessions
    assert own(browser)['overview']['latest'][0]['title_context'] == expected
    home = check(classic(f'/courses/{COURSE}/portal'), 200, 'text/html')
    assert label in home and f'과제 02 · {source.title}' in home
    results = check(classic(f'/courses/{COURSE}/results'), 200, 'text/html')
    assert results.count(f'<h3>{label}</h3>') == 4  # summary, latest, two attempts
    pages, _ = details(sessions, first)
    assert all(label in page and 'other_lab' not in page for page in pages)

    # Archived and scheduled siblings must not even change the visible result's label.
    with state._write() as db:
        db.execute("UPDATE bundle_assignment_releases SET active=0, ready=0 WHERE assignment_id='other_lab'")
    state.register_bundle_assignment_release(assignment_id='future_lab', assignment_key='future_lab',
        title=source.title, release_id='v1', result_policy='immediate', ready=True,
        opens_at=datetime.now(timezone.utc) + timedelta(hours=1),
        **{field: getattr(source, field) for field in fields if field != 'opens_at'})
    overview = own(browser)['overview']
    for group in ('assignments', 'latest', 'history'):
        assert all('title_context' not in row for row in overview[group])
    pages, _ = details(sessions, first)
    assert all('과제 01 · ' not in page and '과제 구분' not in page for page in pages)


def test_history_links_match_each_attempt_even_while_the_resubmission_is_pending(portal, tmp_path):
    web, api, _, _, _ = portal
    first = make_result(portal, tmp_path)
    token = connect(api, claim(web, COURSE))[1]['access_token']
    pending = submit(portal, tmp_path, number=2, token=token)
    sessions = readers(web)
    browser, classic = sessions
    overview = own(browser)['overview']
    assert [(row['submission_id'], row['feedback_policy']) for row in overview['history']] == [
        (pending, None), (first, 'details_allowed')]
    assert all('rubric' not in row and 'diagnostics' not in row for row in overview['history'])
    results = check(classic(f'/courses/{COURSE}/results'), 200, 'text/html')
    assert f'href="{page_path(first)}"' in results
    assert page_path(pending) not in results
    assert '출력 마지막 줄' not in results
    pages, payload = details(sessions, first)
    assert payload['result']['submission_id'] == first
    assert payload['result']['result']['score'] == 3
    for page in pages:
        assert '3 / 10점' in page and '출력 형식' in page
        assert '출력 마지막 줄을 확인하세요.' in page and '줄바꿈과 공백을 비교하세요.' in page
        assert '공개 테스트를 다시 실행하세요.' in page
        assert f'href="/courses/{COURSE}/results#history-{first}"' in page
        assert page_path(pending) not in page
    details(sessions, pending, expected=404)
    state = portal[2][COURSE].state
    state.transition_bundle_submission(pending, 'running')
    state.record_bundle_graded_result(pending, result_id='next-attempt', score=7.5, max_score=10)
    state.publish_bundle_result(pending)
    older, _ = details(sessions, first)
    newer, _ = details(sessions, pending)
    for page in older:
        assert page_path(pending) in page and '3 / 10점' in page and '출력 마지막 줄' in page
    for page in newer:
        assert page_path(first) in page and '7.5 / 10점' in page and '+4.5점' in page
        assert f'href="/courses/{COURSE}/results#current-{pending}"' in page
        assert '출력 마지막 줄' not in page


def test_score_only_never_reads_or_releases_rubric_even_when_storage_is_broken(portal, tmp_path):
    sid = make_result(portal, tmp_path, policy='score_only')
    sessions = readers(portal[0])
    history, = own(sessions[0])['overview']['history']
    assert history['feedback_policy'] == 'score_only'
    for corrupt in (False, True):
        if corrupt:
            with portal[2][COURSE].state._write() as db:
                db.execute("UPDATE bundle_submission_results SET rubric_json='{', diagnostics_json='bad' "
                           "WHERE submission_id=?", (sid,))
        pages, payload = details(sessions, sid)
        for page in pages:
            assert '3 / 10점' in page
            assert '출력 형식' not in page and '줄바꿈과 공백' not in page and '공개 테스트' not in page
        public = payload['result']
        assert not public['feedback_available'] and public['result']['score'] == 3
        assert public['result']['rubric'] == {} and public['result']['diagnostics'] == []


@pytest.mark.parametrize('policy', ('manual', 'after_deadline', 'immediate', 'score_only'))
def test_publication_wait_discloses_only_a_current_hold(portal, tmp_path, monkeypatch, policy):
    import autograde.student_portal_data as projection

    sid = make_result(portal, tmp_path, policy=policy, published=False)
    sessions = readers(portal[0])
    details(sessions, sid, expected=404)
    initial = own(sessions[0])['overview']
    for row in (initial['latest'][0], initial['history'][0]):
        assert row['submission_id'] == sid and row['state'] == 'graded'
        assert row.get('publication_wait') == (policy if policy in ('manual', 'after_deadline') else None)
        assert row['score'] is row['max_score'] is row['published_at'] is row['feedback_policy'] is None
    if policy == 'after_deadline':
        state = portal[2][COURSE].state
        due = state.get_bundle_assignment('asn_workbench_after_deadline').due_at
        monkeypatch.setattr(projection, 'utc_iso', lambda: due)
        after = own(sessions[0])['overview']['latest'][0]
        assert 'publication_wait' not in after and after['score'] is None


def test_explicit_publication_and_html_escaping(portal, tmp_path):
    sid = make_result(portal, tmp_path, policy='manual', published=False)
    state = portal[2][COURSE].state
    sessions = readers(portal[0])
    details(sessions, sid, expected=404)
    with state._write() as db:
        db.execute('UPDATE bundle_submission_results SET rubric_json=? WHERE submission_id=?',
                   (json.dumps({'output': {'title': 'Output', 'feedback': '<b>comment</b> & spaces'}}), sid))
    state.publish_bundle_result(sid)
    pages, payload = details(sessions, sid)
    assert 'publication_wait' not in own(sessions[0])['overview']['history'][0]
    assert payload['result']['result']['rubric']['output']['feedback'] == '<b>comment</b> & spaces'
    for page in pages:
        assert '<b>comment</b>' not in page and '&lt;b&gt;comment&lt;/b&gt; &amp; spaces' in page


def test_after_deadline_feedback_becomes_visible_at_the_published_boundary(portal, tmp_path, monkeypatch):
    import autograde.student_portal_data as projection
    import autograde.student_workbench_api as workbench

    sid = make_result(portal, tmp_path, policy='after_deadline', published=False)
    state = portal[2][COURSE].state
    due = state.get_bundle_assignment('asn_workbench_after_deadline').due_at
    state.publish_bundle_result(sid, at=due)
    sessions = readers(portal[0])
    now = utc_iso(datetime.fromisoformat(due.replace('Z', '+00:00')) - timedelta(seconds=1))
    monkeypatch.setattr(projection, 'utc_iso', lambda: now)
    monkeypatch.setattr(workbench, 'utc_iso', lambda: now)
    details(sessions, sid, expected=404)
    assert own(sessions[0])['overview']['history'][0]['score'] is None
    now = due
    pages, payload = details(sessions, sid)
    assert all('출력 마지막 줄' in page for page in pages)
    assert payload['result']['result']['published_at'] == due
    assert own(sessions[0])['overview']['history'][0]['feedback_policy'] == 'details_allowed'


def test_corrupt_public_documents_are_unavailable_without_disclosing_stored_data(portal, tmp_path):
    sid = make_result(portal, tmp_path)
    state = portal[2][COURSE].state
    sessions = readers(portal[0])
    for rubric, diagnostics in [
        ('{"NOT_PUBLIC":', '[]'),
        ('{"output":{"hint":"NOT_PUBLIC","hint":"duplicate"}}', '[]'),
        ('[]', '[]'),
        ('{}', '{}'),
        ('{"output":{"feedback":"' + '한' * 175000 + '"}}', '[]'),
        ('{}', '[]' + ' ' * 524288),
    ]:
        with state._write() as db:
            db.execute('UPDATE bundle_submission_results SET rubric_json=?, diagnostics_json=? WHERE submission_id=?',
                       (rubric, diagnostics, sid))
        details(sessions, sid, expected=503)


def test_wrong_student_course_and_unavailable_assignments_cannot_expose_attempts(portal, tmp_path):
    web, _, services, _, _ = portal
    state = services[COURSE].state
    sid = make_result(portal, tmp_path)
    from test_course_portal import register_member
    register_member(state, '20269999', [COURSE])
    details(readers(web, key='20269999'), sid, expected=404)
    details(readers(web, course=OTHER), sid, course=OTHER, expected=404)
    sessions = readers(web)
    target = 'asn_' + COURSE
    initialize_assignment_admin(state)
    # A discarded unpublished draft must not hide unrelated results. A legacy
    # deletion attached to this very release must hide them even if still active.
    with state._write() as db:
        now = utc_iso()
        db.execute("""INSERT INTO instructor_assignment_drafts
            (draft_id,course_key,revision,document_json,created_at,updated_at,deleted_at)
            VALUES ('discarded',?,1,'{}',?,?,?)""", (COURSE, now, now, now))
    details(sessions, sid)
    with state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id='discarded'",
                   (target,))
    details(sessions, sid, expected=404)
    with state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=NULL WHERE draft_id='discarded'")
    for ready, active in [(False, True), (True, False), (False, False)]:
        state.set_bundle_assignment_availability(target, course_key=COURSE, ready=ready, active=active)
        details(sessions, sid, expected=404)
    with state._write() as db:
        db.execute('INSERT INTO instructor_assignment_deletions VALUES (?,?,?)', (target, COURSE, utc_iso()))
    details(sessions, sid, expected=404)


def test_verified_member_can_read_their_receipt_until_enrollment_is_revoked(portal, tmp_path):
    web, _, services, facade, _ = portal
    sid = make_result(portal, tmp_path)
    state = services[COURSE].state
    credential = state.get_student_password_credential(student_key=KEY, course_key=COURSE)
    browser = CookieBrowser(web)
    data, _ = login(browser)
    assert 'auth_method' not in data
    public = json.loads(check(browser.request(detail_path(sid)), 200, 'application/json'))
    assert public['result']['submission_id'] == sid
    assert '출력 마지막 줄' in check(browser.request(page_path(sid)), 200, 'text/html')
    state.upsert_enrollment(student_id=credential.student_id, course_key=COURSE, active=False)
    status, headers, body = browser.request(detail_path(sid))
    assert status in (401, 403, 404) and headers['Cache-Control'] == 'no-store'
    assert 'result' not in json.loads(body)
    status, headers, body = browser.request(page_path(sid))
    assert status in (401, 403, 404) or (status == 200 and b'name="password"' in body)
    assert headers['Cache-Control'] == 'no-store'
    assert '출력 마지막 줄' not in body.decode() and b'3 / 10' not in body


@pytest.mark.parametrize('classic', [True, False])
def test_password_rotation_during_feedback_read_discards_the_response(portal, tmp_path, monkeypatch, classic):
    from threading import Thread
    import autograde.published_grade as grades

    sid = make_result(portal, tmp_path)
    browser, legacy = readers(portal[0])
    original = grades.read_public_grade
    rotated = []

    def revoke_after_read(connection, row):
        public = original(connection, row)

        def rotate():
            with portal[3].lock:
                portal[2][COURSE].set_student_password(student_key=KEY, password='654321')
                rotated.append(row['submission_id'])

        other = Thread(target=rotate)
        other.start()
        other.join(5)
        assert not other.is_alive(), 'feedback must not hold the portal-wide login lock'
        return public

    monkeypatch.setattr(grades, 'read_public_grade', revoke_after_read)
    status, headers, body = legacy(page_path(sid)) if classic else browser.request(detail_path(sid))
    assert rotated == [sid]
    assert status in (401, 403) and headers['Cache-Control'] == 'no-store'
    assert '출력 마지막 줄' not in body.decode() and b'3 / 10' not in body
    if not classic:
        assert 'result' not in json.loads(body)


@pytest.mark.parametrize('invalid', ['future', 'source', 'early'])
def test_inconsistent_publication_omits_score_and_feedback_everywhere(portal, tmp_path, invalid):
    policy = 'after_deadline' if invalid == 'early' else 'immediate'
    sid = make_result(portal, tmp_path, policy=policy, published=invalid != 'early')
    state = portal[2][COURSE].state
    with state._write() as db:
        if invalid == 'source':
            db.execute('UPDATE bundle_submission_results SET source_digest=? WHERE submission_id=?',
                       ('sha256:' + '3' * 64, sid))
        else:
            timestamp = utc_iso(datetime.now(timezone.utc) + timedelta(days=1)) if invalid == 'future' else utc_iso()
            db.execute('UPDATE bundle_submission_results SET published_at=? WHERE submission_id=?', (timestamp, sid))
            db.execute("UPDATE bundle_submission_requests SET state='published', updated_at=? WHERE submission_id=?",
                       (timestamp, sid))
    sessions = readers(portal[0])
    details(sessions, sid, expected=404)
    overview = own(sessions[0])['overview']
    for row in overview['latest'] + overview['history']:
        assert row['score'] is None and row['published_at'] is None and row['feedback_policy'] is None
