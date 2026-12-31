"""Instructor browser setup uses the same grants as both individual controls."""
from hashlib import sha256
from html import unescape
from io import BytesIO
import re
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from autograde import python_lab_browser, python_lab_sharing, python_web_policy
from autograde.course_admin import CourseAdminService
from autograde.instructor_web import InstructorWeb
from autograde.platform_service import PlatformAPIError
from test_python_lab_browser import course_shell
from test_python_lab_export import COURSE, RELEASE, publish  # noqa: F401
from test_python_lab_sharing import permission, published  # noqa: F401


ORIGIN = "https://school.example.edu"
BASE = f"/courses/{COURSE}/instructor"
DETAIL = f"{BASE}/assignments/{RELEASE}"
TARGET = DETAIL + "/browser-setup"
CONTEXT = {"q": "python", "visibility": "open", "page": "2"}
LOCATION = DETAIL + "?q=python&visibility=open&page=2#browser-setup"


def site(admin, store):
    web = InstructorWeb(CourseAdminService(admin.state), None, admin, authorize=lambda _: None,
                        secret=b"x" * 32, web_url=ORIGIN, bundle_store=store)
    session, cookie = web._session({}, required=False)
    return web, session, {"autograde_instructor_web": cookie}


def setup(page):
    panel, = re.findall(r'<section id="browser-setup".*?</section>', page, re.S)
    for anchor in re.findall(r'href="#([^"]+)"', panel):
        assert page.count(f' id="{anchor}"') == 1, anchor
    return panel


def handoff(page):
    panel, = re.findall(r'<section id="student-handoff".*?</section>', page, re.S)
    assert panel.index("data-handoff-setup") < panel.index("data-copy-notice")
    return panel


def fields(page):
    form, = re.findall(r'<form method="post" data-testid="browser-setup".*?</form>', setup(page), re.S)
    assert f'action="{TARGET}"' in form
    assert form.count('type="checkbox"') == form.count('value="yes" required') == 2
    assert " checked" not in form
    return {k: unescape(v) for k, v in re.findall(r'name="([^"]+)" value="([^"]*)"', form)}


@pytest.mark.parametrize("prior", ["none", "practice", "upload"])
def test_published_draft_to_combined_setup_followed_by_student_notice(published, prior):
    admin, store = published
    web, session, cookies = site(admin, store)
    if prior == "practice":
        permission(published)
    elif prior == "upload":
        python_web_policy.change(admin, COURSE, RELEASE, {"state": "on", "revision": "0", "confirm": "yes"})
    release = web.catalog.get_release(COURSE, RELEASE)
    draft_page = BASE + "/drafts/" + release["draft_id"]
    draft = web.request("GET", draft_page, CONTEXT, cookies)
    assert draft.status == 200
    assert f'data-testid="browser-setup-link" href="{LOCATION.replace("&", "&amp;")}"' in draft.body
    assert 'data-testid="browser-setup"' not in draft.body
    page = web.request("GET", DETAIL, CONTEXT, cookies)
    assert page.status == 200
    panel = setup(page.body)
    count = "0/2" if prior == "none" else "1/2"
    assert count in panel
    missing = {"none": "연습 ZIP 배포와 웹 공식 제출", "practice": "웹 공식 제출", "upload": "연습 ZIP 배포"}
    for html, url in ((draft.body, LOCATION), (page.body, "#browser-setup")):
        note = handoff(html)
        assert count in note and missing[prior] in note
        assert f'href="{url}">실습 설정 열기</a>' in unescape(note)
    assert "지정 좌석" in panel and "이미 받은 파일은 회수" in panel
    assert 'href="#practice-sharing"' in panel and 'href="#web-submission"' in panel
    inputs = fields(page.body)
    assert inputs == dict(CONTEXT, csrf=session["csrf"], confirm_practice="yes", confirm_web="yes",
                          practice_revision=python_lab_sharing.status(admin, COURSE, RELEASE)[0],
                          web_revision=python_web_policy.status(admin, COURSE, RELEASE)[0])
    changed = web.request("POST", TARGET, inputs, cookies, ORIGIN)
    assert changed.status == 303 and changed.headers["Location"] == LOCATION
    ready = web.request("GET", DETAIL, CONTEXT, cookies)
    panel = setup(ready.body)
    assert "준비 완료 · 2/2" in panel and 'href="#student-handoff"' in panel
    for html in (ready.body, web.request("GET", draft_page, CONTEXT, cookies).body):
        assert "브라우저 실습 · 2/2" in handoff(html)
        assert "공지에 브라우저 실습 순서가 포함됩니다." in handoff(html)
    assert 'data-testid="browser-setup"' not in ready.body
    assert all(f'data-testid="{kind}"' in ready.body for kind in ("practice-sharing", "web-submission"))
    assert "연습 ZIP 배포 중단" in ready.body and "웹 제출 중단" in ready.body
    notice, = re.findall(r'<textarea [^>]*data-handoff-notice[^>]*>(.*?)</textarea>', ready.body, re.S)
    assert "브라우저에서 실습" in notice
    assert not any(s in notice for s in ("browser-setup", "확인해", "practice_revision", "web_revision", session["csrf"]))


