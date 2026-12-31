"""A student's chosen release must match the one an instructor reviews."""
import base64
import json
import sqlite3

from autograde.assignment_admin import initialize_assignment_admin
from autograde.assignment_choice import add_choice_contexts, display_numbers
from autograde.instructor_assignment_catalog import InstructorAssignmentCatalog
from autograde.instructor_results_query import CourseResultsQuery
from autograde.platform_bundle_worker import BundleSubmissionProcessor
from autograde.platform_grader import PilotLocalGrader
from autograde.platform_state import utc_iso
from autograde.student_portal_data import claim_choices, upcoming_claims
from autograde.workspace import WorkspaceBuilder
from test_course_portal import connect, portal, request
from test_legacy_student_portal_api import COURSE, COURSE_PATH, KEY, login, own
from test_student_browser_sessions import CookieBrowser


def test_numbering_is_course_scoped_and_preserved_through_compaction_and_backup(tmp_path):
    with sqlite3.connect(":memory:") as db, sqlite3.connect(tmp_path / "restored.sqlite") as restored:
        db.executescript("""
            CREATE TABLE bundle_assignment_releases (assignment_id TEXT PRIMARY KEY,course_key TEXT);
            CREATE TABLE instructor_assignment_drafts (draft_id TEXT PRIMARY KEY,course_key TEXT);
            CREATE TABLE platform_assignments (assignment_id TEXT PRIMARY KEY,course_key TEXT);
            INSERT INTO bundle_assignment_releases VALUES ('private', 'other'), ('z', 'math'),
                ('x', 'other'), ('a', 'math');
            INSERT INTO instructor_assignment_drafts VALUES ('d', 'math');
            INSERT INTO platform_assignments VALUES ('git-a', 'math');
        """)

        def check(conn):
            assert display_numbers(conn, 'math', ['a', 'x', 'z']) == {'z': 1, 'a': 2}
            assert display_numbers(conn, 'math', ['d'], 'draft') == {'d': 1}
            rows = [dict(assignment_id='git-a', delivery_mode='git', title='Test', due_at=None),
                    dict(assignment_id='a', title='TEST', due_at=None)]
            add_choice_contexts(rows, conn, 'math')
            assert [item['title_context'] for item in rows] == ['Git 01 · 마감일 미설정', '과제 02 · 마감일 미설정']

        check(db)
        db.executescript("DELETE FROM bundle_assignment_releases WHERE course_key='other'; VACUUM;")
        check(db)
        db.backup(restored)
        check(restored)


def test_search_paging_and_hidden_peers_do_not_renumber_releases(portal):
    web, _, services, _, _ = portal
    state = services[COURSE].state
    initialize_assignment_admin(state)
    seed = state.get_bundle_assignment('asn_' + COURSE)
    template = {name: getattr(seed, name) for name in (
        'course_key', 'starter_path', 'starter_digest', 'starter_size_bytes',
        'assessment_path', 'assessment_digest', 'runner_image', 'rubric_version', 'max_score')}
    for index in range(22):
        key = f'qa_{100 - index}'
        state.register_bundle_assignment_release(**template, assignment_id=key, assignment_key=key,
            release_id='v1', title='정렬 프로그래밍', result_policy='manual', ready=True)
    teacher = InstructorAssignmentCatalog(state)
    pages = [teacher.list(COURSE, search='정렬', visibility='open', page=page) for page in (1, 2)]
    labels = {r['assignment_id']: r['title_context'] for p in pages for r in p['items']}
    assert len(labels) == 22 and labels['qa_79'] == '과제 23 · 마감일 미설정'
    student = CookieBrowser(web)
    login(student)

    def choices():
        return {a['assignment_id']: a.get('title_context') for a in own(student)['overview']['assignments']
                if a['title'] == '정렬 프로그래밍'}

    assert choices() == labels
    credential = state.get_student_password_credential(course_key=COURSE, student_key='20260001')
    now = utc_iso()
    all_choices = claim_choices(state, credential, now)
    total, upcoming = upcoming_claims(state, credential, now)
    assert total == len(all_choices) == 23
    assert upcoming == all_choices[:5]
    assert all(item.get('title_context') == labels.get(item['assignment_id']) for item in upcoming)
    for index in range(80, 101):
        state.set_bundle_assignment_availability(f'qa_{index}', course_key=COURSE, active=False)
    assert choices() == {'qa_79': None}
    assert teacher.get_release(COURSE, 'qa_79')['title_context'] == labels['qa_79']
    state.set_bundle_assignment_availability('qa_100', course_key=COURSE, active=True)
    assert choices() == {key: labels[key] for key in ('qa_79', 'qa_100')}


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
    assert public['monday']['title_context'] == '과제 02 · 마감 2035-04-02 13:50 KST'
    assert public[chosen]['title_context'] == '과제 03 · 마감 2035-04-03 13:50 KST'
    assert public['tuesday_extra']['title_context'] == '과제 04 · 마감 2035-04-03 13:50 KST'
    auth_header = 'Basic ' + base64.b64encode(('instructor:' + 'instructor' * 4).encode()).decode()
    page = services[COURSE].instructor_dashboard_page(auth_header)
    assert '과제 03 · 반복자 실습 · 마감 2035-04-03 13:50 KST</a>' in page.body
    assert '(section_b_tuesday · v1)' not in page.body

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
