"""An authenticated portal may create one real receipt without issuing an IDE login."""
import base64
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.cookies import SimpleCookie
import json
import re
import tarfile
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

from autograde import python_web_policy as policy
from autograde.course_admin import CourseAdminService
from autograde.platform_portal import CoursePortal
from autograde.platform_service import PlatformAPIError, StudentPlatformService, SubmissionPolicy
from autograde.student_registration_web import COOKIE
from test_platform_http_bundle import request, running_server
from test_python_lab_export import COURSE, RELEASE, publish  # noqa: F401


WEB = 'https://grade.example.edu:20010'
API = 'https://grade.example.edu:20000'
COURSE_PATH = '/student/api/course/' + COURSE
DETAIL = COURSE_PATH + '/assignments/' + RELEASE
SUBMIT = DETAIL + '/submissions'
KEY = '990001'
ROSTER_PASSWORD = '123456'
PERSONAL_PASSWORD = 'synthetic member password'
SOURCE = '# 답안\r\nif True:\r\n\tprint(int(input()) * 2)\r\n'.encode()


def encode(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def login(portal, *, key=KEY, personal=False):
    service = portal.services[COURSE]
    student = service.state.upsert_local_student(student_key=key, auth_subject='local:' + key)
    service.state.upsert_enrollment(student_id=student.id, course_key=COURSE)
    service.set_student_password(student_key=key, password=ROSTER_PASSWORD)
    if personal:
        credential = service.state.get_student_password_credential(student_key=key, course_key=COURSE)
        portal.members.store.setup_password(credential, PERSONAL_PASSWORD, PERSONAL_PASSWORD)
    return open_session(portal, key, personal)


def open_session(portal, key, personal):
    account = portal.members.authenticate(key, PERSONAL_PASSWORD if personal else ROSTER_PASSWORD)
    assert bool(account.get('_course_credentials')) == (not personal)
    response = portal.members.open(account, {})
    jar = SimpleCookie()
    for header in response.headers['Set-Cookie']:
        jar.load(header)
    return {COOKIE: jar[COOKIE].value}


@pytest.fixture
def classroom(publish):
    admin, store, _ = publish(opens_at='2001-01-01T00:00:00Z', due_at='2099-01-01T00:00:00Z')
    notifications = []
    service = StudentPlatformService(state=admin.state, course_key=COURSE, server_secret=b't' * 32,
                                     public_base_url=API, bundle_store=store,
                                     notify_bundle_submission=notifications.append)
    instructor = SimpleNamespace(assignments=admin, bundle_store=store,
                                 request=lambda *_: None, matches=lambda _: False)
    portal = CoursePortal({COURSE: service}, b't' * 32, WEB, API, courses=CourseAdminService(admin.state),
                          instructor=instructor)
    return SimpleNamespace(portal=portal, admin=admin, service=service, notifications=notifications)


def grant(room, on=True):
    revision, _, _ = policy.status(room.admin, COURSE, RELEASE)
    fields = {'state': 'on', 'confirm': 'yes'} if on else {'state': 'off'}
    policy.change(room.admin, COURSE, RELEASE, {'revision': revision, **fields})


def read(room, path=DETAIL):
    response = room.portal.portal_request('GET', path, {}, room.cookies)
    assert response.status == 200
    return response.body['result']


def form(room):
    data = read(room)
    revision = data['overview']['assignments'][0]['web_submission_revision']
    assert re.fullmatch('[0-9a-f]{64}', revision)
    return {'csrf': data['csrf'], 'request_id': 'a' * 32, 'revision': revision, 'source': encode(SOURCE)}


def submit(room, fields, *, path=SUBMIT, cookies=None, origin=WEB):
    return room.portal.portal_request('POST', path, fields, room.cookies if cookies is None else cookies, origin)


def lookup_fields(fields):
    return {'csrf': fields['csrf'], 'request_id': fields['request_id'], 'action': 'lookup'}


def assert_no_receipt(room):
    assert room.notifications == []
    with room.admin.state._connection() as db:
        for table in ('bundle_submission_requests', 'bundle_submission_receipts',
                      'bundle_submission_admission_counters', 'bundle_submission_idempotency_keys'):
            assert not db.execute(f'SELECT 1 FROM {table}').fetchone()


@pytest.fixture
def enabled(classroom):
    classroom.cookies = login(classroom.portal)
    grant(classroom)
    return classroom


@pytest.mark.parametrize('personal', [False, True], ids=['roster-password', 'personal-password'])
def test_live_grant_creates_official_receipt_without_ide_or_exposing_private_data(classroom, personal):
    room = classroom
    room.cookies = login(room.portal, personal=personal)
    for path in (COURSE_PATH, DETAIL):
        assert 'web_submission_revision' not in read(room, path)['overview']['assignments'][0]
    grant(room)
    fields = form(room)
    item = read(room, COURSE_PATH)['overview']['assignments'][0]
    assert item['web_submission_revision'] == fields['revision']
    assert not item.get('practice_zip')
    response = submit(room, fields)
    assert response.status == 202
    result = response.body['result']
    sid = result['submission_id']
    assert re.fullmatch('bsub_[A-Za-z0-9_-]+', sid)
    receipt = room.admin.state.get_bundle_receipt(sid)
    assert receipt.received_at.endswith('Z')
    assert response.body == {'ok': True, 'result': {
        'schema_version': 1, 'student_key': KEY, 'course_key': COURSE, 'assignment_id': RELEASE,
        'submission_id': sid, 'received_at': receipt.received_at, 'replayed': False,
    }}
    assert room.notifications == [sid]
    assert receipt.course_key == COURSE and receipt.assignment_id == RELEASE
    assert receipt.runner_image == room.admin.runner_image and receipt.rubric_version == 'fixed-stdio-oci-v1'
    artifact = room.service.bundle_store.get(receipt.source_digest)
    assert artifact.metadata.kind == 'submission'
    assert [entry.path for entry in artifact.metadata.files] == ['main.py']
    with tarfile.open(receipt.source_path, 'r:gz') as archive:
        assert archive.extractfile('main.py').read() == SOURCE
    overview = read(room)['overview']
    assert overview['assignments'][0]['has_submission']
    assert overview['assignments'][0]['accepted_at'] is None
    assert overview['latest'][0]['submission_id'] == sid and overview['latest'][0]['score'] is None
    assert room.admin.state.list_student_sessions(student_id=receipt.student_id, course_key=COURSE) == []
    with room.admin.state._connection() as db:
        assert not db.execute('SELECT 1 FROM platform_sessions WHERE revoked_at IS NULL').fetchone()
        assert not db.execute("SELECT 1 FROM platform_refresh_tokens WHERE state='active'").fetchone()
        assert not db.execute("SELECT 1 FROM device_authorizations WHERE state IN ('pending','approved')").fetchone()
        for table in ('platform_assignment_grants', 'platform_assignment_acceptances',
                      'platform_session_issuance_counters', 'bundle_download_events'):
            assert not db.execute(f'SELECT 1 FROM {table}').fetchone()


def test_student_only_sees_published_scores_and_pending_attempt_supersedes_previous_grade(enabled):
    room = enabled
    state = room.admin.state
    fields = form(room)
    sid = submit(room, fields).body['result']['submission_id']
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='result_01', score=3, max_score=4)
    assert read(room)['overview']['latest'][0]['score'] is None
    state.publish_bundle_result(sid)
    assert read(room)['overview']['latest'][0]['score'] == 3
    retry = submit(room, fields | {'request_id': 'b' * 32, 'source': encode(b'print(3)')})
    latest = read(room)['overview']['latest'][0]
    assert latest['submission_id'] == retry.body['result']['submission_id'] and latest['score'] is None
    assert latest['previous_best_id'] == sid and latest['previous_best_score'] == 3
    room.cookies = login(room.portal, key='990002')
    assert read(room)['overview']['history'] == []
    other = submit(room, form(room)).body['result']
    assert other['student_key'] == '990002' and not other['replayed'] and other['submission_id'] != sid