def test_incomplete_and_stale_confirmations_restart_from_current_permissions(published):
    web, _, cookies = site(*published)
    params = fields(web.request("GET", DETAIL, CONTEXT, cookies).body)
    for missing in ("confirm_web", "confirm_practice"):
        bad = {k: v for k, v in params.items() if k != missing}
        response = web.request("POST", TARGET, bad, cookies, ORIGIN)
        assert response.status == 400
        assert 'data-testid="browser-setup"' not in response.body
        assert LOCATION.replace("&", "&amp;") in response.body
    permission(published)
    outdated = web.request("POST", TARGET, params, cookies, ORIGIN)
    assert outdated.status == 409 and LOCATION.replace("&", "&amp;") in outdated.body
    assert 'data-testid="browser-setup"' not in outdated.body
    assert not python_web_policy.status(published[0], COURSE, RELEASE)[1]


def test_read_only_csrf_and_origin_can_never_enable_browser(published):
    admin, store = published
    web, session, cookies = site(admin, store)
    params = fields(web.request("GET", DETAIL, CONTEXT, cookies).body)
    for values, origin, code in ((params, "https://wrong.example", "instructor_origin"),
                                 (params | {"csrf": ""}, ORIGIN, "instructor_csrf")):
        with pytest.raises(PlatformAPIError) as error:
            web.request("POST", TARGET, values, cookies, origin)
        assert error.value.status == 403 and error.value.code == code
    web.principal = SimpleNamespace(read_only=True)
    _, body = web._release_detail(web.courses.get_course(COURSE), RELEASE, session)
    assert "조회 전용" in setup(body) or "편집 권한" in setup(body)
    assert 'href="#browser-setup">실습 상태 확인</a>' in handoff(body)
    assert "실습 설정 열기" not in handoff(body)
    for testid in ("browser-setup", "practice-sharing", "web-submission"):
        assert f'data-testid="{testid}"' not in body
    with pytest.raises(PlatformAPIError) as error:
        web.request("POST", TARGET, params, cookies, ORIGIN)
    assert error.value.code == "instructor_read_only"
    assert not python_web_policy.status(admin, COURSE, RELEASE)[1]
    assert not python_lab_sharing.status(admin, COURSE, RELEASE)[1]


@pytest.mark.parametrize("failed", ["no_lab", "no_examples", "no_grader", "both_granted_but_lab_lost"])
def test_unavailable_component_links_to_recovery_without_joined_write(published, failed):
    admin, store = published
    web, _, cookies = site(admin, store)
    if failed == "both_granted_but_lab_lost":
        params = fields(web.request("GET", DETAIL, CONTEXT, cookies).body)
        assert web.request("POST", TARGET, params, cookies, ORIGIN).status == 303
    if failed in {"no_lab", "both_granted_but_lab_lost"}:
        (admin.paths.root / "python-lab" / python_lab_browser.PAGE).unlink()
    elif failed == "no_examples":
        with admin.state._write() as db:
            db.execute("UPDATE instructor_assignment_drafts SET document_json="
                       "json_remove(document_json, '$.tests[0].practice', '$.tests[3].practice')")
    elif failed == "no_grader":
        admin.runner_image = "registry.example.edu/grading@sha256:" + "b" * 64
    body = web.request("GET", DETAIL, CONTEXT, cookies).body
    panel = setup(body)
    assert "준비 필요" in panel and 'data-testid="browser-setup"' not in body
    if failed == "no_grader":
        assert 'href="#web-submission"' in panel and 'data-testid="practice-sharing"' in body
    elif failed == "both_granted_but_lab_lost":
        assert "1/2" in panel and "연습 ZIP 배포 중단" in body and "웹 제출 중단" in body
    else:
        assert 'href="#offline-practice"' in panel and 'data-testid="web-submission"' in body


@pytest.mark.parametrize("settings", [{"due_at": "2001-01-01T00:00:00Z"}, {"opens_at": "2099-01-01T00:00:00Z"},
                                     {"active": False}, {"ready": False}])
def test_no_setup_offer_or_dangling_link_outside_active_window(publish, settings):
    admin, store, _ = publish(**settings)
    web, _, cookies = site(admin, store)
    draft = web.catalog.get_release(COURSE, RELEASE)["draft_id"]
    for path in (DETAIL, BASE + "/drafts/" + draft):
        response = web.request("GET", path, {}, cookies)
        assert response.status == 200
        assert 'data-testid="browser-setup"' not in response.body
        assert 'data-testid="browser-reservation"' not in response.body
        if settings.get("opens_at"):
            # A missing lab blocks scheduling, but a teacher can prepare the IDE announcement.
            assert "수령 시작 2099-01-01 09:00 KST" in handoff(response.body)
            if path == DETAIL:
                assert "실습실 설치 여부" in response.body and 'href="#offline-practice"' in setup(response.body)
            else:
                assert 'data-testid="browser-setup-link"' in response.body
            continue
        assert 'id="browser-setup"' not in response.body
        assert 'data-handoff-setup' not in response.body
        assert 'data-testid="browser-setup-link"' not in response.body


