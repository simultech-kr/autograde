"""An authenticated portal may create one real receipt without issuing an IDE login."""
import base64
import hashlib
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.cookies import SimpleCookie
import json
import re
import tarfile
from types import SimpleNamespace
from urllib.parse import urlencode
from zipfile import ZipFile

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


def login(portal, *, key=KEY):
    members = portal.members.store
    account = members.register(key, PERSONAL_PASSWORD, course=COURSE)
    members.upload_eligibility(COURSE, f'student_key\n{key}\n'.encode())
    code = members.issue_token(COURSE, key, 'activate', actor='teacher', reason='Synthetic verification')
    members.activate_token(account, code['token'])
    return open_session(portal, key)


def open_session(portal, key):
    account = portal.members.store.authenticate(key, PERSONAL_PASSWORD)
    response = portal.members.open(account, {})
    jar = SimpleCookie()
    for header in response.headers['Set-Cookie']:
        jar.load(header)
    return {COOKIE: jar[COOKIE].value}


@pytest.fixture
def classroom(publish, request):
    admin, store, _ = publish(opens_at='2001-01-01T00:00:00Z', due_at='2099-01-01T00:00:00Z',
                              result_policy=getattr(request, 'param', 'immediate'))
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


def test_live_grant_creates_official_receipt_without_ide_or_exposing_private_data(classroom):
    room = classroom
    room.cookies = login(room.portal)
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
    # An answer received through the web has its own request envelope. It
    # still belongs to this student, without any IDE session or activation.
    source = submit(room, {
        'csrf': fields['csrf'], 'assignment_id': RELEASE,
        'code_version': overview['latest'][0]['code_version'],
    }, path=COURSE_PATH + '/submissions/' + sid + '/source')
    assert source.status == 200 and source.binary_download
    assert source.headers['X-Autograde-Source'] == receipt.source_digest
    with ZipFile(BytesIO(source.body)) as archive:
        assert archive.namelist() == ['main.py'] and archive.read('main.py') == SOURCE
    assert room.notifications == [sid]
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


def test_lookup_recovers_exact_receipt_after_deadline_without_resubmitting(classroom):
    room = classroom
    room.cookies = login(room.portal)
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
    room.cookies = open_session(room.portal, KEY)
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
    with pytest.raises(PlatformAPIError):
        room.portal._authenticate_login(COURSE, {'student_key': KEY, 'password': ROSTER_PASSWORD}, {})
    raw, session = room.portal._authenticate_login(COURSE, {'student_key': KEY, 'password': PERSONAL_PASSWORD}, {})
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
        members = room.portal.members.store
        members.change_password(members.account(KEY), PERSONAL_PASSWORD, 'new-test-password')
    elif loss == 'enrollment':
        with room.admin.state._write() as db:
            db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=?', (COURSE,))
    elif loss == 'hidden':
        room.admin.hide_release(COURSE, RELEASE)
    else:
        room.admin.runner_image = None
    expected = {'hidden': 409, 'runner': 409, 'enrollment': 403}.get(loss, 401)
    assert submit(room, fields).status == expected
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
        patch.setattr(room.service.bundle_store, '_receive_bounded', unavailable)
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


@pytest.fixture
def practice(enabled, monkeypatch):
    from autograde import python_lab_browser as lab
    from test_python_lab_browser import course_shell
    from test_python_lab_sharing import permission

    room = enabled
    path = room.admin.paths.root / 'python-lab' / lab.PAGE
    path.parent.mkdir()
    page = course_shell()
    path.write_bytes(page)
    monkeypatch.setattr(lab, 'PAGE_SHA256', hashlib.sha256(page).hexdigest())
    monkeypatch.setattr(lab, '_CLASS_ZIPS', {})
    permission((room.admin, room.service.bundle_store))
    assert read(room)['overview']['assignments'][0]['practice_zip']
    return room


def grade(room, sid, *, publish=True, score=3):
    state = room.admin.state
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='result_' + sid, score=score, max_score=4)
    if publish:
        state.publish_bundle_result(sid)


def restore_form(room, sid):
    page = read(room)
    return {'action': 'restore', 'csrf': page['csrf'], 'submission_id': sid,
            'revision': page['overview']['assignments'][0]['web_submission_revision']}


