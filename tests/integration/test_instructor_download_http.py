"""Real HTTP exports: teacher ACLs, original bytes, history, and file headers."""
import base64
import hashlib
import io
import json
import zipfile

import pytest

from autograde.assignment_admin import AssignmentAdminService, initialize_assignment_admin
from autograde.course_admin import CourseAdminService, EnrollmentAdminService, initialize_course_admin
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_web import InstructorWeb
from autograde.settings import AppPaths
from test_course_portal import portal, request, WEB, SECRET
from test_instructor_submission_review import submit, AUTH

BASE = '/courses/come3105/instructor'


def attach_admin(portal, tmp_path):
    state = portal[2]['come3105'].state
    initialize_course_admin(state)
    initialize_assignment_admin(state)
    paths = AppPaths.from_value(tmp_path / 'admin-data').ensure()
    courses = CourseAdminService(state)
    admin = AssignmentAdminService(state, paths, course_status=courses.get_course)
    ui = InstructorWeb(courses, EnrollmentAdminService(state, SECRET), admin,
        authorize=portal[2]['come3105']._authorize_instructor, secret=SECRET, web_url=WEB,
        bundle_store=portal[4],
        submission_review=lambda key, auth, sid, index, **kw: portal[2][key].instructor_submission_page(auth, sid, index, **kw))
    portal[3].instructor = ui
    return ui, admin


