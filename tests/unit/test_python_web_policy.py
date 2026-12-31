"""Web submission is an explicit, revocable grant for one isolated Python release."""
from html import unescape
import json
import re
from types import SimpleNamespace

import pytest

from autograde import assignment_admin, python_lab_browser, python_lab_sharing, python_web_policy as policy
from autograde.course_admin import CourseAdminService
from autograde.instructor_web import InstructorWeb
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformAccessDenied, PlatformConflict, utc_iso
from test_python_lab_export import COURSE, RELEASE, publish  # noqa: F401
from test_python_lab_sharing import permission, published  # noqa: F401


def revisions(admin, course=COURSE):
    portal = SimpleNamespace(instructor=SimpleNamespace(assignments=admin))
    return policy.available_revisions(portal, course, [{'assignment_id': RELEASE}, {'assignment_id': 'copy'}])


def change(admin, allow=True, **overrides):
    form = {'revision': policy.status(admin, COURSE, RELEASE)[0], 'state': 'on' if allow else 'off'}
    if allow:
        form['confirm'] = 'yes'
    policy.change(admin, COURSE, RELEASE, form | overrides)


def test_opt_in_is_scoped_and_independent_from_practice(publish):
    admin, _, _ = publish(selected=False)
    assert not revisions(admin)
    assert policy.status(admin, COURSE, RELEASE) == ('0', False, True)
    for bad in [{'state': 'other'}, {'confirm': 'no'}, {'filename': 'test.py'}]:
        with pytest.raises(ValueError):
            change(admin, **bad)
    with pytest.raises(PlatformConflict):
        change(admin, False)
    with admin.state._write() as db:
        admin._event(db, COURSE, None, 'student_practice_zip_on', RELEASE)
    assert not revisions(admin)
    change(admin)
    assert python_lab_sharing.status(admin, COURSE, RELEASE)[1]
    assert not revisions(admin, 'come3105')
    assert not policy.status(admin, COURSE, 'copy')[1]
    current = revisions(admin)
    assert list(current) == [RELEASE] and re.fullmatch('[0-9a-f]{64}', current[RELEASE])
    with admin.state._write() as db:
        policy.require_revision(db, COURSE, RELEASE, current[RELEASE], utc_iso())
        with pytest.raises(PlatformAccessDenied):
            policy.require_revision(db, 'come3105', RELEASE, current[RELEASE], utc_iso())
    with pytest.raises(PlatformConflict):
        change(admin, False, revision='0')
    change(admin, False)
    assert not revisions(admin)
    assert python_lab_sharing.status(admin, COURSE, RELEASE)[1]
    with admin.state._write() as db, pytest.raises(PlatformAccessDenied):
        policy.require_revision(db, COURSE, RELEASE, current[RELEASE], utc_iso())
    change(admin)
    assert current != revisions(admin)
    with admin.state._write() as db, pytest.raises(PlatformConflict):
        policy.require_revision(db, COURSE, RELEASE, current[RELEASE], utc_iso())


def test_deadline_change_and_boundary_invalidate_open_forms(publish):
    admin, _, _ = publish(due_at='2098-01-01T00:00:00Z')
    change(admin)
    old = revisions(admin)[RELEASE]
    admin.extend_deadline(COURSE, RELEASE, '2099-01-01T00:00:00Z', 'extra time')
    current = revisions(admin)[RELEASE]
    assert current != old
    with admin.state._write() as db:
        with pytest.raises(PlatformConflict):
            policy.require_revision(db, COURSE, RELEASE, old, utc_iso())
        with pytest.raises(PlatformAccessDenied):
            policy.require_revision(db, COURSE, RELEASE, current, '2099-01-01T00:00:00Z')


def test_builtin_python_template_has_no_uploaded_starter(publish):
    document = assignment_admin._document({'language': 'python', 'title': '수업 자료'})
    admin, _, _ = publish(starter=assignment_admin._template_materials(document)['starter']['main.py'])
    with admin.state._write() as db:
        db.execute('DELETE FROM instructor_assignment_uploads')
        db.execute('UPDATE instructor_assignment_drafts SET document_json=?', (json.dumps(document),))
    change(admin)
    assert RELEASE in revisions(admin)


