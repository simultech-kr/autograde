"""Real portal requests and instructor identity checks. No grader runs here."""
import base64
import json
from datetime import datetime, timezone
import re

import pytest

from autograde import grading_recovery
from autograde.grading_recovery import recovery_details
from autograde.instructor_identity import InstructorIdentityStore
from autograde.platform_bundle_worker import GRADING_BUDGET_MESSAGE
import test_assignment_participation as participation
from test_course_portal import portal, request, csrf, cookie, WEB
from test_instructor_download_http import BASE, attach_admin
from test_instructor_submission_review import submit, AUTH

IMAGE = 'registry.school.local/python@sha256:' + 'a' * 64
INTERRUPTED = BASE + '/submissions/interrupted'


def interrupted(portal, tmp_path, failure_code='worker_interrupted', message='interrupted'):
    ui, admin = attach_admin(portal, tmp_path)
    ui.submission_review = lambda key, auth, sid, index, **options: portal[2][key].instructor_submission_page(
        auth, sid, index, fragment=True, **options)
    sid, token, _ = submit(portal, tmp_path, {'main.py': b'print("hello")'})
    for step in ('queued', 'running'):
        admin.state.transition_bundle_submission(sid, step)
    row = admin.state.transition_bundle_submission(sid, 'infra_failed', failure_code=failure_code,
                                                  failure_message=message)
    return ui, row, token


@pytest.mark.parametrize('portal', [IMAGE], indirect=True)
@pytest.mark.parametrize('failure_code', ['worker_interrupted', 'sandbox_execution_failed'])
def test_recovery_http_preserves_receipt_and_guards_confirmation(portal, tmp_path, failure_code):
    server = portal[0]
    ui, row, token = interrupted(portal, tmp_path, failure_code)
    ui.assignments.grading_runtime = 'docker'
    state = ui.assignments.state
    sid = row.submission_id
    original = state.get_bundle_receipt(sid)
    detail = BASE + '/submissions/' + sid
    assert request(server, INTERRUPTED, token=token)[0] == 401
    assert request(server, detail + '/retry', authorization=AUTH)[0] == 404
    status, _, page = request(server, BASE, authorization=AUTH)
    assert status == 200 and INTERRUPTED.encode() in page
    status, _, page = request(server, INTERRUPTED, authorization=AUTH)
    assert status == 200 and detail.encode() in page and b'20260001' in page
    assert b'20260001' not in request(server, INTERRUPTED.replace('3105', '2201'), authorization=AUTH)[2]
    status, headers, page = request(server, detail, authorization=AUTH)
    assert status == 200 and (detail + '/retry').encode() in page and b'no-store' in headers['Cache-Control'].encode()
    assert ('격리 실행 환경에서 결과'.encode() in page) == (failure_code == 'sandbox_execution_failed')
    version = re.search(rb'name="failure_at" value="([^"]+)"', page)[1].decode()
    assert version == row.updated_at
    fields = dict(csrf=csrf(page), confirm='yes', failure_at=version)

    def post(target=detail, origin=WEB, **changes):
        return request(server, target + '/retry', method='POST', data={**fields, **changes},
                       origin=origin, cookie=cookie(headers), authorization=AUTH)

    assert post(origin='https://elsewhere.invalid')[0] == 403
    assert post(csrf='wrong')[0] == 403
    assert post(target=detail.replace('3105', '2201'))[0] == 404
    assert post(confirm='no')[0] == 400
    assert post(submission_id=sid)[0] == 400
    assert post(failure_at='stale')[0] == 409
    assert state.get_bundle_submission(sid) == row
    status, reply, _ = post()
    assert status == 303 and reply['Location'] == detail
    assert post()[0] == 409
    status, _, page = request(server, detail, authorization=AUTH)
    assert status == 200 and '복구를 1회 요청'.encode() in page and b'/retry' not in page
    assert '현재 중단된 채점이 없습니다'.encode() in request(server, INTERRUPTED, authorization=AUTH)[2]
    assert state.get_bundle_receipt(sid) == original and state.get_bundle_submission(sid).state == 'queued'
    with state._connection() as db:
        assert [item[0] for item in db.execute('SELECT actor_id FROM bundle_grading_retries')] == ['shared-instructor']


