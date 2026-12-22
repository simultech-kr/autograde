"""Instructor downloads across assignments, through the actual HTTP and file handlers."""
import base64
import io
import json

from autograde.instructor_identity import InstructorIdentityStore
from autograde.semester_results import semester_report
from test_course_portal import portal, request
from test_instructor_download_http import BASE, attach_admin, read_zip
from test_instructor_semester_web import ROOT, _csv, _extra, _find, _get
from test_instructor_submission_review import submit


ROSTER = ROOT + '?view=students'


def _published(state, sid, score):
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='grade-' + sid, score=score, max_score=10)
    state.publish_bundle_result(sid)


def _student_id(state, key='20260001'):
    return str(next(s['student_id'] for s in semester_report(state, 'come3105')['students']
                    if s['student_key'] == key))


def _file(page, student, kind='grades.csv'):
    return _find(page, ROOT + '/' + kind, view='students', scope='student', student=student)


def test_portal_to_one_student_includes_every_assignment_and_no_classmates(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    sid, token, _ = submit(portal, tmp_path, {'main.cpp': b'// first answer'})
    _published(admin.state, sid, 0)
    _extra(admin.state)
    ui.students.add_student('come3105', student_key='0007', password='123456', name='<other>')
    student = _student_id(admin.state)
    other = _student_id(admin.state, '0007')
    for path in ('/instructor', BASE, ROOT):
        status, _, body = _get(portal, path)
        assert status == 200 and _find(body, ROOT, view='students')
    status, headers, page = _get(portal, ROSTER)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert '학생별 과제 결과'.encode() in page and b'&lt;other&gt;' in page
    assert b'scope=all' not in page
    detail = _find(page, ROOT, view='students', student=student)
    status, _, one = _get(portal, detail)
    assert status == 200 and b'&lt;other&gt;' not in one
    assert '보충 과제 2'.encode() in one and '미제출'.encode() in one
    url = _file(page, student)
    status, headers, raw = _get(portal, url)
    assert status == 200 and 'student-20260001' in headers['Content-Disposition']
    assert headers['Cache-Control'] == 'no-store' and headers['Content-Type'].startswith('text/csv')
    rows = _csv(raw)
    assert len(rows) == 2 and {r['학번'] for r in rows} == {'20260001'}
    assert [float(r['점수']) for r in rows if r['점수']] == [0]
    assert any(r['상태'] == '미제출' and r['과제명'] == '보충 과제 2' for r in rows)
    assert _csv(_get(portal, _file(one, student))[2]) == rows
    archive = read_zip(_get(portal, _file(one, student, 'submissions.zip'))[2])
    assert b'// first answer' in archive.values()
    assert [s['student_key'] for s in json.loads(archive['manifest.json'])['students']] == ['20260001']
    assert [r['학번'] for r in _csv(archive['grades.csv'])] == ['20260001']
    empty = _csv(_get(portal, _file(page, other))[2])
    assert len(empty) == 2 and all(r['학번'] == '0007' and not r['점수'] for r in empty)
    assert request(portal[0], url, token=token)[0] == 401
    assert _get(portal, url.replace('scope=student', 'scope=all'))[0] == 400
    assert _get(portal, url.replace('view=students&', ''))[0] == 409
    assert _get(portal, url.replace('student=' + student + '&', 'student=' + other + '&'))[0] == 409
    assert _get(portal, url.replace('grades.csv', 'check.html'))[0] == 400
    assert _get(portal, ROSTER + '&student=999999')[0] == 404
    for suffix in ('&student=0', '&student=invalid', '&scope=all', '&selection=bad', '&list_page=2'):
        assert _get(portal, ROSTER + suffix)[0] == 400


def test_individual_snapshot_policy_and_source_follow_resubmissions(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    first, token, _ = submit(portal, tmp_path, {'main.cpp': b'old solution'})
    _published(admin.state, first, 9)
    student = _student_id(admin.state)
    path = ROSTER + '&student=' + student
    page = _get(portal, path)[2]
    old = [_file(page, student, kind) for kind in ('grades.csv', 'submissions.zip')]
    ui.students.add_student('come3105', student_key='other', password='123456')
    assert all(_get(portal, url)[0] == 200 for url in old)
    new = tmp_path / 'new'
    new.mkdir()
    (new / 'main.cpp').write_bytes(b'new solution')
    blob = portal[4].create_from_directory(new, kind='submission')
    result = portal[2]['come3105'].submit_bundle(token, 'student-history-new', 'asn_come3105',
        io.BytesIO(blob.path.read_bytes()), blob.compressed_bytes)
    sid = result['submission']['submission_id']
    for url in old:
        status, headers, error = _get(portal, url)
        assert status == 409 and 'Content-Disposition' not in headers
        assert _find(error, ROOT, view='students', student=student)
    pending = _get(portal, path)[2]
    assert _csv(_get(portal, _file(pending, student))[2])[0]['점수'] == ''
    _published(admin.state, sid, 4)
    for policy, score, version, source in [('latest', 4, '2', b'new solution'), ('best', 9, '1', b'old solution')]:
        page = _get(portal, path + '&policy=' + policy)[2]
        row, = _csv(_get(portal, _file(page, student))[2])
        assert (float(row['점수']), row['반영 회차'], row['제출 횟수'], float(row['최신 점수'])) == (score, version, '2', 4)
        files = read_zip(_get(portal, _file(page, student, 'submissions.zip'))[2])
        assert [v for k, v in files.items() if k.endswith('main.cpp')] == [source]


def test_filtered_list_and_detail_have_independent_pages_and_complete_downloads(portal, tmp_path, monkeypatch):
    from autograde import instructor_semester_web as web
    monkeypatch.setattr(web, 'PAGE_SIZE', 1)
    ui, admin = attach_admin(portal, tmp_path)
    ui.students.add_student('come3105', student_key='20260002', password='123456')
    _extra(admin.state)
    page = _get(portal, ROSTER + '&q=2026&page=2&policy=best')[2]
    student = _student_id(admin.state, '20260002')
    link = _find(page, ROOT, student=student, list_page='2', q='2026', policy='best')
    one = _get(portal, link)[2]
    two = _get(portal, _find(one, ROOT, student=student, page='2', list_page='2', q='2026'))[2]
    assert _find(two, ROOT, view='students', q='2026', policy='best', page='2')
    assert len(_csv(_get(portal, _file(two, student))[2])) == 2
    assert b'submissions.zip' not in two
    assert '조건에 맞는 학생이 없습니다'.encode() in _get(portal, ROSTER + '&q=no_such_student')[2]


def test_student_downloads_reauthorize_and_do_not_cross_roles_or_courses(portal, tmp_path, monkeypatch):
    from autograde import instructor_semester_web as web
    ui, admin = attach_admin(portal, tmp_path)
    identities = InstructorIdentityStore(tmp_path / 'access.sqlite3')
    identities.initialize()
    ui.identities = identities
    def account(name, role):
        password = 'student-results-password'
        identities.create(name, name, role, password)
        identities.set_grant(name, 'come3105', allowed=True)
        return 'Basic ' + base64.b64encode((name + ':' + password).encode()).decode()
    teacher = account('teacher', 'instructor')
    helper = account('helper', 'assistant')
    assert ROSTER.encode() not in _get(portal, '/instructor', helper)[2]
    assert _get(portal, ROSTER, helper)[0] == 403
    page = _get(portal, ROSTER, teacher)[2]
    url = _file(page, _student_id(admin.state))
    assert _get(portal, url, helper)[0] == 403
    assert _get(portal, url.replace('come3105', 'come2201'), teacher)[0] == 404
    encode = web.student_results_csv
    def revoke(report):
        data = encode(report)
        identities.set_grant('teacher', 'come3105', allowed=False)
        return data
    monkeypatch.setattr(web, 'student_results_csv', revoke)
    status, headers, _ = _get(portal, url, teacher)
    assert status == 404 and 'Content-Disposition' not in headers
    identities.set_grant('teacher', 'come3105', allowed=True)
    with admin.state._write() as db:
        db.execute("UPDATE admin_courses SET status='archived' WHERE course_key='come3105'")
    assert _get(portal, url, teacher)[0] == 409
    assert ROSTER.encode() not in _get(portal, '/instructor', teacher)[2]
