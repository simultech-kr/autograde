"""Single-section overviews must never materialize another section's results."""
from contextlib import contextmanager

import pytest

from autograde.course_admin import CourseAdminService
from autograde.instructor_identity import InstructorPrincipal, ScopedCourses
from autograde.platform_state import PlatformStateStore
from test_bundle_platform_state import BundleFixture, COURSE, NOW


@pytest.fixture
def courses(tmp_path):
    state = PlatformStateStore(tmp_path / 'portal.db')
    with state._write() as db:
        db.executemany(
            'INSERT INTO admin_courses (course_key, code, status, created_at, updated_at) VALUES (?,?,?,?,?)',
            [(key, key, status, NOW.isoformat(), NOW.isoformat())
             for key, status in [(COURSE, 'active'), ('dept-2', 'active'), ('next-year', 'preparation')]])
    demo = BundleFixture(state)
    demo.assignment(opens_at=None)
    demo.submit()
    # The same learner has no submission in the other active section.
    state.upsert_enrollment(student_id=demo.student.id, course_key='dept-2')
    return CourseAdminService(state)


def scoped(courses, role, keys):
    return ScopedCourses(courses, InstructorPrincipal('id', 'user', 'User', role, 1, frozenset(keys)))


@pytest.mark.parametrize('role', ['instructor', 'assistant', 'evaluator'])
def test_scoped_overview_and_picker_intersect_grants_before_sql(courses, role):
    all_rows = {c['course_key']: c for c in courses.management_overview()}
    assert all_rows[COURSE]['submitted'] == 1 and all_rows['dept-2']['submitted'] == 0
    view = scoped(courses, role, ['dept-2', 'next-year'])
    assert view.management_overview() == [all_rows['dept-2'], all_rows['next-year']]
    assert view.management_overview(course_keys={COURSE, 'dept-2'}) == [all_rows['dept-2']]
    assert view.list_courses(active_only=True) == [courses.get_course('dept-2')]
    assert view.list_courses(course_keys={COURSE}) == []
    assert view.management_overview(course_keys={'dept-2', "a' OR 1=1 --"}) == [all_rows['dept-2']]


def test_admin_overview_supports_single_filter_without_changing_unfiltered_results(courses):
    view = scoped(courses, 'admin', [])
    assert view.management_overview() == courses.management_overview()
    assert view.list_courses() == courses.list_courses()
    only = view.management_overview(course_keys={COURSE})
    assert only == [c for c in courses.management_overview() if c['course_key'] == COURSE]
    assert view.management_overview(course_keys={"z' OR 1=1 --"}) == []


@pytest.mark.parametrize('method', ['list_courses', 'management_overview'])
def test_empty_grants_cannot_fall_back_to_global_read(courses, monkeypatch, method):
    monkeypatch.setattr(courses.state, '_connection', lambda: pytest.fail('unnecessary query for empty scope'))
    assert getattr(courses, method)(course_keys=[]) == []
    assert getattr(scoped(courses, 'instructor', []), method)() == []
    assert getattr(scoped(courses, 'assistant', [COURSE]), method)(course_keys={'dept-2'}) == []


def test_many_grants_use_bounded_parameter_count(courses):
    assigned = [COURSE] + [f'other-{i}' for i in range(2000)]
    row, = scoped(courses, 'instructor', assigned).management_overview()
    assert row['course_key'] == COURSE and row['submitted'] == 1


@pytest.mark.parametrize('grants', [['dept-2'], ['dept-2', 'next-year']])
def test_queries_are_scoped_before_ranking_and_use_one_read_only_snapshot(courses, monkeypatch, grants):
    trace = []
    original = courses.state._connection

    @contextmanager
    def traced():
        with original() as db:
            db.execute('PRAGMA query_only=ON')
            db.set_trace_callback(trace.append)
            yield db

    monkeypatch.setattr(courses.state, '_connection', traced)
    view = scoped(courses, 'instructor', grants)
    assert len(view.management_overview()) == len(grants)
    assert trace.count('BEGIN') == 1
    queries = [q for q in trace if q.lstrip().upper().startswith(('SELECT', 'WITH'))]
    assert len(queries) == 4
    assert all(all(key in q for key in grants) for q in queries)
    assert all(COURSE not in q for q in queries)
    # Filtering after ranking still scans every student's submissions. Confirm
    # that SQLite can seek to the requested enrollment(s) and then receipts.
    with original() as db:
        plan = [row[-1] for row in db.execute('EXPLAIN QUERY PLAN ' + queries[-1])]
    assert any('SEARCH e ' in step and 'course_key=?' in step for step in plan)
    assert any('SEARCH r ' in step and 'student_id=?' in step for step in plan)
    if len(grants) == 1:
        assert any('SEARCH r ' in step and 'assignment_id=?' in step for step in plan)
    trace.clear()
    assert len(view.list_courses()) == len(grants)
    select, = [q for q in trace if q.startswith('SELECT')]
    assert all(key in select for key in grants)


def test_same_student_other_section_retries_do_not_expand_the_read(courses, monkeypatch):
    state = courses.state
    state.register_bundle_assignment_release(
        assignment_id='other', course_key='dept-2', assignment_key='lab2', release_id='v1', title='Other lab',
        starter_path='/immutable/code', starter_digest='a' * 64, starter_size_bytes=2,
        assessment_path='/immutable/test', assessment_digest='b' * 64, runner_image='pilot-local:v1',
        rubric_version='v1', max_score=10, result_policy='immediate', ready=True)
    view = scoped(courses, 'instructor', ['dept-2'])
    original = state._connection
    steps = 0

    def count():
        nonlocal steps
        steps += 1
        return 0

    @contextmanager
    def measured():
        with original() as db:
            db.set_progress_handler(count, 1)
            yield db

    monkeypatch.setattr(state, '_connection', measured)
    before, = view.management_overview()
    assert before['expected'] == before['not_submitted'] == 1
    baseline = steps
    with state._write() as db:
        db.execute("""
            WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n WHERE i<1000)
            INSERT INTO bundle_submission_requests (
                submission_id,student_id,session_id,assignment_id,endpoint,idempotency_key,
                request_hash,source_digest,source_size_bytes,state,received_at,updated_at)
            SELECT 'retry-'||n.i,student_id,session_id,assignment_id,endpoint,'key-'||n.i,
                   request_hash,source_digest,source_size_bytes,state,received_at,updated_at
            FROM bundle_submission_requests CROSS JOIN n WHERE submission_id='bundle_sub_01'
        """)
    steps = 0
    assert view.management_overview() == [before]
    # Compare instruction counts, not wall time or index names. Allow plan overhead
    # while ruling out traversing all 1,000 submissions from the other course.
    assert 0 < steps < baseline * 2
