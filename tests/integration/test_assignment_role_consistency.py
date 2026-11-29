"""A student's chosen release must match the one an instructor reviews."""
import json

from autograde.assignment_admin import initialize_assignment_admin
from autograde.instructor_assignment_catalog import InstructorAssignmentCatalog
from autograde.instructor_results_query import CourseResultsQuery
from autograde.platform_bundle_worker import BundleSubmissionProcessor
from autograde.platform_grader import PilotLocalGrader
from autograde.workspace import WorkspaceBuilder
from test_course_portal import connect, portal, request
from test_legacy_student_portal_api import COURSE, COURSE_PATH, KEY, login, own
from test_student_browser_sessions import CookieBrowser


def test_same_title_from_selection_to_published_grade(portal, tmp_path):
    web, ide, services, _, blobs = portal
    state = services[COURSE].state
    initialize_assignment_admin(state)
    seed = state.get_bundle_assignment('asn_' + COURSE)
    template = {name: getattr(seed, name) for name in (
        'course_key', 'starter_path', 'starter_digest', 'starter_size_bytes',
        'assessment_path', 'assessment_digest', 'runner_image', 'rubric_version', 'max_score')}
    chosen = 'section_b_tuesday'
    for key, due_at in [('monday', '2035-04-02T04:50:00Z'), (chosen, '2035-04-03T04:50:01Z'),
                        ('tuesday_extra', '2035-04-03T04:50:59Z')]:
        state.register_bundle_assignment_release(**template, assignment_id=key, assignment_key=key,
            release_id='v1', title='반복자 실습', result_policy='manual', due_at=due_at, ready=True)

    student = CookieBrowser(web)
    login(student)
    course = own(student)
    public = {a['assignment_id']: a for a in course['overview']['assignments']}
    teacher = InstructorAssignmentCatalog(state)
    for key in ('monday', chosen, 'tuesday_extra'):
        assert teacher.get_release(COURSE, key)['title_context'] == public[key]['title_context']
    assert public['monday']['title_context'] == '마감 2035-04-02 13:50 KST'
    assert public[chosen]['title_context'] == '마감 2035-04-03 13:50 KST · 과제 구분 ' + chosen

    status, _, data = student.request(COURSE_PATH + '/claims', data={'assignment_id': chosen, 'csrf': course['csrf']})
    assert status == 200
    claim = json.loads(data)['result']['claim']
    assert claim['assignment_id'] == chosen
    _, auth = connect(ide, claim['code'])
    token = auth['access_token']
    assert request(ide, f'/v1/assignments/{chosen}/starter', token=token)[0] == 200
    work = tmp_path / 'student-work'
    work.mkdir()
    (work / 'answer.txt').write_text('my solution')
    archive = blobs.create_from_directory(work, kind='submission')
    status, _, raw = request(ide, f'/v1/assignments/{chosen}/submissions', method='POST', token=token, raw=archive.path.read_bytes())
    assert status == 202
    sid = json.loads(raw)['submission']['submission_id']
    grader = PilotLocalGrader()
    try:
        processor = BundleSubmissionProcessor(state=state, course_key=COURSE,
            workspace_builder=WorkspaceBuilder(tmp_path / 'grading'), grader=grader)
        processor.process(sid)
    finally:
        grader.close()

    query = CourseResultsQuery(state)

    def teacher_result():
        return query.read(COURSE, {'assignment_id': chosen, 'student': KEY})['rows'][0]

    reviewed = teacher_result()
    pending = own(student)['overview']['latest'][0]
    assert reviewed['submission_id'] == pending['submission_id'] == sid
    assert reviewed['state'] == pending['state'] == 'graded'
    assert reviewed['score'] == 10 and pending['score'] is None
    state.publish_bundle_result(sid)
    published = own(student)['overview']['latest'][0]
    assert teacher_result()['score'] == published['score'] == 10
    assert published['state'] == 'published' and published['assignment_id'] == chosen
    assert query.read(COURSE, {'assignment_id': 'tuesday_extra', 'student': KEY})['rows'][0]['submission_id'] is None