def test_independent_copy_retains_content_but_needs_a_new_grant(publish):
    admin, _, starter = publish()
    change(admin)
    original = revisions(admin)
    copy = admin.reuse_release(COURSE, RELEASE, creation_key='independent-copy')
    admin.state.register_bundle_assignment_release(
        assignment_id='copy', course_key=COURSE, assignment_key=copy['draft_id'], release_id='copy-v1',
        title=copy['title'], starter_path=str(starter.path), starter_digest=starter.digest,
        starter_size_bytes=starter.compressed_bytes, assessment_path='/private/assessment',
        assessment_digest='b' * 64, runner_image=admin.runner_image, environment_package='python-3.12',
        rubric_version='fixed-stdio-oci-v1', ready=True, max_score=4, result_policy='immediate')
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id='copy' WHERE draft_id=?",
                   (copy['draft_id'],))
        admin._event(db, COURSE, copy['draft_id'], 'published', 'copy')
    assert policy.status(admin, COURSE, 'copy') == ('0', False, True)
    assert revisions(admin) == original
    policy.change(admin, COURSE, 'copy', {'revision': '0', 'state': 'on', 'confirm': 'yes'})
    assert revisions(admin)['copy'] != original[RELEASE]


@pytest.mark.parametrize('fields', [
    {'published': False}, {'active': False}, {'ready': False}, {'environment_package': None},
    {'rubric_version': 'fixed-stdio-v1'}, {'runner_image': 'registry.example.edu/grading@sha256:' + 'b' * 64},
    {'opens_at': '2099-01-01T00:00:00Z'}, {'due_at': '2001-01-01T00:00:00Z'}, {'extra': 'other.py'},
])
def test_only_released_single_file_isolated_python_can_be_granted(publish, fields):
    admin, _, _ = publish(**fields)
    with pytest.raises(PlatformConflict):
        change(admin)
    assert not revisions(admin)


@pytest.mark.parametrize('corrupt', ['metadata', 'document', 'starter'])
def test_real_starter_and_published_metadata_must_match(publish, corrupt):
    admin, _, artifact = publish()
    with admin.state._write() as db:
        if corrupt == 'metadata':
            db.execute("UPDATE instructor_assignment_uploads SET metadata_json='{}' WHERE role='starter'")
        elif corrupt == 'document':
            db.execute("UPDATE instructor_assignment_drafts SET document_json='{}'")
        else:
            artifact.path.chmod(0o600)
            artifact.path.write_bytes(b'x' * artifact.compressed_bytes)
    with pytest.raises(PlatformConflict):
        change(admin)
    assert not revisions(admin)


def test_revoke_if_runtime_removed_and_do_not_resurrect_on_restore(publish):
    admin, _, _ = publish()
    change(admin)
    admin.grading_runtime = 'pilot-local'
    assert not revisions(admin)
    change(admin, False)
    with pytest.raises(PlatformConflict):
        change(admin)
    admin.grading_runtime = 'podman'
    change(admin)
    admin.hide_release(COURSE, RELEASE)
    assert not policy.status(admin, COURSE, RELEASE)[1]
    with admin.state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET ready=1')
    assert not revisions(admin)
    change(admin)
    admin.archive_release(COURSE, RELEASE)
    assert not policy.status(admin, COURSE, RELEASE)[1]
    admin.delete_release(COURSE, RELEASE)
    admin.restore_release(COURSE, RELEASE)
    assert not policy.status(admin, COURSE, RELEASE)[1]
    assert not revisions(admin)


def test_teacher_route_and_notice_without_practice(publish):
    admin, store, _ = publish(selected=False)
    origin = 'https://school.example.edu'
    site = InstructorWeb(CourseAdminService(admin.state), None, admin, authorize=lambda _: None,
                         secret=b'x' * 32, web_url=origin, bundle_store=store)
    path = f'/courses/{COURSE}/instructor/assignments/{RELEASE}'
    session, cookie = site._session({}, required=False)
    cookies = {'autograde_instructor_web': cookie}
    course = site.courses.get_course(COURSE)
    _, body = site._release_detail(course, RELEASE, session)
    assert 'data-testid="web-submission"' in body and '웹 제출 허용' in body
    assert 'data-testid="practice-sharing"' not in body
    post = path + '/web-submission'
    form = dict(csrf=session['csrf'], revision='0', state='on', confirm='yes', q='python')
    for request, requested_origin in [(form, 'https://other.example.edu'), (form | {'csrf': 'bad'}, origin)]:
        with pytest.raises(PlatformAPIError) as error:
            site.request('POST', post, request, cookies, requested_origin)
        assert error.value.status == 403
    assert not revisions(admin)
    response = site.request('POST', post, form, cookies, origin)
    assert response.status == 303 and response.headers['Location'] == path + '?q=python#web-submission'
    _, body = site._release_detail(course, RELEASE, session)
    assert '웹 제출 중단' in body and '웹 제출에는 수령 코드가 필요 없습니다.' in body
    assert '이 코드로 공식 제출' in body
    page = site.request('GET', path, {}, cookies)
    assert page.status == 200 and 'data-testid="web-submission"' in page.body
    site.principal = SimpleNamespace(read_only=True)
    _, body = site._release_detail(course, RELEASE, session)
    assert '웹 공식 제출 · 허용 중' in body and 'data-testid="web-submission"' not in body
    with pytest.raises(PlatformAPIError) as error:
        site.request('POST', post, form, cookies, origin)
    assert error.value.code == 'instructor_read_only'