def test_web_receipt_does_not_replace_an_existing_ide_or_bypass_its_quota(enabled):
    room = enabled
    service = room.service
    credential = service.state.get_student_password_credential(student_key=KEY, course_key=COURSE)
    _, claim = service.create_authenticated_assignment_claim(credential, RELEASE)
    device = service.create_device_authorization({'device_name': 'lab seat 01'})
    code = {'device_code': device['device_code']}
    service.redeem_assignment_claim({'claim_code': claim, **code})
    token = service.exchange_device_authorization(code)['access_token']
    before, = service.list_sessions(token)['sessions']
    service.submission_policy = SubmissionPolicy(max_outstanding_per_student=1)
    sid = submit(room, form(room)).body['result']['submission_id']
    after, = service.list_sessions(token)['sessions']
    assert before['session_id'] == after['session_id'] and after['current']
    assert service.get_submission(token, sid)['submission']['submission_id'] == sid
    receipt = service.state.get_bundle_receipt(sid)
    with open(receipt.source_path, 'rb') as stream, pytest.raises(PlatformAPIError) as denied:
        service.submit_bundle(token, 'ide-request', RELEASE, stream, receipt.source_size_bytes)
    assert denied.value.status == 429
    assert room.notifications == [sid]
    service.submission_policy = SubmissionPolicy(max_outstanding_per_student=2)
    ide_request = 'd' * 32
    with open(receipt.source_path, 'rb') as stream:
        ide = service.submit_bundle(token, ide_request, RELEASE, stream, receipt.source_size_bytes)
    assert room.notifications == [sid, ide['submission']['submission_id']]
    lookup = lookup_fields(form(room)) | {'request_id': ide_request}
    assert submit(room, lookup).body['error']['code'] == 'receipt_not_found'


