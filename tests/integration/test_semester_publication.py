"""Semester results → private gradebook → reviewed student release over real HTTP."""
import base64
from urllib.parse import parse_qs, urlsplit

from autograde.instructor_identity import InstructorIdentityStore
from autograde.platform_auth import verify_browser_value
import test_codeoss_api_failure_scenarios as ide
from test_course_portal import SECRET, WEB, cookie, portal, request
from test_instructor_download_http import BASE, attach_admin
from test_instructor_portal import Elements
from test_instructor_semester_web import ROOT, _extra, _find, _get, _grade, _resubmit, _selections
from test_instructor_submission_review import AUTH, submit
from test_instructor_web import Forms
from test_student_gradebook_http import own, prepare
from test_student_privacy_http import member_browser


COURSE = 'come3105'
CREATE = ROOT + '/gradebook'


def _fields(page, action):
    form, = [form for form in Forms(page.decode()).forms if form.get('action') == action]
    assert form['method'].lower() == 'post'
    return form['fields']


def _start(portal, url=ROOT, mode='all', auth=AUTH):
    status, headers, body = _get(portal, url, auth)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    fields = _fields(body, CREATE)
    elements = Elements(body.decode())
    assert any(s.get('name') == 'mode' for s in elements.all('select'))
    assert {'all', 'total'} <= {option.get('value') for option in elements.all('option')}
    assert fields['csrf'] and fields['snapshot'] and fields['policy']
    assert ('selection' in fields) == ('selection=' in url)
    return cookie(headers), dict(fields, mode=mode)


def _post(portal, session, form, path=CREATE, *, auth=AUTH, origin=WEB):
    return request(portal[0], path, method='POST', data=form, cookie=session, origin=origin, authorization=auth)


def _draft(portal, ui, session, form):
    status, headers, _ = _post(portal, session, form)
    assert status == 303
    path = headers['Location']
    assert path.startswith(BASE + '/gradebook/gbook_')
    draft = ui.gradebook.review(COURSE, path.rsplit('/', 1)[-1])
    assert draft['status'] == 'draft'
    return path, draft


def _preview(portal, session, path, draft, expected):
    status, _, body = request(portal[0], path, cookie=session, authorization=AUTH)
    assert status == 200
    fields = _fields(body, path + '/preview')
    selected = {i['name']: i['value'] for i in Elements(body.decode()).all('input')
                if i.get('type') == 'checkbox' and 'checked' in i and i.get('name', '').startswith('column_')}
    assert selected == {'column_' + c['key']: 'yes' for c in draft['columns'] if c['label'] in expected}
    assert len(selected) == len(expected)
    status, headers, _ = _post(portal, session, fields | selected, path + '/preview')
    assert status == 303 and 'csrf=' not in headers['Location']
    status, _, page = request(portal[0], headers['Location'], cookie=session, authorization=AUTH)
    assert status == 200
    assert all(private not in page for private in (b'ONLY-OTHER-STUDENT', b'onerror=alert', '교수자 메모'.encode()))
    confirmation = dict(_fields(page, path + '/publish'), confirm='yes')
    if b'name="confirm_withdrawal"' in page:
        confirmation['confirm_withdrawal'] = 'yes'
    return confirmation


def _items(browser):
    return [(item['label'], item['value']) for item in own(browser)['gradebook']['items']]


