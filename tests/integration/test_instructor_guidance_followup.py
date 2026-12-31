"""Exercise feedback follow-up through real instructor, student and IDE HTTP requests."""
import json
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from test_course_portal import portal, request
from test_instructor_batch_guidance import (
    COURSE, _compose, _links, _personal, _post, _preview, _second_student, room,
)
from test_instructor_portal import Elements
from test_instructor_submission_review import AUTH, BASE
from test_instructor_web_api import ROOT, api, read
from test_student_submission_guidance import ack, send, student
from test_student_workbench_api import make_result


PATH = BASE + '/guidance-followup'
CAPABILITY = 'results.guidance.followup'
A, B = '20260001', '20260002'


def _url(room, **query):
    return PATH + '?' + urlencode(dict(assignment_id=room.assignment, **query))


def _link(html, name):
    link, = [a for a in Elements(html).all('a') if a.get('data-testid') == name]
    return link['href']


def _page(room, *expected, view=None, path=None):
    target = path or (_url(room, view=view) if view else _url(room))
    status, headers, raw = request(room.web, target, authorization=AUTH)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    html = raw.decode()
    rows = [attrs for _, attrs in Elements(html).tags if attrs.get('data-testid') == 'followup-row']
    assert sorted(r['data-state'] for r in rows) == sorted(state for _, state in expected)
    assert {key for key in (A, B) if key in html} == {key for key, _ in expected}
    for private in ('조건을 다시 확인하세요', 'private-note', 'private feedback', 'private-input',
                    'private-output', 'private-source', 'synthetic-author', 'shared-instructor'):
        assert private not in html
    return html


def _retry(room, score, *, failed=()):
    (room.work / 'main.py').write_text('print("private-source")')
    bundle = room.bundles.create_from_directory(room.work, kind='submission')
    status, _, raw = request(room.ide, f'/v1/assignments/{room.assignment}/submissions', method='POST',
                             token=room.token, raw=bundle.path.read_bytes(), idempotency_key='followup-retry')
    assert status == 202
    sid = json.loads(raw)['submission']['submission_id']
    room.state.transition_bundle_submission(sid, 'queued')
    room.state.transition_bundle_submission(sid, 'running')
    room.state.record_bundle_graded_result(sid, result_id='new-result', score=score, max_score=100,
        rubric={f'case_{n}': {'status': 'failed' if n in failed else 'passed',
                              'hidden_input': 'private-input'} for n in range(1, 6)},
        diagnostics=[{'message': 'private feedback', 'raw_stdout': 'private-output'}])
    return sid


def test_batch_success_to_two_students_acknowledgement_and_published_comparison(room, tmp_path):
    second = _second_student(room, tmp_path)
    _page(room)
    session, draft, _ = _compose(room)
    reviewed, _ = _preview(room, session, dict(draft, pick_1=second))
    status, headers, _ = _post(room, session, reviewed)
    assert status == 303
    status, _, raw = request(room.web, headers['Location'], cookie=session, authorization=AUTH)
    assert status == 200 and b'batch-success' in raw
    entry = _link(raw.decode(), 'guidance-followup')
    assert entry == _url(room)
    waiting = ((A, 'waiting'), (B, 'waiting'))
    html = _page(room, *waiting, path=entry)
    assert {BASE + '/' + sid + '#submission-guidance' for sid in (room.sid, second)} <= _links(html)
    status, _, original = request(room.web, BASE + '/' + room.sid, authorization=AUTH)
    assert status == 200 and _link(original.decode(), 'guidance-followup') == entry
    assert _link(html, 'followup-back') == '/app?' + urlencode(dict(course_key=COURSE, assignment_id=room.assignment))
    filters = {a['data-filter']: a['href'] for a in Elements(html).all('a') if 'data-filter' in a}
    for view in ('all', 'unconfirmed', 'waiting', 'pending', 'improved', 'review'):
        dest = urlsplit(filters[view])
        assert not dest.netloc and dest.path == PATH
        query = parse_qs(dest.query)
        assert query['assignment_id'] == [room.assignment] and query.get('view', ['all']) == [view]
    _page(room, *waiting, path=filters['unconfirmed'])
    browser, csrf = student(room.web)
    ack(browser, csrf, room.sid, 1)
    _page(room, (B, 'waiting'), path=filters['unconfirmed'])
    _page(room, *waiting, path=filters['waiting'])

    newer = _retry(room, 97.25)
    for html in (_page(room, (A, 'pending'), (B, 'waiting')),
                 _page(room, (A, 'pending'), path=filters['pending'])):
        assert '97.25' not in html and '+17.25' not in html and '/compare/' not in html
    _page(room, path=filters['improved'])
    room.state.publish_bundle_result(newer)
    _page(room, path=filters['pending'])
    _page(room, (B, 'waiting'), path=filters['waiting'])
    _page(room, (A, 'improved'), (B, 'waiting'), path=filters['all'])
    html = _page(room, (A, 'improved'), path=filters['improved'])
    assert '97.25' in html and '+17.25' in html
    assert '이번에 통과' in html and '테스트 3' in html
    path = _link(html, 'followup-compare')
    assert path == BASE + '/' + newer + '/compare/' + room.sid
    status, headers, raw = request(room.web, path, authorization=AUTH)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert b'private-source' in raw and b'+17.25' in raw
    assert b'private-input' not in raw and b'private-output' not in raw