def visible(room, expected):
    for path in (COURSE_PATH, DETAIL):
        data = read(room, path)
        assert 'source' not in json.dumps(data['overview']) and encode(SOURCE) not in str(data)
        assert data['overview']['assignments'][0].get('web_restore_available') is expected


def test_restore_after_new_login_is_exact_read_only_and_uncached(practice, monkeypatch):
    room = practice
    fields = form(room)
    sid = submit(room, fields).body['result']['submission_id']
    grade(room, sid)
    old_form = restore_form(room, sid)
    room.portal._revoke_browser_sessions(room.cookies)
    assert submit(room, old_form).status == 401
    room.cookies = open_session(room.portal, KEY)
    assert submit(room, old_form).status == 403
    with monkeypatch.context() as patch:
        patch.setattr(room.service.bundle_store, 'get', lambda *_: pytest.fail('GET must not read source'))
        visible(room, True)
        new_form = restore_form(room, sid)
    headers = {'Content-Type': 'application/x-www-form-urlencoded', 'Origin': WEB,
               'Cookie': COOKIE + '=' + room.cookies[COOKIE]}
    with running_server(room.portal, public_base_url=WEB) as server:
        status, response_headers, data = request(server, 'POST', SUBMIT,
                                                body=urlencode(new_form).encode(), headers=headers)
    assert status == 200, data
    assert 'no-store' in response_headers['cache-control']
    assert json.loads(data) == {'ok': True, 'result': {
        'schema_version': 1, 'student_key': KEY, 'course_key': COURSE, 'assignment_id': RELEASE,
        'revision': fields['revision'], 'submission_id': sid, 'source': encode(SOURCE),
    }}
    assert submit(room, new_form).body == json.loads(data)
    assert room.notifications == [sid]
    with room.admin.state._connection() as db:
        for table in ('bundle_submission_requests', 'bundle_submission_receipts',
                      'bundle_submission_idempotency_keys'):
            assert db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] == 1
        assert db.execute('SELECT attempts FROM bundle_submission_admission_counters').fetchone()[0] == 1
        for table in ('platform_assignment_grants', 'platform_assignment_acceptances', 'bundle_download_events'):
            assert not db.execute(f'SELECT 1 FROM {table}').fetchone()
        assert not db.execute('SELECT 1 FROM platform_sessions WHERE revoked_at IS NULL').fetchone()


def deny_restore(room, fields, *, status=404, **kwargs):
    response = submit(room, fields, **kwargs)
    assert response.status == status
    if status == 404:
        assert response.body['error']['code'] == 'restore_not_available'
    if status == 503:
        assert response.body['error']['code'] == 'restore_unavailable'
    assert all(value not in str(response.body) for value in (
        'private', str(room.admin.paths.root), encode(SOURCE), 'main.py', 'bsub_'))


def test_restore_after_deadline_extensions_uses_original_receipt_and_current_permission(practice):
    room = practice
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid)
    original = room.admin.state.get_bundle_receipt(sid)
    stale = restore_form(room, sid)
    original_hash = hashlib.sha256(stale['revision'].encode() + SOURCE).hexdigest()
    for date in ('2099-02-01', '2099-03-01'):
        room.admin.extend_deadline(COURSE, RELEASE, date + 'T00:00:00Z', 'makeup')
        visible(room, True)
        current = restore_form(room, sid)
        assert current['revision'] != stale['revision']
        deny_restore(room, stale)
        result = submit(room, current).body['result']
        assert result['revision'] == current['revision']
        assert result['submission_id'] == sid and result['source'] == encode(SOURCE)
        stale = current
    assert room.admin.state.get_bundle_receipt(sid) == original
    with room.admin.state._connection() as db:
        for table in ('bundle_submission_requests', 'bundle_submission_idempotency_keys'):
            assert db.execute(f'SELECT request_hash FROM {table} WHERE submission_id=?', (sid,)).fetchone()[0] == original_hash
    assert room.notifications == [sid]
    grant(room, False)
    grant(room)
    visible(room, None)
    deny_restore(room, restore_form(room, sid))


