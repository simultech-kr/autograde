"""Real instructor HTTP navigation, snapshot downloads, and permission fences."""
import base64
import csv
import io
import json
from urllib.parse import parse_qs, urlsplit

from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_submission_downloads import InstructorSubmissionDownloads
from test_course_portal import portal, request
from test_instructor_download_http import attach_admin, BASE, read_zip
from test_instructor_portal import Elements
from test_instructor_submission_review import submit, AUTH

ROOT = BASE + '/semester-results'


def _get(portal, url, auth=AUTH):
    return request(portal[0], url, authorization=auth)


def _find(body, path, **params):
    for anchor in Elements(body.decode()).all('a'):
        url = anchor.get('href', '')
        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        if parsed.path == path and all(query.get(key) == [value] for key, value in params.items()):
            return url
    raise AssertionError(f'missing link {path}, {params}')


def _csv(raw):
    return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))


def test_links_download_same_selected_results_and_actual_receipt(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    sid, token, _ = submit(portal, tmp_path, {'main.cpp': b'// original\n'})
    ui.students.add_student('come3105', student_key='0007', password='123456', name='<경계>')
    assert ROOT.encode() in _get(portal, BASE)[2]
    status, _, page = _get(portal, ROOT)
    assert status == 200 and '&lt;경계&gt;'.encode() in page
    csv_url = _find(page, ROOT + '/grades.csv', scope='all')
    zip_url = _find(page, ROOT + '/submissions.zip', scope='all')
    assert _get(portal, csv_url, None)[0] == 401
    assert request(portal[0], zip_url, token=token)[0] == 401
    status, headers, raw = _get(portal, csv_url)
    assert status == 200 and headers['Content-Type'] == 'text/csv; charset=utf-8'
    assert headers['Cache-Control'] == 'no-store' and headers['Content-Disposition'].startswith('attachment;')
    rows = _csv(raw)
    assert {row['학번'] for row in rows} == {'0007', '20260001'}
    assert sid in raw.decode()
    status, headers, zipped = _get(portal, zip_url)
    assert status == 200 and headers['Content-Type'] == 'application/zip'
    files = read_zip(zipped)
    assert files['grades.csv'] == raw
    assert b'// original\n' in files.values()
    report = json.loads(files['manifest.json'])
    student = next(s for s in report['students'] if s['student_key'] == '20260001')
    assert student['cells'][0]['submission_id'] == sid
    status, _, selected = _get(portal, ROOT + '?policy=best&q=0007')
    assert status == 200
    filenames = []
    for scope, expected in [('all', 2), ('page', 1), ('student', 1)]:
        url = _find(selected, ROOT + '/submissions.zip', scope=scope)
        status, headers, result = _get(portal, url)
        filenames.append(headers['Content-Disposition'])
        members = read_zip(result)
        assert status == 200 and len(_csv(members['grades.csv'])) == expected
        assert not any(path.endswith('main.cpp') for path in members)
    assert len(set(filenames)) == 3 and 'student-0007' in filenames[-1]
    single = _find(selected, ROOT + '/submissions.zip', scope='student')
    assert _get(portal, single.replace('scope=student', 'scope=all'))[0] == 400
    assert _get(portal, csv_url.replace('policy=latest', 'policy=best'))[0] == 409
    ui.students.add_student('come3105', student_key='0008', password='654321')
    for old_link in [csv_url, zip_url, single]:
        status, headers, message = _get(portal, old_link)
        assert status == 409 and '최신 정산 결과 열기'.encode() in message
        assert 'Content-Disposition' not in headers


def test_oversized_zip_recovers_through_same_review_and_specific_receipt(portal, tmp_path, monkeypatch):
    attach_admin(portal, tmp_path)
    sid, _, _ = submit(portal, tmp_path)
    _, _, page = _get(portal, ROOT)
    url = _find(page, ROOT + '/submissions.zip', scope='student')
    monkeypatch.setattr(InstructorSubmissionDownloads, 'MAX_BATCH_SUBMISSIONS', 0)
    status, headers, error = _get(portal, url)
    assert status == 413 and 'Content-Disposition' not in headers
    fields = parse_qs(urlsplit(url).query)
    detail_url = _find(error, ROOT, snapshot=fields['snapshot'][0], student=fields['student'][0])
    status, _, detail = _get(portal, detail_url)
    assert status == 200
    exact = _find(detail, BASE + f'/submissions/{sid}/download.zip')
    assert _get(portal, exact)[0] == 200


def test_scope_roles_archive_and_mid_download_revocation(portal, tmp_path, monkeypatch):
    ui, admin = attach_admin(portal, tmp_path)
    identities = InstructorIdentityStore(tmp_path / 'semester-teachers.sqlite3')
    identities.initialize()
    ui.identities = identities
    password = 'synthetic-semester-password'
    def account(name, role):
        identities.create(name, name, role, password)
        identities.set_grant(name, 'come3105', allowed=True)
        return 'Basic ' + base64.b64encode((name + ':' + password).encode()).decode()
    teacher, assistant = account('teacher', 'instructor'), account('helper', 'assistant')
    assert _get(portal, ROOT.replace('come3105', 'come2201'), teacher)[0] == 404
    assert ROOT.encode() not in _get(portal, BASE, assistant)[2]
    assert _get(portal, ROOT, assistant)[0] == 403
    status, _, page = _get(portal, ROOT, teacher)
    assert status == 200
    csv_url = _find(page, ROOT + '/grades.csv', scope='all')
    zip_url = _find(page, ROOT + '/submissions.zip', scope='all')
    original = InstructorSubmissionDownloads.semester
    def revoked(*args):
        result = original(*args)
        identities.set_grant('teacher', 'come3105', allowed=False)
        return result
    monkeypatch.setattr(InstructorSubmissionDownloads, 'semester', revoked)
    assert _get(portal, zip_url, teacher)[0] == 404
    identities.set_grant('teacher', 'come3105', allowed=True)
    from autograde import instructor_semester_web as web
    encode = web.semester_csv
    def archived(report):
        result = encode(report)
        with admin.state._write() as db:
            db.execute("UPDATE admin_courses SET status='archived' WHERE course_key='come3105'")
        return result
    monkeypatch.setattr(web, 'semester_csv', archived)
    status, headers, _ = _get(portal, csv_url, teacher)
    assert status == 409 and 'Content-Disposition' not in headers
    assert _get(portal, ROOT, teacher)[0] == 409
    assert ROOT.encode() not in _get(portal, BASE, teacher)[2]


def test_second_page_batch_has_exact_members_and_large_csv_uses_attachment_limit(portal, tmp_path, monkeypatch):
    _, admin = attach_admin(portal, tmp_path)
    for index in range(21):
        key = f'00{index:02d}'
        person = admin.state.upsert_local_student(student_key=key, auth_subject='local:' + key)
        admin.state.upsert_enrollment(student_id=person.id, course_key='come3105')
    status, _, page = _get(portal, ROOT + '?page=2')
    assert status == 200
    batch = _find(page, ROOT + '/grades.csv', scope='page', page='2')
    status, _, data = _get(portal, batch)
    assert status == 200 and [row['학번'] for row in _csv(data)] == ['0020', '20260001']
    csv_url = _find(page, ROOT + '/grades.csv', scope='all')
    from autograde import instructor_semester_web as web
    data = b'1,2\r\n' * 250000
    monkeypatch.setattr(web, 'semester_csv', lambda report: data)
    status, headers, raw = _get(portal, csv_url)
    assert status == 200 and headers['Content-Type'] == 'text/csv; charset=utf-8' and raw == data
    monkeypatch.setattr(web, '_CSV_LIMIT', len(data) - 1)
    status, headers, raw = _get(portal, csv_url)
    assert status == 413 and 'Content-Disposition' not in headers
