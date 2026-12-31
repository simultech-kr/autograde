"""Exercise common feedback across the real web, IDE and student HTTP boundaries."""
from html import escape
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from autograde import platform_auth
from autograde.instructor_identity import InstructorIdentityStore
from autograde.submission_guidance import instructor_guidance
from test_course_portal import SECRET, WEB, connect, cookie, portal, register_member, request
from test_instructor_browser_auth import PASSWORD, login
from test_instructor_case_filter import graded_case_submission
from test_instructor_portal import Elements
from test_instructor_submission_review import AUTH, BASE
from test_instructor_web import Forms
from test_instructor_web_api import ROOT, api, read
from test_student_portal_home import submit
from test_student_submission_guidance import ack, student
from test_student_workbench_api import detail_path, read as student_read


COURSE = 'come3105'
PATH = BASE + '/guidance-batch'
CAPABILITY = 'results.guidance.batch'
MESSAGE = '조건을 다시 확인하세요.\n</textarea><script>alert("x")</script> & <img src=x>'


@pytest.fixture
def room(api, tmp_path):
    state, assignment, sid, work, session = graded_case_submission(api, tmp_path)
    (web, ide, services, _, bundles), ui = api
    ui.dashboard_service = lambda key: services[key]
    ui.submission_review = lambda key, auth, receipt, index, **kw: services[key].instructor_submission_page(
        auth, receipt, index, fragment=True, **kw)
    query = dict(assignment_id=assignment, case_filter='failed:3')
    path = PATH + '?' + urlencode(query)
    assert request(web, path, authorization=AUTH)[0] == 404
    state.publish_bundle_result(sid)
    return SimpleNamespace(api=api, state=state, web=web, ide=ide, ui=ui, assignment=assignment,
                           sid=sid, path=path, query=query, work=work, bundles=bundles,
                           token=session['access_token'])


def _second_student(room, tmp_path):
    key = '20260002'
    register_member(room.state, key, [COURSE])
    credential = room.state.get_student_password_credential(student_key=key, course_key=COURSE)
    _, code = room.api[0][2][COURSE].create_authenticated_assignment_claim(credential, room.assignment)
    token = connect(room.ide, code)[1]['access_token']
    sid = submit(room.api[0], tmp_path, number=2, token=token, assignment_id=room.assignment)
    room.state.transition_bundle_submission(sid, 'running')
    room.state.record_bundle_graded_result(sid, result_id='second-case-result', score=80, max_score=100,
        rubric={f'case_{n}': {'status': 'failed' if n == 3 else 'passed'} for n in range(1, 6)})
    room.state.publish_bundle_result(sid)
    return sid


def _fields(html):
    form, = [form for form in Forms(html).forms if form.get('action') == PATH]
    assert form['method'] == 'post'
    return form['fields']


def _links(html):
    return {a['href'] for a in Elements(html).all('a') if 'href' in a}


def _compose(room, browser=None):
    status, headers, raw = request(room.web, room.path, authorization=None if browser else AUTH, cookie=browser)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    html = raw.decode()
    assert 'private feedback' not in html and 'data-dirty-guard' in html
    choices = [c for c in Elements(html).all('input') if c.get('data-testid') == 'batch-recipient']
    assert choices and not any('checked' in c for c in choices)
    choice, = [c for c in choices if c['value'] == room.sid]
    fields = dict(_fields(html), message=MESSAGE, **{choice['name']: room.sid})
    assert fields['action'] == 'preview'
    return browser or cookie(headers), fields, html


def _post(room, session, fields, *, origin=WEB, auth=AUTH, path=PATH):
    return request(room.web, path, method='POST', data=fields, cookie=session, origin=origin, authorization=auth)


def _preview(room, session, draft, *, auth=AUTH):
    status, headers, raw = _post(room, session, draft, auth=auth)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    html = raw.decode()
    assert 'data-testid="batch-publish"' in html and 'private feedback' not in html
    assert instructor_guidance(room.state, COURSE, room.sid)['revision'] == 0
    return dict(_fields(html), action='publish'), html