@pytest.mark.parametrize('deadline', ['2098-12-01T00:00:00.000000Z', None])
def test_restore_rejects_inconsistent_earlier_or_removed_deadline(practice, deadline):
    room = practice
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid)
    # Simulate inconsistent release metadata in this isolated database. The
    # normal release trigger permits only audited, strictly later deadlines.
    with room.admin.state._write() as db:
        db.execute('DROP TRIGGER trg_bundle_deadline_extension')
        db.execute('UPDATE bundle_assignment_releases SET due_at=? WHERE assignment_id=?', (deadline, RELEASE))
    visible(room, None)
    deny_restore(room, restore_form(room, sid))


def test_restore_authority_uses_browser_student_origin_and_exact_fields(practice, monkeypatch):
    room = practice
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid)
    request_fields = restore_form(room, sid)
    monkeypatch.setattr(room.service.bundle_store, 'get', lambda *_: pytest.fail('read submitted file before authorization'))
    for fields in ({'source': encode(SOURCE)}, {'student_key': KEY}, {'submission_id': 'other'},
                   {'submission_id': 1}, {'csrf': 4}, {'revision': 'xyz'}, {'request_id': 'a'*32}):
        deny_restore(room, request_fields | fields, status=400)
    for key in request_fields:
        deny_restore(room, {k: v for k, v in request_fields.items() if k != key}, status=400)
    deny_restore(room, request_fields, origin=API, status=403)
    deny_restore(room, request_fields, cookies={}, status=401)
    deny_restore(room, request_fields | {'csrf': 'invalid'}, status=403)
    deny_restore(room, request_fields | {'revision': 'f'*64})
    deny_restore(room, request_fields, path=SUBMIT.replace(RELEASE, 'other'))
    assert room.portal.portal_request('GET', SUBMIT, request_fields, room.cookies).status == 405
    room.cookies = login(room.portal, key='990002')
    visible(room, None)
    deny_restore(room, request_fields, status=403)
    deny_restore(room, restore_form(room, sid))


def test_restore_replaces_only_after_publication_and_never_returns_an_earlier_best(practice):
    room = practice
    fields = form(room)
    first = submit(room, fields).body['result']['submission_id']
    grade(room, first, score=4)
    visible(room, True)
    answer = b'print(-3)\r\n'.ljust(32768, b'#')
    last = submit(room, fields | {'request_id': 'b' * 32, 'source': encode(answer)}).body['result']['submission_id']
    visible(room, None)
    deny_restore(room, restore_form(room, first))
    deny_restore(room, restore_form(room, last))
    grade(room, last, publish=False, score=0)
    visible(room, None)
    deny_restore(room, restore_form(room, last))
    room.admin.state.publish_bundle_result(last)
    visible(room, True)
    deny_restore(room, restore_form(room, first))
    assert submit(room, restore_form(room, last)).body['result']['source'] == encode(answer)


def test_ide_receipt_supersedes_web_even_with_the_same_archive(practice):
    room = practice
    service = room.service
    credential = service.state.get_student_password_credential(student_key=KEY, course_key=COURSE)
    _, claim = service.create_authenticated_assignment_claim(credential, RELEASE)
    device = service.create_device_authorization({'device_name': 'lab seat 01'})
    code = {'device_code': device['device_code']}
    service.redeem_assignment_claim({'claim_code': claim, **code})
    token = service.exchange_device_authorization(code)['access_token']
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid)
    visible(room, True)
    receipt = service.state.get_bundle_receipt(sid)
    with open(receipt.source_path, 'rb') as stream:
        ide = service.submit_bundle(token, 'b' * 32, RELEASE, stream, receipt.source_size_bytes)
    last = ide['submission']['submission_id']
    visible(room, None)
    deny_restore(room, restore_form(room, sid))
    grade(room, last)
    visible(room, None)
    deny_restore(room, restore_form(room, sid))
    deny_restore(room, restore_form(room, last))


@pytest.mark.parametrize('classroom', ['score_only', 'manual', 'after_deadline'], indirect=True)
def test_no_restore_for_restricted_publication_policies(practice):
    room = practice
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid, publish=room.admin.state.get_bundle_receipt(sid).result_policy != 'after_deadline')
    visible(room, None)
    deny_restore(room, restore_form(room, sid))


def test_submit_only_permission_cannot_leak_source(enabled):
    room = enabled
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid)
    visible(room, None)
    deny_restore(room, restore_form(room, sid))


