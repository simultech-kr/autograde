"""A validated instructor preview can advise on browser labs without changing release permissions."""
import hashlib
from html import escape
import re
import shutil
from pathlib import Path

import pytest

from autograde import instructor_student_preview as preview, python_lab_browser as lab
from autograde.assignment_admin import _archive_files
from test_python_student_preview import (CONTEXT, COURSE, STARTER, http_setup, isolated, lesson,
                                         preview_url, setup)


def _installed(admin, monkeypatch):
    """Exercise the real template loader and version check with a tiny synthetic fixture."""
    runtime = admin.paths.root / "python-lab" / lab.PAGE
    runtime.parent.mkdir()
    payload = lab._PREFIX + b"[]" + lab._SUFFIX + b"null}</script>"
    runtime.write_bytes(payload)
    monkeypatch.setattr(lab, "PAGE_SHA256", hashlib.sha256(payload).hexdigest())
    return runtime


def _revalidate(lesson, draft, path):
    response = lesson.browser.post(path + "/checks", revision=str(draft["revision"]), trusted_code="yes")
    assert response.status == 303
    assert lesson.admin.run_one()
    status, _, html = lesson.read(preview_url(lesson, path))
    assert status == 200 and "PRIVATE_" not in html
    return html


def test_missing_runtime_and_extra_files_explain_repair_without_blocking_ide(lesson):
    draft, path = lesson.create()
    status, headers, html = lesson.read(preview_url(lesson, path))
    assert status == 200 and headers["Cache-Control"] == "no-store"
    assert "브라우저 실습 사전 점검 1/3" in html and "운영자에게" in html and "강의자료" in html
    assert escape(path + "?" + CONTEXT + "#draft-starter") in html
    assert "IDE 전용 과제는 그대로 공개" in html
    assert 'id="draft-starter"' in lesson.browser.get(path).body
    assert "PRIVATE_" not in html
    assert lesson.admin.get_draft(COURSE, draft["draft_id"])["can_publish"]
    assert lesson.browser.post(path + "/publish", revision=str(draft["revision"]), confirm="yes").status == 303


def test_readiness_rechecks_installed_template_and_does_not_grant_access(lesson, monkeypatch):
    runtime = _installed(lesson.admin, monkeypatch)
    draft, path = lesson.create()
    draft = lesson.admin.upload_zip(COURSE, draft["draft_id"], draft["revision"], "starter",
                                    _archive_files({"main.py": STARTER.encode()}))
    html = _revalidate(lesson, draft, path)
    assert "브라우저 실습 사전 점검 3/3" in html
    assert "브라우저 실습 설정" in html and "공개 후 수령 기간" in html and "성적 반영" in html
    assert "준비 필요" not in html and "추가 문서는" not in html
    assert '<form' not in html.split('data-browser-readiness', 1)[1].split('</aside>', 1)[0]
    snapshot = lesson.admin.get_draft(COURSE, draft["draft_id"])
    assert snapshot["published_assignment_id"] is None and snapshot["can_publish"]
    assert not lesson.admin.state.get_bundle_assignment(snapshot["latest_check"]["assignment_id"]).ready
    runtime.write_bytes(b"modified")
    status, _, html = lesson.read(preview_url(lesson, path))
    assert status == 200 and "브라우저 실습 사전 점검 2/3" in html and "운영자에게" in html


def _missing_practice(lesson):
    draft, path = lesson.create()
    old = preview_url(lesson, path)
    draft["tests"][0]["practice"] = False  # Still public, not authorized for pre-submission practice.
    draft = lesson.admin.update_draft(COURSE, draft["draft_id"], draft["revision"], tests=draft["tests"])
    assert lesson.read(old)[0] == 409
    return path, _revalidate(lesson, draft, path)


def test_public_alone_does_not_count_and_repair_targets_the_saved_tests(lesson):
    path, html = _missing_practice(lesson)
    assert "브라우저 실습 사전 점검 0/3" in html
    assert "public-in" not in html and "public-out" not in html
    assert "‘학생에게 이 케이스 공개’와 ‘제출 전 연습 예제로 제공’" in html
    assert escape(path + "?" + CONTEXT + "#test_0_title") in html
    page = lesson.browser.get(path).body
    assert 'href="#test_0_title"' in page and 'id="test_0_title"' in page
    assert "브라우저 실습에 필요한 연습 예제가 없습니다" in page
    assert '학생에게 과제 공개</button>' in page


def test_utf16_limits_follow_the_lab_textarea_and_template_has_no_dead_test_link(lesson):
    draft, path = lesson.create()
    # Isolate the UTF-16 limit from the web runner's 32 KiB UTF-8 limit.
    source = ("\ufeff#🐍" + "a" * 23996 + "\r\n").encode()
    files = {"main.py": source, "README.md": b"x"}
    ready = preview._browser_readiness(lesson.admin, draft, files, path, "/new")
    assert "사전 점검 2/3" in ready and "#draft-starter" not in ready
    files["main.py"] += b" "
    blocked = preview._browser_readiness(lesson.admin, draft, files, path, "/new")
    assert "24,001자" in blocked and "#draft-starter" in blocked
    files["main.py"] = b"pass"
    fixed = preview._browser_readiness(lesson.admin, dict(draft, mode="template"), files, path, "/new")
    assert 'href="/new#assignment-author"' in fixed and '#test_0_title' not in fixed


@pytest.mark.parametrize("extra", ["", "x"])
def test_imported_starter_uses_normalized_web_runner_bytes_without_blocking_publication(lesson, monkeypatch, extra):
    _installed(lesson.admin, monkeypatch)
    draft, path = lesson.create()
    # The editor receives 32,768 or 32,769 bytes after removing BOM and normalizing CRLF.
    source = ("\ufeff#" + "한" * 10922 + extra + "\r\n").encode()
    draft = lesson.admin.upload_zip(COURSE, draft["draft_id"], draft["revision"], "starter",
                                    _archive_files({"main.py": source}))
    html = _revalidate(lesson, draft, path)
    if extra:
        assert "사전 점검 2/3" in html and "32,769바이트" in html and "32 KiB 이하" in html
        assert escape(path + "?" + CONTEXT + "#draft-starter") in html
    else:
        assert "사전 점검 3/3" in html and "#draft-starter" not in html
    assert lesson.admin.get_draft(COURSE, draft["draft_id"])["can_publish"]


def test_real_browser_repair_link_and_mobile_layout(lesson):
    api = pytest.importorskip("playwright.sync_api")
    path, html = _missing_practice(lesson)
    with api.sync_playwright() as pw:
        if Path(pw.chromium.executable_path).exists():
            browser = pw.chromium.launch()
        elif Path("/Applications/Google Chrome.app").is_dir() or shutil.which("google-chrome"):
            browser = pw.chromium.launch(channel="chrome")
        else:
            pytest.skip("A local Chromium or Chrome installation is required")
        page = browser.new_page(viewport={"width": 360, "height": 800}, color_scheme="dark")
        page.set_default_timeout(3500)
        page.route("**/*", lambda route: route.fulfill(
            content_type="text/html; charset=utf-8",
            body=html if "/student-preview" in route.request.url else lesson.browser.get(path).body))
        page.goto("https://grade.example.edu" + path + "/student-preview")
        api.expect(page.locator("[data-browser-readiness]")).to_be_visible()
        assert page.locator("[data-lab-check]").count() == 3
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.get_by_role("link", name="테스트·배점 수정").click()
        page.wait_for_url(re.compile("#test_0_title$"))
        api.expect(page.locator("#test_0_title")).to_be_visible()
        browser.close()