@pytest.mark.parametrize('score, state', [(80, 'same'), (55, 'declined')])
def test_review_filter_keeps_only_retries_needing_another_look(room, tmp_path, score, state):
    send(room.state, room.sid)
    send(room.state, _second_student(room, tmp_path))
    room.state.publish_bundle_result(_retry(room, score, failed=(3,)))
    html = _page(room, (A, state), view='review')
    assert '다시 실패' in html and '테스트 3' in html
    _page(room, view='improved')
    _page(room, (B, 'waiting'), view='waiting')


def test_improvement_does_not_hide_newly_failing_case_from_review(room):
    send(room.state, room.sid)
    room.state.publish_bundle_result(_retry(room, 90, failed=(4,)))
    for view in ('improved', 'review'):
        html = _page(room, (A, 'improved'), view=view)
        assert '이번에 통과' in html and '테스트 3' in html
        assert '새로 실패' in html and '테스트 4' in html


def test_pagination_retains_assignment_and_filter_but_not_identity(room, tmp_path, monkeypatch):
    from autograde import instructor_guidance_followup

    monkeypatch.setattr(instructor_guidance_followup, '_SIZE', 1)
    send(room.state, room.sid)
    send(room.state, _second_student(room, tmp_path))
    first = _page(room, (A, 'waiting'), view='waiting')
    next_page = _url(room, view='waiting', page=2)
    assert next_page in _links(first)
    second = _page(room, (B, 'waiting'), path=next_page)
    assert _url(room, view='waiting') in _links(second)
    assert room.sid not in second
    assert _link(second, 'followup-back').endswith('assignment_id=' + room.assignment)


def test_followup_is_read_only_and_rejects_unknown_or_ambiguous_filters(room):
    session, draft, _ = _compose(room)
    assert _post(room, session, dict(assignment_id=room.assignment, csrf=draft['csrf']), path=PATH)[0] in (404, 405)
    send(room.state, room.sid)
    assert request(room.web, _url(room))[0] == 401
    assert request(room.web, _url(room), token=room.token)[0] == 401
    _page(room, (A, 'waiting'), path=_url(room, page=1))
    for path in (PATH, PATH + '?view=waiting', _url(room, view='unknown'), _url(room, page='0'),
                 _url(room, page='-1'), _url(room, page='1.5'), _url(room, student=A),
                 _url(room, return_to='//other.invalid'), _url(room) + '&assignment_id=' + room.assignment,
                 _url(room, view='waiting') + '&view=improved', _url(room, page=1) + '&page=2'):
        status, headers, raw = request(room.web, path, authorization=AUTH)
        assert status == 400, path
        assert 'Location' not in headers and room.sid.encode() not in raw
    for path in (_url(room).replace(COURSE, 'come2201'), PATH + '?assignment_id=missing'):
        status, _, raw = request(room.web, path, authorization=AUTH)
        assert status == 404 and room.sid.encode() not in raw


