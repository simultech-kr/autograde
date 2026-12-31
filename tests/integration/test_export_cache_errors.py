"""Export preparation failures must not masquerade as lost submissions."""
import base64
import errno
import json
import os
from urllib.parse import parse_qs, urlsplit

from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_submission_downloads import InstructorExportCacheError, InstructorSubmissionDownloads
from autograde.privacy_file_guard import privacy_file_guard
from test_course_portal import portal, request
from test_instructor_download_http import BASE, attach_admin, check_file
from test_instructor_portal import Elements
from test_instructor_semester_web import ROOT, _extra, _find, _get, _selections
from test_instructor_submission_review import submit
from test_student_results_download import ROSTER, _file, _published, _student_id


def _unsafe_cache(cache, tmp_path):
    outside = tmp_path / 'private-server-location'
    outside.mkdir()
    cache.mkdir(parents=True, exist_ok=True)
    link = cache / 'instructor-submission-downloads'
    link.symlink_to(outside, target_is_directory=True)
    return link


def _notice(response, code, *private):
    status, headers, raw = response
    assert status == 503 and headers['Content-Type'].startswith('text/html')
    assert headers['Cache-Control'] == 'no-store' and 'Content-Disposition' not in headers
    assert b'role="alert"' in raw and code.encode() in raw
    assert '제출 원본과 점수는 변경되지 않았습니다'.encode() in raw
    assert '원본을 읽을 수 없습니다'.encode() not in raw
    for value in private:
        assert str(value).encode() not in raw
    return raw