def test_concurrent_retry_does_not_charge_twice_but_new_attempt_does(enabled):
    room = enabled
    fields = form(room)
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(pool.map(lambda _: submit(room, fields), range(3)))
    assert [response.status for response in responses] == [202] * 3
    results = [response.body['result'] for response in responses]
    assert sorted(row['replayed'] for row in results) == [False, True, True]
    assert {row['submission_id'] for row in results} == set(room.notifications)
    assert len(room.notifications) == 1
    assert submit(room, fields | {'source': encode(b'print(5)')}).status == 409
    second = submit(room, fields | {'request_id': 'b' * 32})
    assert second.status == 202 and not second.body['result']['replayed']
    assert room.notifications == [results[0]['submission_id'], second.body['result']['submission_id']]
    history = read(room)['overview']['history']
    assert [item['submission_id'] for item in history] == room.notifications[::-1]
    assert [item['version'] for item in history] == [2, 1]
    assert history[0]['code_version'] == history[1]['code_version']
    with room.admin.state._connection() as db:
        assert db.execute('SELECT attempts FROM bundle_submission_admission_counters').fetchone()[0] == 2


@pytest.mark.parametrize('personal', [False, True], ids=['roster-password', 'personal-password'])
def test_lookup_recovers_exact_receipt_after_deadline_without_resubmitting(classroom, personal):
    room = classroom
    room.cookies = login(room.portal, personal=personal)
    grant(room)
    fields = form(room)
    lookup = lookup_fields(fields)
    missing = submit(room, lookup)
    assert missing.status == 404 and missing.body['error']['code'] == 'receipt_not_found'
    assert_no_receipt(room)
    first = submit(room, fields).body['result']
    second = submit(room, fields | {'request_id': 'b' * 32}).body['result']
    grant(room, False)
    room.portal._revoke_browser_sessions(room.cookies)
    assert submit(room, lookup).status == 401
    room.cookies = open_session(room.portal, KEY, personal)
    lookup['csrf'] = read(room)['csrf']
    room.service._now = lambda: datetime(2100, 1, 1, tzinfo=timezone.utc)
    for _ in range(2):
        recovered = submit(room, lookup)
        assert recovered.status == 200
        assert recovered.body == {'ok': True, 'result': first | {'replayed': True}}
    assert room.notifications == [first['submission_id'], second['submission_id']]
    with room.admin.state._connection() as db:
        assert db.execute('SELECT attempts FROM bundle_submission_admission_counters').fetchone()[0] == 2
        assert db.execute('SELECT COUNT(*) FROM bundle_submission_requests').fetchone()[0] == 2


def test_lookup_is_strictly_scoped_to_the_browser_student(enabled):
    room = enabled
    fields = form(room)
    first = submit(room, fields).body['result']
    room.cookies = login(room.portal, key='990002')
    assert submit(room, lookup_fields(fields)).status == 403
    own = form(room)
    lookup = lookup_fields(own)
    assert own['request_id'] == fields['request_id']
    missing = submit(room, lookup)
    assert missing.status == 404 and missing.body['error']['code'] == 'receipt_not_found'
    assert first['submission_id'] not in str(missing.body)
    second = submit(room, own).body['result']
    assert submit(room, lookup).body['result'] == second | {'replayed': True}


