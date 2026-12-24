"""No offline copy without a live grant, including after an in-flight revocation."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from types import SimpleNamespace
import io
from zipfile import ZipFile

import pytest

from autograde import python_lab_browser as lab, python_lab_sharing as sharing
from autograde.platform_portal import CoursePortal
from autograde.student_registration_web import COOKIE
from autograde.platform_service import PlatformAPIError, StudentPlatformService
from autograde.platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound
from test_python_lab_export import COURSE, RELEASE, publish  # noqa: F401
from test_python_lab_browser import course_shell


@pytest.fixture
def published(publish, monkeypatch):
    admin, store, _ = publish()
    path = admin.paths.root / 'python-lab' / lab.PAGE
    path.parent.mkdir()
    page = course_shell()
    path.write_bytes(page)
    monkeypatch.setattr(lab, 'PAGE_SHA256', sha256(page).hexdigest())
    monkeypatch.setattr(lab, '_CLASS_ZIPS', {})
    return admin, store


def permission(pair, enable=True, **fields):
    admin, store = pair
    revision, _ = sharing.status(admin, COURSE, RELEASE)
    params = {'revision': revision, 'state': 'on' if enable else 'off'}
    if enable:
        params['confirm'] = 'yes'
    sharing.change(admin, store, COURSE, RELEASE, params | fields)


def test_opt_in_scope_concurrent_edit_and_hide(published):
    admin, store = published
    assert sharing.status(admin, COURSE, RELEASE) == ('0', False)
    for bad in ({'confirm': ''}, {'confirm': 'no'}, {'state': 'other'}, {'path': 'private.zip'}):
        with pytest.raises(ValueError):
            permission(published, **bad)
    with pytest.raises(PlatformConflict):
        permission(published, False)
    permission(published)
    assert sharing.status(admin, 'come3105', RELEASE) == ('0', False)
    assert sharing.status(admin, COURSE, 'another-release') == ('0', False)
    current, _ = sharing.status(admin, COURSE, RELEASE)
    permission(published, False)
    with pytest.raises(PlatformConflict):
        permission(published, revision='0')
    permission(published)
    with pytest.raises(PlatformConflict):
        permission(published, False, revision=current)
    admin.hide_release(COURSE, RELEASE)
    assert not sharing.status(admin, COURSE, RELEASE)[1]
    with pytest.raises(PlatformConflict):
        permission(published)


def test_revocation_even_if_runtime_removed(published):
    admin, _ = published
    permission(published)
    (admin.paths.root / 'python-lab' / lab.PAGE).unlink()
    permission(published, False)
    assert not sharing.status(admin, COURSE, RELEASE)[1]
    with pytest.raises(PlatformConflict):
        permission(published)


@pytest.fixture
def logged_in(published):
    admin, store = published
    secret = b't' * 32
    state = admin.state
    service = StudentPlatformService(state=state, server_secret=secret, course_key=COURSE,
                                     public_base_url='https://course.example.edu:20000', bundle_store=store)
    portal = CoursePortal({COURSE: service}, secret, 'https://course.example.edu:20010', service.public_base_url,
                          instructor=SimpleNamespace(assignments=admin, bundle_store=store))
    members = portal.members.store
    password = 'student-pass-2026'
    account = members.register('990001', password, course=COURSE)
    members.upload_eligibility(COURSE, b'student_key\n990001\n')
    token = members.issue_token(COURSE, '990001', 'activate', actor='teacher', reason='Synthetic verification')
    members.activate_token(account, token['token'])
    raw, session = portal._authenticate_login(COURSE, {'student_key': '990001', 'password': password}, {})
    cookies = {COOKIE: raw}

    def download():
        return sharing.download(portal, COURSE, RELEASE, cookies, {'csrf': session.csrf})

    return portal, download


def test_parallel_class_compresses_once_and_amendment_rebuilds(published, logged_in, monkeypatch):
    portal, download = logged_in
    admin, _ = published
    listed = [{'assignment_id': RELEASE, 'environment_package': 'python-3.12'}]
    assert not sharing.shared_ids(portal, COURSE, listed)
    with pytest.raises(PlatformNotFound):
        download()
    permission(published)
    assert sharing.shared_ids(portal, COURSE, listed) == {RELEASE}
    assert not sharing.shared_ids(portal, COURSE, [listed[0] | {'due_at': '2000-01-01T00:00:00Z'}])
    renders, render = [], lab._render_zip

    def track(page, lesson, **options):
        renders.append(lesson['task'])
        return render(page, lesson, **options)

    monkeypatch.setattr(lab, '_render_zip', track)
    with ThreadPoolExecutor(max_workers=6) as pool:
        files = list(pool.map(lambda _: download().body, range(12)))
    assert len(set(files)) == len(renders) == 1
    with ZipFile(io.BytesIO(files[0])) as archive:
        html = archive.read(lab.PAGE).decode()
        assert 'IDE로 제출하는 수업' in html and '웹에서 공식 제출' in html
        assert '공식 제출과 성적 확인은 수업 IDE' not in html
    admin.update_assignment_document(COURSE, RELEASE, 0, '새로운 과제 설명', 'instructor-only note')
    revised = download().body
    assert revised != files[0] and len(renders) == 2
    with ZipFile(io.BytesIO(revised)) as archive:
        contents = archive.read(lab.PAGE).decode()
        assert '새로운 과제 설명' in contents
        assert all(term not in contents for term in ('instructor-only note', 'hidden-answer', 'PRIVATE', 'after-answer'))
    permission(published, False)
    with pytest.raises(PlatformNotFound):
        download()


@pytest.mark.parametrize('loss', ['grant', 'reissued', 'logout', 'membership', 'archived', 'changed'])
def test_revoked_while_preparing_never_responds_with_zip(published, logged_in, monkeypatch, loss):
    portal, download = logged_in
    admin, _ = published
    permission(published)
    original = lab._render_zip

    def disrupt(page, lesson, **options):
        if loss in {'grant', 'reissued'}:
            permission(published, False)
            if loss == 'reissued':
                permission(published)
        elif loss == 'logout':
            portal.members.sessions.clear()
        elif loss == 'membership':
            with admin.state._write() as db:
                db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=?', (COURSE,))
        elif loss == 'archived':
            admin.archive_release(COURSE, RELEASE)
        else:
            admin.update_assignment_document(COURSE, RELEASE, 0, '변경한 안내', '변경 사유')
        return original(page, lesson, **options)

    monkeypatch.setattr(lab, '_render_zip', disrupt)
    with pytest.raises((PlatformAPIError, PlatformNotFound, PlatformAccessDenied, PlatformConflict)):
        download()