def test_source_and_batch_show_recovery_then_download_after_repair(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    ui.operations = object()
    sid, token, original = submit(portal, tmp_path, {'main.py': b'print(42)'})
    review = BASE + '/submissions/' + sid
    hub = BASE + '/assignments/asn_come3105/downloads'
    link = _unsafe_cache(admin.paths.cache, tmp_path)
    paths = {
        review + '/download.zip': review,
        review + '/files/0/download': review + '/files/0#review-source',
        hub + '/submissions-latest.zip': hub,
        hub + '/submissions-all.zip': hub,
    }
    for path, back in paths.items():
        assert request(portal[0], path, token=token)[0] == 401
        assert _get(portal, path.replace('come3105', 'come2201'))[0] == 404
        body = _notice(_get(portal, path), 'export_cache_path', tmp_path, original.digest, token)
        assert b'href="/instructor/operations#classroom-readiness"' in body
        assert f'href="{back}"'.encode() in body
        status, _, page = _get(portal, back.split('#')[0])
        assert status == 200
        links = [a for a in Elements(page.decode()).all('a') if a.get('href') == path]
        assert links and all('download' not in a for a in links)
    assert not list(link.iterdir())
    link.unlink()
    check_file(*_get(portal, review + '/download.zip'))
    check_file(*_get(portal, hub + '/submissions-latest.zip'))


def test_semester_return_preserves_scope_and_offers_csv_without_replaying_snapshot(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    sid, token, original = submit(portal, tmp_path, {'main.py': b'print(42)'})
    _published(admin.state, sid, 8)
    _extra(admin.state)
    ui.students.add_student('come3105', student_key='0007', password='123456')
    student = _student_id(admin.state)
    _unsafe_cache(admin.paths.cache, tmp_path)
    selection = _selections(_get(portal, ROOT + '?policy=best')[2])[1]
    selected = _get(portal, selection + '&q=2026')[2]
    personal = _get(portal, ROSTER + '&policy=best&student=' + student)[2]
    urls = [_find(selected, ROOT + '/submissions.zip', scope=scope) for scope in ('all', 'student', 'page')]
    urls += [_find(selected, ROOT + '/check.html', scope='all'), _file(personal, student, 'submissions.zip')]
    for url in urls:
        fields = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert fields['policy'] == 'best'
        snapshot = fields.pop('snapshot')
        fields.pop('scope')
        body = _notice(_get(portal, url), 'export_cache_path', tmp_path, original.digest, token, snapshot)
        assert b'CSV' in body and b'/instructor/operations#' not in body
        back = _find(body, ROOT, **fields)
        assert 'snapshot=' not in back and _get(portal, back)[0] == 200
        csv = url.replace('submissions.zip', 'grades.csv').replace('check.html', 'grades.csv')
        status, headers, data = _get(portal, csv)
        assert status == 200 and headers['Content-Type'].startswith('text/csv') and b'20260001' in data


def test_legacy_api_exposes_only_safe_cache_error_and_still_distinguishes_missing_source(portal, tmp_path):
    sid, token, original = submit(portal, tmp_path)
    link = _unsafe_cache(portal[4].root.parent / 'cache', tmp_path)
    path = BASE + '/submissions/' + sid + '/download.zip'
    assert _get(portal, path.replace('come3105', 'come2201'))[0] == 404
    status, headers, raw = _get(portal, path)
    assert status == 503 and 'Content-Disposition' not in headers
    error = json.loads(raw)['error']
    assert error['code'] == 'export_cache_path' and error['message']
    for value in (str(tmp_path), token, original.digest):
        assert value.encode() not in raw
    assert not list(link.iterdir())
    original.path.chmod(0o600)
    original.path.write_bytes(b'broken')
    status, _, raw = _get(portal, path)
    assert status == 503 and json.loads(raw)['error']['code'] == 'submission_source_unavailable'


def test_json_and_html_reuse_the_same_safe_message_for_every_cache_error(portal, tmp_path, monkeypatch):
    sid, token, original = submit(portal, tmp_path)
    path = BASE + '/submissions/' + sid + '/download.zip'

    def fail(*args, **kwargs):
        raise InstructorExportCacheError(code) from OSError('unsafe-device-diagnostic')

    monkeypatch.setattr(InstructorSubmissionDownloads, 'download', fail)
    messages = {}
    for code in InstructorExportCacheError.messages:
        status, headers, raw = _get(portal, path)
        assert status == 503 and 'Content-Disposition' not in headers
        error = json.loads(raw)['error']
        assert error['code'] == code and b'unsafe-device-diagnostic' not in raw
        messages[code] = error['message']
    attach_admin(portal, tmp_path)
    for code, message in messages.items():
        body = _notice(_get(portal, path), code, tmp_path, token, original.digest, 'unsafe-device-diagnostic')
        assert message.encode() in body


def test_cache_failure_rechecks_grant_and_hides_admin_actions(portal, tmp_path, monkeypatch):
    ui, _ = attach_admin(portal, tmp_path)
    ui.operations = object()
    sid, _, _ = submit(portal, tmp_path)
    path = BASE + '/submissions/' + sid + '/download.zip'
    identities = InstructorIdentityStore(tmp_path / 'teachers.sqlite3')
    identities.initialize()
    password = 'synthetic-test-teacher-password'
    identities.create('teacher', 'Teacher', 'instructor', password)
    identities.set_grant('teacher', 'come3105', allowed=True)
    ui.identities = identities
    auth = 'Basic ' + base64.b64encode(('teacher:' + password).encode()).decode()
    monkeypatch.setattr(InstructorSubmissionDownloads, 'MAX_CACHE_FILES', 0)
    body = _notice(_get(portal, path, auth), 'export_cache_busy', tmp_path, password)
    assert all(not a.get('href', '').startswith('/instructor/operations')
               for a in Elements(body.decode()).all('a'))
    original = InstructorSubmissionDownloads.download

    def revoked(*args, **kwargs):
        identities.set_grant('teacher', 'come3105', allowed=False)
        return original(*args, **kwargs)

    monkeypatch.setattr(InstructorSubmissionDownloads, 'download', revoked)
    status, _, body = _get(portal, path, auth)
    assert status == 404 and b'export_cache_busy' not in body


def test_privacy_lease_denied_prevents_downloads_and_valid_contention_is_a_conflict(portal, tmp_path, monkeypatch):
    sid, token, original = submit(portal, tmp_path)
    single = BASE + '/submissions/' + sid + '/download.zip'
    root = portal[2]['come3105'].state.database.parent
    with privacy_file_guard(root, exclusive=True):
        assert _get(portal, single)[0] == 409
    _, admin = attach_admin(portal, tmp_path)
    _published(admin.state, sid, 8)
    student = _student_id(admin.state)
    home = _get(portal, ROOT)[2]
    semester = _find(home, ROOT + '/submissions.zip', scope='all')
    personal = _file(_get(portal, ROSTER)[2], student, 'submissions.zip')
    real_open = os.open

    def denied(path, *args, **kwargs):
        if path == root / '.privacy-files.lock':
            raise PermissionError(errno.EACCES, 'private-lock-access-failure', str(path))
        return real_open(path, *args, **kwargs)

    paths = (single, BASE + '/assignments/asn_come3105/downloads/submissions-all.zip',
             semester, semester.replace('submissions.zip', 'grades.csv'), personal)
    with monkeypatch.context() as patch:
        patch.setattr(os, 'open', denied)
        for path in paths:
            body = _notice(_get(portal, path), 'export_cache_permissions', tmp_path, original.digest, token,
                           'private-lock-access-failure', 'snapshot=')
            assert '점수 CSV는 결과 화면에서'.encode() not in body
            if path == personal:
                assert _find(body, ROOT, view='students', policy='latest')
    with privacy_file_guard(root, exclusive=True):
        for path in paths:
            assert _get(portal, path)[0] == 409
    check_file(*_get(portal, semester))
