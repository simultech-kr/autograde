"""Check actual portal downloads, offline, including explicit consent for text changes."""
from hashlib import sha256
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from autograde import python_faculty as faculty, python_faculty_studio as studio, python_lab_browser as lab
from autograde.assignment_case_review import description_score_warning


@pytest.mark.parametrize("bulk", [False, True], ids=["lightweight", "studio"])
def test_description_follows_grading_only_on_teacher_action(tmp_path, request, bulk):
    browser = request.config.getoption("--python-editor-browser")
    if not browser:
        pytest.skip("Select --python-editor-browser chrome")
    from playwright.sync_api import expect, sync_playwright

    if bulk:
        source = os.environ.get("AUTOGRADE_PYTHON_LAB_HTML")
        if not source:
            pytest.skip("Provide the pinned Python Lab HTML or ZIP")
        base = lab.read_template(Path(source), packaged=source.lower().endswith(".zip"))
        raw = studio._from_lab(base, bulk=True)
        assert sha256(raw).hexdigest() == studio.BULK_STUDIO_SHA256
    else:
        raw = faculty.render(review_points=True)
    page_path = tmp_path / "MAKE-LESSON.html"
    page_path.write_bytes(raw)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel=browser) as chrome:
        page = chrome.new_page(locale="ko-KR", offline=True, service_workers="block")
        page.set_default_timeout(8000)
        page.on("request", lambda r: errors.append("network") if r.url.startswith(("https:", "http:")) else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        get = page.locator
        page.goto(page_path.as_uri())
        get("#preset").select_option("bicycle")
        original = get("#task").input_value()
        fix, warning = get("#score-fix"), get("#bad")
        get("#approve").check()
        get("[data-step=grading]").click()
        first = get("#cases [name=weight]").first
        first.fill("40")
        expect(get("#task")).to_have_value(original)
        expect(warning).to_contain_text("총점 120점")
        expect(get("#approve")).not_to_be_checked()
        for button in ("#download", "#preview", "#approve"):
            expect(get(button)).to_be_disabled()
        if bulk:
            expect(get("#studio-check")).to_be_disabled()
            expect(get("#student-export")).to_be_disabled()
        for width in (320, 1280):
            page.set_viewport_size({"width": width, "height": 860})
            page.emulate_media(color_scheme="dark" if width==320 else "light")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        get("#export").screenshot(path=tmp_path / "points-warning.png")
        first.fill("20")
        expect(fix).to_be_hidden()
        # Same number of points and rows, different audience.
        scope = get("#cases [name=scope]").first
        scope.select_option("private")
        expect(warning).to_contain_text("공개 2개 · 비공개 3개")
        scope.select_option("exercise")
        first.fill("40")
        fix.click()
        expect(get("#task")).to_be_focused()
        assert get("#task").input_value() == original.replace(
            "공개 예시 세 개와 비공개 테스트 두 개가 각각 20점입니다.", "공개 예시와 비공개 테스트를 함께 채점합니다.")
        # Update only a standalone score, without changing prose about a program's output.
        task = "두 팀의 총점은 99점입니다.\n\n  총점은 100점입니다.  "
        get("#task").fill(task)
        expect(fix).to_contain_text("120점")
        fix.click()
        revised = task.replace("100점", "120점")
        expect(get("#task")).to_have_value(revised)
        expect(get("#approve")).not_to_be_checked()
        expect(get("#download")).to_be_disabled()
        get("#preview").click()
        expect(get("#sample")).to_contain_text("총점은 120점입니다.")
        get("#close").click()
        get("#approve").check()
        with page.expect_download() as transfer:
            get("#download").click()
        with ZipFile(transfer.value.path()) as archive:
            doc = json.loads(archive.read("document.json"))
        assert doc["description"].strip() == revised.strip()
        assert sum(t["weight"] for t in doc["tests"]) == 120
        assert not description_score_warning(doc, doc["description"])
        assert description_score_warning(doc, original)
        if bulk:
            get("[data-step=grading]").click()
            get("#bulk-open").click()
            get("#bulk-input").fill("51")
            get("#bulk-run").click()
            expect(get("#bulk-status")).to_have_attribute("data-state", "ready", timeout=30000)
            expect(get("#bulk-review")).to_be_disabled()
            expect(get("#bulk-task-fix")).to_contain_text("130점")
            get("#bulk-task-fix").click()
            expect(get("#bulk-review")).to_be_enabled()
            get("#bulk-review").check()
            get("#bulk-weight").fill("5")
            expect(get("#bulk-review")).not_to_be_checked()
            expect(get("#bulk-apply")).to_be_disabled()
            expect(get("#bulk-task-fix")).to_contain_text("125점")
            get("#bulk-task-fix").click()
            get("#bulk-review").check()
            get("#bulk-apply").click()
            expect(get("#task")).to_have_value(revised.replace("120점", "125점"))
            expect(get("#total")).to_have_text("125점")
        assert not errors
