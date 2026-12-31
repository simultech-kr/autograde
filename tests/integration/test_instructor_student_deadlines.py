"""Instructor delivery, access scope and recovery for individual release deadlines."""
from datetime import datetime, timedelta, timezone
from html import escape
from urllib.parse import urlencode

import pytest

from autograde.instructor_identity import InstructorIdentityStore
from autograde.student_deadlines import history
from test_assignment_participation import NOW, enrolled, submit
from test_instructor_assignment_deletion import published
from test_instructor_personal_auth import PASSWORD, basic
from test_instructor_upload_http import download, http_setup, send
from test_instructor_ux import release
from test_instructor_web import BASE, Forms, setup
from test_submission_timeline import grade

KEY = 'come2201'
AID = 'deadline_lab'
DETAIL = BASE + '/assignments/' + AID
PATH = DETAIL + '/student-deadlines'
CONTEXT = dict(q='정렬 & 반복', visibility='open', page='3')
KST = timezone(timedelta(hours=9))


def later(days=4):
    return (datetime.now(KST) + timedelta(days=days)).replace(second=0, microsecond=0)


def fields(**changes):
    return dict(dict(student_key='00123', due_at=later().strftime('%Y-%m-%dT%H:%M'), confirm='yes',
                     reason='장비 <점검> & 보충'), **changes)


def prepare(setup, origin='web'):
    _, _, _, students, _ = setup
    item, draft = published(setup, origin, assignment_id=AID)
    students.add_student(KEY, student_key='00123', name='홍 <학생>')
    students.add_student(KEY, student_key='00456', name='김 학생')
    return item, draft


def changes(state):
    return history(state, course_key=KEY, assignment_id=AID)


@pytest.mark.parametrize('origin', ['cli', 'web'])
def test_personal_deadline_http_form_and_audit_stay_on_one_release(http_setup, origin):
    server, browser, state, _, students, _ = http_setup
    item, draft = prepare(http_setup[1:], origin)
    students.add_student(KEY, student_key='00555', name='중지 학생', active=False)
    students.add_student('come3105', student_key='00666', name='다른 수업')
    suffix = '?' + urlencode(CONTEXT)
    for path in [DETAIL] + ([BASE + '/drafts/' + draft['draft_id']] if draft else []):
        status, _, body = download(server, path + suffix, browser=browser)
        assert status == 200 and escape(PATH + suffix) in body.decode()
        if draft:
            assert '분반 전체 마감 연장' in body.decode() and '학생별 유예는 지원하지 않습니다' not in body.decode()
    status, headers, body = download(server, PATH + suffix, browser=browser)
    html = body.decode()
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert escape(DETAIL + suffix) in html and '홍 &lt;학생&gt;' in html and '00456' in html
    assert '중지 학생' not in html and '00666' not in html and '민감한 개인정보' in html
    entry, = [f for f in Forms(html).forms if f.get('action') == PATH]
    assert 'data-dirty-guard' in entry
    due = later()
    payload = fields(**entry['fields'], due_at=due.strftime('%Y-%m-%dT%H:%M'))
    status, headers, _ = send(server, PATH, urlencode(payload).encode(), 'application/x-www-form-urlencoded',
                              browser=browser)
    assert status == 303 and headers['Location'] == PATH + suffix + '#deadline-history'
    assert payload['student_key'] not in headers['Location']
    assert state.get_bundle_assignment(AID).due_at == item.due_at
    event, = changes(state)
    assert event['actor'] == 'shared-instructor' and event['student_key'] == '00123'
    assert datetime.fromisoformat(event['new_due_at']) == due
    assert event['old_due_at'] == item.due_at and event['reason'] == payload['reason']
    audit = browser.get(PATH).body
    assert '장비 &lt;점검&gt; &amp; 보충' in audit and '공유 교수자 계정' in audit
    assert '개인 마감 ' + due.strftime('%Y-%m-%d %H:%M') in audit
    release(state, assignment_id='next_lab', due_at=later(2))
    assert '장비 &lt;점검&gt;' not in browser.get(PATH.replace(AID, 'next_lab')).body
    assert browser.post(PATH, **fields(due_at=payload['due_at'])).status == 409
    assert len(changes(state)) == 1


@pytest.mark.parametrize('wrong', [
    {'confirm': ''}, {'student_key': '00000'}, {'student_key': ['00123', '00456']},
    {'due_at': ''}, {'due_at': '2099-02-30T13:00'}, {'due_at': '2099-03-01T13:00Z'},
    {'reason': ' '}, {'reason': 'a\nb'}, {'reason': '나' * 201}, {'actor': 'other'},
])
def test_invalid_post_retains_safe_input_but_requires_reconfirmation(setup, wrong):
    browser, state, *_ = setup
    prepare(setup)
    result = browser.post(PATH, **fields(**wrong))
    assert result.status == 400 and '마감을 변경하지 않았습니다' in result.body
    assert 'name="confirm" value="yes" required autocomplete="off">' in result.body
    if 'reason' not in wrong:
        assert '장비 &lt;점검&gt; &amp; 보충' in result.body
    assert not changes(state)