@pytest.mark.parametrize("extra", ["", "x"])
def test_large_starter_warns_without_revoking_any_delivery_option(publish, monkeypatch, extra):
    source = ("\ufeff#" + "한" * 10922 + extra + "\r\n").encode()
    admin, store, _ = publish(starter=source)
    runtime = admin.paths.root / "python-lab" / python_lab_browser.PAGE
    runtime.parent.mkdir()
    runtime.write_bytes(course_shell())
    monkeypatch.setattr(python_lab_browser, "PAGE_SHA256", sha256(runtime.read_bytes()).hexdigest())
    web, session, cookies = site(admin, store)
    before = web.request("GET", DETAIL, CONTEXT, cookies).body
    assert "0/2" in setup(before)
    assert ("32,769바이트" in setup(before)) == bool(extra)
    permission((admin, store))
    offline = web.request("GET", DETAIL, CONTEXT, cookies).body
    assert "1/2" in handoff(offline) and "연습 ZIP 배포 중단" in offline
    assert 'data-testid="practice-download"' in offline
    download = web.request("GET", DETAIL + "/downloads/practice.zip", {}, cookies)
    assert download.status == 200
    with ZipFile(BytesIO(download.body)) as archive:
        html = archive.read(python_lab_browser.PAGE).decode()
        assert "한" * 10922 + extra in html and "hidden-answer" not in html
    assert web.request("POST", TARGET, fields(offline), cookies, ORIGIN).status == 303
    ready = web.request("GET", DETAIL, CONTEXT, cookies).body
    assert 'data-testid="browser-setup"' not in ready
    assert "연습 ZIP 배포 중단" in ready and "웹 제출 중단" in ready
    draft = web.catalog.get_release(COURSE, RELEASE)["draft_id"]
    for page in (ready, web.request("GET", BASE + "/drafts/" + draft, CONTEXT, cookies).body):
        panel = handoff(page)
        assert "2/2" in panel and ("32,769바이트" in panel) == bool(extra)
        notice, = re.findall(r'<textarea [^>]*data-handoff-notice[^>]*>(.*?)</textarea>', panel, re.S)
        assert "브라우저에서 실습" in notice and ("32 KiB 이하로 줄이고" in notice) == bool(extra)
        assert not any(value in notice for value in ("32,769", "실습 설정", "/instructor", "PRIVATE", "한한", session["csrf"]))
    if extra:
        assert "시작 코드 수정 필요" in setup(ready) and "권한 · 2/2" in setup(ready)
        assert "준비 완료" not in setup(ready)
    else:
        assert "준비 완료 · 2/2" in setup(ready)


def test_catalog_shows_current_student_options_and_preserves_list_context(published, monkeypatch):
    admin, store = published
    web, session, cookies = site(admin, store)
    params = {"q": "수업", "visibility": "open"}
    url = DETAIL + "?q=%EC%88%98%EC%97%85&visibility=open&page=1#browser-setup"

    def catalog(label, *, read_only=False):
        # No per-row starter ZIP load, teacher source read, or nested POST form.
        with monkeypatch.context() as context:
            context.setattr(python_lab_browser, "availability_details",
                            lambda *_: pytest.fail("Catalog must not load assignment bundles"))
            if read_only:
                web.principal = SimpleNamespace(read_only=True)
                _, page = web._assignment_list(web.courses.get_course(COURSE), params, session)
                web.principal = None
            else:
                response = web.request("GET", BASE + "/assignments", params, cookies)
                assert response.status == 200
                page = response.body
        link, = re.findall(r'<a [^>]*data-testid="catalog-browser-setup".*?</a>', page)
        assert f'href="{url}"' in unescape(link)
        assert f"<strong>{label}</strong>" in link
        assert ("실습 상태 확인" if read_only else "실습 설정") in link
        assert 'data-testid="browser-setup"' not in page
        assert all(private not in page for private in ["hidden-answer", "PRIVATE SOLUTION", "SECRET"])

    catalog("IDE 제출만 가능")
    permission(published)
    catalog("연습 ZIP · 제출은 IDE만")
    before = web.request("GET", DETAIL, params, cookies).body
    inputs = fields(before)
    assert web.request("POST", TARGET, inputs, cookies, ORIGIN).status == 303
    catalog("브라우저 실습·제출 · IDE")
    catalog("브라우저 실습·제출 · IDE", read_only=True)
    (admin.paths.root / "python-lab" / python_lab_browser.PAGE).unlink()
    catalog("웹 파일 제출 · IDE")
    revision, _, _ = python_web_policy.status(admin, COURSE, RELEASE)
    python_web_policy.change(admin, COURSE, RELEASE, dict(revision=revision, state="off"))
    catalog("IDE 제출만 가능")
    admin.hide_release(COURSE, RELEASE)
    assert 'data-testid="catalog-browser-setup"' not in web.request("GET", BASE + "/assignments", {}, cookies).body
