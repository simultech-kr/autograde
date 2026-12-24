"""Exercise short and full test lists on a real disposable Python instructor portal."""
import base64
from pathlib import Path
import runpy

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("count,width,scheme", [(4, 375, "dark"), (50, 1280, "light")])
def test_instructor_manages_many_python_cases(request, isolated_image, isolated_runtime, count, width, scheme):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import expect, sync_playwright

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        web, _, course, teacher, _, admin, _ = session
        cases = [dict(title=f"입력 {i}", input=f"{i}\n", output=f"{2*i}\n", weight=2, public=i == 1,
                      **({"practice": True} if i == 1 else {})) for i in range(1, count + 1)]
        draft = admin.create_draft(course, title="두 배로 만들기", mode="direct", language="python",
                                   tests=cases, negative_score=0)
        key = draft["draft_id"]
        origin = web.public_base_url
        target = f"{origin}/courses/{course}/instructor/drafts/{key}"
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        posts, errors = [], []

        def local_only(route):
            if not route.request.url.startswith(origin + "/"):
                return route.abort()
            if route.request.method == "POST":
                posts.append(route.request.url)
            route.continue_(headers={**route.request.headers, "Authorization": auth})

        with pw.chromium.launch(channel=channel, headless=True) as browser:
            context = browser.new_context(locale="ko-KR", viewport={"width": width, "height": 850},
                                          color_scheme=scheme)
            context.route("**/*", local_only)
            page = context.new_page()
            page.set_default_timeout(7000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            assert page.goto(target).ok
            form = page.locator("form[data-form-kind=tests]")
            tools = form.locator("[data-case-tools]")
            rows = form.locator("[data-case]:not([hidden])")
            expanded = form.locator("[data-case]:not([hidden])[open]")
            top = tools.locator("[data-case-save]")
            bottom = form.locator("button[type=submit]")
            collapse = tools.locator("[data-case-collapse]")
            expand = tools.locator("[data-case-expand]")

            def check_summary(size):
                if not form.is_visible():
                    page.get_by_text("테스트·배점 직접 편집", exact=True).click()
                expect(top).to_be_visible()
                expect(rows).to_have_count(size)
                expect(expanded).to_have_count(0)
                expect(rows.first.locator("summary")).to_contain_text("제출 전 연습")
                expect(form.locator("[data-case-total]")).to_contain_text(f"{size} / 50개")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            check_summary(count)
            expand.click()
            expect(expanded).to_have_count(count)
            if count == 50:
                expect(form.locator("[data-case-add]")).to_be_disabled()
                expect(rows.first.locator("[data-case-copy]")).to_be_disabled()
            collapse.click()
            expect(expanded).to_have_count(0)

            # A folded row must become visible before the browser focuses its invalid input.
            rows.last.locator("summary").click()
            weight = rows.last.locator("input[name$=_weight]")
            weight.fill("")
            collapse.click()
            top.click()
            expect(expanded).to_have_count(1)
            expect(weight).to_be_focused()
            expect(form.locator("[data-case-total]")).to_contain_text("배점을 확인하세요")
            weight.fill("3")
            collapse.click()
            tools.get_by_role("link", name="오답 기대 점수로 이동").click()
            negative = form.locator("[name=negative_score]")
            expect(negative).to_be_focused()
            negative.fill(str(2 * count + 1))
            bottom.click()
            expect(negative).to_be_focused()
            assert "배점 합계" in negative.evaluate("el => el.validationMessage")
            assert not posts and admin.get_draft(course, key)["revision"] == 1

            negative.fill("1")
            top.click()
            expect(page.locator("[data-draft-revision]")).to_have_text("2")
            saved = admin.get_draft(course, key)
            assert posts == [target]
            assert saved["tests"][-1]["weight"] == 3 and saved["negative_score"] == 1
            assert saved["max_score"] == 2 * count + 1
            expect(expanded).to_have_count(0)
            assert page.reload().ok
            check_summary(count)

            # Delete a middle row, then reuse its slot. The copy must be appended
            # and keep the public flag without inheriting pre-submission disclosure.
            rows.nth(1).locator("summary").click()
            page.once("dialog", lambda dialog: dialog.accept())
            rows.nth(1).locator("[data-case-remove]").click()
            expect(rows).to_have_count(count - 1)
            if count == 4:
                expect(tools).to_be_hidden()
            expect(form.locator("[data-case-add]")).to_be_enabled()
            rows.first.locator("summary").click()
            rows.first.locator("[data-case-copy]").click()
            expect(rows).to_have_count(count)
            expect(tools).to_be_visible()
            title = rows.last.locator(f"[name=test_{count-1}_title]")
            expect(title).to_be_focused()
            expect(title).to_have_value("입력 1")
            expect(rows.last.locator("[name$=_public]")).to_be_checked()
            expect(rows.last.locator("[data-case-practice]")).not_to_be_checked()
            expect(form.locator("[data-practice-total]")).to_contain_text("현재 선택 1 /")
            title.fill("새로운 경계값")
            collapse.click()
            bottom.click()
            expect(page.locator("[data-draft-revision]")).to_have_text("3")
            saved = admin.get_draft(course, key)
            assert posts == [target, target]
            assert [t["title"] for t in saved["tests"]] == [
                "입력 1", *(f"입력 {i}" for i in range(3, count + 1)), "새로운 경계값"]
            assert [t["title"] for t in saved["tests"] if t.get("practice")] == ["입력 1"]
            assert saved["tests"][-1]["public"] and saved["tests"][-2]["weight"] == 3
            assert page.reload().ok
            check_summary(count)
            expect(rows.last.locator("summary")).to_contain_text("새로운 경계값")
            expect(rows.last.locator("summary")).not_to_contain_text("제출 전 연습")
            assert not errors