def test_explicit_preview_edit_publish_redirect_ack_and_retry(room, tmp_path):
    other = _second_student(room, tmp_path)
    before = room.state.get_bundle_submission(room.sid), room.state.get_bundle_receipt(room.sid)
    session, draft, html = _compose(room)
    back = '/app?' + urlencode(dict(course_key=COURSE, **room.query))
    assert back in _links(html) and '20260002' in html and 'batch-publish' not in html
    reviewed, preview = _preview(room, session, dict(draft, message='  ' + MESSAGE.replace('\n', '\r\n') + '  '))
    assert reviewed['message'] == MESSAGE and MESSAGE not in preview and escape(MESSAGE) in preview
    assert '20260001' in preview and '20260002' not in preview and other not in preview
    assert back in _links(preview)
    status, _, raw = _post(room, session, dict(reviewed, action='edit'))
    assert status == 200 and escape(MESSAGE) in raw.decode() and MESSAGE not in raw.decode()
    assert [c['value'] for c in Elements(raw.decode()).all('input') if 'checked' in c] == [room.sid]
    assert instructor_guidance(room.state, COURSE, room.sid)['revision'] == 0

    status, headers, _ = _post(room, session, reviewed)
    assert status == 303 and headers['Cache-Control'] == 'no-store'
    location = headers['Location']
    result = urlsplit(location)
    assert not result.netloc and result.path == PATH
    query = parse_qs(result.query)
    assert set(query) == {'assignment_id', 'case_filter', 'done'}
    assert all(query[k] == [v] for k, v in room.query.items())
    for purpose, token, keys in (('review', reviewed['ticket'], {'review'}),
                                 ('complete', query['done'][0], {'count', 'scope', 'at', 'proof'})):
        claims = platform_auth.verify_browser_value(SECRET, 'instructor-guidance-' + purpose, token)
        assert set(claims) == keys | {'iat', 'exp'} and claims['exp'] - claims['iat'] == 600
        assert all(text not in json.dumps(claims) for text in (room.sid, '20260001', 'alert', MESSAGE))
    for _ in range(2):
        status, headers, raw = request(room.web, location, cookie=session, authorization=AUTH)
        assert status == 200 and b'data-testid="batch-success"' in raw
        assert '1명에게 개별 공개'.encode() in raw and b'20260001' not in raw
        assert headers['Cache-Control'] == 'no-store'
        pending = '/app?' + urlencode(dict(course_key=COURSE, assignment_id=room.assignment,
                                            status='guidance_pending'))
        assert {back, pending} <= _links(raw.decode())
    status, _, raw = request(room.web, location, authorization=AUTH)
    assert status == 409 and b'batch-success' not in raw
    status, _, raw = request(room.web, location + 'x', authorization=AUTH, cookie=session)
    assert status == 409 and b'batch-success' not in raw

    browser, csrf = student(room.web)
    note = student_read(browser, detail_path(room.sid))['instructor_guidance']
    assert note['message'] == MESSAGE and note['revision'] == 1 and 'actor' not in note
    stranger, _ = student(room.web, '20260002')
    assert stranger.request(detail_path(room.sid))[0] == 404
    assert 'instructor_guidance' not in student_read(stranger, detail_path(other))
    assert instructor_guidance(room.state, COURSE, other)['revision'] == 0
    confirmed = ack(browser, csrf, room.sid, 1)['instructor_guidance']['acknowledged_at']
    assert confirmed and _post(room, session, reviewed)[0] == 409
    assert instructor_guidance(room.state, COURSE, room.sid)['acknowledged_at'] == confirmed
    assert (room.state.get_bundle_submission(room.sid), room.state.get_bundle_receipt(room.sid)) == before
    results = read(room.api, **room.query)[2]
    assert 'alert(' not in json.dumps(results) and 'shared-instructor' not in json.dumps(results)