def test_reissued_web_grant_is_not_authorization_for_old_code(practice):
    room = practice
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid)
    original = restore_form(room, sid)
    grant(room, False)
    visible(room, None)
    deny_restore(room, original)
    grant(room)
    visible(room, None)
    current = restore_form(room, sid)
    assert original['revision'] != current['revision']
    deny_restore(room, original)
    deny_restore(room, current)


@pytest.mark.parametrize('loss', ['logout', 'expired', 'withdrawn', 'course', 'archived', 'deadline', 'extension', 'runner',
                                  'practice', 'practice_reissued', 'web', 'resubmitted'])
def test_restore_checks_for_mid_read_authorization_and_receipt_changes(practice, monkeypatch, loss):
    from test_python_lab_sharing import permission

    room = practice
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid)
    attempt = restore_form(room, sid)
    store = room.service.bundle_store
    read_file = store.get

    def change(digest):
        artifact = read_file(digest)
        monkeypatch.setattr(store, 'get', read_file)
        if loss == 'logout':
            room.portal._revoke_browser_sessions(room.cookies)
        elif loss == 'expired':
            stop = room.portal.clock() + 601
            room.portal.clock = lambda: stop
        elif loss == 'archived':
            room.admin.archive_release(COURSE, RELEASE)
        elif loss == 'deadline':
            room.service._now = lambda: datetime(2099, 1, 1, tzinfo=timezone.utc)
        elif loss == 'extension':
            room.admin.extend_deadline(COURSE, RELEASE, '2099-02-01T00:00:00Z', 'makeup')
        elif loss == 'runner':
            room.admin.runner_image = None
        elif loss.startswith('practice'):
            permission((room.admin, store), False)
            if loss == 'practice_reissued':
                permission((room.admin, store))
        elif loss == 'web':
            grant(room, False)
        elif loss == 'resubmitted':
            with ThreadPoolExecutor(max_workers=1) as pool:
                newer = pool.submit(lambda: submit(room, form(room) | {'request_id': 'b'*32})).result(5)
            assert newer.status == 202
            assert room.notifications[1] != sid
        else:
            with room.admin.state._write() as db:
                db.execute({'withdrawn': 'UPDATE platform_enrollments SET active=0',
                            'course': 'UPDATE admin_courses SET auth_revision=auth_revision+1'}[loss])
        return artifact

    monkeypatch.setattr(store, 'get', change)
    expected = 403 if loss in ('logout', 'expired', 'withdrawn', 'course') else 404
    deny_restore(room, attempt, status=expected)


@pytest.mark.parametrize('damage', ['missing', 'changed', 'replaced', 'hardlink', 'wrong_path',
                                    'request_hash', 'request_binding', 'permission'])
def test_restore_rejects_changed_storage_and_inconsistent_receipt(practice, damage, monkeypatch, tmp_path):
    room = practice
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid)
    attempt = restore_form(room, sid)
    artifact = room.service.bundle_store.get(room.admin.state.get_bundle_receipt(sid).source_digest)
    if damage in ('changed', 'replaced'):
        artifact.path.chmod(0o600)
        artifact.path.write_bytes(b'x' * artifact.compressed_bytes)
        if damage == 'replaced':
            # Simulate a replacement between bundle verification and the final read.
            monkeypatch.setattr(room.service.bundle_store, 'get', lambda *_: artifact)
    elif damage == 'hardlink':
        (tmp_path / 'other.tar.gz').hardlink_to(artifact.path)
    elif damage == 'missing':
        artifact.path.parent.chmod(0o700)
        artifact.path.unlink()
    elif damage == 'wrong_path':
        from dataclasses import replace
        monkeypatch.setattr(room.service.bundle_store, 'get', lambda *_: replace(artifact, path=room.admin.paths.root))
    elif damage == 'permission':
        def failure(*args):
            raise PermissionError('/private/blocked')
        monkeypatch.setattr(room.service.bundle_store, 'get', failure)
    else:
        with room.admin.state._write() as db:
            db.execute('UPDATE bundle_submission_requests SET request_hash=?', ('f' * 64,))
            if damage == 'request_hash':
                db.execute('UPDATE bundle_submission_idempotency_keys SET request_hash=?', ('f' * 64,))
    deny_restore(room, attempt, status=404 if damage.startswith('request') else 503)
    assert room.notifications == [sid]


