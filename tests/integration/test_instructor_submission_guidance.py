"""Authenticated instructor review, synthetic receipts, isolated SQLite and real HTTP."""
import base64
from datetime import datetime, timezone
from html import escape
import json
import re
from urllib.parse import parse_qs, urlsplit

import pytest

from autograde.instructor_identity import InstructorIdentityStore
from autograde.submission_guidance import acknowledge_guidance, instructor_guidance, save_guidance
from test_course_portal import portal, request, cookie, WEB
from test_instructor_download_http import attach_admin
from test_instructor_portal import Elements
from test_instructor_submission_review import AUTH, BASE
from test_submission_timeline import grade, scenario

COURSE = 'come3105'


def setup(portal, tmp_path, *, published=True):
    ui, _ = attach_admin(portal, tmp_path)
    ui.submission_review = lambda key, auth, sid, index, **kw: portal[2][key].instructor_submission_page(
        auth, sid, index, fragment=True, **kw)
    service, token, a, b, send, _ = scenario(portal, tmp_path)
    sid = send(a, 'guidance-first')['submission']['submission_id']
    grade(service.state, sid, 8, publish=published)
    return service.state, sid, lambda: send(b, 'guidance-second')['submission']['submission_id']


def read(web, sid, auth=AUTH, *, source=False):
    path = BASE + '/' + sid + ('/files/0' if source else '')
    status, headers, content = request(web, path, authorization=auth)
    assert status == 200, content[:500]
    assert 'no-store' in headers['Cache-Control']
    return cookie(headers), content.decode()


def form(page, sid, action='publish'):
    path = BASE + '/' + sid + '/guidance'
    for block in re.findall(r'<form [^>]*>.*?</form>', page, re.DOTALL):
        if 'action="' + path + '"' not in block:
            continue
        fields = dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', block))
        if fields['action'] == action:
            assert fields['submission_id'] == sid
            return fields
    pytest.fail('Missing ' + action + ' form for the selected receipt')


def post(web, sid, session, fields, *, auth=AUTH, origin=WEB):
    return request(web, BASE + '/' + sid + '/guidance', method='POST', data=fields, origin=origin,
                   cookie=session, authorization=auth)


def test_filtered_review_parent_survives_nested_links_feedback_conflict_and_fallback(portal, tmp_path):
    state, first, send = setup(portal, tmp_path)
    sid = send()
    grade(state, sid, 9)
    web = portal[0]
    ui = portal[3].instructor
    ui.next_ui_policy = lambda: frozenset({COURSE})
    detail = BASE + '/' + sid
    suffix = '?assignment_id=asn_come3105&case_filter=failed%3A3&status=published&sort=student&page=2'
    status, headers, raw = request(web, detail + suffix, authorization=AUTH)
    assert status == 200
    session, page = cookie(headers), raw.decode()
    parent = re.search(r'data-parent-link href="([^"]+)"', page)[1].replace('&amp;', '&')
    assert urlsplit(parent).path == '/app'
    assert parse_qs(urlsplit(parent).query) == {'course_key': [COURSE], **parse_qs(suffix[1:])}
    assert f'href="{detail}/download.zip"' in page
    assert f'href="{detail}/files/0{escape(suffix)}#review-source"' in page
    assert f'href="{detail}/compare/{first}{escape(suffix)}"' in page
    for path in ('/files/0', '/compare/' + first, '/compare/' + first + '/files/0', '/history/0'):
        status, _, nested = request(web, detail + path + suffix, authorization=AUTH)
        assert status == 200
        assert f'data-parent-link href="{detail}{escape(suffix)}"' in nested.decode()
        assert f'href="{BASE}/{first}{escape(suffix)}"' in nested.decode()
    fields = dict(form(page, sid), message='교수자 피드백')
    status, headers, _ = post(web, sid, session, fields)
    assert status == 303 and headers['Location'] == detail + suffix + '#submission-guidance'
    status, _, conflict = post(web, sid, session, dict(fields, message='충돌한 내용'))
    assert status == 409 and '충돌한 내용' in conflict.decode()
    assert f'data-parent-link href="{detail}{escape(suffix)}"' in conflict.decode()
    assert form(conflict.decode(), sid)['case_filter'] == 'failed:3'
    status, headers, raw = request(web, detail + suffix, authorization=AUTH)
    withdraw = dict(form(raw.decode(), sid, 'withdraw'), confirm='yes')
    status, headers, _ = post(web, sid, cookie(headers), withdraw)
    # The latest receipt keeps an editable feedback panel after withdrawal.
    assert status == 303 and headers['Location'] == detail + suffix + '#submission-guidance'
    ui.next_ui_policy = lambda: frozenset()
    status, _, raw = request(web, detail + suffix, authorization=AUTH)
    assert status == 200 and f'data-parent-link href="{BASE}{escape(suffix)}"' in raw.decode()