@pytest.mark.parametrize('portal', [IMAGE], indirect=True)
@pytest.mark.parametrize('role', ['instructor', 'assistant', 'evaluator'])
@pytest.mark.parametrize('batch', [False, True])
def test_personal_account_permissions_and_audit(portal, tmp_path, role, batch):
    ui, row, _ = interrupted(portal, tmp_path)
    ui.assignments.grading_runtime = 'podman'
    ids = InstructorIdentityStore(tmp_path / 'identity.sqlite3')
    ids.initialize()
    password = 'synthetic-recovery-password'
    ids.create('teacher', 'Teacher', role, password)
    ids.set_grant('teacher', 'come3105', allowed=True)
    ui.identities = ids
    portal[2]['come3105']._instructor_authorizer = ids.authorize_course
    auth = 'Basic ' + base64.b64encode(('teacher:' + password).encode()).decode()
    path = INTERRUPTED if batch else BASE + '/submissions/' + row.submission_id
    assert request(portal[0], path.replace('3105', '2201'), authorization=auth)[0] == 404
    status, headers, page = request(portal[0], path, authorization=auth)
    control = 'name="retry_' + row.submission_id + '"' if batch else path + '/retry'
    assert status == 200 and (control.encode() in page) == (role == 'instructor')
    key = 'retry_' + row.submission_id if batch else 'failure_at'
    fields = {key: row.updated_at, 'csrf': csrf(page) if role == 'instructor' else 'unused', 'confirm': 'yes'}
    status, _, _ = request(portal[0], path if batch else path + '/retry', method='POST', data=fields, authorization=auth,
                           origin=WEB, cookie=cookie(headers))
    assert status == (303 if role == 'instructor' else 403)
    with ui.assignments.state._connection() as db:
        actors = [item[0] for item in db.execute('SELECT actor_id FROM bundle_grading_retries')]
    assert actors == ([ids.authenticate(auth).user_id] if role == 'instructor' else [])


@pytest.mark.parametrize('portal', [IMAGE], indirect=True)
@pytest.mark.parametrize('batch', [False, True])
@pytest.mark.parametrize('restore_grant', [False, True])
def test_grant_change_before_queue_commit_invalidates_confirmation(
        portal, tmp_path, batch, restore_grant, monkeypatch):
    ui, row, _ = interrupted(portal, tmp_path)
    ui.assignments.grading_runtime = 'podman'
    ids = InstructorIdentityStore(tmp_path / 'identity.sqlite3')
    ids.initialize()
    password = 'synthetic-recovery-password'
    ids.create('teacher', 'Teacher', 'instructor', password)
    ids.set_grant('teacher', 'come3105', allowed=True)
    ui.identities = ids
    portal[2]['come3105']._instructor_authorizer = ids.authorize_course
    auth = 'Basic ' + base64.b64encode(('teacher:' + password).encode()).decode()
    path = INTERRUPTED if batch else BASE + '/submissions/' + row.submission_id
    status, headers, page = request(portal[0], path, authorization=auth)
    assert status == 200
    key = 'retry_' + row.submission_id if batch else 'failure_at'
    fields = {key: row.updated_at, 'csrf': csrf(page), 'confirm': 'yes'}
    read = grading_recovery._details

    def revoke_during_validation(db, course, sid):
        details = read(db, course, sid)
        assert db.in_transaction and not details['blocked']
        ids.set_grant('teacher', course, allowed=False)
        if restore_grant:  # Regranting access does not revive the old session.
            ids.set_grant('teacher', course, allowed=True)
        return details

    monkeypatch.setattr(grading_recovery, '_details', revoke_during_validation)
    status, _, _ = request(portal[0], path if batch else path + '/retry', method='POST', data=fields,
                           authorization=auth, origin=WEB, cookie=cookie(headers))
    assert status == 403
    assert ui.assignments.state.get_bundle_submission(row.submission_id) == row
    with ui.assignments.state._connection() as db:
        assert not db.execute('SELECT 1 FROM bundle_grading_retries').fetchone()