def test_next_and_legacy_navigation_exclude_score_only_assignments(room, tmp_path):
    send(room.state, room.sid)
    make_result(room.api[0], tmp_path, policy='score_only')
    assert request(room.web, PATH + '?assignment_id=asn_workbench_score_only', authorization=AUTH)[0] == 404
    status, _, payload = read(room.api, assignment_id=room.assignment)
    assert status == 200
    choices = {entry['assignment_id']: entry for entry in payload['assignments']}
    assert choices['asn_workbench_score_only']['followup_unavailable'] is True
    assert choices[room.assignment].get('followup_unavailable', False) is False
    room.ui.next_ui_policy = lambda: frozenset()
    page = _page(room, (A, 'waiting'))
    back = _link(page, 'followup-back')
    assert back == BASE + '?' + urlencode(dict(assignment_id=room.assignment))
    status, _, raw = request(room.web, back, authorization=AUTH)
    assert status == 200
    links = [a['href'] for a in Elements(raw.decode()).all('a') if a.get('data-testid') == 'guidance-followup']
    # The legacy participation summary includes all assignments, even in the
    # filtered view. A score-only assignment must not offer an unusable link.
    assert links == [_url(room)]


def test_unavailable_assignment_and_disabled_review_are_hidden(room):
    assert CAPABILITY in read(room.api, ROOT + '/bootstrap')[2]['capabilities']
    send(room.state, room.sid)
    room.state.set_bundle_assignment_availability(room.assignment, course_key=COURSE, active=False)
    status, _, raw = request(room.web, _url(room), authorization=AUTH)
    assert status == 404 and room.sid.encode() not in raw
    room.state.set_bundle_assignment_availability(room.assignment, course_key=COURSE, active=True)
    _page(room, (A, 'waiting'))
    room.ui.submission_review = None
    assert CAPABILITY not in read(room.api, ROOT + '/bootstrap')[2]['capabilities']
    assert request(room.web, _url(room), authorization=AUTH)[0] == 404


def test_read_error_is_recoverable_without_sql_or_student_details(room, monkeypatch):
    import sqlite3
    from autograde import instructor_guidance_followup

    send(room.state, room.sid)

    def unavailable(*args):
        raise sqlite3.OperationalError('private database location')

    monkeypatch.setattr(instructor_guidance_followup, 'read_followup', unavailable)
    path = _url(room, view='waiting')
    status, headers, raw = request(room.web, path, authorization=AUTH)
    assert status == 503 and headers['Cache-Control'] == 'no-store'
    assert b'role="alert"' in raw and path in _links(raw.decode())
    assert b'private database location' not in raw and room.sid.encode() not in raw and A.encode() not in raw


@pytest.mark.parametrize('role', ['instructor', 'assistant', 'evaluator'])
def test_personal_instructor_scope_capability_and_revocation(room, tmp_path, role):
    send(room.state, room.sid)
    identities, session, payload = _personal(room, tmp_path, role)
    assert (CAPABILITY in payload['capabilities']) == (role == 'instructor')
    status, _, raw = request(room.web, _url(room), cookie=session)
    if role != 'instructor':
        assert status == 403 and room.sid.encode() not in raw and A.encode() not in raw
        return
    assert status == 200 and room.sid.encode() in raw and b'private-note' not in raw
    assert request(room.web, _url(room).replace(COURSE, 'come2201'), cookie=session)[0] == 404
    identities.set_grant('teacher', COURSE, allowed=False)
    status, headers, raw = request(room.web, _url(room), cookie=session)
    assert status == 303 and headers['Location'] == '/instructor/login' and room.sid.encode() not in raw


def _publish_one(room, browser=None):
    session, fields, html = _compose(room, browser)
    auth = None if browser else AUTH
    answer = _link(html, 'batch-answer')
    assert answer == BASE + '/' + room.sid
    assert request(room.web, answer, cookie=session, authorization=auth)[0] == 200
    reviewed, _ = _preview(room, session, fields, auth=auth)
    status, headers, _ = _post(room, session, reviewed, auth=auth)
    assert status == 303
    status, _, raw = request(room.web, headers['Location'], cookie=session, authorization=auth)
    assert status == 200
    assert _link(raw.decode(), 'guidance-followup') == _url(room)
    return session, _link(raw.decode(), 'batch-followup')