def test_review_parent_rejects_free_text_cross_course_redirects_and_invalid_filters(portal, tmp_path):
    _, sid, _ = setup(portal, tmp_path)
    web = portal[0]
    detail = BASE + '/' + sid
    for query in ('student=private', 'course_key=come2201', 'return=https://example.invalid',
                  'status=private', 'sort=other', 'case_filter=failed%3A1', 'page=1000001',
                  'assignment_id=../outside', 'assignment_id=a&case_filter=failed%3A51'):
        assert request(web, detail + '?' + query, authorization=AUTH)[0] == 400
    assert request(web, detail + '/download.zip?status=completed', authorization=AUTH)[0] == 400
    assert request(web, detail + '?status=completed')[0] == 401
    session, page = read(web, sid)
    for extra in ({'student': 'private'}, {'course_key': 'come2201'}, {'status': 'private'}, {'return': '//other'}):
        fields = dict(form(page, sid), message='등록되지 않아야 함', **extra)
        assert post(web, sid, session, fields)[0] == 400


def test_publish_edit_acknowledge_and_withdraw_without_changing_grade(portal, tmp_path):
    state, sid, _ = setup(portal, tmp_path)
    web = portal[0]
    before = state.get_bundle_submission(sid), state.get_bundle_receipt(sid)
    session, page = read(web, sid, source=True)
    assert '20260001' in page and 'come3105 실습' in page and '#1 제출' in page and 'KST' in page
    assert 'maxlength="1000"' in page and 'data-dirty-guard' in page
    body = '반복문을 확인하세요.\n</textarea><script>실행 금지</script>'
    fields = dict(form(page, sid), message=body)
    assert fields['revision'] == '0'
    status, headers, _ = post(web, sid, session, fields)
    assert status == 303 and headers['Location'] == BASE + '/' + sid + '#submission-guidance'
    credential = state.get_student_password_credential(student_key='20260001', course_key=COURSE)
    acknowledge_guidance(state, credential, sid, 1)
    assert post(web, sid, session, fields)[0] == 303  # A lost response must not clear the acknowledgment.
    session, page = read(web, sid)
    assert escape(body) in page and body not in page
    assert '학생 확인 <time' in page
    changed = dict(form(page, sid), message='반복 횟수도 확인하세요.')
    assert changed['revision'] == '1'
    assert post(web, sid, session, changed)[0] == 303
    session, page = read(web, sid)
    assert '학생의 확인 응답 없음' in page and escape(body) not in page
    fields = form(page, sid, 'withdraw')
    assert fields['revision'] == '2'
    assert post(web, sid, session, fields)[0] == 400
    assert post(web, sid, session, dict(fields, confirm='yes'))[0] == 303
    _, page = read(web, sid)
    assert '철회했습니다' in page and changed['message'] not in page
    assert form(page, sid)['revision'] == '3'
    assert (state.get_bundle_submission(sid), state.get_bundle_receipt(sid)) == before


def test_stale_revision_keeps_draft_separate_from_published_feedback(portal, tmp_path):
    state, sid, _ = setup(portal, tmp_path)
    web = portal[0]
    session, page = read(web, sid)
    fields = form(page, sid)
    assert post(web, sid, session, dict(fields, message='확인한 피드백'))[0] == 303
    draft = '<img src=x>다른 창에서 작성'
    status, _, conflict = post(web, sid, session, dict(fields, message=draft))
    assert status == 409
    conflict = conflict.decode()
    assert '확인한 피드백' in conflict and escape(draft) in conflict and draft not in conflict
    assert 'data-recovered' in conflict and form(conflict, sid)['revision'] == '1'
    assert instructor_guidance(state, COURSE, sid)['message'] == '확인한 피드백'
    status, _, invalid = post(web, sid, session, dict(form(conflict, sid), message='가' * 1001))
    assert status == 400 and ('가' * 1001).encode() in invalid
    assert instructor_guidance(state, COURSE, sid)['revision'] == 1


