"""Advance decisions must never serve an exercise early or overwrite a concurrent decision."""
from hashlib import sha256
from html import unescape
import re
from types import SimpleNamespace

import pytest

from autograde import instructor_assignment_catalog, platform_state, python_lab_browser
from autograde import python_lab_sharing as sharing, python_web_policy as policy
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from autograde.python_lab_export import public_lesson
from test_browser_setup_ui import BASE, DETAIL, ORIGIN, TARGET, site, handoff, setup
from test_python_lab_export import COURSE, RELEASE, publish  # noqa: F401
from test_python_lab_browser import course_shell
from test_python_lab_sharing import logged_in  # noqa: F401

OPEN = utc_iso("2098-01-01T10:00:00Z")
DUE = utc_iso("2098-01-01T11:00:00Z")
QUERY = dict(visibility="scheduled", q="수업", page="1")
LIST = [{"assignment_id": RELEASE, "environment_package": "python-3.12"}]


@pytest.fixture
def published(publish, monkeypatch):
    admin, store, _ = publish(opens_at=OPEN, due_at=DUE)
    runtime = admin.paths.root / "python-lab" / python_lab_browser.PAGE
    runtime.parent.mkdir()
    runtime.write_bytes(course_shell())
    monkeypatch.setattr(python_lab_browser, "PAGE_SHA256", sha256(runtime.read_bytes()).hexdigest())
    monkeypatch.setattr(python_lab_browser, "_CLASS_ZIPS", {})
    return admin, store


@pytest.fixture
def upcoming(published):
    return site(*published)


def form(body):
    panel = setup(body)
    fieldset, = re.findall(r'<form method="post" data-testid="browser-reservation".*?</form>', panel, re.S)
    assert ' checked' not in fieldset and f'action="{TARGET}"' in fieldset
    return {k: unescape(v) for k, v in re.findall(r'name="([^"]+)" value="([^"]*)"', fieldset)}


def at(monkeypatch, moment):
    # Keep account and session expiry on the real clock.
    for mod in (policy, sharing, platform_state, instructor_assignment_catalog):
        monkeypatch.setattr(mod, 'utc_iso', lambda value=None: utc_iso(value or moment))


def test_both_permissions_only_open_in_the_half_open_window(upcoming, logged_in, published, monkeypatch):
    web, session, cookies = upcoming
    portal, download = logged_in
    admin, store = published
    catalog = web.request("GET", BASE + "/assignments", QUERY, cookies).body
    assert "수령 전 · 실습 예약 안 함" in catalog and '#browser-setup' in catalog and '#student-handoff' in catalog
    detail = web.request("GET", DETAIL, QUERY, cookies).body
    params = form(detail)
    assert params["reservation"] == "schedule" and params["confirm_practice"] == params["confirm_web"] == "yes"
    assert "IDE에서 제출" in setup(detail)
    assert all(params[k] == v for k, v in QUERY.items())
    response = web.request("POST", TARGET, params, cookies, ORIGIN)
    assert response.status == 303 and "visibility=scheduled" in response.headers["Location"]
    assert "수령 전 · 브라우저 실습 예약됨" in web.request("GET", BASE + "/assignments", QUERY, cookies).body
    assert response.headers['Location'].endswith('#browser-setup')
    assert web.request("POST", TARGET, params, cookies, ORIGIN).status == 409
    draft = web.catalog.get_release(COURSE, RELEASE)["draft_id"]
    for path in (DETAIL, BASE + "/drafts/" + draft):
        page = web.request("GET", path, QUERY, cookies).body
        assert 'data-testid="practice-download"' not in page and 'data-testid="practice-teach"' not in page
        assert 'data-testid="browser-setup"' not in page
        assert "수령 시작 2098-01-01 19:00 KST · 마감 2098-01-01 20:00 KST" in page
        notice, = re.findall(r'<textarea [^>]*data-handoff-notice[^>]*>(.*?)</textarea>', handoff(page), re.S)
        assert "브라우저에서 실습" in notice and "시작 후" in notice
        assert "대기 화면이 보이면" in notice and "웹 제출 버튼이 보이지 않으면" in notice
        assert "수령 기간에 학생용 링크를 시험 계정으로" in handoff(page)
        assert "시험 계정" not in notice
        assert "학생 화면 열기" not in handoff(page)
        assert not any(x in notice for x in [session["csrf"], "secret", "hidden-answer", "practice_revision",
                                            "instructor", params["schedule_revision"]])
    cancel = form(web.request("GET", DETAIL, QUERY, cookies).body)
    assert cancel["reservation"] == "cancel"
    at(monkeypatch, "2098-01-01T09:59:59.999999Z")
    assert not sharing.shared_ids(portal, COURSE, LIST)
    assert not policy.available_revisions(portal, COURSE, LIST)
    with pytest.raises(PlatformNotFound):
        download()
    with pytest.raises(PlatformNotFound):
        public_lesson(admin, store, COURSE, RELEASE)
    with admin.state._connection() as db, pytest.raises(PlatformAccessDenied):
        policy.require_revision(db, COURSE, RELEASE, "a"*64, "2098-01-01T09:59:59.999999Z")
    at(monkeypatch, OPEN)
    assert sharing.shared_ids(portal, COURSE, LIST) == {RELEASE}
    revision = policy.available_revisions(portal, COURSE, LIST)[RELEASE]
    assert download().status == 200
    with admin.state._connection() as db:
        policy.require_revision(db, COURSE, RELEASE, revision, OPEN)
    assert web.request("POST", TARGET, cancel, cookies, ORIGIN).status == 409
    assert "준비 완료 · 2/2" in setup(web.request("GET", DETAIL, {}, cookies).body)
    at(monkeypatch, DUE)
    assert not sharing.shared_ids(portal, COURSE, LIST)
    assert not policy.available_revisions(portal, COURSE, LIST)
    with pytest.raises(PlatformNotFound):
        download()
    with admin.state._connection() as db, pytest.raises(PlatformAccessDenied):
        policy.require_revision(db, COURSE, RELEASE, revision, DUE)