def test_reviewed_merge_preserves_private_columns_and_zero_without_exposing_other_students(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    uploaded = prepare(portal, publish=False)
    ui.gradebook.publish(COURSE, uploaded['draft_id'], uploaded['revision'], selected_columns=['column_2', 'column_4'])
    sid, _, _ = submit(portal, tmp_path)
    _grade(admin.state, sid, 0)
    student = member_browser(portal)
    before = own(student)['gradebook']
    # A search hides the submitter on the instructor page, never from the draft.
    session, fields = _start(portal, ROOT + '?q=20260002')
    path, draft = _draft(portal, ui, session, fields)
    assert draft['student_count'] == 2 and draft['missing_student_count'] == 0
    assert [c['label'] for c in draft['columns']] == ['중간고사', '기말고사', '출석', '교수자 메모', 'come3105 실습', '실습 합계']
    rows = {row['student_key']: row['values'] for row in draft['rows']}
    assert rows['20260002']['column_5'] == 'ONLY-OTHER-STUDENT'
    assert [rows['20260002'][c['key']] for c in draft['columns'][-2:]] == [None, None]
    expected = [('중간고사', 0), ('출석', 9.5), ('come3105 실습', 0), ('실습 합계', 0)]
    confirmation = _preview(portal, session, path, draft, dict(expected))
    assert own(student)['gradebook'] == before
    assert _post(portal, session, confirmation, path + '/publish')[0] == 303
    assert _items(student) == expected
    assert own(student)['gradebook']['publication_id'] == draft['draft_id']


def test_submission_after_preview_invalidates_publish_and_fresh_retry_uses_new_scores(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    first, token, _ = submit(portal, tmp_path)
    _grade(admin.state, first, 8.5)
    student = member_browser(portal)
    session, fields = _start(portal)
    path, draft = _draft(portal, ui, session, fields)
    labels = ['come3105 실습', '실습 합계']
    old = _preview(portal, session, path, draft, labels)
    second = _resubmit(portal, tmp_path, token, 2)
    # A new receipt alone, even before its grade exists, invalidates the review.
    assert _post(portal, session, old, path + '/publish')[0] == 409
    _grade(admin.state, second, 3)
    status, _, blocked = _post(portal, session, old, path + '/publish')
    assert status == 409
    retry = _find(blocked, ROOT, policy='latest')
    assert _post(portal, session, fields)[0] == 409
    assert ui.gradebook.review(COURSE, draft['draft_id'])['status'] == 'draft'
    assert len(ui.gradebook.list_for_instructor(COURSE)) == 1
    assert own(student)['gradebook'] is None

    session, fresh = _start(portal, retry)
    path, fresh_draft = _draft(portal, ui, session, fresh)
    publish = _preview(portal, session, path, fresh_draft, labels)
    assert _post(portal, session, publish, path + '/publish')[0] == 303
    assert _items(student) == [(label, 3) for label in labels]
    # Changing to best + total updates the existing detail and total together.
    session, best = _start(portal, ROOT + '?policy=best', mode='total')
    path, best_draft = _draft(portal, ui, session, best)
    assert [c['label'] for c in best_draft['columns']] == labels
    publish = _preview(portal, session, path, best_draft, labels)
    assert _post(portal, session, publish, path + '/publish')[0] == 303
    assert _items(student) == [(label, 8.5) for label in labels]


def test_selection_bound_total_replaces_same_subtotal_and_rejects_overlap(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    first, token, _ = submit(portal, tmp_path)
    _grade(admin.state, first, 4)
    _extra(admin.state)
    student = member_browser(portal)
    first_only = _selections(_get(portal, ROOT)[2])[1]
    label = '실습 소계 · come3105 실습'
    for score in (4, 9):
        session, fields = _start(portal, first_only, mode='total')
        without_selection = {k: v for k, v in fields.items() if k != 'selection'}
        assert _post(portal, session, without_selection)[0] == 409
        path, draft = _draft(portal, ui, session, fields)
        assert [c['label'] for c in draft['columns']] == [label]
        retry = _find(_get(portal, path)[2], ROOT, policy='latest')
        retry_status, _, retry_body = _get(portal, retry)
        assert retry_status == 200
        assert _fields(retry_body, CREATE)['snapshot']
        assert b'<option value="total" selected>' in retry_body
        binding = verify_browser_value(SECRET, 'semester-assignment-selection',
                                       parse_qs(urlsplit(retry).query)['selection'][0])
        assert binding['mode'] == 'total' and binding['mask'] == '1'
        publish = _preview(portal, session, path, draft, [label])
        assert _post(portal, session, publish, path + '/publish')[0] == 303
        assert _items(student) == [(label, score)]
        if score == 4:
            _grade(admin.state, _resubmit(portal, tmp_path, token, 2), 9)
    session, all_work = _start(portal, mode='total')
    assert _post(portal, session, all_work)[0] == 400
    assert len(ui.gradebook.list_for_instructor(COURSE)) == 2 and _items(student) == [(label, 9)]


def test_review_keeps_class_comparison_warning_through_student_preview(portal, tmp_path):
    from dataclasses import asdict
    from test_semester_assignment_detail import _publish_new_learner

    ui, admin = attach_admin(portal, tmp_path)
    state = admin.state
    sid, _, _ = submit(portal, tmp_path)
    _grade(state, sid, 10)
    release = asdict(state.get_bundle_assignment('asn_come3105'))
    del release['created_at'], release['updated_at']
    admin.archive_release(COURSE, 'asn_come3105')
    release.update(assignment_id='revised', release_id='v2', title='Quiz v2', max_score=100)
    _publish_new_learner(portal, tmp_path, ui, state, release)
    session, fields = _start(portal, mode='total')
    path, draft = _draft(portal, ui, session, fields)
    assert draft['semester_review']['differences'] == [['Quiz v2', 1]]
    for location in (path, path + '?view=student&columns=column_2'):
        status, _, body = _get(portal, location)
        assert status == 200 and '배점·채점 기준 차이' in body.decode() and 'Quiz v2 1명' in body.decode()
        assert '원점수를 그대로 합산' in body.decode()


def test_unpublished_latest_and_client_score_fields_cannot_enter_gradebook(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    sid, _, _ = submit(portal, tmp_path)
    _grade(admin.state, sid, 7.125, publish=False)
    # Even a valid export ticket cannot import an instructor-only score.
    _, headers, page = _get(portal, ROOT)
    assert not any(f.get('action') == CREATE for f in Forms(page.decode()).forms)
    export = _find(page, ROOT + '/gradebook.xlsx', scope='all')
    snapshot = parse_qs(urlsplit(export).query)['snapshot'][0]
    session = cookie(headers)
    _, _, admin_page = request(portal[0], BASE + '/gradebook', cookie=session, authorization=AUTH)
    csrf = _fields(admin_page, BASE + '/gradebook/import')['csrf']
    fields = dict(csrf=csrf, snapshot=snapshot, policy='latest', mode='all')
    status, _, denial = _post(portal, session, fields)
    assert status == 409 and b'7.125' not in denial
    admin.state.publish_bundle_result(sid)
    session, fields = _start(portal)
    for changes, expected in (({'csrf': 'bad'}, 403), ({'policy': 'best'}, 409), ({'snapshot': 'bad'}, 409),
                              ({'score': '100'}, 400), ({'column_2': 'yes'}, 400), ({'mode': 'auto'}, 400)):
        assert _post(portal, session, fields | changes)[0] == expected
    assert _get(portal, CREATE)[0] == 405
    assert _post(portal, session, fields, origin='https://other.example')[0] == 403
    assert _post(portal, None, fields)[0] == 403
    assert _post(portal, session, fields, CREATE.replace(COURSE, 'come2201'))[0] == 409
    assert not ui.gradebook.list_for_instructor(COURSE) and not ui.gradebook.list_for_instructor('come2201')


def test_create_requires_authorized_instructor_even_with_a_valid_snapshot(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    sid, token, _ = submit(portal, tmp_path)
    _grade(admin.state, sid, 5)
    session, fields = _start(portal)
    assert _post(portal, session, fields, auth=None)[0] == 401
    assert _post(portal, session, fields, auth='Bearer ' + token)[0] == 401

    identities = InstructorIdentityStore(tmp_path / 'teachers.sqlite3')
    identities.initialize()
    ui.identities = identities
    for name, role, course, expected in [('assistant', 'assistant', COURSE, 403),
                                         ('different', 'instructor', 'come2201', 404)]:
        password = 'synthetic-semester-password'
        identities.create(name, name, role, password)
        identities.set_grant(name, course, allowed=True)
        auth = 'Basic ' + base64.b64encode((name + ':' + password).encode()).decode()
        # Bind a valid cookie and CSRF to this person, so denial actually tests the ACL.
        status, headers, _ = _get(portal, BASE.replace(COURSE, course), auth)
        assert status == 200
        csrf = verify_browser_value(SECRET, 'instructor-web', cookie(headers).split('=', 1)[1])['csrf']
        assert _post(portal, cookie(headers), dict(fields, csrf=csrf), auth=auth)[0] == expected
    assert ui.gradebook.list_for_instructor(COURSE) == []


def test_read_only_staff_cannot_view_gradebook_or_follow_course_home_links(portal, tmp_path):
    ui, _ = attach_admin(portal, tmp_path)
    entry = prepare(portal, publish=False)
    gradebook = BASE + '/gradebook'
    detail = gradebook + '/' + entry['draft_id']
    urls = (gradebook, gradebook + '/template.xlsx', detail, detail + '?cell=3:column_5',
            detail + '?view=student&columns=column_2')
    # Verify these are real instructor endpoints, including the private note cell.
    assert _find(_get(portal, BASE)[2], gradebook)
    for url in urls:
        status, _, page = _get(portal, url)
        assert status == 200
        if '?cell=' in url:
            assert b'ONLY-OTHER-STUDENT' in page

    identities = InstructorIdentityStore(tmp_path / 'staff.sqlite3')
    identities.initialize()
    ui.identities = identities
    for role in ('assistant', 'evaluator'):
        password = 'synthetic-staff-password'
        identities.create(role, role, role, password)
        identities.set_grant(role, COURSE, allowed=True)
        auth = 'Basic ' + base64.b64encode((role + ':' + password).encode()).decode()
        status, _, home = _get(portal, BASE, auth)
        assert status == 200
        assert not any(urlsplit(a.get('href', '')).path.startswith((gradebook, ROOT))
                       for a in Elements(home.decode()).all('a'))
        for url in urls:
            status, headers, body = _get(portal, url, auth)
            assert status == 403 and 'Content-Disposition' not in headers
            assert not body.startswith(b'PK') and b'ONLY-OTHER-STUDENT' not in body


def test_full_course_total_grows_with_new_assignment_and_requires_blank_confirmation(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    sid, _, _ = submit(portal, tmp_path)
    _grade(admin.state, sid, 7)
    student = member_browser(portal)
    session, form = _start(portal)
    path, first = _draft(portal, ui, session, form)
    original = {'come3105 실습': 7, '실습 합계': 7}
    publish = _preview(portal, session, path, first, original)
    assert _post(portal, session, publish, path + '/publish')[0] == 303
    assert dict(_items(student)) == original

    _extra(admin.state)
    new_only = _selections(_get(portal, ROOT)[2])[3]
    session, form = _start(portal, new_only)
    assert _post(portal, session, form)[0] == 400
    assert len(ui.gradebook.list_for_instructor(COURSE)) == 1

    session, form = _start(portal)
    path, expanded = _draft(portal, ui, session, form)
    expected = {'come3105 실습': 7, '보충 과제 2': None, '실습 합계': None}
    assert len(expanded['columns']) == len(expected)
    total, = [c for c in expanded['columns'] if c['label'] == '실습 합계']
    assert total['key'] == first['columns'][-1]['key'] and total['assignment_keys'] == ['lab01', 'lab02']
    confirmation = _preview(portal, session, path, expanded, expected)
    unconfirmed = dict(confirmation)
    assert unconfirmed.pop('confirm_withdrawal') == 'yes'
    assert _post(portal, session, unconfirmed, path + '/publish')[0] == 400
    assert dict(_items(student)) == original
    assert _post(portal, session, confirmation, path + '/publish')[0] == 303
    assert dict(_items(student)) == expected

    # A subsequent grade fills the same total. It must not add a second column.
    token = ide.connect(portal, 'extra02')['access_token']
    receipt = ide.submit(portal, token, ide.bundle(portal, tmp_path), assignment='extra02')
    _grade(admin.state, ide.decoded(receipt, 202)['submission']['submission_id'], 6.5)
    student = member_browser(portal)
    session, form = _start(portal)
    path, updated = _draft(portal, ui, session, form)
    assert len(updated['columns']) == len(expected)
    publish = _preview(portal, session, path, updated, expected)
    assert _post(portal, session, publish, path + '/publish')[0] == 303
    assert dict(_items(student)) == {'come3105 실습': 7, '보충 과제 2': 6.5, '실습 합계': 13.5}
