"""Teacher edits a Python draft in Chrome, then a synthetic student submits twice."""
import base64
import math
from pathlib import Path
import runpy
from time import monotonic

import pytest


def test_conflicting_cases_and_fractional_grades(request, isolated_image, isolated_runtime, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select --python-editor-browser chrome for this isolated authoring check")
    from playwright.sync_api import expect, sync_playwright
    from autograde.python_workshop import _addition
    demo = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        web, api, course, teacher, pins, admin, bundles = session
        origin = web.public_base_url
        draft = admin.create_python_workshop(course, creation_key="fractional-grading-01", preset="python-addition")
        key = draft["draft_id"]
        target = f"{origin}/courses/{course}/instructor/drafts/{key}"
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        errors = []

        def authorize(route):
            if not route.request.url.startswith(origin + "/"):
                return route.abort()
            route.continue_(headers={**route.request.headers, "Authorization": auth})

        with pw.chromium.launch(channel=channel) as browser:
            context = browser.new_context(locale="ko-KR", viewport={"width": 1280, "height": 900})
            context.route("**/*", authorize)
            page = context.new_page()
            page.set_default_timeout(6500)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            assert page.goto(target).ok
            form = page.locator("[data-form-kind=tests]")
            edit = page.get_by_text("테스트·배점 직접 편집", exact=True)
            edit.click()
            rows = form.locator("[data-case]:not([hidden])")
            negative = form.locator("[name=negative_score]")
            saved = page.locator("[data-saved-case-review]")
            repeat = form.locator("[data-case-repeat]")
            check = page.locator('form[action$="/checks"] button[type=submit]')
            expect(saved).to_contain_text("서로 다른 입력 2개")
            expect(repeat).to_be_hidden()
            # Copied tests may have intentional weights. Warn rather than deleting either.
            rows.last.locator("[data-case-copy]").click()
            expect(repeat).to_contain_text("합계 80점")
            expect(repeat).to_contain_text("같은 입력과 출력")
            page.once("dialog", lambda dialog: dialog.accept())
            rows.last.locator("[data-case-remove]").click()
            expect(repeat).to_be_hidden()
            form.locator("#test_0_input").fill("2 3")
            form.locator("#test_1_input").fill("2 3")
            expect(repeat).to_contain_text("예상 출력이 다릅니다")
            expect(repeat).to_contain_text("공개와 비공개")
            expect(repeat).not_to_contain_text("-9")
            repeat.get_by_role("link", name="케이스 2").click()
            expect(form.locator("#test_1_output")).to_be_focused()
            for width, scheme in [(375, "dark"), (1280, "light")]:
                page.set_viewport_size({"width": width, "height": 920})
                page.emulate_media(color_scheme=scheme)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                repeat.screenshot(path=tmp_path / f"editor-{width}.png")
            form.locator("button[type=submit]").click()
            expect(page.locator("[data-draft-revision]")).to_have_text("2")
            expect(saved).to_contain_text("서로 다른 입력 1개")
            expect(saved).to_contain_text("예상 출력이 다릅니다")
            expect(check).to_be_disabled()
            assert not admin.get_draft(course, key)["latest_check"]
            assert page.reload().ok
            expect(check).to_be_disabled()
            saved.screenshot(path=tmp_path / "saved-review.png")
            saved.get_by_role("link").click()
            expect(form).to_be_visible()
            form.locator("#test_1_input").fill("-10 1")
            expect(repeat).to_be_hidden()
            form.locator("#test_0_weight").fill("0.1")
            form.locator("#test_1_weight").fill("0.2")
            negative.fill("0.3")
            form.locator("button[type=submit]").click()
            expect(negative).to_be_focused()
            assert "배점 합계보다 낮아야" in negative.evaluate("el=>el.validationMessage")
            assert admin.get_draft(course, key)["revision"] == 2
            negative.fill("0.1")
            form.locator("button[type=submit]").click()
            expect(page.locator("[data-draft-revision]")).to_have_text("3")
            expect(saved).to_contain_text("공개 0.1점 · 비공개 0.2점")
            expect(saved.locator("[data-case-blocker]")).to_be_hidden()
            expect(check).to_be_enabled()
            assert not check.get_attribute("aria-describedby")
            saved.screenshot(path=tmp_path / "corrected-review.png")
            assert page.reload().ok
            expect(saved).to_contain_text("서로 다른 입력 2개")
            expect(saved).to_contain_text("공개 0.1점 · 비공개 0.2점")
            expect(check).to_be_enabled()
            page.locator("[name=trusted_code]").check()
            check.click()
            until = monotonic() + 90
            while monotonic() < until:
                current = admin.get_draft(course, key)
                if current["can_publish"]:
                    break
                job = current["latest_check"] or {}
                assert job.get("status") != "failed", job.get("message")
                page.wait_for_timeout(300)
            else:
                pytest.fail("Validation did not finish")
            assert page.goto(target).ok
            publish = page.locator('form[action$="/publish"]')
            publish.locator("[name=confirm]").check()
            publish.locator("button[type=submit]").click()
            expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
            assignment = admin.get_draft(course, key)["published_assignment_id"]
            assert assignment and not errors

        inputs = _addition()
        client = demo["connect"](web, api, course, "990001", pins["990001"], assignment,
                                 starter_source=inputs["starter.py"].encode())
        submissions = []
        for name, expected in [("negative.py", .1), ("solution.py", .3)]:
            sid, outcome = demo["submit"](client, assignment, bundles, inputs[name].encode())
            assert sid not in submissions
            submissions.append(sid)
            assert math.isclose(outcome["score"], expected)
            assert math.isclose(outcome["max_score"], .3)
            assert "-10 1" not in str(outcome)