def test_schedule_can_be_cancelled_even_if_runtime_went_away(upcoming, published, monkeypatch):
    web, _, cookies = upcoming
    admin, _ = published
    first = form(web.request("GET", DETAIL, QUERY, cookies).body)
    assert web.request("POST", TARGET, first, cookies, ORIGIN).status == 303
    (admin.paths.root / "python-lab" / python_lab_browser.PAGE).unlink()
    admin.runner_image = ""
    body = web.request("GET", DETAIL, QUERY, cookies).body
    assert "예약 점검 필요" in setup(body) and "열립니다" not in setup(body)
    second = form(body)
    assert second["reservation"] == "cancel"
    assert web.request("POST", TARGET, second | {"confirm_cancel": ""}, cookies, ORIGIN).status == 400
    assert web.request("POST", TARGET, second, cookies, ORIGIN).status == 303
    assert web.request("POST", TARGET, first, cookies, ORIGIN).status == 409
    assert not sharing.status(admin, COURSE, RELEASE)[1] and not policy.status(admin, COURSE, RELEASE)[1]
    with admin.state._connection() as db:
        audit = [r[0] for r in db.execute("SELECT action FROM instructor_assignment_events WHERE action LIKE 'browser_%' ORDER BY id")]
        assert audit == ["browser_scheduled", "browser_schedule_cancelled"]
        assert admin._release(db, COURSE, RELEASE)['opens_at'] == OPEN


def test_schedule_needs_both_confirmations_and_teacher_access(upcoming):
    web, session, cookies = upcoming
    params = form(web.request("GET", DETAIL, QUERY, cookies).body)
    for field in ("confirm_practice", "confirm_web", "schedule_revision"):
        assert web.request("POST", TARGET, params | {field: ""}, cookies, ORIGIN).status == 400
    assert web.request("POST", TARGET, params | {"state": "on"}, cookies, ORIGIN).status == 400
    with pytest.raises(PlatformAPIError) as err:
        web.request("POST", TARGET, params | {"csrf": ""}, cookies, ORIGIN)
    assert err.value.code == "instructor_csrf"
    web.principal = SimpleNamespace(read_only=True)
    _, page = web._release_detail(web.courses.get_course(COURSE), RELEASE, session)
    assert "실습 상태 확인" in handoff(page) and "browser-reservation" not in setup(page)
    with pytest.raises(PlatformAPIError) as err:
        web.request("POST", TARGET, params, cookies, ORIGIN)
    assert err.value.code == "instructor_read_only"


