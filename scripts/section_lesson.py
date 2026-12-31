"""Shared synthetic lesson for the private developer and packaged Mac sessions."""
from datetime import date
import secrets
from urllib.parse import urlsplit

from autograde.course_admin import CourseAdminService
from autograde.instructor_identity import InstructorIdentityStore
from faculty_live import require


def accounts_at(path):
    users = InstructorIdentityStore(path, browser_auth=True)
    users.initialize()
    password = secrets.token_urlsafe(32)
    users.create('operator', '시연 운영자', 'admin', secrets.token_urlsafe(32))
    users.create('teacher', '시연 교수자', 'instructor', password)
    users.check_ready()
    return users, password


TITLE = '캠퍼스 자전거 대여료 계산하기'
NEXT_YEAR = date.today().year + 1
PRIVATE = ('extra_minutes', 'return (minutes // 10)', '세 구간을 채운 뒤 남은 시간',
           '40분과 41분을 각각 입력해 보세요', '10으로 나눈 몫은 같지만 나머지는 다릅니다',
           '두 시간 넘게 이용한 경우', '구간 수에 500을 곱한 값과 요금 상한을 비교하세요', '연습생 가', '권한 밖 수업', '미완성 실습')


def prepare(admin, source, accounts):
    courses = CourseAdminService(admin.state)
    original = courses.get_course(source)
    target, other = [courses.create_course(
        code=original['code'], year=original['year'], semester=original['semester'],
        section=section, name=name)['course_key']
        for section, name in (('02', 'Python 기초 실습'), ('03', '권한 밖 수업'))]
    courses.set_status(target, 'active')
    for course in (source, target):
        accounts.set_grant('teacher', course, allowed=True)
    admin.create_python_workshop(source, creation_key=secrets.token_urlsafe(), preset='python-02-signal')
    admin.create_draft(source, title='미완성 실습', mode='direct')
    item = admin.create_python_workshop(source, creation_key=secrets.token_urlsafe())
    item = admin.update_draft(source, item['draft_id'], item['revision'], result_policy='after_deadline',
                              opens_at='2024-01-01T00:00:00Z', due_at='2024-01-31T00:00:00Z')
    # The starter also mentions 40 and 41 minutes. Match complete private hints,
    # not that public example. Check both hidden cases against the entire HTML.
    private = [case for case in item['tests'] if not case['public']]
    assert len(private) == 2
    assert all(any(fragment in case['hint'] for fragment in PRIVATE) for case in private)
    assert not any(fragment in item['description'] for fragment in PRIVATE)
    assert item['title'] == TITLE and not admin.list_drafts(target)
    return target, other, item


def verify_copy(admin, original, target, *, target_members=()):
    source = original['course_key']
    assert admin.get_draft(source, original['draft_id']) == original
    copied, = admin.list_drafts(target)
    assert copied['draft_id'] != original['draft_id']
    assert copied['visibility'] == 'draft' and copied['published_assignment_id'] is None
    assert copied['latest_check'] is None and not copied['can_publish']
    assert copied['accepted_count'] == copied['submission_count'] == 0
    assert copied['opens_at'] is None
    assert copied['due_at'] == f'{NEXT_YEAR}-03-17T04:50:00.000000Z'
    for field in ('title', 'description', 'result_policy', 'tests', 'language', 'negative_score'):
        assert copied[field] == original[field], field
    for part in ('starter', 'grading'):
        assert admin.python_sources(target, copied['draft_id'], copied['revision'], part) == (
            admin.python_sources(source, original['draft_id'], original['revision'], part))
    with admin.state._connection() as db:
        for course, count in ((source, 3), (target, len(target_members))):
            assert db.execute('SELECT count(*) FROM platform_enrollments WHERE course_key=?',
                              (course,)).fetchone()[0] == count
        members = db.execute('''SELECT s.student_key FROM platform_enrollments e
            JOIN platform_students s ON e.student_id=s.id WHERE e.course_key=?''', (target,))
        assert sorted(row[0] for row in members) == sorted(target_members)
    return copied


def teacher_session(web, password):
    """Complete the normal login over the private CA, without showing the login form on the projector."""
    from autograde.instructor_sessions import COOKIE
    from demo_python_class import Browser, field

    client = Browser(web)
    csrf = field(client.request('/instructor/login'), 'csrf')
    dest = client.request('/instructor/login', expected=(303,), form={
        'username': 'teacher', 'password': password, 'factor': '', 'csrf': csrf})
    name, _, value = client.cookie.partition('=')
    require(dest == '/instructor' and name == COOKIE and value, '시연용 교수자 로그인에 실패했습니다.')
    return dict(url=web.public_base_url, name=name, value=value, httpOnly=True, secure=True, sameSite='Strict')


def smoke(page, admin, source, target, original, *, target_members=()):
    page.get_by_role('link', name='이전 과제 가져오기', exact=True).first.click()
    page.get_by_role('link', name='다른 수업에서 가져오기', exact=True).click()
    page.locator('select[name=source]').select_option(source)
    page.get_by_role('button', name='과제 보기', exact=True).click()
    page.locator('[data-source-item]').get_by_role('link', name='내용 확인 · ' + TITLE).click()
    form = page.locator('form[data-form-kind=course-transfer]')
    form.locator('[name=due_at]').fill(f'{NEXT_YEAR}-03-17T13:50')
    form.locator('[name=confirm]').check()
    with page.expect_response(lambda r: r.request.method == 'POST') as saved:
        form.get_by_role('button', name='비공개 초안으로 가져오기').click()
    assert saved.value.status == 303
    copied = verify_copy(admin, original, target, target_members=target_members)
    page.wait_for_url('**/drafts/**')
    assert urlsplit(page.url).path == f'/courses/{target}/instructor/drafts/{copied["draft_id"]}'
