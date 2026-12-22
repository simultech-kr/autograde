"""Course-scoped student results navigation in HTML, live updates and the Next.js API."""
import base64
import json

from autograde.instructor_identity import InstructorIdentityStore
from autograde.student_registration import StudentRegistration
from test_course_portal import portal, request, cookie
from test_instructor_download_http import BASE, attach_admin
from test_instructor_portal import Elements
from test_instructor_submission_review import AUTH, submit


COURSE = 'come3105'
RESULTS = '/instructor/api/v1/courses/come3105/results'
ROSTER = BASE + '/students'
SUMMARY = BASE + '/semester-results?view=students'


def _entry(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    ui.next_ui_policy = lambda: frozenset({COURSE})
    ui.dashboard_service = lambda key: portal[2][key]
    return ui, admin


def _links(html):
    return [a['href'] for a in Elements(html).all('a') if a.get('href', '').startswith(SUMMARY)]


def _live_links(web, auth):
    status, headers, body = request(web, BASE + '/submissions?legacy=1', authorization=auth)
    assert status == 200
    status, _, refresh = request(web, BASE + '/submissions/live', authorization=auth, cookie=cookie(headers))
    assert status == 200
    return _links(body.decode()), _links(json.loads(refresh)['html'])


def test_entry_uses_student_id_across_roster_html_live_and_json(portal, tmp_path):
    web = portal[0]
    ui, admin = _entry(portal, tmp_path)
    ui.students.add_student(COURSE, student_key='old/key', password='123456')
    active = ui.students.get_student(COURSE, 'old/key')
    student = active['student_id']
    assert student != active['enrollment_id']
    ui.students.add_student(COURSE, student_key='inactive', active=False)
    inactive = ui.students.get_student(COURSE, 'inactive')
    ui.students.add_student('come2201', student_key='20265555', password='234567')
    outside = ui.students.get_student('come2201', '20265555')
    # Permission to join the course does not establish an enrollment.
    StudentRegistration(admin.state).upload_eligibility(COURSE, b'student_key\n20265555\n')
    target = SUMMARY + f'&student={student}'
    for path in (ROSTER, ROSTER + '/entry/' + str(active['enrollment_id'])):
        status, _, html = request(web, path, authorization=AUTH)
        assert status == 200 and target in _links(html.decode())
        assert all('old/key' not in url and 'old%2Fkey' not in url for url in _links(html.decode()))
    links = _links(request(web, ROSTER, authorization=AUTH)[2].decode())
    assert SUMMARY in links
    filtered = _links(request(web, ROSTER + '?q=old', authorization=AUTH)[2].decode())
    assert SUMMARY + '&q=old' in filtered and SUMMARY + f'&q=old&student={student}' in filtered
    for excluded in (inactive, outside):
        assert SUMMARY + '&student=' + str(excluded['student_id']) not in links
    for links in _live_links(web, AUTH):
        assert target in links
    status, _, page = request(web, RESULTS, authorization=AUTH)
    assert status == 200
    rows = json.loads(page)['rows']
    assert {r['student_key'] for r in rows} == {'20260001', 'old/key'}
    assert next(r['semester_student_id'] for r in rows if r['student_key'] == 'old/key') == student
    assert 'semester_student_id' not in portal[2][COURSE].instructor_dashboard(AUTH)['rows'][0]
    status, _, body = request(web, target, authorization=AUTH)
    assert status == 200 and b'old/key' in body and b'20260001' not in body
    assert request(web, SUMMARY + '&student=' + str(outside['student_id']), authorization=AUTH)[0] == 404


def test_inactive_student_with_past_submissions_still_has_a_link(portal, tmp_path):
    ui, _ = _entry(portal, tmp_path)
    submit(portal, tmp_path, {'main.cpp': b'// submitted\n'})
    ui.students.set_active(COURSE, '20260001', False, reason='finished')
    student = ui.students.get_student(COURSE, '20260001')
    _, _, body = request(portal[0], ROSTER, authorization=AUTH)
    assert SUMMARY + '&student=' + str(student['student_id']) in _links(body.decode())


def test_only_authorized_teachers_receive_student_navigation_ids(portal, tmp_path):
    web = portal[0]
    ui, admin = _entry(portal, tmp_path)
    ids = InstructorIdentityStore(tmp_path / 'accounts.sqlite3')
    ids.initialize()
    ui.identities = ids
    portal[2][COURSE]._instructor_authorizer = ids.authorize_course
    password = 'synthetic-instructor-password'
    detail = ROSTER + '/entry/' + str(ui.students.get_student(COURSE, '20260001')['enrollment_id'])
    for role in ('instructor', 'assistant', 'evaluator'):
        ids.create(role, role, role, password)
        ids.set_grant(role, COURSE, allowed=True)
        auth = 'Basic ' + base64.b64encode((role + ':' + password).encode()).decode()
        allowed = role == 'instructor'
        status, _, page = request(web, RESULTS, authorization=auth)
        assert status == 200 and ('semester_student_id' in json.loads(page)['rows'][0]) == allowed
        for path in (ROSTER, detail):
            status, _, roster = request(web, path, authorization=auth)
            assert status == 200 and bool(_links(roster.decode())) == allowed
        assert all(bool(links) == allowed for links in _live_links(web, auth))
        if not allowed:
            assert request(web, SUMMARY + '&student=1', authorization=auth)[0] == 403
        ids.set_grant(role, COURSE, allowed=False)
        assert request(web, RESULTS, authorization=auth)[0] == 404
    ui.identities = None
    portal[2][COURSE]._instructor_authorizer = None
    ui.assignments = None
    assert 'semester_student_id' not in json.loads(request(web, RESULTS, authorization=AUTH)[2])['rows'][0]
    ui.assignments = admin
    with admin.state._write() as db:
        db.execute("UPDATE admin_courses SET status='archived' WHERE course_key=?", (COURSE,))
    assert 'semester_student_id' not in json.loads(request(web, RESULTS, authorization=AUTH)[2])['rows'][0]
    assert not _links(request(web, ROSTER, authorization=AUTH)[2].decode())