@pytest.mark.parametrize('existing', [False, True])
def test_new_receipt_disallows_stale_edits_without_retargeting(portal, tmp_path, existing):
    state, sid, resubmit = setup(portal, tmp_path)
    web = portal[0]
    session, page = read(web, sid)
    if existing:
        assert post(web, sid, session, dict(form(page, sid), message='기존 공개 글'))[0] == 303
        session, page = read(web, sid)
    newer = resubmit()
    grade(state, newer, 10)
    draft = '아직 전송하지 않은 의견'
    status, _, conflict = post(web, sid, session, dict(form(page, sid), message=draft))
    assert status == 409 and draft.encode() in conflict and b'readonly' in conflict
    assert b'value="publish"' not in conflict
    assert instructor_guidance(state, COURSE, newer)['message'] == ''
    session, page = read(web, sid)
    assert '최신 제출 보기' in page and 'name="message"' not in page
    if existing:
        assert '기존 공개 글' in page
        status, headers, _ = post(web, sid, session, dict(form(page, sid, 'withdraw'), confirm='yes'))
        assert status == 303 and headers['Location'] == BASE + '/' + sid + '#review-history'
    assert instructor_guidance(state, COURSE, sid) is None


def test_origin_csrf_receipt_and_course_are_all_bound(portal, tmp_path):
    state, sid, _ = setup(portal, tmp_path)
    web = portal[0]
    session, page = read(web, sid)
    fields = dict(form(page, sid), message='피드백')
    assert post(web, sid, session, fields, auth=None)[0] == 401
    assert post(web, sid, session, fields, origin='https://elsewhere.invalid')[0] == 403
    assert post(web, sid, session, dict(fields, csrf='wrong'))[0] == 403
    for overrides in ({'student_key': '20260002'}, {'submission_id': 'bsub_elsewhere'},
                      {'revision': '-1'}, {'revision': '0' * 30}, {'message': '  '}, {'action': 'delete'}):
        assert post(web, sid, session, dict(fields, **overrides))[0] == 400
    assert request(web, BASE.replace('3105', '2201') + '/' + sid + '/guidance', method='POST',
                   data=fields, origin=WEB, cookie=session, authorization=AUTH)[0] == 404
    assert instructor_guidance(state, COURSE, sid)['revision'] == 0


@pytest.mark.parametrize('role', ['instructor', 'assistant', 'evaluator'])
def test_scoped_personal_accounts_preserve_controller_authorization(portal, tmp_path, role):
    state, sid, _ = setup(portal, tmp_path)
    identities = InstructorIdentityStore(tmp_path / 'accounts.sqlite3')
    identities.initialize()
    password = 'synthetic-guidance-password'
    identities.create('teacher', 'Teacher', role, password)
    identities.set_grant('teacher', COURSE, allowed=True)
    portal[3].instructor.identities = identities
    portal[2][COURSE]._instructor_authorizer = identities.authorize_course
    auth = 'Basic ' + base64.b64encode(('teacher:' + password).encode()).decode()
    session, page = read(portal[0], sid, auth)
    assert ('/guidance"' in page) == (role == 'instructor')
    fields = dict(form(page, sid), message='개인 계정 피드백') if role == 'instructor' else {'csrf': 'unused'}
    assert post(portal[0], sid, session, fields, auth=auth)[0] == (303 if role == 'instructor' else 403)
    assert instructor_guidance(state, COURSE, sid)['revision'] == int(role == 'instructor')
    if role == 'instructor':
        with state._connection() as db:
            actor = db.execute('SELECT actor FROM submission_guidance WHERE submission_id=?', (sid,)).fetchone()
        assert actor[0] == identities.authenticate(auth).user_id
    identities.set_grant('teacher', COURSE, allowed=False)
    assert request(portal[0], BASE + '/' + sid, authorization=auth)[0] == 404


def test_does_not_offer_feedback_before_publication(portal, tmp_path):
    state, sid, _ = setup(portal, tmp_path, published=False)
    _, page = read(portal[0], sid)
    assert '/guidance"' not in page and instructor_guidance(state, COURSE, sid) is None