@pytest.mark.parametrize('loss', ['archived', 'withdrawn', 'course', 'deleted', 'unopened'])
def test_lookup_rechecks_course_enrollment_and_assignment_visibility(enabled, loss):
    room = enabled
    fields = form(room)
    receipt = submit(room, fields).body['result']
    if loss == 'archived':
        room.admin.archive_release(COURSE, RELEASE)
    elif loss == 'unopened':
        room.service._now = lambda: datetime(2000, 1, 1, tzinfo=timezone.utc)
    else:
        with room.admin.state._write() as db:
            db.execute({
                'withdrawn': 'UPDATE platform_enrollments SET active=0',
                'course': "UPDATE admin_courses SET status='archived'",
                'deleted': "UPDATE instructor_assignment_drafts SET deleted_at='2026-01-01T00:00:00.000000Z'",
            }[loss])
    denied = submit(room, lookup_fields(fields))
    if loss in {'archived', 'deleted', 'unopened'}:
        assert denied.status == 404 and denied.body['error']['code'] == 'not_found'
    else:
        assert denied.status in (401, 403)
    assert receipt['submission_id'] not in str(denied.body)
    assert room.notifications == [receipt['submission_id']]


def test_lookup_only_accepts_the_exact_post_with_current_login_origin_and_csrf(enabled):
    room = enabled
    fields = form(room)
    lookup = lookup_fields(fields)
    for extra in ({'source': fields['source']}, {'revision': fields['revision']}, {'student_key': KEY},
                  {'request_id': 'A' * 32}, {'request_id': 'a' * 31}, {'request_id': 123}, {'action': 'status'}):
        assert submit(room, lookup | extra).status == 400
    for key in lookup:
        assert submit(room, {k: v for k, v in lookup.items() if k != key}).status == 400
    assert submit(room, fields | {'action': 'lookup'}).status == 400
    assert submit(room, lookup, origin=API).status == 403
    assert submit(room, lookup, cookies={}).status == 401
    assert submit(room, lookup | {'csrf': 'invalid'}).status == 403
    assert submit(room, lookup, path=SUBMIT.replace(RELEASE, 'another')).body['error']['code'] == 'not_found'
    assert_no_receipt(room)


@pytest.mark.parametrize('limits', [
    SubmissionPolicy(max_daily_per_student=1), SubmissionPolicy(max_outstanding_per_student=1),
])
def test_admission_limits_apply_to_new_attempts_only(enabled, limits):
    room = enabled
    room.service.submission_policy = limits
    fields = form(room)
    assert submit(room, fields).status == 202
    assert submit(room, fields | {'request_id': 'e' * 32}).status == 429
    assert submit(room, fields).body['result']['replayed'] is True
    assert len(read(room)['overview']['history']) == len(room.notifications) == 1


def test_student_switch_or_legacy_cookie_cannot_reuse_previous_login(enabled):
    room = enabled
    fields = form(room)
    assert room.portal.portal_request('GET', SUBMIT, {}, room.cookies).status == 405
    assert submit(room, fields, cookies={}).status == 401
    for origin in (None, API, 'https://other.example.edu'):
        assert submit(room, fields, origin=origin).status == 403
    assert submit(room, fields | {'csrf': '위조'}).status == 403
    assert submit(room, fields, path=SUBMIT.replace(COURSE, 'come3105')).status == 404
    assert submit(room, fields, path=SUBMIT.replace(RELEASE, 'another')).status == 409
    raw, session = room.portal._authenticate_login(COURSE, {'student_key': KEY, 'password': ROSTER_PASSWORD}, {})
    old_cookie = {'autograde_portal_' + COURSE: raw}
    for cookies in (old_cookie, old_cookie | {COOKIE: 'expired'}):
        assert submit(room, fields | {'csrf': session.csrf}, cookies=cookies).status == 401
    room.cookies = login(room.portal, key='990002')
    assert submit(room, fields).status == 403
    assert_no_receipt(room)


def test_revoked_grant_and_reissued_grant_both_reject_stale_form(enabled):
    room = enabled
    fields = form(room)
    grant(room, False)
    assert 'web_submission_revision' not in read(room)['overview']['assignments'][0]
    assert submit(room, fields).status == 409
    grant(room)
    assert form(room)['revision'] != fields['revision']
    assert submit(room, fields).status == 409
    assert_no_receipt(room)


@pytest.mark.parametrize('loss', ['logout', 'expired', 'password', 'enrollment', 'hidden', 'runner'])
def test_authentication_or_authorization_can_end_after_loading_form(enabled, loss):
    room = enabled
    fields = form(room)
    if loss == 'logout':
        room.portal._revoke_browser_sessions(room.cookies)
    elif loss == 'expired':
        expired = room.portal.clock() + 601
        room.portal.clock = lambda: expired
    elif loss == 'password':
        room.service.set_student_password(student_key=KEY, password='987654')
    elif loss == 'enrollment':
        with room.admin.state._write() as db:
            db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=?', (COURSE,))
    elif loss == 'hidden':
        room.admin.hide_release(COURSE, RELEASE)
    else:
        room.admin.runner_image = None
    assert submit(room, fields).status == (409 if loss in {'hidden', 'runner'} else 401)
    assert_no_receipt(room)