def test_group_scope_cannot_be_selected_by_a_personal_post_and_later_group_deadline_wins(setup):
    browser, state, *_ = setup
    item, _ = prepare(setup)
    assert browser.post(DETAIL + '/extend', **fields()).status == 400
    assert state.get_bundle_assignment(AID).due_at == item.due_at
    assert browser.post(PATH, **fields()).status == 303
    for n, visible in [(3, True), (6, False)]:
        group = fields(due_at=later(n).strftime('%Y-%m-%dT%H:%M'))
        del group['student_key']
        assert browser.post(DETAIL + '/extend', **group).status == 303
        assert (' · 개인 마감 ' in browser.get(PATH).body) == visible
    assert browser.post(PATH, **fields(due_at=later(5).strftime('%Y-%m-%dT%H:%M'))).status == 409
    assert len(changes(state)) == 1


def test_inactive_or_deleted_release_and_roster_changes_stop_stale_request(setup):
    browser, state, _, students, admin = setup
    prepare(setup)
    assert browser.post(PATH, **fields()).status == 303
    students.set_active(KEY, '00456', False, reason='학적 변경')
    assert browser.post(PATH, **fields(student_key='00456')).status == 400
    review = admin.archive_impact(KEY, AID)
    admin.archive_release(KEY, AID, extension_revision=review['revision'])
    archived = browser.get(PATH)
    assert '장비 &lt;점검&gt;' in archived.body
    assert not [f for f in Forms(archived.body).forms if f.get('action') == PATH]
    assert browser.post(PATH, **fields()).status == 409
    admin.delete_release(KEY, AID)
    assert browser.get(PATH).status == browser.post(PATH, **fields()).status == 404
    assert len(changes(state)) == 1


def test_no_deadline_and_out_of_section_access(setup):
    browser, state, *_ = setup
    release(state, assignment_id=AID)
    assert PATH not in browser.get(DETAIL).body
    assert browser.post(PATH, **fields()).status == 409
    other = PATH.replace(KEY, 'come3105')
    assert browser.get(other).status == browser.post(other, **fields()).status == 404
    assert not changes(state)


def test_after_deadline_policy_stops_whole_section_after_one_result_published(setup):
    browser, state, *_ = setup
    state.register_bundle_assignment_release(
        assignment_id=AID, course_key=KEY, assignment_key=AID, release_id='v1', title='시험',
        starter_path='/synthetic/starter.tar.gz', starter_digest='a' * 64, starter_size_bytes=10,
        assessment_path='/synthetic/private', assessment_digest='b' * 64,
        runner_image='pilot-local:v1', rubric_version='v1', max_score=10,
        result_policy='after_deadline', ready=True, due_at=NOW + timedelta(minutes=3), at=NOW)
    _, token = enrolled(state, '00456')
    enrolled(state, '00123')
    assert '학생마다 자신의 마감 이후' in browser.get(PATH).body
    receipt = submit(state, token, AID, 'example')
    grade(state, receipt.submission_id, 10, at=NOW + timedelta(minutes=4))
    response = browser.get(PATH)
    assert '이미 공개되어' in response.body and '이 학생만 마감 연장' not in response.body
    assert browser.post(PATH, **fields()).status == 409 and not changes(state)


@pytest.mark.parametrize('role,grant,expected', [
    ('assistant', True, 403), ('evaluator', True, 403), ('instructor', False, 404),
    ('instructor', True, 200), ('admin', False, 200),
])
def test_account_scope_and_actor_from_authenticated_role(http_setup, tmp_path, role, grant, expected):
    server, browser, state, *_ = http_setup
    prepare(http_setup[1:])
    accounts = InstructorIdentityStore(tmp_path / 'identities.sqlite3')
    accounts.initialize()
    accounts.create('teacher', '교수자', role, PASSWORD)
    if grant:
        accounts.set_grant('teacher', KEY, allowed=True)
    browser.web.identities = accounts
    args = dict(browser=browser, authorization=basic('teacher'))
    code, headers, data = download(server, PATH, **args)
    assert code == expected, data[:120]
    if code != 200:
        assert '홍 &lt;학생&gt;' not in data.decode()
        assert not changes(state)
        return
    key, value = headers['Set-Cookie'].split(';', 1)[0].split('=', 1)
    browser.cookies = {key: value}
    entry, = [f for f in Forms(data.decode()).forms if f.get('action') == PATH]
    payload = fields(**entry['fields'])
    for token, expected_status in [('stale', 403), (payload['csrf'], 303)]:
        status, _, _ = send(server, PATH, urlencode(dict(payload, csrf=token)).encode(),
                            'application/x-www-form-urlencoded', **args)
        assert status == expected_status
    event, = changes(state)
    assert event['actor'] == next(a['user_id'] for a in accounts.list_accounts() if a['username'] == 'teacher')
    assert '교수자 (나)' in download(server, PATH, **args)[2].decode()