def _focused(room, session, url, *expected):
    auth = None if room.ui.identities else AUTH
    status, headers, raw = request(room.web, url, cookie=session, authorization=auth)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    html = raw.decode()
    assert 'batch-followup-summary' in html and _link(html, 'followup-all') == _url(room)
    assert B not in html and (A in html) == bool(expected)
    assert 'private-note' not in html and '조건을 다시 확인하세요' not in html
    rows = [r for _, r in Elements(html).tags if r.get('data-testid') == 'followup-row']
    assert [(r['data-state'], r['data-focus']) for r in rows] == list(expected)
    filters = {a['data-filter']: a['href'] for a in Elements(html).all('a') if 'data-filter' in a}
    token = parse_qs(urlsplit(url).query)['batch']
    for link in (*filters.values(), _link(html, 'followup-refresh')):
        assert parse_qs(urlsplit(link).query)['batch'] == token
    return filters, html


def test_this_group_excludes_earlier_students_and_score_gain_does_not_imply_case_pass(room, tmp_path):
    send(room.state, _second_student(room, tmp_path))
    session, url = _publish_one(room)
    _page(room, (A, 'waiting'), (B, 'waiting'))
    filters, _ = _focused(room, session, url, ('waiting', 'waiting'))
    _focused(room, session, filters['confirmed'])
    browser, csrf = student(room.web)
    ack(browser, csrf, room.sid, 1)
    _focused(room, session, filters['confirmed'], ('waiting', 'waiting'))
    newer = _retry(room, 92.5, failed=(3,))
    _, pending = _focused(room, session, filters['pending'], ('pending', 'pending'))
    assert '92.5' not in pending and '/compare/' not in pending
    room.state.publish_bundle_result(newer)
    _focused(room, session, filters['passed'])
    for view in ('improved', 'resubmitted', 'review'):
        _, html = _focused(room, session, filters[view], ('improved', 'failed'))
        assert '+12.5' in html and _link(html, 'followup-compare') == BASE + '/' + newer + '/compare/' + room.sid
    send(room.state, room.sid, revision=1, message='', withdraw=True)
    status, _, raw = request(room.web, url, cookie=session, authorization=AUTH)
    assert status == 404 and A.encode() not in raw and B.encode() not in raw
    assert _link(raw.decode(), 'followup-all') == _url(room)


def test_group_link_never_falls_back_to_unfiltered_roster(room, tmp_path):
    from autograde import platform_auth
    from test_course_portal import SECRET

    identities, browser, _ = _personal(room, tmp_path, 'instructor')
    room.api[0][2][COURSE]._instructor_authorizer = identities.authorize_course
    session, url = _publish_one(room, browser)
    filters, _ = _focused(room, session, url, ('waiting', 'waiting'))
    room.state.publish_bundle_result(_retry(room, 100))
    _focused(room, session, filters['passed'], ('improved', 'passed'))
    token = parse_qs(urlsplit(url).query)['batch'][0]
    claims = platform_auth.verify_browser_value(SECRET, 'instructor-guidance-cohort', token)
    assert set(claims) == {'at', 'scope', 'case_filter', 'count', 'proof', 'iat', 'exp'}
    assert claims['exp'] - claims['iat'] == 7200 and claims['count'] == 1
    expired = platform_auth.sign_browser_value(SECRET, 'instructor-guidance-cohort', claims,
                                                now=claims['iat'] - 7201, lifetime_seconds=7200)
    for other in (url + 'x', url + '&batch=' + token, _url(room, batch=''), _url(room, batch=expired),
                  PATH + '?' + urlencode(dict(assignment_id='other', batch=token))):
        status, _, raw = request(room.web, other, cookie=session)
        assert status in (400, 404) and A.encode() not in raw and b'followup-row' not in raw
    from test_course_portal import cookie
    from test_instructor_browser_auth import login
    status, _, raw = request(room.web, url, cookie=cookie(login(room.web)[1]))
    assert status == 404 and A.encode() not in raw
    identities.set_grant('teacher', COURSE, allowed=False)
    status, headers, raw = request(room.web, url, cookie=session)
    assert status == 303 and headers['Location'] == '/instructor/login' and A.encode() not in raw


