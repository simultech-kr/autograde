"""Choose a built-in exercise, then distinguish a syntax error from a failed test."""
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import time
from urllib.parse import urlsplit

import pytest


ROOT = Path(__file__).resolve().parents[2]
SIGNAL = ROOT / "examples/python-workshop/lessons/02-signal"


def _create_and_publish(page, root, admin, course, tmp_path, expect):
    assert page.goto(root + "/assignments/new").ok
    expect(page.locator("[data-workshop]")).to_have_count(5)
    entry = page.locator('[data-workshop="python-02-signal"]')
    entry.locator("summary").click()
    expect(entry).to_contain_text("70 이상")
    expect(entry.locator("code")).to_have_text(["5\n75 70 99 62 35", "3"])
    assert "86 92 74 30 73 89 43" not in page.content()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert entry.locator("pre").first.evaluate("""el => {
        const text = document.createRange();
        text.selectNodeContents(el.querySelector("code"));
        const visibleLines = [...text.getClientRects()].filter(r => r.width > 0);
        return new Set(visibleLines.map(r => r.top)).size === 2 && el.scrollWidth <= el.clientWidth;
    }""")
    entry.screenshot(path=tmp_path / "lesson.png")
    page.set_viewport_size({"width": 1280, "height": 900})
    page.locator(".assignment-workshop").screenshot(path=tmp_path / "selection.png")
    entry.get_by_role("button", name="이 실습으로 초안 만들기").click()
    page.wait_for_url("**/drafts/*")
    path = urlsplit(page.url).path
    draft_id = path.rsplit("/", 1)[1]
    assert not admin.get_draft(course, draft_id)["published_assignment_id"]
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        draft = admin.get_draft(course, draft_id)
        check = draft["latest_check"]
        if check and check["status"] not in ("queued", "running"):
            break
        page.wait_for_timeout(200)
    assert draft["can_publish"], check
    assert [case["score"] for case in check["details"]["cases"]] == [100, 60]
    assert page.goto(root + "/drafts/" + draft_id).ok
    publish = page.locator('form[action$="/publish"]')
    expect(publish.locator("[name=confirm]")).not_to_be_checked()
    publish.locator("[name=confirm]").check()
    publish.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    return admin.get_draft(course, draft_id)["published_assignment_id"]


def _open_receipt(page, listing, sid, expect, focus=None):
    fragment = f"#review-case-{focus}" if focus else ""
    listing.locator(f'a[href$="/submissions/{sid}{fragment}"]').click()
    assert urlsplit(page.url).path.endswith("/submissions/" + sid)
    if focus:
        expect(page.locator(fragment)).to_be_in_viewport()
    feedback = page.get_by_test_id("submission-feedback")
    expect(feedback).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert feedback.evaluate("el => el.scrollWidth <= el.clientWidth")
    # Only the public evaluation and hints can be reused for private tests.
    # The fourth answer (3) also occurs in a public example.
    body = page.content()
    for private in ("성공 기록 한 개", "떨어진 두 구간", "마지막 구간의 역전",
                    "86 92 74 30 73 89 43", "76 41 71 82 97 70"):
        assert private not in body
    text = feedback.text_content()
    assert not re.search(r"예상 출력\s*[:：]?\s*[14](?!\d)", text)
    assert len(re.findall(r"예상 출력\s*[:：]?\s*3(?!\d)", text)) <= 1
    assert not re.search(r"입력\s*[:：]?\s*1\s+81(?!\d)", text)
    return feedback


def _follow_syntax_error(page, feedback, expect):
    expect(feedback).to_contain_text("문법 검사")
    expect(feedback).to_contain_text("콜론", use_inner_text=True)
    link = feedback.get_by_role("link", name="main.py:1:8")
    expect(link).to_be_visible()
    previous = urlsplit(page.url).path
    link.click()
    line = page.locator("#source-line-1")
    expect(line).to_be_in_viewport()
    expect(line).to_be_focused()
    assert urlsplit(page.url).path == previous
    assert urlsplit(page.url).fragment == "source-line-1"
    expect(line).to_contain_text("if True")


