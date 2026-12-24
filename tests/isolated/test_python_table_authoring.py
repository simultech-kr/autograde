"""A pasted grading table through real teacher validation and two graded submissions."""
import base64
from pathlib import Path
import runpy

import pytest

from test_python_teacher_browser import (
    PARTIAL,
    SOLUTION,
    STARTER,
    check_student_practice,
    validate_and_publish,
)


ROOT = Path(__file__).resolve().parents[2]
EVALUATION = "음수 결과를 그대로 출력하는지 확인합니다."
HINT = "합이 음수인 경우의 부호를 확인하세요."


def test_pasted_cases_reach_grading_only_after_teacher_review(request, isolated_image, isolated_runtime):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import expect, sync_playwright

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        web, api, course, teacher, pins, admin, bundles = session
        draft = admin.create_draft(course, mode="direct", language="python", title="부호가 있는 두 정수의 합",
                                   description="공백으로 구분한 정수 두 개를 입력받고 합을 한 줄에 출력하세요.")
        key = draft["draft_id"]
        draft = admin.save_python_sources(course, key, draft["revision"], "starter", {"starter": STARTER})
        draft = admin.save_python_sources(course, key, draft["revision"], "grading",
                                          {"solution": SOLUTION, "negative": PARTIAL})
        origin = web.public_base_url
        path = f"{origin}/courses/{course}/instructor/drafts/{key}"
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        posts, errors = [], []

        def local_only(route):
            if not route.request.url.startswith(origin + "/"):
                return route.abort()
            if route.request.method == "POST":
                posts.append(route.request.url)
            route.continue_(headers={**route.request.headers, "Authorization": auth})

        with pw.chromium.launch(channel=channel, headless=True) as browser:
            context = browser.new_context(locale="ko-KR")
            context.route("**/*", local_only)
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(7000)
            assert page.goto(path).ok
            form = page.locator("form[data-form-kind=tests]")
            batch = form.locator("details[data-case-batch]")
            batch.locator("summary").click()
            expect(batch.locator("[data-batch-newline]")).to_be_checked()
            # The first input cell includes a literal newline, as copied from a spreadsheet.
            # The second input is a plain cell. Only the two outputs should gain a newline.
            source = batch.locator("textarea[data-batch-source]")
            source.fill('기본 덧셈\t"2 3\n"\t5\t60\t\t\n'
                        f'부호 확인\t-10 1\t-9\t40\t{EVALUATION}\t{HINT}\n')
            preview = batch.locator("[data-batch-preview]")
            expect(preview).to_be_visible()
            expect(preview).to_contain_text("학생 공개 · " + EVALUATION)
            expect(preview).to_contain_text("실패 시 공개 · " + HINT)
            expect(batch.locator("[data-batch-status]")).to_contain_text("비공개 2개")
            expect(form.locator("[name=test_0_title]")).to_have_value("")
            batch.locator("[data-batch-apply]").click()
            expect(source).to_have_value("")
            expect(preview).to_be_empty()
            rows = form.locator("[data-case]:not([hidden])")
            expect(rows).to_have_count(2)
            expect(rows.locator("input[type=checkbox]:checked")).to_have_count(0)
            expect(form.locator("[name=test_0_input]")).to_have_value("2 3\n")
            expect(form.locator("[name=test_1_input]")).to_have_value("-10 1")
            expect(form.locator("[name=test_0_output]")).to_have_value("5\n")
            expect(form.locator("[name=test_1_output]")).to_have_value("-9\n")
            assert not posts and not admin.get_draft(course, key)["tests"]

            if not rows.first.evaluate("row => row.open"):
                rows.first.locator("summary").click()
            rows.first.locator("[name=test_0_public]").check()
            rows.first.locator("[name=test_0_practice]").check()
            form.locator("[name=negative_score]").fill("60")
            form.locator("button[type=submit]").click()
            expect(page.locator("[data-draft-revision]")).to_have_text(str(draft["revision"] + 1))
            assert posts == [path]
            saved = admin.get_draft(course, key)
            public, private = saved["tests"]
            assert public["public"] and public["practice"] and public["weight"] == 60
            assert not private["public"] and not private.get("practice") and private["weight"] == 40
            assert private["evaluation"] == EVALUATION and private["hint"] == HINT
            assert saved["negative_score"] == 60 and saved["max_score"] == 100
            assignment = validate_and_publish(page, path, course, key, admin)
            assert not errors

        client = demo["connect"](web, api, course, "990001", pins["990001"], assignment,
                                 starter_source=STARTER.encode())
        check_student_practice(client, assignment)
        first, partial = demo["submit"](client, assignment, bundles, PARTIAL.encode())
        failed = partial["rubric"]["case_2"]
        assert partial["score"] == 60 and failed["status"] == "failed"
        assert EVALUATION in failed["feedback"] and HINT in failed["hint"]
        last, solved = demo["submit"](client, assignment, bundles, SOLUTION.encode())
        assert last != first and solved["score"] == 100 and solved["previous_best"]["score"] == 60
        passed = solved["rubric"]["case_2"]
        assert passed["status"] == "passed" and EVALUATION in passed["feedback"]
        assert HINT not in passed.get("hint", "")
        for result in (partial, solved):
            assert "-10 1" not in str(result) and "부호 확인" not in str(result)
            assert "-9" not in str(result["rubric"]["case_2"])
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))