def zipped(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return output.getvalue()


def read_zip(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return {name: archive.read(name) for name in archive.namelist() if not name.endswith('/')}


def check_file(status, headers, raw, mime='application/zip'):
    assert status == 200, raw[:1000]
    assert headers['Content-Type'] == mime
    assert headers['Content-Disposition'].startswith('attachment;')
    assert headers['Cache-Control'] == 'no-store'
    assert headers['X-Content-Type-Options'] == 'nosniff'
    assert headers['X-Autograde-SHA256'] == hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize('with_admin', [False, True])
def test_received_zip_and_raw_file_auth_scope_and_headers(portal, tmp_path, with_admin):
    if with_admin:
        attach_admin(portal, tmp_path)
    sid, student_token, original = submit(portal, tmp_path, {'main.cpp': b'// received source\n', '자료.bin': b'\x00\xff\x01'})
    root = BASE + '/submissions/' + sid
    for endpoint in (root + '/download.zip', root + '/files/0/download'):
        assert request(portal[0], endpoint)[0] == 401
        assert request(portal[0], endpoint, token=student_token)[0] == 401
        assert request(portal[0], endpoint.replace('come3105', 'come2201'), authorization=AUTH)[0] == 404
    status, headers, raw = request(portal[0], root + '/download.zip', authorization=AUTH)
    check_file(status, headers, raw)
    assert read_zip(raw) == {'main.cpp': b'// received source\n', '자료.bin': b'\x00\xff\x01'}
    index = next(i for i, entry in enumerate(original.metadata.files) if entry.path == '자료.bin')
    status, headers, raw = request(portal[0], root + f'/files/{index}/download', authorization=AUTH)
    check_file(status, headers, raw, 'application/octet-stream')
    assert raw == b'\x00\xff\x01' and "filename*=UTF-8''" in headers['Content-Disposition']
    assert request(portal[0], root + '/files/999/download', authorization=AUTH)[0] == 404
    assert request(portal[0], root + '/files/../../download', authorization=AUTH)[0] == 404
    status, _, page = request(portal[0], root, authorization=AUTH)
    assert status == 200 and (root + '/download.zip').encode() in page
    (tmp_path / 'teacher-source-downloads.html').write_bytes(page)


def test_registered_originals_and_download_hub_are_distinct_from_templates(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    draft = admin.create_draft('come3105', mode='direct', language='cpp', title='실습 <원본>',
        tests=[{'title':'출력', 'input':'secret-input', 'output':'right', 'weight':10}], negative_score=0)
    originals = {role: zipped({'main.cpp': ('// '+role+' saved original\n').encode()}) for role in ('starter','solution','negative')}
    for role, content in originals.items():
        draft = admin.upload_zip('come3105', draft['draft_id'], draft['revision'], role, content)
    root = BASE + '/drafts/' + draft['draft_id']
    status, _, page = request(portal[0], root + '/downloads', authorization=AUTH)
    assert status == 200 and '실습 &lt;원본&gt;'.encode() in page
    assert b'delivery.zip' not in page
    assert request(portal[0], root + '/downloads/delivery.zip', authorization=AUTH)[0] == 404
    assert b'secret-input' not in page and str(admin.paths.root).encode() not in page
    for role, expected in originals.items():
        path = root + '/downloads/' + role + '.zip'
        assert request(portal[0], path)[0] == 401
        assert request(portal[0], path.replace('come3105','come2201'), authorization=AUTH)[0] == 404
        status, headers, raw = request(portal[0], path, authorization=AUTH)
        check_file(status, headers, raw)
        assert raw == expected
    status, headers, raw = request(portal[0], root + '/downloads/grading.zip', authorization=AUTH)
    check_file(status, headers, raw)
    grading = read_zip(raw)
    assert b'secret-input' in grading['tests.json']
    copy = admin.create_draft('come3105', mode='direct', language='cpp')
    restored = admin.import_grading_template('come3105', copy['draft_id'], copy['revision'], raw)
    assert restored['tests'][0]['input'] == 'secret-input'
    status, _, raw = request(portal[0], root + '/downloads/all.zip', authorization=AUTH)
    assert status == 200 and read_zip(raw)['starter.zip'] == originals['starter']
    status, _, catalog = request(portal[0], BASE + '/assignments', authorization=AUTH)
    assert status == 200 and (root + '/downloads').encode() in catalog
    status, _, detail = request(portal[0], root, authorization=AUTH)
    assert status == 200 and (root + '/downloads').encode() in detail
    (tmp_path / 'teacher-registered-downloads.html').write_bytes(page)


def test_delivery_uses_student_bundle_not_teacher_upload_and_reports_later_notice(portal, tmp_path):
    _, admin = attach_admin(portal, tmp_path)
    course, identity = 'come3105', 'released_demo'
    draft = admin.create_draft(course, mode='direct', language='cpp', title='배포본 확인',
        description='처음 설명', tests=[dict(title='검증', input='private case', output='answer', weight=10)],
        negative_score=0)
    draft_id = draft['draft_id']
    originals = {'starter': zipped({'main.cpp': b'// student', 'README.md': b'old upload notes'}),
                 'solution': zipped({'main.cpp': b'// private solution'}),
                 'negative': zipped({'main.cpp': b'// private negative'})}
    for role, data in originals.items():
        draft = admin.upload_zip(course, draft_id, draft['revision'], role, data)
    files = {'main.cpp': b'// student', 'README.md': '처음 설명\n'.encode()}
    directory = tmp_path / 'published'
    directory.mkdir()
    for name, data in files.items():
        (directory / name).write_bytes(data)
    bundle = portal[4].create_from_directory(directory, kind='starter')
    admin.state.register_bundle_assignment_release(assignment_id=identity, course_key=course,
        assignment_key=identity, release_id='v1', title='배포본 확인', starter_path=str(bundle.path),
        starter_digest=bundle.digest, starter_size_bytes=bundle.compressed_bytes, ready=True,
        assessment_path='/unused', assessment_digest='a' * 64, runner_image='pilot-local:v1',
        rubric_version='v1', max_score=10, result_policy='immediate')
    with admin.state._write() as connection:
        connection.execute('UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?',
                           (identity, draft_id))
    root = BASE + '/assignments/' + identity
    delivery = root + '/downloads/delivery.zip'
    def read(url):
        return request(portal[0], url, authorization=AUTH)
    def counts():
        row, = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=identity)
        return row.download_count, row.acceptance_count, row.submission_count
    assert counts() == (0, 0, 0)
    assert request(portal[0], delivery)[0] == 401
    assert read(delivery.replace('come3105', 'come2201'))[0] == 404
    assert read(BASE + '/drafts/' + draft_id + '/downloads/delivery.zip')[0] == 404
    status, _, page = read(root + '/downloads')
    assert status == 200 and delivery.encode() in page and b'private case' not in page
    assert '학생 배포본 ZIP 받기'.encode() in page and b'/document' not in page
    status, headers, first = read(delivery)
    check_file(status, headers, first)
    assert read_zip(first) == files and 'delivery.zip' in headers['Content-Disposition']
    assert read(root + '/downloads/starter.zip')[2] == originals['starter']
    admin.update_assignment_document(course, identity, 0, '수정된 설명', '오탈자')
    status, _, page = read(root + '/downloads')
    assert status == 200 and '수정 1회'.encode() in page and (root + '/document').encode() in page
    assert read(delivery)[2] == first
    archive = read_zip(read(root + '/downloads/all.zip')[2])
    assert 'delivery.zip' not in archive and archive['starter.zip'] == originals['starter']
    assert json.loads(archive['document.json'])['description'] == '수정된 설명'
    # Damaged private originals do not prevent access to the independent student tree.
    with admin.state._write() as connection:
        connection.execute('UPDATE instructor_assignment_uploads SET archive=? WHERE draft_id=?',
                           (b'corrupt', draft_id))
    assert delivery.encode() in read(root + '/downloads')[2] and read(delivery)[2] == first
    assert counts() == (0, 0, 0)
    # Even a cached copy must not be served when the student artifact is lost.
    bundle.path.chmod(0o600)
    bundle.path.write_bytes(b'corrupted source')
    status, headers, error = read(delivery)
    assert status == 503 and 'application/zip' not in headers['Content-Type']
    assert str(bundle.path).encode() not in error and b'corrupted source' not in error
    assert b'delivery.zip' not in read(root + '/downloads')[2]


def test_delivery_does_not_offer_hidden_release_or_student_token(portal, tmp_path):
    _, admin = attach_admin(portal, tmp_path)
    _, token, _ = submit(portal, tmp_path)
    root = BASE + '/assignments/asn_come3105/downloads'
    assert request(portal[0], root + '/delivery.zip', token=token)[0] == 401
    admin.archive_release('come3105', 'asn_come3105')
    assert b'delivery.zip' not in request(portal[0], root, authorization=AUTH)[2]
    assert request(portal[0], root + '/delivery.zip', authorization=AUTH)[0] == 404
    assert request(portal[0], root + '/starter.zip', authorization=AUTH)[0] == 200


def test_latest_and_all_receipts_preserve_history_and_fail_without_partial_zip(portal, tmp_path, monkeypatch):
    ui, admin = attach_admin(portal, tmp_path)
    first, token, original = submit(portal, tmp_path, {'main.cpp': b'// first\n'})
    source = tmp_path / 'resubmission'
    source.mkdir()
    (source / 'main.cpp').write_bytes(b'// second\n')
    bundle = portal[4].create_from_directory(source, kind='submission')
    service = portal[2]['come3105']
    second = service.submit_bundle(token, 'teacher-download-second', 'asn_come3105',
        io.BytesIO(bundle.path.read_bytes()), bundle.compressed_bytes)['submission']['submission_id']
    root = BASE + '/assignments/asn_come3105/downloads'
    status, _, page = request(portal[0], root, authorization=AUTH)
    assert status == 200 and b'submissions-latest.zip' in page and b'submissions-all.zip' in page
    (tmp_path / 'teacher-assignment-downloads.html').write_bytes(page)
    for mode, expected in [('latest',[second]), ('all',[first,second])]:
        status, headers, raw = request(portal[0], root + f'/submissions-{mode}.zip', authorization=AUTH)
        check_file(status, headers, raw)
        files = read_zip(raw)
        manifest = json.loads(files.pop('manifest.json'))
        assert sorted(row['submission_id'] for row in manifest['submissions']) == sorted(expected)
        assert all(name.endswith('main.cpp') for name in files)
    status, _, raw = request(portal[0], BASE + f'/submissions/{first}/download.zip', authorization=AUTH)
    assert status == 200 and read_zip(raw)['main.cpp'] == b'// first\n'
    # A cached ZIP must not hide later source corruption or produce a partial batch.
    bundle.path.chmod(0o600)
    bundle.path.write_bytes(b'broken')
    status, headers, raw = request(portal[0], root + '/submissions-all.zip', authorization=AUTH)
    assert status == 503 and '원본'.encode() in raw and 'application/zip' not in headers['Content-Type']
    assert str(bundle.path).encode() not in raw
    assert original.path.read_bytes() != b'broken'


@pytest.mark.parametrize('delivery', [False, True])
def test_teacher_grants_are_required_and_rechecked_before_attachment(portal, tmp_path, monkeypatch, delivery):
    ui, admin = attach_admin(portal, tmp_path)
    sid, _, _ = submit(portal, tmp_path)
    identities = InstructorIdentityStore(tmp_path / 'teachers.sqlite3')
    identities.initialize()
    password = 'synthetic-test-teacher-password'
    identities.create('teacher', 'Teacher', 'instructor', password)
    identities.set_grant('teacher','come3105',allowed=True)
    ui.identities = identities
    auth = 'Basic ' + base64.b64encode(('teacher:'+password).encode()).decode()
    if delivery:
        from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads as Downloads
        path = BASE + '/assignments/asn_come3105/downloads/delivery.zip'
    else:
        from autograde.instructor_submission_downloads import InstructorSubmissionDownloads as Downloads
        path = BASE + '/submissions/' + sid + '/download.zip'
    assert request(portal[0], path, authorization=auth)[0] == 200
    assert request(portal[0], path.replace('come3105','come2201'), authorization=auth)[0] == 404
    original = Downloads.download
    def revoked(*args, **kwargs):
        result = original(*args, **kwargs)
        identities.set_grant('teacher','come3105',allowed=False)
        return result
    monkeypatch.setattr(Downloads, 'download', revoked)
    assert request(portal[0], path, authorization=auth)[0] == 404
    assert request(portal[0], BASE + '/assignments/asn_come3105/downloads', authorization=auth)[0] == 404


def test_legacy_download_rechecks_revoked_personal_grant(portal, tmp_path, monkeypatch):
    sid, _, _ = submit(portal, tmp_path)
    identities = InstructorIdentityStore(tmp_path / 'legacy-teachers.sqlite3')
    identities.initialize()
    password = 'synthetic-legacy-teacher-password'
    identities.create('teacher', 'Teacher', 'instructor', password)
    identities.set_grant('teacher', 'come3105', allowed=True)
    portal[2]['come3105']._instructor_authorizer = identities.authorize_course
    auth = 'Basic ' + base64.b64encode(('teacher:'+password).encode()).decode()
    from autograde.instructor_submission_downloads import InstructorSubmissionDownloads
    original = InstructorSubmissionDownloads.download
    def revoked(*args, **kwargs):
        result = original(*args, **kwargs)
        identities.set_grant('teacher', 'come3105', allowed=False)
        return result
    monkeypatch.setattr(InstructorSubmissionDownloads, 'download', revoked)
    assert request(portal[0], BASE + f'/submissions/{sid}/download.zip', authorization=auth)[0] == 403


def test_export_limit_is_actionable_http_response(portal, tmp_path, monkeypatch):
    attach_admin(portal, tmp_path)
    sid, _, _ = submit(portal, tmp_path)
    from autograde.instructor_submission_downloads import InstructorSubmissionDownloads
    monkeypatch.setattr(InstructorSubmissionDownloads, 'MAX_DOWNLOAD_BYTES', 1)
    for endpoint in (BASE + f'/submissions/{sid}/download.zip',
                     BASE + '/assignments/asn_come3105/downloads/submissions-all.zip'):
        status, headers, body = request(portal[0], endpoint, authorization=AUTH)
        assert status == 413 and '한도를 초과'.encode() in body
        assert 'application/zip' not in headers['Content-Type']