def test_copyable_notice_follows_both_live_grants_in_operating_and_published_draft_views(published):
    admin, store = published
    origin = 'https://school.example.edu'
    site = InstructorWeb(CourseAdminService(admin.state), None, admin, authorize=lambda _: None,
                         secret=b'x' * 32, web_url=origin, bundle_store=store)
    session, cookie = site._session({}, required=False)
    course = site.courses.get_course(COURSE)
    release = site.catalog.get_release(COURSE, RELEASE)
    base = f'/courses/{COURSE}/instructor'

    def notice(*, web=False):
        pages = []
        for path in (f'{base}/assignments/{RELEASE}', f'{base}/drafts/{release["draft_id"]}'):
            page = site.request('GET', path, {}, {'autograde_instructor_web': cookie})
            assert page.status == 200
            assert ('data-web-access-check' in page.body) == web
            if web:
                assert '학생 포털 연결 점검' in page.body
            text, = re.findall(r'<textarea [^>]*data-handoff-notice[^>]*>(.*?)</textarea>', page.body, re.S)
            pages.append(unescape(text))
        assert pages[0] == pages[1]
        assert pages[0].count(f'{origin}/app/student?course_key={COURSE}&assignment={RELEASE}') == 1
        assert not any(s in pages[0] for s in (session['csrf'], '/instructor', 'hidden-answer', 'PRIVATE SOLUTION'))
        assert '시험 계정' not in pages[0] and '학생 포털 연결 점검' not in pages[0]
        assert ('웹 제출 버튼이 보이지 않으면' in pages[0]) == web
        if web:
            assert '웹에서 다시 제출' in pages[0]
            assert '수령 코드를 발급받아 Autograde IDE에 입력' in pages[0]
            assert '공식 제출 · 서버 채점' in pages[0]
        return pages[0]

    ide = notice()
    assert 'Autograde IDE' in ide and '연습 ZIP' not in ide and '웹에서 공식 제출' not in ide
    permission(published)
    offline = notice()
    assert '연습 ZIP' in offline and 'IDE 폴더' in offline and '브라우저에서 실습' not in offline
    change(admin)
    inline = notice(web=True)
    steps = ['브라우저에서 실습', '예제 실행', '제출 전 확인하기', '이 코드로 공식 제출', '내 점수']
    assert [inline.index(step) for step in steps] == sorted(inline.index(step) for step in steps)
    assert '이 탭에만' in inline and '로그인 만료' in inline and 'main.py 저장' in inline
    assert '웹에서 공식 제출' in inline and '연습 ZIP 받기' in inline
    assert '작성한 코드 이어서 실습' in inline
    _, body = site._release_detail(course, RELEASE, session)
    assert '연습 ZIP과 웹 공식 제출을 모두 허용' in body
    permission(published, False)
    upload = notice(web=True)
    assert '웹에서 공식 제출' in upload and '32 KiB' in upload
    assert '연습 ZIP' not in upload and '브라우저에서 실습' not in upload
    assert '작성한 코드 이어서 실습' not in upload
    permission(published)
    assert notice(web=True) == inline
    change(admin, False)
    assert notice() == offline
    permission(published, False)
    assert notice() == ide
    permission(published)
    change(admin)
    (admin.paths.root / 'python-lab' / python_lab_browser.PAGE).unlink()
    assert notice(web=True) == upload

def setup_form(admin):
    return dict(practice_revision=python_lab_sharing.status(admin, COURSE, RELEASE)[0],
                web_revision=policy.status(admin, COURSE, RELEASE)[0],
                confirm_practice="yes", confirm_web="yes", q="python", page="2")