def test_csrf_origin_auth_and_form_validation_on_preview_and_publish(room):
    session, draft, _ = _compose(room)
    reviewed, _ = _preview(room, session, draft)
    assert request(room.web, room.path)[0] == 401
    assert request(room.web, room.path + '&return_to=//invalid', authorization=AUTH)[0] == 400
    for kind in ('resolved:3', 'passed:3', 'failed:0', 'failed:51'):
        path = PATH + '?' + urlencode(dict(room.query, case_filter=kind))
        assert request(room.web, path, authorization=AUTH)[0] == 404
    for form in (draft, reviewed):
        assert _post(room, session, form, auth=None)[0] == 401
        assert _post(room, None, form)[0] == 403
        assert _post(room, session, form, origin='https://other.invalid')[0] == 403
        assert _post(room, session, dict(form, csrf='wrong'))[0] == 403
        assert _post(room, session, list(form.items()) + [('pick_0', room.sid)])[0] == 400
        for change in ({'student_key': '20260001'}, {'action': 'direct'}, {'pick_0': '../other'},
                       {'message': ' '}, {'message': '가' * 1001}, {'pick_1': room.sid}):
            assert _post(room, session, dict(form, **change))[0] == 400
    assert _post(room, session, dict(draft, action='publish'))[0] == 400
    for size in (0, 101):
        invalid = {k: v for k, v in draft.items() if not k.startswith('pick_')}
        invalid.update({f'pick_{i}': f'bsub_item{i}' for i in range(size)})
        status, _, raw = _post(room, session, invalid)
        assert status == 400 and escape(MESSAGE).encode() in raw and b'data-recovered' in raw
    assert instructor_guidance(room.state, COURSE, room.sid)['revision'] == 0


def test_ticket_binds_receipts_normalized_message_course_filter_session_and_expiry(room, tmp_path, monkeypatch):
    other = _second_student(room, tmp_path)
    session, draft, _ = _compose(room)
    reviewed, _ = _preview(room, session, draft)
    another, second_draft, _ = _compose(room)
    assert _post(room, another, dict(reviewed, csrf=second_draft['csrf']))[0] == 409
    for change in ({'message': 'changed'}, {'pick_0': other}, {'pick_1': other},
                   {'ticket': reviewed['ticket'] + 'x'}, {'ticket': ''}, {'ticket': '가' * 1025},
                   {'case_filter': 'blocked:3'}, {'assignment_id': 'asn_come3105'}):
        status, _, raw = _post(room, session, dict(reviewed, **change))
        assert status == 409 and b'batch-publish' not in raw and b'batch-success' not in raw
    assert _post(room, session, reviewed, path=PATH.replace(COURSE, 'come2201'))[0] == 409
    claims = platform_auth.verify_browser_value(SECRET, 'instructor-guidance-review', reviewed['ticket'])
    monkeypatch.setattr(platform_auth, 'time', SimpleNamespace(time=lambda: claims['exp']))
    status, _, raw = _post(room, session, reviewed)
    assert status == 409 and escape(MESSAGE).encode() in raw and b'data-recovered' in raw
    assert not any('checked' in c for c in Elements(raw.decode()).all('input'))
    for sid in (room.sid, other):
        assert instructor_guidance(room.state, COURSE, sid)['revision'] == 0


def test_resubmission_after_review_preserves_text_and_stops_the_entire_group(room, tmp_path):
    other = _second_student(room, tmp_path)
    session, draft, _ = _compose(room)
    reviewed, _ = _preview(room, session, dict(draft, pick_1=other))
    (room.work / 'main.py').write_text('print(101)')
    bundle = room.bundles.create_from_directory(room.work, kind='submission')
    status, _, raw = request(room.ide, f'/v1/assignments/{room.assignment}/submissions', method='POST',
                             token=room.token, raw=bundle.path.read_bytes(), idempotency_key='batch-resubmission')
    assert status == 202
    newer = json.loads(raw)['submission']['submission_id']
    status, _, raw = _post(room, session, reviewed)
    assert status == 409 and escape(MESSAGE).encode() in raw and b'data-recovered' in raw
    assert room.sid.encode() not in raw and newer.encode() not in raw
    choices = [c for c in Elements(raw.decode()).all('input') if c.get('data-testid') == 'batch-recipient']
    assert [c['value'] for c in choices] == [other] and 'checked' not in choices[0]
    with room.state._connection() as db:
        assert db.execute('SELECT COUNT(*) FROM submission_guidance').fetchone()[0] == 0