def test_known_retry_invalid_credential_and_over_quota_do_not_prepare_files(enabled, monkeypatch):
    room = enabled
    fields = form(room)
    room.service.submission_policy = SubmissionPolicy(max_daily_per_student=1)
    saved = submit(room, fields).body['result']
    monkeypatch.setattr(room.service.bundle_store, 'stage_ingest',
                        lambda *a, **kw: pytest.fail('attempt should not stage any files'))
    assert submit(room, fields).body['result'] == saved | {'replayed': True}
    assert submit(room, fields | {'csrf': 'other'}).status == 403
    assert submit(room, fields | {'source': encode(b'pass')}).status == 409
    assert submit(room, fields | {'request_id': 'b' * 32}).status == 429
    assert room.notifications == [saved['submission_id']]


@pytest.mark.parametrize('change,expected', [('logout', 403), ('grant', 409), ('deadline', 409)])
def test_file_preparation_releases_db_writer_but_retains_privacy_guard(enabled, monkeypatch, change, expected):
    import sqlite3
    from autograde.privacy_file_guard import PrivacyFileBusy, privacy_file_guard

    room = enabled
    fields = form(room)
    store = room.service.bundle_store
    database = room.service.state.database
    initial = set((store.root / 'sha256').rglob('bundle.tar.gz'))
    write = store._write_sidecar

    def try_purge():
        with pytest.raises(PrivacyFileBusy), privacy_file_guard(database.parent, exclusive=True):
            pytest.fail('purge cannot overlap a private staging operation')

    def prepare(*args, **kwargs):
        write(*args, **kwargs)
        # A competing writer succeeds while this request syncs private files.
        writer = sqlite3.connect(database, timeout=0)
        try:
            writer.execute('BEGIN IMMEDIATE')
            writer.rollback()
        finally:
            writer.close()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(try_purge).result(timeout=2)
        if change == 'logout':
            room.portal._revoke_browser_sessions(room.cookies)
        elif change == 'grant':
            grant(room, False)
        else:
            monkeypatch.setattr(room.service, '_now', lambda: datetime(2099, 1, 1, tzinfo=timezone.utc))

    monkeypatch.setattr(store, '_write_sidecar', prepare)
    assert submit(room, fields).status == expected
    assert set((store.root / 'sha256').rglob('bundle.tar.gz')) == initial
    assert not list(store.root.glob('.incoming-*'))
    assert_no_receipt(room)


def test_two_concurrent_file_preparations_cannot_exceed_quota(enabled, monkeypatch):
    from threading import Barrier

    room = enabled
    fields = form(room)
    room.service.submission_policy = SubmissionPolicy(max_daily_per_student=1)
    store = room.service.bundle_store
    initial = set((store.root / 'sha256').rglob('bundle.tar.gz'))
    rendezvous = Barrier(2, timeout=5)
    write = store._write_sidecar

    def prepare(*args, **kwargs):
        write(*args, **kwargs)
        rendezvous.wait()

    monkeypatch.setattr(store, '_write_sidecar', prepare)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = (fields, fields | {'request_id': 'b' * 32, 'source': encode(b'pass')})
        outcomes = list(pool.map(lambda attempt: submit(room, attempt), attempts))
    assert sorted(outcome.status for outcome in outcomes) == [202, 429]
    assert len(room.notifications) == 1
    assert len(set((store.root / 'sha256').rglob('bundle.tar.gz')) - initial) == 1
    assert not list(store.root.glob('.incoming-*'))


def test_known_replay_returns_original_receipt_even_if_writer_is_busy(enabled, monkeypatch):
    fields = form(enabled)
    original = submit(enabled, fields).body['result']
    state = enabled.service.state
    monkeypatch.setattr(state, 'busy_timeout_ms', 200)
    with ThreadPoolExecutor(max_workers=1) as pool, state._write():
        replay = pool.submit(submit, enabled, fields).result(timeout=3)
    assert replay.status == 202
    assert replay.body['result'] == original | {'replayed': True}
    assert enabled.notifications == [original['submission_id']]
