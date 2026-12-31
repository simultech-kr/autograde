"""The read-only review must not change past student access or expose answers."""
from html import unescape
import re
from pathlib import Path
import shutil

import pytest

from autograde import assignment_admin, assignment_delivery_review as review
from autograde.assignment_admin import _archive_files
from autograde.platform_service import PlatformAPIError
from test_course_portal import request, cookie
from test_instructor_browser_auth import browser_http, login  # noqa: F401
from test_instructor_web import AUTH, WEB
from test_python_draft_safeguards import BASE, setup, teacher, simulate_image_check  # noqa: F401


COURSE = "come2201"
ANSWER = "print(sum(map(int, input().split())))"


def _legacy(teacher, monkeypatch, problem):
    browser, admin, key, _ = teacher
    admin.upload_zip(COURSE, key, 1, "solution", _archive_files({"main.py": ANSWER.encode()}))
    tests = [dict(title="Example", input="1 2\n", output="3\n", public=True, practice=True, weight=40),
             dict(title="Hidden", input="1 2\n" if problem == "mixed" else "-17 9\n",
                  output="3\n", public=False, weight=60)]
    admin.update_draft(COURSE, key, 2, tests=tests, description=ANSWER if problem == "original" else "합계")
    monkeypatch.setattr(admin, "_validate", lambda job: simulate_image_check(admin, job))
    # Model an earlier server that allowed these exact copies.
    with monkeypatch.context() as old:
        old.setattr(assignment_admin, "_check_python_disclosure", lambda *args: None)
        old.setattr(assignment_admin, "case_review", lambda doc: None)
        admin.queue_check(COURSE, key, 3, True)
        assert admin.run_one()
        aid = admin.publish(COURSE, key, 3).assignment_id
        admin.update_assignment_document(COURSE, aid, 0,
            ANSWER if problem == "latest" else "수정된 합계 설명",
            "샘플 -17 9 공개" if problem == "note" else "표기 수정")
    return aid


def _catalog(browser, **params):
    result = browser.web.request("GET", BASE + "/assignments", params, browser.cookies, authorization=AUTH)
    assert result.status == 200
    return result.body


@pytest.mark.parametrize(("problem", "label"), [
    ("original", "정답 노출 의심"), ("latest", "정답 노출 의심"),
    ("note", "입력 노출 의심"), ("mixed", "입력 노출 의심"), ("clean", review.CLEAR),
])
def test_prior_release_review_is_explicit_private_and_read_only(teacher, monkeypatch, problem, label):
    browser, admin, key, _ = teacher
    aid = _legacy(teacher, monkeypatch, problem)
    before = admin.get_draft(COURSE, key)
    instructions = admin.get_assignment_document(COURSE, aid)
    with monkeypatch.context() as fast:
        fast.setattr(review, "review_page", lambda *a: pytest.fail("list must not open archives"))
        assert "Python 배포 점검" in _catalog(browser)
    page = _catalog(browser, review="delivery")
    assert "현재 페이지에서 1개 점검" in page and label in page
    assert f"검토 필요 {int(problem != 'clean')}개" in page
    assert "-17 9" not in page and ANSWER not in page and "Hidden" not in page
    assert "현재 페이지에서 0개 점검" in _catalog(browser, q="unrelated", review="delivery")
    assert "Python 배포 점검" not in _catalog(browser, visibility="deleted", review="delivery")
    assert admin.get_draft(COURSE, key) == before
    assert admin.get_assignment_document(COURSE, aid) == instructions
    assert admin.state.get_bundle_assignment(aid).ready


