"""Editing and recovery checks against a disposable instructor server in real Chrome."""
import base64
import os
from pathlib import Path
import runpy
from urllib.parse import parse_qs

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("width,scheme", [(1366, "light"), (360, "dark")])
def test_batch_preview_never_overwrites_existing_inputs(request, isolated_image, isolated_runtime, width, scheme):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import expect, sync_playwright

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        web, _, course, teacher, _, admin, _ = session
        original = dict(title="이미 공개한 예시", input="1 0\n", output="1\n", weight=5, public=True, practice=True)
        draft = admin.create_draft(course, title="두 수 더하기", mode="direct", language="python",
                                   tests=[original], negative_score=0)
        key = draft["draft_id"]
        origin = web.public_base_url
        target = f"{origin}/courses/{course}/instructor/drafts/{key}"
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        posts, external, errors = [], [], []

        def local_only(route):
            req = route.request
            if not req.url.startswith(origin + "/"):
                external.append(req.url)
                return route.abort()
            if req.method == "POST":
                posts.append((req.url, parse_qs(req.post_data or "")))
                if len(posts) == 1:
                    return route.fulfill(status=413, body="")
            route.continue_(headers={**req.headers, "Authorization": auth})

        with pw.chromium.launch(channel=channel, headless=True) as browser:
            context = browser.new_context(locale="ko-KR", viewport={"width": width, "height": 920}, color_scheme=scheme)
            context.route("**/*", local_only)
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(7000)
            response = page.goto(target)
            assert response.ok and response.headers["content-security-policy"].count("script-src") == 1
            form = page.locator("form[data-form-kind=tests]")
            page.get_by_text("테스트·배점 직접 편집", exact=True).click()
            batch = form.locator("[data-case-batch]")
            source = batch.locator("[data-batch-source]")
            preview = batch.locator("[data-batch-preview]")
            status = batch.locator("[data-batch-status]")
            apply = batch.locator("[data-batch-apply]")
            undo = form.locator("[data-batch-undo]")
            save = form.locator("button[type=submit]")
            rows = form.locator("[data-case]:not([hidden])")
            dirty = "() => !window.dispatchEvent(new Event('beforeunload', {cancelable: true}))"
            assert not page.evaluate(dirty)
            batch.locator("summary").focus()
            page.keyboard.press("Enter")
            batch.locator("[data-batch-example]").click()
            expect(preview.locator("article")).to_have_count(2)
            expect(status).to_contain_text("합계 105점")
            assert page.evaluate(dirty) and page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            capture = os.environ.get("AUTOGRADE_TABLE_PREVIEW")
            if capture:
                batch.screenshot(path=Path(capture) / f"table-{width}.png", animations="disabled")
            save.click()
            expect(source).to_be_focused()
            expect(status).to_contain_text("추가하거나")
            assert not posts
            batch.locator("[data-batch-clear]").click()
            assert not page.evaluate(dirty)
            for data, reason in [
                    ("기본\t2 3\t5\t5\n숨김\t2 1\t3\t0", "2행"),
                    ("원문\t" + "한" * 7500 + "\t3\t1", "64 KiB"),
                    ("\n".join(f"테스트{i}\t2 3\t5\t1" for i in range(50)), "49개")]:
                source.fill(data)
                expect(apply).to_be_disabled()
                expect(preview).to_be_hidden()
                expect(status).to_contain_text(reason)
                expect(rows).to_have_count(1)
                expect(source).to_have_value(data)
            source.fill("제목\t입력\t예상 출력\t배점\n경계\t-10 1\t-9\t95")
            apply.click()
            expect(rows).to_have_count(2)
            undo.click()
            expect(rows).to_have_count(1)
            expect(rows.first.locator("[name$=_practice]")).to_be_checked()
            expect(source).to_have_value("제목\t입력\t예상 출력\t배점\n경계\t-10 1\t-9\t95")
            batch.locator("[data-batch-newline]").uncheck()
            # Pasted contents must never become markup in either the preview or the draft.
            raw = "제목\t입력\t예상 출력\t배점\n<img src=x>\t\"2\t3\n4\"\t-9\t95"
            source.fill(raw)
            expect(preview.locator("img")).to_have_count(0)
            expect(preview).to_contain_text("<img src=x>")
            apply.click()
            expect(rows).to_have_count(2)
            expect(form.locator("[name=test_1_input]")).to_have_value("2\t3\n4")
            expect(form.locator("[name=test_1_output]")).to_have_value("-9")
            expect(rows.last.locator("input:checked")).to_have_count(0)
            expect(form.locator("[data-case-total]")).to_contain_text("합계 100점")
            assert not posts
            save.click()
            expect(form.locator("[data-save-status]")).to_contain_text("용량")
            expect(undo).to_be_hidden()
            expect(form.locator("[name=test_1_output]")).to_have_value("-9")
            assert page.evaluate(dirty)
            assert admin.get_draft(course, key)["revision"] == 1
            save.click()
            expect(page.locator("[data-draft-revision]")).to_have_text("2")
            saved = admin.get_draft(course, key)
            assert [url for url, _ in posts] == [target] * 2
            assert not any(raw in value for _, body in posts for values in body.values() for value in values)
            assert not page.evaluate(dirty)
            assert saved["tests"][0] == original
            assert saved["tests"][1]["title"] == "<img src=x>" and not saved["tests"][1]["public"]
            assert page.reload().ok
            expect(rows).to_have_count(2)
            expect(source).to_have_value("")
            assert not external and not errors