def test_capability_and_entry_require_review_support(room):
    assert CAPABILITY in read(room.api, ROOT + '/bootstrap')[2]['capabilities']
    room.ui.submission_review = None
    assert CAPABILITY not in read(room.api, ROOT + '/bootstrap')[2]['capabilities']
    assert request(room.web, room.path, authorization=AUTH)[0] == 404


def test_legacy_results_links_and_back_preserve_the_case_filter(room):
    room.ui.next_ui_policy = lambda: frozenset()
    back = BASE + '?' + urlencode(room.query)
    status, _, raw = request(room.web, back, authorization=AUTH)
    assert status == 200
    link, = [a for a in Elements(raw.decode()).all('a') if a.get('data-testid') == 'case-batch-guidance']
    assert link['href'] == room.path and link['target'] == '_blank' and 'noopener' in link['rel']
    for suffix in ('&student=20260001', '&status=published'):
        status, _, raw = request(room.web, back + suffix, authorization=AUTH)
        assert status == 200 and b'case-batch-guidance' not in raw
    session, draft, page = _compose(room)
    assert back in _links(page)
    reviewed, preview = _preview(room, session, draft)
    assert back in _links(preview)
    status, headers, _ = _post(room, session, reviewed)
    assert status == 303
    status, _, raw = request(room.web, headers['Location'], cookie=session, authorization=AUTH)
    assert status == 200
    pending = BASE + '?' + urlencode(dict(assignment_id=room.assignment, status='guidance_pending'))
    assert {back, pending} <= _links(raw.decode())


def _personal(room, tmp_path, role):
    identities = InstructorIdentityStore(tmp_path / 'instructor.sqlite3', browser_auth=True)
    identities.initialize()
    identities.create('teacher', 'Synthetic teacher', role, PASSWORD)
    identities.set_grant('teacher', COURSE, allowed=True)
    room.ui.identities = identities
    status, headers, _ = login(room.web)
    assert status == 303
    session = cookie(headers)
    status, _, payload = read(room.api, ROOT + '/bootstrap', authorization=None, session=session)
    assert status == 200 and (CAPABILITY in payload['capabilities']) == (role == 'instructor')
    return identities, session, payload


def test_personal_instructor_publishes_two_notes_and_expiry_only_hides_confirmation(room, tmp_path, monkeypatch):
    other = _second_student(room, tmp_path)
    _, session, payload = _personal(room, tmp_path, 'instructor')
    _, draft, _ = _compose(room, session)
    text = '한' * 1000
    reviewed, _ = _preview(room, session, dict(draft, pick_1=other, message=text), auth=None)
    status, headers, _ = _post(room, session, reviewed, auth=None)
    assert status == 303
    location = headers['Location']
    status, _, raw = request(room.web, location, cookie=session)
    assert status == 200 and '2명에게 개별 공개'.encode() in raw
    done = parse_qs(urlsplit(location).query)['done'][0]
    claims = platform_auth.verify_browser_value(SECRET, 'instructor-guidance-complete', done)
    monkeypatch.setattr(platform_auth, 'time', SimpleNamespace(time=lambda: claims['exp']))
    status, _, raw = request(room.web, location, cookie=session)
    assert status == 409 and b'batch-success' not in raw
    with room.state._connection() as db:
        notes = db.execute('SELECT submission_id, actor, revision, message FROM submission_guidance')
        assert {tuple(row) for row in notes} == {
            (sid, payload['principal']['id'], 1, text) for sid in (room.sid, other)}