@pytest.mark.parametrize("existing", ["none", "practice", "web"])
def test_browser_setup_preserves_existing_permissions_and_records_only_new_grants(published, existing):
    admin, store = published
    if existing == "practice":
        permission(published)
    if existing == "web":
        change(admin)
    before = setup_form(admin)
    web_form = revisions(admin)
    policy.enable_browser(admin, store, COURSE, RELEASE, before)
    assert python_lab_sharing.status(admin, COURSE, RELEASE)[1] and RELEASE in revisions(admin)
    after = setup_form(admin)
    assert (after["practice_revision"] == before["practice_revision"]) == (existing == "practice")
    assert (after["web_revision"] == before["web_revision"]) == (existing == "web")
    if web_form:
        assert revisions(admin) == web_form
    for form in (before, after):
        with pytest.raises(PlatformConflict):
            policy.enable_browser(admin, store, COURSE, RELEASE, form)
    assert setup_form(admin) == after
    # Both switches still work independently.
    change(admin, False)
    assert python_lab_sharing.status(admin, COURSE, RELEASE)[1]
    permission(published, False)
    assert not python_lab_sharing.status(admin, COURSE, RELEASE)[1]


@pytest.mark.parametrize("fault", ["confirm_web", "confirm_practice", "extra", "version", "web", "practice"])
def test_browser_setup_rejects_incomplete_or_stale_decisions(published, fault):
    admin, store = published
    fields = setup_form(admin)
    if fault in ("web", "practice"):
        fields[fault + "_revision"] = "99"
    elif fault == "version":
        fields["practice_revision"] = "-1"
    elif fault == "extra":
        fields["student"] = "someone"
    else:
        del fields[fault]
    with pytest.raises(PlatformConflict if fault in ("web", "practice") else ValueError):
        policy.enable_browser(admin, store, COURSE, RELEASE, fields)
    assert not revisions(admin) and not python_lab_sharing.status(admin, COURSE, RELEASE)[1]


def test_browser_enable_rolls_back_first_grant_when_second_event_fails(published, monkeypatch):
    admin, store = published
    event = admin._event
    before = setup_form(admin)
    called = []

    def fail(db, course, draft, action, assignment):
        called.append(action)
        if action == policy._ALLOW:
            raise RuntimeError("second event failed")
        return event(db, course, draft, action, assignment)

    monkeypatch.setattr(admin, "_event", fail)
    with pytest.raises(RuntimeError, match="second event"):
        policy.enable_browser(admin, store, COURSE, RELEASE, before)
    assert called == [python_lab_sharing._ALLOW, policy._ALLOW]
    assert setup_form(admin) == before


def test_browser_setup_rechecks_both_revisions_after_io(published, monkeypatch):
    admin, store = published
    before = setup_form(admin)

    def concurrent_edit(*_):
        change(admin)
        change(admin, False)
        return "available"

    monkeypatch.setattr(python_lab_browser, "availability", concurrent_edit)
    with pytest.raises(PlatformConflict):
        policy.enable_browser(admin, store, COURSE, RELEASE, before)
    assert not revisions(admin) and not python_lab_sharing.status(admin, COURSE, RELEASE)[1]


def test_browser_setup_rechecks_deadline_after_io(publish, monkeypatch):
    admin, store, _ = publish(due_at="2099-01-01T00:00:00Z")

    def ended(*_):
        monkeypatch.setattr(policy, "utc_iso", lambda: "9999-12-31T23:59:59Z")
        return "available"

    monkeypatch.setattr(python_lab_browser, "availability", ended)
    with pytest.raises(PlatformConflict):
        policy.enable_browser(admin, store, COURSE, RELEASE, setup_form(admin))
    assert not revisions(admin) and not python_lab_sharing.status(admin, COURSE, RELEASE)[1]


def test_browser_setup_never_enables_web_upload_without_public_examples(publish):
    admin, store, _ = publish(selected=False)
    with pytest.raises(PlatformConflict):
        policy.enable_browser(admin, store, COURSE, RELEASE, setup_form(admin))
    assert not revisions(admin) and not python_lab_sharing.status(admin, COURSE, RELEASE)[1]


def test_direct_portal_help_matches_the_instructors_grant(published):
    admin, store = published
    portal = SimpleNamespace(instructor=SimpleNamespace(assignments=admin))
    session = SimpleNamespace(csrf="test")
    items = [dict(assignment_id=RELEASE, title="Python exercise", environment_package="python-3.12")]

    def page():
        return python_lab_sharing.direct_forms(portal, COURSE, session, items)

    permission(published)
    assert "IDE의 같은 과제" in page() and "브라우저에서 실습" not in page()
    policy.enable_browser(admin, store, COURSE, RELEASE, setup_form(admin))
    assert "브라우저에서 실습" in page() and "IDE의 같은 과제" not in page()
    assert "‘브라우저에서 실습’이 보이면" in page()
    assert "웹 제출 버튼이 보이지 않으면 Autograde IDE" in page()
    assert "시험 계정" not in page() and "학생 포털 연결 점검" not in page()
    change(admin, False)
    assert "브라우저에서 실습" not in page()
    assert "웹 제출 버튼" not in page()