@pytest.mark.parametrize('loss', ['logout', 'reissued', 'course'])
def test_revocation_after_preflight_is_seen_by_receipt_transaction(enabled, monkeypatch, loss):
    room = enabled
    fields = form(room)
    lookup = policy.available_revisions

    def revoke(*args, **kwargs):
        revisions = lookup(*args, **kwargs)
        if loss == 'logout':
            room.portal._revoke_browser_sessions(room.cookies)
        elif loss == 'reissued':
            grant(room, False)
            grant(room)
        else:
            with room.admin.state._write() as db:
                db.execute('UPDATE admin_courses SET auth_revision=auth_revision+1 WHERE course_key=?', (COURSE,))
        return revisions

    monkeypatch.setattr(policy, 'available_revisions', revoke)
    assert submit(room, fields).status == (409 if loss == 'reissued' else 403)
    assert_no_receipt(room)


def test_storage_error_rolls_back_receipt_and_same_request_can_retry(enabled, monkeypatch):
    room = enabled
    fields = form(room)

    def unavailable(*args, **kwargs):
        raise OSError('private path must not be echoed')

    with monkeypatch.context() as patch:
        patch.setattr(room.service.bundle_store, 'ingest', unavailable)
        response = submit(room, fields)
        assert response.status == 503 and 'private path' not in str(response.body)
    assert_no_receipt(room)
    retry = submit(room, fields)
    assert retry.status == 202 and not retry.body['result']['replayed']


@pytest.mark.parametrize('resource', ['sqlite', 'bundle'])
def test_busy_publication_returns_retryable_error_without_holding_the_class(enabled, monkeypatch, resource):
    from autograde.python_web_submission import _archive

    room = enabled
    fields = form(room)
    store = room.service.bundle_store
    state = room.admin.state
    monkeypatch.setattr(state, 'busy_timeout_ms', 200)
    digest = hashlib.sha256(_archive(store, SOURCE).getvalue()).hexdigest()
    lock = state._write() if resource == 'sqlite' else store._digest_lock(digest)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with lock:
            response = pool.submit(submit, room, fields).result(timeout=3)
            assert response.status == 503 and response.body['error']['code'] == 'submission_unavailable'
    assert_no_receipt(room)
    assert submit(room, fields).status == 202


def test_rejects_noncanonical_or_unsafe_input_before_receipt(enabled):
    room = enabled
    fields = form(room)
    for source in ('', '!', 'YQ==', 'YQ!', 'YR', encode(b' \n\t'), encode(b'\xff'), encode(b'\x00'),
                   encode(b'\xef\xbb\xbfprint(1)')):
        assert submit(room, fields | {'source': source}).status == 422
    assert submit(room, fields | {'source': encode(b'#' * 32769)}).status == 413
    for invalid in ({'student_key': '990002'}, {'filename': 'other.py'}, {'request_id': 'A' * 32},
                    {'request_id': 'a' * 31}, {'revision': 'wrong'}):
        assert submit(room, fields | invalid).status == 400
    assert_no_receipt(room)


def test_maximum_utf8_answer_reaches_receipt_through_real_form_parser(enabled):
    room = enabled
    raw = SOURCE.ljust(32768, b'#')
    fields = form(room)
    body = urlencode(fields | {'source': encode(raw)}).encode()
    headers = {'Content-Type': 'application/x-www-form-urlencoded',
               'Origin': WEB, 'Cookie': COOKIE + '=' + room.cookies[COOKIE]}
    with running_server(room.portal, public_base_url=WEB) as server:
        status, accepted_headers, payload = request(server, 'POST', SUBMIT, body=body, headers=headers)
        recovered, response_headers, result = request(
            server, 'POST', SUBMIT, body=urlencode(lookup_fields(fields)).encode(), headers=headers)
    assert status == 202, payload
    assert recovered == 200 and json.loads(result)['result'] == json.loads(payload)['result'] | {'replayed': True}
    for response in (accepted_headers, response_headers):
        assert 'no-store' in response['cache-control']
    receipt = room.admin.state.get_bundle_receipt(json.loads(payload)['result']['submission_id'])
    with tarfile.open(receipt.source_path, 'r:gz') as archive:
        assert archive.extractfile('main.py').read() == raw