def test_unauthorized_wrong_section_unavailable_and_pagination(teacher, monkeypatch):
    browser, admin, _, _ = teacher
    _legacy(teacher, monkeypatch, "clean")
    item, = browser.web.catalog.list(COURSE)["items"]
    with pytest.raises(PlatformAPIError) as error:
        browser.web.request("GET", BASE + "/assignments", {"review": "delivery"}, {}, authorization="")
    assert error.value.status == 401
    with pytest.raises(ValueError, match="한 페이지"):
        review.review_page(admin, COURSE, [item] * 21)
    assert list(review.review_page(admin, "different", [item]).values()) == [review.INCOMPLETE]
    for state in ("open", "scheduled", "hidden", "closed"):
        assert list(review.review_page(admin, COURSE, [dict(item, visibility=state)]).values()) == [review.CLEAR]
    for state in ("deleted", "draft", "inactive"):
        assert not review.review_page(admin, COURSE, [dict(item, visibility=state)])
    def broken(*a, **kw):
        raise ValueError("SENSITIVE_SOURCE")
    monkeypatch.setattr(admin, "_check_python_starter", broken)
    page = _catalog(browser, review="delivery")
    assert "확인 불가 1개" in page and review.INCOMPLETE in page and "SENSITIVE_SOURCE" not in page


def test_follow_real_catalog_review_link_over_http(teacher, browser_http, monkeypatch):
    server, _, _ = browser_http
    aid = _legacy(teacher, monkeypatch, "latest")
    _, headers, _ = login(server)
    session = cookie(headers)
    path = BASE + "/assignments"
    status, _, page = request(server, path + "?visibility=open", cookie=session)
    assert status == 200
    href, = re.findall(r'href="([^"]+#delivery-review)"', page.decode())
    route = unescape(href).split("#")[0]
    assert route.startswith(path + "?") and "visibility=open" in route
    status, _, review_body = request(server, route, cookie=session)
    assert status == 200 and "정답 노출 의심" in review_body.decode()
    assert request(server, route)[0] == 303
    for wrong in ("?review=unexpected", "?review=delivery&review=delivery", "/" + aid + "?review=delivery"):
        assert request(server, path + wrong, cookie=session)[0] == 400


def test_instructor_reviews_handout_and_returns_to_filtered_catalog(teacher, browser_http, monkeypatch, tmp_path):
    api = pytest.importorskip("playwright.sync_api")
    server, _, _ = browser_http
    _legacy(teacher, monkeypatch, "note")
    _, headers, _ = login(server)
    session = cookie(headers)
    path = BASE + "/assignments"

    def load(route):
        req = route.request
        if not req.url.startswith(WEB + path) or req.method != "GET":
            return route.abort()
        status, headers, body = request(server, req.url.removeprefix(WEB), cookie=session)
        route.fulfill(status=status, content_type=headers["Content-Type"], body=body)

    with api.sync_playwright() as pw:
        if Path(pw.chromium.executable_path).exists():
            chrome = pw.chromium.launch()
        elif Path("/Applications/Google Chrome.app").is_dir() or shutil.which("google-chrome"):
            chrome = pw.chromium.launch(channel="chrome")
        else:
            pytest.skip("A local Chrome or Chromium installation is required")
        for width, theme in ((375, "dark"), (1366, "light")):
            page = chrome.new_page(viewport={"width": width, "height": 920}, color_scheme=theme)
            page.set_default_timeout(5000)
            page.route("**/*", load)
            page.goto(WEB + path + "?visibility=open")
            page.get_by_role("link", name="Python 배포 점검", exact=True).click()
            api.expect(page.locator("#delivery-review")).to_contain_text("검토 필요 1개")
            api.expect(page.get_by_text("입력 노출 의심", exact=False)).to_be_visible()
            assert "-17 9" not in page.content() and ANSWER not in page.content()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.locator("#delivery-review").evaluate("el => el.scrollIntoView()")
            page.screenshot(path=tmp_path / f"review-{width}.png")
            page.get_by_role("link", name="점검 닫기").click()
            api.expect(page.locator("#delivery-review")).to_have_count(0)
            assert "visibility=open" in page.url and "review=" not in page.url
            page.close()
        chrome.close()