def test_group_link_bound_to_same_teacher_browser_even_with_shared_account(room):
    session, url = _publish_one(room)
    _focused(room, session, url, ('waiting', 'waiting'))
    status, _, raw = request(room.web, url, authorization=AUTH)
    assert status == 404 and A.encode() not in raw and b'batch-followup-summary' not in raw



def test_instructor_reopens_exact_publication_from_a_new_login_without_disclosing_other_notes(room, tmp_path):
    from test_course_portal import cookie
    from test_instructor_browser_auth import login, PASSWORD

    other = _second_student(room, tmp_path)
    send(room.state, other)
    identities, original_session, _ = _personal(room, tmp_path, 'instructor')
    room.api[0][2][COURSE]._instructor_authorizer = identities.authorize_course
    _, original = _publish_one(room, original_session)
    room.state.publish_bundle_result(_retry(room, 100))
    status, response, _ = login(room.web)
    assert status == 303
    current = cookie(response)
    assert current != original_session
    status, _, expired = request(room.web, original, cookie=current)
    assert status == 404 and A.encode() not in expired
    history = _link(expired.decode(), 'followup-history')
    assert history == _url(room, view='groups')
    status, _, all_notes = request(room.web, _url(room), cookie=current)
    assert status == 200 and _link(all_notes.decode(), 'followup-history') == history
    status, headers, body = request(room.web, history, cookie=current)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    html = body.decode()
    assert '내가 보낸 공통 피드백' in html and '테스트 3' in html and '1명 변화 보기' in html
    assert not any(field in html for field in (A, B, room.sid, other, '조건을 다시 확인하세요', 'private-note'))
    renewed = _link(html, 'followup-reopen')
    assert original != renewed
    _, progress = _focused(room, current, renewed, ('improved', 'passed'))
    assert _link(progress, 'followup-history') == history
    assert request(room.web, renewed, cookie=original_session)[0] == 404
    assert request(room.web, renewed + '&view=groups', cookie=current)[0] == 400
    # Another legitimate instructor of this same section can see the course, but not my selections.
    identities.create('another', 'Another Teacher', 'instructor', PASSWORD)
    identities.set_grant('another', COURSE, allowed=True)
    colleague = cookie(login(room.web, username='another')[1])
    status, _, body = request(room.web, history, cookie=colleague)
    assert status == 200 and b'followup-reopen' not in body and A.encode() not in body
    assert request(room.web, renewed, cookie=colleague)[0] == 404
    # The original alert and the directory must both stop offering a withdrawn selection.
    send(room.state, room.sid, revision=1, message='', withdraw=True)
    status, _, body = request(room.web, history, cookie=current)
    assert status == 200 and b'followup-reopen' not in body
    assert request(room.web, renewed, cookie=current)[0] == 404
    identities.set_grant('teacher', COURSE, allowed=False)
    assert request(room.web, history, cookie=current)[0] == 303


def test_history_suppressed_for_shared_login_and_no_partial_listing_on_read_failure(room, tmp_path, monkeypatch):
    import sqlite3
    from autograde import guidance_followup

    status, _, raw = request(room.web, _url(room), authorization=AUTH)
    assert status == 200 and b'followup-history' not in raw
    history = _url(room, view='groups')
    assert request(room.web, history, authorization=AUTH)[0] == 403
    _, browser, _ = _personal(room, tmp_path, 'instructor')

    def fail(*args, **kwargs):
        raise sqlite3.OperationalError('private database name')

    monkeypatch.setattr(guidance_followup, 'recent_batches', fail)
    status, _, page = request(room.web, history, cookie=browser)
    assert status == 503 and A.encode() not in page and b'private database' not in page
    assert _link(page.decode(), 'followup-refresh') == history