@pytest.mark.parametrize('role', ['instructor', 'assistant', 'evaluator'])
def test_personal_browser_account_capability_authorization_and_revocation(room, tmp_path, role):
    identities, session, payload = _personal(room, tmp_path, role)
    if role != 'instructor':
        status, _, raw = request(room.web, room.path, cookie=session)
        assert status == 403 and room.sid.encode() not in raw
        form = dict(room.query, csrf=payload['csrf'], action='preview', message='test', pick_0=room.sid)
        assert _post(room, session, form, auth=None)[0] == 403
    else:
        _, draft, _ = _compose(room, session)
        reviewed, _ = _preview(room, session, draft, auth=None)
        assert request(room.web, room.path.replace(COURSE, 'come2201'), cookie=session)[0] == 404
        assert _post(room, session, reviewed, auth=None, path=PATH.replace(COURSE, 'come2201'))[0] == 404
        identities.set_grant('teacher', COURSE, allowed=False)
        # A grant change revokes the entire browser session before course lookup.
        status, headers, _ = request(room.web, room.path, cookie=session)
        assert status == 303 and headers['Location'] == '/instructor/login'
        assert _post(room, session, reviewed, auth=None)[0] == 401
    assert instructor_guidance(room.state, COURSE, room.sid)['revision'] == 0


def test_busy_database_recovers_without_replaying_publication(room, tmp_path):
    other = _second_student(room, tmp_path)
    session, draft, _ = _compose(room)
    reviewed, _ = _preview(room, session, dict(draft, pick_1=other))
    room.state.busy_timeout_ms = 30
    with room.state._write():
        status, headers, raw = _post(room, session, reviewed)
    assert status == 503 and headers['Cache-Control'] == 'no-store'
    html = raw.decode()
    assert 'batch-recover' in html and 'batch-publish' not in html and 'data-recovered' in html
    assert escape(MESSAGE) in html and MESSAGE not in html and 'sqlite' not in html.lower()
    for sid in (room.sid, other):
        assert instructor_guidance(room.state, COURSE, sid)['revision'] == 0
    fields = dict(_fields(html), message=MESSAGE)
    assert fields['action'] == 'edit' and fields['ticket'] != reviewed['ticket']
    status, _, raw = _post(room, session, fields)
    assert status == 200 and b'batch-preview' in raw and b'batch-publish' not in raw
    selected = [x for x in Elements(raw.decode()).all('input') if 'checked' in x]
    assert {x['value'] for x in selected} == {room.sid, other}
    fresh = {x['name']: x['value'] for x in selected}
    reviewed, _ = _preview(room, session, dict(_fields(raw.decode()), message=MESSAGE, **fresh))
    assert _post(room, session, reviewed)[0] == 303
    for sid in (room.sid, other):
        assert instructor_guidance(room.state, COURSE, sid)['revision'] == 1


def test_roster_read_error_retains_draft_and_drops_outdated_picks(room, monkeypatch):
    import sqlite3
    from autograde import instructor_batch_guidance as view
    from test_student_submission_guidance import send

    def busy(*args):
        raise sqlite3.OperationalError('internal storage detail')

    session, draft, _ = _compose(room)
    with monkeypatch.context() as temporary:
        temporary.setattr(view, 'audience', busy)
        status, _, raw = request(room.web, room.path, cookie=session, authorization=AUTH)
        assert status == 503 and '명단 다시 불러오기'.encode() in raw
        status, _, raw = _post(room, session, draft)
        assert status == 503 and b'internal storage detail' not in raw
    # A colleague wrote a note during recovery. Don't replace it or select a different student.
    send(room.state, room.sid)
    status, _, raw = _post(room, session, dict(_fields(raw.decode()), message=MESSAGE))
    assert status == 409 and escape(MESSAGE).encode() in raw and b'batch-publish' not in raw
    assert instructor_guidance(room.state, COURSE, room.sid)['revision'] == 1

