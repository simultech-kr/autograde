"""Exercise shared student links on the standalone web listener, with real cookies."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import re

from autograde.platform_auth import verify_browser_value
from autograde.platform_state import PlatformAccessDenied
from test_course_portal import portal, connect, csrf, request, SECRET, WEB
from test_legacy_student_portal_api import login as member_login
from test_student_browser_sessions import CookieBrowser
from test_student_portal_ux import add_assignment


BASE = '/app/student?course_key=come3105&assignment='
TARGET = 'asn_come3105'
LOGIN = '/courses/come3105/login'
CLAIMS = '/courses/come3105/claims'


def test_revocation_while_picker_or_claim_reads_credentials_discards_private_html(portal, monkeypatch):
    web, _, _, _, _ = portal
    browser = CookieBrowser(web)
    _, _, entry = browser.request(BASE + TARGET)
    status, _, detail = browser.request(LOGIN, data={
        'csrf': csrf(entry), 'student_key': '20260001', 'password': 'student-pass-2026'})
    assert status == 200

    def revoked(*args, **kwargs):
        raise PlatformAccessDenied("unpublished_details")

    monkeypatch.setattr('autograde.platform_portal.claim_choices', revoked)
    for path, data in [('/courses/come3105', None), (CLAIMS, {'csrf': csrf(detail), 'assignment_id': TARGET})]:
        status, headers, body = browser.request(path, data=data)
        assert status == 403 and headers['Cache-Control'] == 'no-store'
        assert '수강 상태' in body.decode() and 'come3105 실습' not in body.decode()
        assert b'unpublished_details' not in body and b'AK1-' not in body


def test_link_survives_course_login_and_retry_and_only_issues_on_explicit_post(portal):
    web, _, services, _, _ = portal
    browser = CookieBrowser(web)
    state = services['come3105'].state
    add_assignment(state, state.get_bundle_assignment(TARGET), number=1, due_at=None, title='Other task')
    status, _, entry = browser.request(BASE + TARGET)
    assert status == 200 and b'name="password"' in entry and b'name="assignment_id"' not in entry
    assert 'come3105 실습' not in entry.decode() and b'Other task' not in entry
    signed = browser.cookie('autograde_portal_come3105')
    assert verify_browser_value(SECRET, 'portal-entry', signed)['assignment'] == TARGET
    for password, expected in [('654321', 403), ('student-pass-2026', 200)]:
        status, headers, entry = browser.request(LOGIN, data={
            'csrf': csrf(entry), 'student_key': '20260001', 'password': password})
        assert status == expected and headers['Cache-Control'] == 'no-store'
        assert b'Other task' not in entry and b'<code>AK1-' not in entry
    assert 'come3105 실습' in entry.decode() and '한국 시간' in entry.decode()
    assert b'Python 3.12' not in entry and b'main.py' not in entry
    assert '이 수업 전체 과제 보기' in entry.decode()
    assert re.findall(rb'name="assignment_id" value="([^"]+)"', entry) == [TARGET.encode()]
    assert b'Other task' in browser.request('/courses/come3105')[2]
    status, _, claim = browser.request(CLAIMS, data={'csrf': csrf(entry), 'assignment_id': TARGET})
    assert status == 200 and b'<code>AK1-' in claim and b'Other task' not in claim
    assert browser.cookie('autograde_portal_come3105') is None


def test_python_link_guides_practice_and_distinguishes_resubmission(portal, tmp_path):
    web, api, services, _, store = portal
    service = services['come3105']
    original = service.state.get_bundle_assignment(TARGET)
    source = tmp_path / 'python-task'
    source.mkdir()
    (source / 'README.md').write_text('Print the sum.')
    (source / 'main.py').write_text('pass\n')
    starter = store.create_from_directory(source, kind='starter')
    fields = ('course_key', 'assessment_path', 'assessment_digest', 'runner_image',
              'rubric_version', 'max_score', 'result_policy')
    for key, due in [('sum', original.due_at), ('practice', None),
                     ('past', datetime.now(timezone.utc) - timedelta(hours=1))]:
        service.state.register_bundle_assignment_release(
            assignment_id='asn_' + key, assignment_key=key, release_id='v1', title=key,
            environment_package='python-3.12', starter_path=str(starter.path), starter_digest=starter.digest,
            starter_size_bytes=starter.compressed_bytes, ready=True, due_at=due,
            **{field: getattr(original, field) for field in fields})
    browser = CookieBrowser(web)
    member_login(browser)
    page = browser.request(BASE + 'asn_sum')[2].decode()
    assert page.index('Python 3.12') < page.index('README') < page.index('main.py') < page.index('연습 실행')
    assert '마감 전에 <strong>공식 제출 · 서버 채점</strong>을 선택하세요' in page
    assert '수정본' not in page
    practice = browser.request(BASE + 'asn_practice')[2].decode()
    assert '공식 제출 · 서버 채점' in practice and '마감 전에' not in practice
    closed = browser.request(BASE + 'asn_past')[2].decode()
    assert 'Python 3.12' in closed and '공식 제출 · 서버 채점' not in closed
    assert 'name="assignment_id"' not in closed

    # Record a real receipt but never start a worker or execute student code.
    _, _, claim = browser.request(CLAIMS, data={'csrf': csrf(page.encode()), 'assignment_id': 'asn_sum'})
    code = re.search(rb'<code>(AK1-[A-Z0-9-]+)</code>', claim)[1].decode()
    token = connect(api, code)[1]['access_token']
    (source / 'main.py').write_text('print(1 + 2)\n')
    payload = store.create_from_directory(source, kind='submission').path.read_bytes()
    service.submit_bundle(token, 'student-link-python', 'asn_sum', BytesIO(payload), len(payload))
    page = browser.request(BASE + 'asn_sum')[2].decode()
    assert '내 실습' in page and '수정본을 채점받으려면 마감 전에' in page
    assert '<strong>공식 제출 · 서버 채점</strong>을 다시 선택하세요' in page


def test_link_with_member_session_keeps_title_context_and_binds_the_claim(portal):
    web, _, services, _, _ = portal
    state = services['come3105'].state
    original = state.get_bundle_assignment(TARGET)
    extra = add_assignment(state, original, number=2, due_at=original.due_at, title=original.title)
    browser = CookieBrowser(web)
    member_login(browser)
    status, _, page = browser.request(BASE + extra.assignment_id + '&view=course')
    assert status == 200 and b'name="password"' not in page and b'<code>AK1-' not in page
    assert '과제 02 · ' + original.title in page.decode() and TARGET.encode() not in page
    assert '과제 구분' not in page.decode()
    assert browser.request(CLAIMS, data={'csrf': csrf(page), 'assignment_id': TARGET})[0] == 403
    assert browser.request(CLAIMS, data={'csrf': csrf(page), 'assignment_id': extra.assignment_id},
                           origin='https://other.invalid')[0] == 403
    state.set_bundle_assignment_availability(extra.assignment_id, course_key='come3105', ready=False)
    status, _, page = browser.request(CLAIMS, data={'csrf': csrf(page), 'assignment_id': extra.assignment_id})
    assert status == 403 and b'<code>AK1-' not in page and TARGET.encode() not in page
    assert b'name="assignment_id"' not in page and '이 수업 전체 과제 보기' in page.decode()


def test_link_never_falls_back_to_another_task_for_unknown_future_or_wrong_course(portal):
    web, _, services, _, _ = portal
    state = services['come3105'].state
    original = state.get_bundle_assignment(TARGET)
    now = datetime.now(timezone.utc)
    add_assignment(state, original, number=3, due_at=None, title='Unreleased', opens_at=now + timedelta(days=1))
    add_assignment(state, original, number=4, due_at=now - timedelta(minutes=1), title='Past')
    browser = CookieBrowser(web)
    assert browser.course_login()[0] == 200
    for target in ('asn_ux_3', 'asn_come2201', 'missing'):
        status, _, page = browser.request(BASE + target)
        assert status == 404 and '이 링크의 과제를 확인할 수 없습니다' in page.decode()
        assert b'name="assignment_id"' not in page and b'Unreleased' not in page
        assert 'come2201 실습' not in page.decode() and 'come3105 실습' not in page.decode()
    status, _, page = browser.request(BASE + 'asn_ux_4')
    assert status == 200 and '수령 기간이 끝난 과제' in page.decode() and b'name="assignment_id"' not in page
    for url in (BASE, BASE + '../abc', BASE + 'a' * 257, BASE + TARGET + '&view=scores',
                BASE + TARGET + '&tab=gradebook', '/app/student?assignment=' + TARGET,
                '/app/student?course_key=unknown&assignment=' + TARGET):
        status, _, page = browser.request(url)
        assert status == 404 and b'name="assignment_id"' not in page and b'<code>AK1-' not in page
    assert browser.request(BASE + TARGET + '&assignment=another')[0] == 400


def test_link_rejects_tampered_login_state_and_untrusted_post_targets(portal):
    web = portal[0]
    browser = CookieBrowser(web)
    _, _, entry = browser.request(BASE + TARGET)
    signed = browser.cookie('autograde_portal_come3105')
    form = {'csrf': csrf(entry), 'student_key': '20260001', 'password': 'student-pass-2026'}
    status, _, page = request(web, LOGIN, method='POST', origin=WEB, data=form,
                              cookie='autograde_portal_come3105=' + signed + 'x')
    assert status == 403 and b'name="assignment_id"' not in page
    assert browser.request(LOGIN, data={**form, 'assignment': 'asn_come2201'})[0] == 403
