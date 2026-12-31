"""Exercise the authenticated web and IDE listeners against the same real receipts."""
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import re
from zipfile import ZipFile

import pytest

from autograde import student_source
from autograde.platform_service import SubmissionPolicy
from test_course_portal import WEB, claim, connect, cookie, csrf, portal, register_member, request
from test_student_course_api import course, member
from test_student_portal_home import portal_login, submit
from test_student_registration import member_login

COURSE = 'come3105'
ASSIGNMENT = 'asn_' + COURSE
HISTORY = f'/v1/assignments/{ASSIGNMENT}/history'
API = f'/student/api/course/{COURSE}/submissions/'


def _example(portal, tmp_path):
    web, api, services, _, _ = portal
    token = connect(api, claim(web, COURSE))[1]['access_token']
    sid = submit(portal, tmp_path, number=1, token=token, score=8, published=True)
    auth = member(portal)
    result = course(web, auth)[2]['result']
    proof = dict(csrf=result['csrf'], assignment_id=ASSIGNMENT,
                 code_version=result['overview']['history'][0]['code_version'])
    return auth, token, sid, proof, services[COURSE].state


def _get(web, auth, sid, proof, *, origin=WEB, path=None):
    status, headers, raw = request(web, path or API + sid + '/source', method='POST',
                                   data=proof, cookie=auth, origin=origin)
    assert 'no-store' in headers['Cache-Control']
    if status != 200:
        assert 'Content-Disposition' not in headers
        assert not raw.startswith(b'PK') and b'PRIVATE' not in raw
    return status, headers, raw


def _contents(result, sid, proof):
    status, headers, raw = result
    assert status == 200, raw[:100]
    assert headers['Content-Type'] == 'application/zip'
    assert headers['Content-Disposition'] == f'attachment; filename="submission-v1-{sid}.zip"'
    assert headers['X-Autograde-Submission'] == sid
    assert headers['X-Autograde-Source'] == proof['code_version']
    assert headers['X-Autograde-SHA256'] == 'sha256:' + sha256(raw).hexdigest()
    with ZipFile(BytesIO(raw)) as archive:
        assert archive.namelist() == ['answer.txt']
        assert archive.read('answer.txt') == b'answer number 1'


def test_closed_old_version_available_with_web_login_and_no_active_ide(portal, tmp_path, monkeypatch):
    web, api, services, _, _ = portal
    auth, token, sid, proof, _ = _example(portal, tmp_path)
    latest = submit(portal, tmp_path, number=2, token=token)
    assert request(api, '/v1/sessions/current', method='DELETE', token=token)[0] == 204
    # Advance the service clock beyond the release deadline. Do not edit
    # immutable release metadata or change the browser grant's own clock.
    after_due = datetime.now(timezone.utc) + timedelta(days=2)
    monkeypatch.setattr(services[COURSE], '_aware_now', lambda: after_due)
    _contents(_get(web, auth, sid, proof), sid, proof)
    assert course(web, auth)[2]['result']['overview']['latest'][0]['submission_id'] == latest
    assert request(api, f'/v1/submissions/{sid}/source', token=token)[0] == 401
    classic, (_, _, html) = portal_login(web, 'results')
    path = f'/courses/{COURSE}/submissions/{sid}/source'
    assert path.encode() in html and '공용 PC'.encode() in html
    assert f'/courses/{COURSE}/submissions/{latest}/source'.encode() in html
    assert f'/courses/{COURSE}/results/{latest}'.encode() not in html
    form = dict(proof, csrf=csrf(html))
    _contents(_get(web, classic, sid, form, path=path), sid, proof)
    assert request(web, path, cookie=classic)[0] == 405
    assert _get(web, classic, sid, form, path=path, origin='https://another.invalid')[0] == 403
    assert _get(web, classic, sid, dict(form, csrf='changed'), path=path)[0] == 403


def test_strict_post_scope_and_no_arbitrary_owner_path_or_version(portal, tmp_path):
    web, api, _, _, store = portal
    auth, token, sid, proof, state = _example(portal, tmp_path)
    path = API + sid + '/source'
    assert request(web, path, cookie=auth)[0] == 405
    assert request(api, path, token=token)[0] == 404
    assert _get(web, None, sid, proof)[0] == 401
    assert _get(web, auth, sid, proof, origin=None)[0] == 403
    assert _get(web, auth, sid, dict(proof, csrf='wrong'))[0] == 403
    for patch in (dict(student_key='20260001'), dict(path=str(store.root)), dict(code_version='wrong')):
        assert _get(web, auth, sid, dict(proof, **patch))[0] == 400
    assert _get(web, auth, sid, dict(proof, code_version='sha256:' + '1' * 64))[0] == 409
    assert _get(web, auth, sid, dict(proof, assignment_id='asn_come2201'))[0] == 404
    register_member(state, '20260002', [COURSE])
    other = cookie(member_login(web, key='20260002', password='student-pass-2026')[1])
    other_proof = dict(proof, csrf=course(web, other)[2]['result']['csrf'])
    assert _get(web, other, sid, other_proof)[0] == 404
    assert _get(web, other, 'bsub_unknown', other_proof)[0] == 404
    assert request(api, f'/v1/submissions/{sid}/source?student_key=other', token=token)[0] == 400