def test_signal_syntax_error_partial_then_full_credit(isolated_image, isolated_runtime, request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import expect, sync_playwright

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        web, api, course, teacher, pins, admin, bundles = session
        origin = web.public_base_url
        root = origin + f"/courses/{course}/instructor"
        browser = pw.chromium.launch(channel=channel, headless=True)
        context = browser.new_context(locale="ko-KR", viewport={"width": 320, "height": 880},
                                      http_credentials=dict(origin=origin, username="instructor", password=teacher))
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/")
                      else route.abort())
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        page.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
        page.set_default_timeout(8000)
        assignment = _create_and_publish(page, root, admin, course, tmp_path, expect)
        release = root + "/assignments/" + assignment
        client = demo["connect"](web, api, course, "990003", pins["990003"], assignment,
                                 starter_source=(SIGNAL / "starter.py").read_bytes())
        sid, syntax = demo["submit"](client, assignment, bundles, b"if True\n    print(1)\n")
        assert syntax["score"] == 0 and not syntax["previous_best"]
        assert page.goto(release).ok
        alert = page.get_by_test_id("precheck-failed")
        expect(alert).to_contain_text("main.py")
        expect(page.get_by_test_id("case-teach")).to_have_count(0)
        page.locator("#case-insights").screenshot(path=tmp_path / "precheck.png")
        alert.get_by_role("link", name="실행 전 점검 실패 1명 보기").click()
        review = page.locator("#case-review")
        expect(review).to_contain_text("최신 공개 결과 기준 · 1명")
        expect(review).to_contain_text("990003")
        filtered = page.url
        page.set_viewport_size({"width": 320, "height": 880})
        feedback = _open_receipt(page, review, sid, expect)
        workbench = page.locator(".review-workbench")
        workbench.screenshot(path=tmp_path / "feedback.png")
        _follow_syntax_error(page, feedback, expect)
        page.set_viewport_size({"width": 1280, "height": 900})
        partial_id, partial = demo["submit"](client, assignment, bundles, (SIGNAL / "negative.py").read_bytes())
        assert partial["score"] == 60 and partial["previous_best"]["score"] == 0
        assert page.goto(filtered).ok
        expect(review).to_contain_text("최신 공개 결과 기준 · 0명")
        assert page.goto(release).ok
        expect(alert).to_have_count(0)
        expect(page.get_by_test_id("case-teach")).to_be_visible()
        page.locator("#case-insights").screenshot(path=tmp_path / "partial.png")
        page.get_by_role("link", name="테스트 4 실패 1명 보기").click()
        correction = _open_receipt(page, review, partial_id, expect, 4)
        expect(correction.locator(".review-counts")).to_have_text("테스트 5개 · 실패 2 · 통과 3")
        hint = "실패한 시점에 현재 구간 길이를 0으로 돌렸나요?"
        expect(correction).to_contain_text("테스트 4")
        expect(correction).to_contain_text("출력이 요구사항과 다릅니다")
        expect(correction).to_contain_text(hint, use_inner_text=True)
        expect(correction).not_to_contain_text("main.py:1:8")
        workbench.screenshot(path=tmp_path / "correction.png")
        solved_id, solved = demo["submit"](client, assignment, bundles, (SIGNAL / "solution.py").read_bytes())
        assert solved["score"] == 100 and solved["previous_best"]["score"] == 60
        assert page.goto(release).ok
        improved = page.locator("#case-insights dl > div").filter(has_text="재제출로 만점 달성")
        expect(improved.locator("dd")).to_have_text("1명")
        expect(alert).to_have_count(0)
        page.locator("#case-insights").screenshot(path=tmp_path / "fixed.png")
        page.get_by_role("link", name="테스트 4 실패 → 통과 1명 보기").click()
        resolved = _open_receipt(page, review, solved_id, expect, 4)
        expect(resolved.locator(".review-counts")).to_have_text("테스트 5개 · 통과 5")
        expect(resolved).to_contain_text(re.compile("통과|만점"))
        expect(resolved).not_to_contain_text(hint)
        expect(resolved).not_to_contain_text("main.py:1:8")
        workbench.screenshot(path=tmp_path / "resolved.png")
        # The timeline must show feedback and source for the selected receipt,
        # even when the student's most recent submission scored full marks.
        history = page.locator("details").filter(has_text="동일 과제 제출 이력")
        if not history.evaluate("el => el.open"):
            history.locator("summary").click()
        earlier = _open_receipt(page, history, sid, expect)
        expect(earlier).not_to_contain_text(hint)
        expect(page.get_by_role("link", name="최신 제출 보기")).to_have_attribute("href", re.compile("/" + solved_id + "$"))
        _follow_syntax_error(page, earlier, expect)
        # Deliberately exclude all identifiers, request data and paths to the
        # temporary classroom. The offline tour uses these three public responses.
        sample = [{k: result[k] for k in ("score", "max_score", "rubric", "diagnostics")}
                  for result in (syntax, partial, solved)]
        record = tmp_path / "lesson-results.json"
        record.write_text(
            json.dumps(sample, sort_keys=True, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        assert not errors
        browser.close()
    # Rebuild the presentation from the isolated grading run. No live student
    # record may be substituted, even by a change in the API response shape.
    workshop = ROOT / "examples/python-workshop"
    walkthrough = runpy.run_path(str(workshop / "build_feedback_walkthrough.py"))
    presenter = runpy.run_path(str(workshop / "build_presenter.py"))
    assert sha256(walkthrough["render"](record)).hexdigest() == presenter["FEEDBACK_SHA256"]