def test_pilot_runtime_has_no_rerun_control(portal, tmp_path):
    ui, row, _ = interrupted(portal, tmp_path)
    detail = BASE + '/submissions/' + row.submission_id
    status, headers, page = request(portal[0], detail, authorization=AUTH)
    assert status == 200 and b'/retry' not in page and '격리 채점'.encode() in page
    _, headers, page = request(portal[0], BASE + '/settings', authorization=AUTH)
    assert request(portal[0], detail + '/retry', method='POST', data=dict(csrf=csrf(page), confirm='yes',
                   failure_at=row.updated_at), origin=WEB, cookie=cookie(headers), authorization=AUTH)[0] == 409
    assert b'name="retry_' not in request(portal[0], INTERRUPTED, authorization=AUTH)[2]
    fields = {'csrf': csrf(page), 'confirm': 'yes', 'retry_' + row.submission_id: row.updated_at}
    assert request(portal[0], INTERRUPTED, method='POST', data=fields, origin=WEB,
                   cookie=cookie(headers), authorization=AUTH)[0] == 409
    assert ui.assignments.state.get_bundle_submission(row.submission_id) == row


def _additional_interruption(state, key, course='come3105'):
    # Use the normal synthetic enrollment, device and receipt admission workflow.
    _, verifier = participation.enrolled(state, key, course)
    row = participation.submit(state, verifier, 'asn_' + course, 'attempt_' + key, course=course)
    for step in ('queued', 'running'):
        state.transition_bundle_submission(row.submission_id, step)
    return state.transition_bundle_submission(row.submission_id, 'infra_failed',
                                              failure_code='worker_interrupted', failure_message='interrupted')