@pytest.mark.parametrize('revoke', ['enrollment', 'release'])
def test_revoke_during_archive_read_returns_no_bytes(portal, tmp_path, monkeypatch, revoke):
    web, api, _, _, store = portal
    auth, token, sid, proof, state = _example(portal, tmp_path)
    original = store.get

    def read_then_revoke(digest):
        result = original(digest)
        with state._write() as db:
            if revoke == 'release':
                db.execute('UPDATE bundle_assignment_releases SET ready=0 WHERE assignment_id=?', (ASSIGNMENT,))
            else:
                db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=?', (COURSE,))
        return result

    monkeypatch.setattr(store, 'get', read_then_revoke)
    assert _get(web, auth, sid, proof)[0] in (403, 404)
    for endpoint in (HISTORY, f'/v1/submissions/{sid}/source'):
        assert request(api, endpoint, token=token)[0] in (401, 403, 404)


def test_ide_revocation_during_bundle_read_and_zip_capacity(portal, tmp_path, monkeypatch):
    web, api, _, _, store = portal
    auth, token, sid, proof, _ = _example(portal, tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(student_source, 'ZIP_LIMIT', 8)
        assert _get(web, auth, sid, proof)[0] == 413
    with monkeypatch.context() as patch:
        patch.setattr(store, 'get', lambda digest: (_ for _ in ()).throw(OSError('PRIVATE')))
        assert _get(web, auth, sid, proof)[0] == 503
    _contents(_get(web, auth, sid, proof), sid, proof)
    original = store.get

    def logout(digest):
        artifact = original(digest)
        assert request(api, '/v1/sessions/current', method='DELETE', token=token)[0] == 204
        return artifact

    monkeypatch.setattr(store, 'get', logout)
    status, headers, raw = request(api, f'/v1/submissions/{sid}/source', token=token)
    assert status in (401, 403) and 'Content-Disposition' not in headers and not raw.startswith(b'\x1f\x8b')


def test_ide_checks_the_actual_response_file_before_sending_headers(portal, tmp_path, monkeypatch):
    _, api, services, _, _ = portal
    _, token, sid, _, _ = _example(portal, tmp_path)
    wrong = tmp_path / 'other-archive'
    wrong.write_bytes(b'PRIVATE')
    service = services[COURSE]
    original = service.get_bundle_source

    def swapped(*args, **kwargs):
        return replace(original(*args, **kwargs), path=wrong)

    monkeypatch.setattr(service, 'get_bundle_source', swapped)
    status, headers, raw = request(api, f'/v1/submissions/{sid}/source', token=token)
    assert status == 503 and json.loads(raw)['error']['code'] == 'bundle_delivery_unavailable'
    assert 'Content-Disposition' not in headers and b'PRIVATE' not in raw


def test_ide_can_recover_first_of_101_and_refuses_renumbering(portal, tmp_path):
    web, api, services, _, store = portal
    token = connect(api, claim(web, COURSE))[1]['access_token']
    service = services[COURSE]
    service.submission_policy = SubmissionPolicy(max_outstanding_per_student=110, max_daily_per_student=110)
    folder = tmp_path / 'older'
    folder.mkdir()
    (folder / 'old.txt').write_text('first original')
    original = store.create_from_directory(folder, kind='submission').path.read_bytes()
    (folder / 'old.txt').write_text('later')
    later = store.create_from_directory(folder, kind='submission').path.read_bytes()

    def add(index):
        body = original if index == 0 else later
        return service.submit_bundle(token, f'archive-version-{index}', ASSIGNMENT,
                                     BytesIO(body), len(body))['submission']['submission_id']

    ids = [add(i) for i in range(101)]
    initial = json.loads(request(api, HISTORY, token=token)[2])
    assert initial['total'] == 101 and initial['page'] == 1 and initial['has_more']
    assert [row['submission_id'] for row in initial['submissions']] == ids[:0:-1]
    version = initial['version']
    assert re.fullmatch('[a-f0-9]{64}', version)
    path = HISTORY + '?page=2&version=' + version
    status, headers, raw = request(api, path, token=token)
    assert status == 200 and 'no-store' in headers['Cache-Control']
    final = json.loads(raw)
    assert final['page'] == 2 and final['total'] == 101 and final['version'] == version
    assert not final['has_more'] and [row['submission_id'] for row in final['submissions']] == ids[:1]
    assert request(api, f'/v1/submissions/{ids[0]}/source', token=token)[2] == original
    for query in ('page=0', 'page=2', 'page=1&page=2', 'page=1&student_key=20260001',
                  'page=01', 'version=' + version, 'page=3&version=' + version):
        assert request(api, HISTORY + '?' + query, token=token)[0] == 400
    add(101)
    status, _, raw = request(api, path, token=token)
    assert status == 409 and json.loads(raw)['error']['code'] == 'history_changed'
    assert b'submissions' not in raw