def test_one_permission_does_not_promise_a_browser_lesson(upcoming, published):
    web, _, cookies = upcoming
    admin, _ = published
    params = form(web.request("GET", DETAIL, QUERY, cookies).body)
    assert web.request("POST", TARGET, params, cookies, ORIGIN).status == 303
    revision, _, _ = policy.status(admin, COURSE, RELEASE)
    policy.change(admin, COURSE, RELEASE, {"state": "off", "revision": revision})
    body = web.request("GET", DETAIL, QUERY, cookies).body
    assert "연습 ZIP · 예약됨 / 웹 공식 제출 · 예약 안 함" in setup(body)
    assert "예약 완료" not in setup(body)
    assert "IDE" in handoff(body) and "브라우저에서 실습’을 선택" not in handoff(body)
    assert web.request("POST", TARGET, form(body), cookies, ORIGIN).status == 303
    assert form(web.request("GET", DETAIL, QUERY, cookies).body)["reservation"] == "schedule"


@pytest.mark.parametrize("fault", ["document", "hidden", "runtime", "server", "during_check", "course"])
def test_stale_schedule_does_not_create_a_partial_grant(upcoming, published, monkeypatch, fault):
    web, _, cookies = upcoming
    admin, store = published
    params = form(web.request("GET", DETAIL, QUERY, cookies).body)
    if fault == "document":
        admin.update_assignment_document(COURSE, RELEASE, 0, "내용 수정", "공지 수정")
    elif fault == "hidden":
        admin.hide_release(COURSE, RELEASE)
    elif fault == "runtime":
        (admin.paths.root / "python-lab" / python_lab_browser.PAGE).unlink()
    elif fault == "server":
        admin.runner_image = ""
    elif fault == "course":
        with admin.state._write() as db:
            db.execute("UPDATE admin_courses SET status='archived' WHERE course_key=?", (COURSE,))
    elif fault == "during_check":
        inspect = python_lab_browser.availability_details

        def cross_start(*args, **kw):
            result = inspect(*args, **kw)
            at(monkeypatch, OPEN)
            return result

        monkeypatch.setattr(python_lab_browser, "availability_details", cross_start)
    with pytest.raises(PlatformConflict):
        policy.change_reservation(admin, store, COURSE, RELEASE, params)
    assert not sharing.status(admin, COURSE, RELEASE)[1] and not policy.status(admin, COURSE, RELEASE)[1]


def test_only_reserved_scoped_student_link_gets_the_clock(upcoming, published, logged_in, monkeypatch):
    from autograde import student_portal_api, student_portal_data
    from autograde.student_registration_web import COOKIE
    web, _, cookies = upcoming
    admin, _ = published
    portal, _ = logged_in
    token, _ = portal._authenticate_login(COURSE, dict(student_key="990001", password="student-pass-2026"), {})
    auth = {COOKIE: token}
    course_url = "/student/api/course/" + COURSE
    target = course_url + "/assignments/" + RELEASE

    def get(path=target, headers=auth):
        return student_portal_api.request(portal, "GET", path, {}, headers, None)

    def snapshot(path=target):
        response = get(path)
        assert response.status == 200
        return response.body["result"]["overview"]

    before = snapshot()
    assert not any(before[k] for k in ("assignments", "latest", "history"))
    assert "reserved_opens_at" not in before

    def change():
        params = form(web.request("GET", DETAIL, QUERY, cookies).body)
        assert web.request("POST", TARGET, params, cookies, ORIGIN).status == 303

    change()
    assert snapshot() == before | {"reserved_opens_at": OPEN}
    assert snapshot(course_url) == before
    assert snapshot(target + "-unknown") == before
    assert get(target, {}).status == 401
    assert get(target.replace(COURSE, "other")).status in (403, 404)
    change()
    assert snapshot() == before
    change()
    web_id, _, _ = policy.status(admin, COURSE, RELEASE)
    policy.change(admin, COURSE, RELEASE, {"state": "off", "revision": web_id})
    assert snapshot() == before
    change()  # Cancel the partial reservation.
    change()
    assert snapshot()["reserved_opens_at"] == OPEN
    with monkeypatch.context() as clock:
        at(clock, OPEN)
        clock.setattr(student_portal_data, "utc_iso", lambda: OPEN)
        current = snapshot()
        assert "reserved_opens_at" not in current
        assert current["assignments"][0]["assignment_id"] == RELEASE
        assert current["assignments"][0]["practice_zip"]
    admin.hide_release(COURSE, RELEASE)
    assert snapshot() == before