@pytest.mark.parametrize('portal', [IMAGE], indirect=True)
def test_batch_checks_every_selection_before_queueing_a_full_page(portal, tmp_path, monkeypatch):
    server = portal[0]
    ui, first, token = interrupted(portal, tmp_path)
    ui.assignments.grading_runtime = 'docker'
    state = ui.assignments.state
    monkeypatch.setattr(participation, 'NOW', datetime.now(timezone.utc))
    rows = [first] + [_additional_interruption(state, f'2026{i:04}') for i in range(2, 51)]
    other = _additional_interruption(state, '20260051', 'come2201')
    originals = {r.submission_id: state.get_bundle_receipt(r.submission_id) for r in rows}
    status, headers, page = request(server, INTERRUPTED, authorization=AUTH)
    assert status == 200 and b'no-store' in headers['Cache-Control'].encode()
    selected = dict(re.findall(r'name="(retry_bsub_[^"]+)" value="([^"]+)"', page.decode()))
    assert len(selected) == 50
    assert selected == {'retry_' + row.submission_id: row.updated_at for row in rows}
    assert b'type="checkbox" required name="confirm"' in page
    assert not re.search(rb'<input [^>]*type="checkbox"[^>]*\bchecked\b', page)

    def post(fields, *, target=INTERRUPTED, origin=WEB, **options):
        data = {'csrf': csrf(page), 'confirm': 'yes', **fields, **options}
        return request(server, target, method='POST', data=data, origin=origin,
                       cookie=cookie(headers), authorization=AUTH)

    assert request(server, INTERRUPTED, method='POST', token=token, data=selected, origin=WEB)[0] == 401
    assert post(selected, csrf='wrong')[0] == 403
    assert post(selected, origin='https://elsewhere.invalid')[0] == 403
    assert post(selected, confirm='no')[0] == 400
    assert post({})[0] == 400
    assert post(selected, unexpected='yes')[0] == 400
    assert post(selected, retry_bsub_extra=first.updated_at)[0] == 400
    first_key = 'retry_' + first.submission_id
    assert post({first_key: first.updated_at}, target=INTERRUPTED.replace('3105', '2201'))[0] == 404
    assert post({first_key: first.updated_at, 'retry_' + other.submission_id: other.updated_at})[0] == 404
    status, _, fault = post({**selected, list(selected)[-1]: 'stale'})
    assert status == 409 and '복구한 접수가 없습니다'.encode() in fault
    # Reject the second queue update, after the audit inserts and a successful
    # first update. The transaction must roll back both tables, not just the
    # request that hit the trigger.
    with state._write() as db:
        db.execute("""CREATE TRIGGER test_queue_failure BEFORE UPDATE ON bundle_submission_requests
                      WHEN NEW.state='queued' AND (SELECT COUNT(*) FROM bundle_submission_requests
                                                  WHERE state='queued')=1
                      BEGIN SELECT RAISE(ABORT,'admin_course_not_active'); END""")
    assert post(selected)[0] == 409
    with state._write() as db:
        db.execute('DROP TRIGGER test_queue_failure')
    assert all(state.get_bundle_submission(r.submission_id) == r for r in rows)
    with state._connection() as db:
        assert not db.execute('SELECT 1 FROM bundle_grading_retries').fetchone()
    status, reply, _ = post(selected)
    assert status == 303
    progress = reply['Location']
    assert re.fullmatch(re.escape(INTERRUPTED) + r'/requests/[0-9]{20}-[0-9a-f]{32}', progress)
    status, response, screen = request(server, progress, authorization=AUTH)
    assert status == 200 and b'no-store' in response['Cache-Control'].encode()
    assert '채점 복구 진행 상황'.encode() in screen and screen.count(b'data-recovery-badge class=') == 50
    assert b'20260051' not in screen and b'<script data-instructor-recovery>' in screen
    assert b'20260001' in screen and b'bretry_' not in screen
    assert progress.encode() in request(server, INTERRUPTED, authorization=AUTH)[2]
    poll = progress + '/status'
    status, metadata, data = request(server, poll, authorization=AUTH, cookie=cookie(response))
    assert status == 200 and 'no-store' in metadata['Cache-Control'] and 'Set-Cookie' not in metadata
    result = json.loads(data)
    assert result['pending'] == 50 and result['completed'] == 0 and len(result['rows']) == 50
    assert all(r == dict(label='채점 대기', tone='info', newer=False) for r in result['rows'])
    assert all(key not in data for key in (b'bsub_', b'bretry_', b'20260001', b'shared-instructor', b'source_digest'))
    assert request(server, poll, method='POST', authorization=AUTH, data={'csrf': csrf(page)},
                   cookie=cookie(response), origin=WEB)[0] == 405
    assert request(server, poll, authorization=AUTH)[0] != 200
    for suffix in ('', '/status'):
        assert request(server, progress + suffix, token=token)[0] == 401
        wrong = progress[:-1] + ('0' if progress[-1] != '0' else '1')
        for stale in (wrong, progress.replace('come3105', 'come2201'), progress + 'x'):
            status, _, page_body = request(server, stale + suffix, authorization=AUTH, cookie=cookie(response))
            assert status == 404 and b'20260001' not in page_body
    assert post(selected)[0] == 409
    assert state.get_bundle_submission(other.submission_id) == other
    with state._connection() as db:
        audits = [tuple(r) for r in db.execute(
            'SELECT submission_id,failure_at,actor_id FROM bundle_grading_retries WHERE course_key=?', ('come3105',))]
    assert sorted(audits) == sorted((r.submission_id, r.updated_at, 'shared-instructor') for r in rows)
    for sid, original in originals.items():
        assert state.get_bundle_receipt(sid) == original
        assert state.get_bundle_submission(sid).state == 'queued'