def test_classic_results_follow_latest_receipt_and_never_include_the_message(portal, tmp_path):
    state, first, resubmit = setup(portal, tmp_path)
    web, _, services, facade, _ = portal
    ui = facade.instructor
    ui.dashboard_service = lambda key: services[key]
    # The timeline fixture freezes the clock at submission, before publication.
    services[COURSE]._now = lambda: datetime.now(timezone.utc)
    status, headers, body = request(web, BASE, authorization=AUTH)
    assert status == 200
    initial = body.decode()
    assert '<option value="guidance_pending">피드백 확인 대기</option>' in initial
    target = f'{BASE}/{first}#submission-guidance'
    assert f'data-guidance="write" href="{target}"' in initial
    assert '피드백 작성</a>' in initial
    session, page = read(web, first)
    secret = 'private guidance must stay in review'
    assert post(web, first, session, dict(form(page, first), message=secret))[0] == 303
    ui.next_ui_policy = lambda: frozenset({COURSE})
    url = BASE + '?legacy=1&assignment_id=asn_come3105&status=guidance_pending'
    status, headers, body = request(web, url, authorization=AUTH)
    assert status == 200 and secret not in body.decode()
    assert f'data-guidance="pending" href="{target}"' in body.decode()
    assert 'status=guidance_pending' in body.decode()
    session = cookie(headers)

    def live():
        status, headers, content = request(web, BASE + '/live', authorization=AUTH, cookie=session)
        assert status == 200 and headers['Cache-Control'] == 'no-store'
        html = json.loads(content)['html']
        assert secret not in html and 'shared-instructor' not in html
        return html

    assert f'data-guidance="pending" href="{target}"' in live()
    credential = state.get_student_password_credential(student_key='20260001', course_key=COURSE)
    ack = acknowledge_guidance(state, credential, first, 1)['instructor_guidance']['acknowledged_at']
    confirmed = live()
    assert f'data-guidance="confirmed" href="{target}"' in confirmed
    assert f'<time datetime="{ack}">' in confirmed and 'data-guidance="pending"' not in confirmed
    session2, page = read(web, first)
    assert post(web, first, session2, dict(form(page, first), message=secret + ' revised'))[0] == 303
    assert f'data-guidance="pending" href="{target}"' in live()
    second = resubmit()
    assert 'data-guidance=' not in live()
    grade(state, second, 10)
    latest = live()
    assert target not in latest and f'data-guidance="write" href="{BASE}/{second}#submission-guidance"' in latest
    assert 'data-guidance=' not in services[COURSE].instructor_dashboard_updates(AUTH, portal=False).body['html']


def test_classic_results_limit_authoring_to_course_writers_and_visible_releases(portal, tmp_path):
    state, sid, _ = setup(portal, tmp_path)
    web, _, services, facade, _ = portal
    ui = facade.instructor
    ui.dashboard_service = lambda key: services[key]
    services[COURSE]._now = lambda: datetime.now(timezone.utc)
    identities = InstructorIdentityStore(tmp_path / 'classic-accounts.sqlite3')
    identities.initialize()
    password = 'synthetic-readonly-password'
    identities.create('helper', 'Helper', 'assistant', password)
    identities.set_grant('helper', COURSE, allowed=True)
    ui.identities = identities
    services[COURSE]._instructor_authorizer = identities.authorize_course
    auth = 'Basic ' + base64.b64encode(('helper:' + password).encode()).decode()

    def classic():
        status, _, html = request(web, BASE, authorization=auth)
        assert status == 200
        assert b'private note' not in html
        return [(link['data-guidance'], link['href']) for link in Elements(html.decode()).all('a')
                if 'data-guidance' in link]

    assert classic() == []
    save_guidance(state, COURSE, sid, revision=0, message='private note', actor='teacher')
    assert classic() == [('pending', f'{BASE}/{sid}#submission-guidance')]
    save_guidance(state, COURSE, sid, revision=1, message='', actor='teacher', withdraw=True)
    assert classic() == []
    save_guidance(state, COURSE, sid, revision=2, message='private note', actor='teacher')
    with state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET ready=0 WHERE course_key=?', (COURSE,))
    assert classic() == []
