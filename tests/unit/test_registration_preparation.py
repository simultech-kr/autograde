"""Preparation rosters use real database state without granting course access."""
import pytest

from autograde.course_admin import CourseAdminService
from autograde.google_membership import GoogleMembership
from autograde.platform_state import PlatformNotFound, PlatformStateStore
from autograde.student_registration import RegistrationError, StudentRegistration


STUDENT = '00123456'
ROSTER = f'student_key\n{STUDENT}\n'.encode()
TEACHER = 'faculty'


@pytest.fixture
def preparing(tmp_path):
    state = PlatformStateStore(tmp_path / 'new-course.sqlite')
    courses = CourseAdminService(state)
    course = courses.create_course(code='py101', name='Python', year=2026, semester='2')['course_key']
    return courses, StudentRegistration(state), course


def test_staged_roster_is_retained_but_cannot_grant_access_before_opening(preparing):
    courses, members, course = preparing
    first = '학번,이름\n00123456,학생A\n00900001,학생B\n00123456,학생A\n'.encode('utf-8-sig')
    preview = members.preview_eligibility(course, first, 'add', actor=TEACHER)
    assert preview['added'] == 2 and preview['duplicates'] == 1
    assert not members.eligibility(course)
    assert members.apply_eligibility(course, preview['change_id'], actor=TEACHER) == {
        'added': 2, 'removed': 0, 'matched': 0}
    replacement = members.preview_eligibility(course, ROSTER, 'replace', actor=TEACHER)
    assert members.apply_eligibility(course, replacement['change_id'], actor=TEACHER) == {
        'added': 0, 'removed': 1, 'matched': 0}
    members = StudentRegistration(PlatformStateStore(members.state.database))
    assert members.eligibility(course) == [STUDENT]
    row, = members.roster_overview(course)
    assert row['roster_listed'] == 1 and row['account_active'] is None and not row['name']
    assert row['enrollment_id'] is None and not row['has_password']
    account = members.register(STUDENT, 'synthetic registration password')
    assert course not in {item['course_key'] for item in members.summary(account)}
    with pytest.raises(PlatformNotFound):
        members.request_course(account, course)
    with pytest.raises(PlatformNotFound):
        members.request_courses(account, [course])
    for purpose in ('activate', 'reset'):
        with pytest.raises(PlatformNotFound):
            members.issue_token(course, STUDENT, purpose, actor=TEACHER, reason='student ID checked')
    courses.set_status(course, 'active')
    assert not members.requests(course)
    assert members.roster_overview(course)[0]['enrollment_id'] is None
    assert members.request_course(account, course)['status'] == 'pending'
    assert members.roster_overview(course)[0]['enrollment_id'] is None
    code = members.issue_token(course, STUDENT, 'activate', actor=TEACHER, reason='student ID checked')
    active = members.activate_token(account, code['token'])
    assert {row['course_key'] for row in members.summary(active) if row['enrolled']} == {course}
    row, = members.roster_overview(course)
    assert row['request_status'] == 'matched' and row['has_password']


@pytest.mark.parametrize('change', ['open', 'rename', 'google', 'archive'])
def test_preparation_review_does_not_survive_changes_to_the_course(preparing, change):
    courses, members, course = preparing
    preview = members.preview_eligibility(course, ROSTER, 'add', actor=TEACHER)
    if change == 'open':
        courses.set_status(course, 'active')
    elif change == 'rename':
        courses.update_course(course, section='02')
    elif change == 'google':
        google = GoogleMembership(members.state)
        google.sync_classroom(course, 'test-course', 'Synthetic classroom', [], actor=TEACHER)
        with pytest.raises(RegistrationError, match='Google'):
            members.preview_eligibility(course, ROSTER, 'add', actor=TEACHER)
    else:
        courses.set_status(course, 'archived')
        with pytest.raises(PlatformNotFound):
            members.preview_eligibility(course, ROSTER, 'add', actor=TEACHER)
        with pytest.raises(PlatformNotFound):
            members.upload_eligibility(course, ROSTER)
    with pytest.raises(RegistrationError) as error:
        members.apply_eligibility(course, preview['change_id'], actor=TEACHER)
    assert error.value.status == 409
    assert members.eligibility(course) == []


def test_stale_pending_request_cannot_match_on_another_courses_activation(preparing):
    courses, members, course = preparing
    other = courses.create_course(code='py102', name='Python II', year=2026, semester='2')['course_key']
    courses.set_status(other, 'active')
    members.upload_eligibility(other, ROSTER)
    account = members.register(STUDENT, 'synthetic registration password', course=other)
    # The public API rejects such a request. Exercise legacy/restored pending data too.
    with members.state._write() as db:
        db.execute("INSERT INTO student_course_registrations VALUES('stale',?,?,'pending','now','now',NULL)",
                   (STUDENT, course))
    assert members.upload_eligibility(course, ROSTER) == {'uploaded': 1, 'matched': 0}
    code = members.issue_token(other, STUDENT, 'activate', actor=TEACHER, reason='student ID checked')
    active = members.activate_token(account, code['token'])
    assert members.requests(course)[0]['status'] == 'pending'
    preview = members.preview_eligibility(course, ROSTER, 'add', actor=TEACHER)
    assert members.apply_eligibility(course, preview['change_id'], actor=TEACHER)['matched'] == 0
    assert members.roster_overview(course)[0]['enrollment_id'] is None
    courses.set_status(course, 'active')
    assert members.request_course(active, course)['status'] == 'matched'
    assert {row['course_key'] for row in members.summary(active) if row['enrolled']} == {other, course}