@pytest.mark.parametrize('portal', [IMAGE], indirect=True)
def test_newer_submission_invalidates_whole_selection_but_keeps_individual_recovery(portal, tmp_path, monkeypatch):
    server, api = portal[:2]
    ui, first, token = interrupted(portal, tmp_path)
    ui.assignments.grading_runtime = 'podman'
    state = ui.assignments.state
    monkeypatch.setattr(participation, 'NOW', datetime.now(timezone.utc))
    second = _additional_interruption(state, '20260002')
    status, headers, page = request(server, INTERRUPTED, authorization=AUTH)
    assert status == 200 and page.count(b'name="retry_') == 2
    original = state.get_bundle_receipt(first.submission_id)
    status, _, _ = request(api, '/v1/assignments/asn_come3105/submissions', method='POST', token=token,
                           raw=portal[4].create_from_directory(tmp_path / 'review-source', kind='submission').path.read_bytes(),
                           idempotency_key='newer-submission-after-review')
    assert status == 202
    fields = {'csrf': csrf(page), 'confirm': 'yes', 'retry_' + second.submission_id: second.updated_at,
              'retry_' + first.submission_id: first.updated_at}
    status, _, page = request(server, INTERRUPTED, method='POST', data=fields, origin=WEB,
                              cookie=cookie(headers), authorization=AUTH)
    assert status == 409 and '더 최근 제출'.encode() in page
    assert state.get_bundle_submission(second.submission_id) == second
    assert state.get_bundle_submission(first.submission_id) == first
    _, _, page = request(server, INTERRUPTED, authorization=AUTH)
    assert b'name="retry_' + first.submission_id.encode() not in page and '개별 확인'.encode() in page
    path = BASE + '/submissions/' + first.submission_id
    status, headers, page = request(server, path, authorization=AUTH)
    assert status == 200 and '더 최근 제출'.encode() in page
    fields = dict(csrf=csrf(page), confirm='yes', failure_at=first.updated_at)
    assert request(server, path + '/retry', method='POST', data=fields, origin=WEB,
                   cookie=cookie(headers), authorization=AUTH)[0] == 303
    assert state.get_bundle_submission(first.submission_id).state == 'queued'
    assert state.get_bundle_receipt(first.submission_id) == original
    assert state.get_bundle_submission(second.submission_id) == second


@pytest.mark.parametrize('portal', [IMAGE], indirect=True)
@pytest.mark.parametrize('suffix', ['', ' PRIVATE-WORKER-DIAGNOSTICS'])
def test_budget_guidance_uses_only_known_safe_classification(portal, tmp_path, suffix):
    ui, row, _ = interrupted(portal, tmp_path, 'sandbox_execution_failed', GRADING_BUDGET_MESSAGE + suffix)
    ui.assignments.grading_runtime = 'docker'
    details = recovery_details(ui.assignments.state, 'come3105', row.submission_id)
    assert 'failure_message' not in details and bool(details['budget_exhausted']) == (not suffix)
    for path in (INTERRUPTED, BASE + '/submissions/' + row.submission_id):
        status, _, page = request(portal[0], path, authorization=AUTH)
        assert status == 200 and b'PRIVATE-WORKER-DIAGNOSTICS' not in page
        assert GRADING_BUDGET_MESSAGE.encode() not in page
        assert ('부하가 줄면 한 건'.encode() in page) == (not suffix)
    preview = ui._check_result(
        {'revision': 1, 'status': 'failed', 'details': {'error_type': 'fixed_stdio_budget_exhausted'}},
        {'revision': 1, 'language': 'python'}, BASE + '/drafts/example')
    assert '전체 채점 시간이 부족해' in preview and '테스트 수와 입력 크기' in preview
    assert 'main.py 문법' not in preview
