"""Run different incorrect Python programs through the isolated classroom and both instructor UIs."""
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from classroom_https import ROOT
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401


def test_filter_three_zero_scores_and_follow_correction(classroom_tls, request):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Requires a local browser and the HTTPS classroom")
    from playwright.sync_api import expect, sync_playwright

    demo, _, session, teacher, base = classroom_tls
    web, api, course, _, pins, admin, bundles = session
    assignment = demo["publish"](teacher, base, course, admin)
    clients = [demo["connect"](web, api, course, key, pin, assignment) for key, pin in pins.items()]
    capture = os.environ.get("AUTOGRADE_CASE_REVIEW_PREVIEW")
    origin = web.public_base_url
    endpoint = "/instructor/api/v1/courses/" + course + "/results?"
    query = dict(assignment_id=assignment)
    receipts = {}
    for student, (kind, code) in zip(clients, (
        ("mismatch", b"print(-12345)\n"),
        ("runtime", b"n = int('classroom-demo-text')\nprint(n)\n"),
        ("overflow", b"print('x' * 70000)\n"),
    ), strict=True):
        sid, result = demo["submit"](student, assignment, bundles, code)
        assert result["score"] == 0
        receipts[kind] = sid

    data = teacher.request(endpoint + urlencode(query))
    first = next(item for item in data["case_insights"]["cases"] if item["index"] == 1)
    assert first["failure_reasons"] == dict(mismatch=1, runtime=1, timeout=0, overflow=1, unknown=0)
    assert "classroom-demo-text" not in json.dumps(data) and "-12345" not in json.dumps(data)
    path = base + "/assignments/" + assignment
    with sync_playwright() as p, p.chromium.launch(channel=channel, chromium_sandbox=True) as browser:
        context = browser.new_context(locale="ko-KR", ignore_https_errors=True, service_workers="block",
                                      viewport={"width": 1440, "height": 1000})
        context.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
        key, value = teacher.cookie.split("=", 1)
        context.add_cookies([dict(url=origin, name=key, value=value, secure=True, httpOnly=True)])
        page = context.new_page()
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
        page.goto(origin + path)
        group = page.get_by_test_id("case-reasons-1")
        expect(group).to_contain_text("실행 오류 1명")
        group.get_by_role("link", name="테스트 1 실행 오류 1명 보기").click()
        panel, row = page.get_by_test_id("case-insights"), page.get_by_test_id("result-row")
        for kind, sid in (("runtime", receipts["runtime"]), ("overflow", receipts["overflow"]),
                          ("mismatch", receipts["mismatch"])):
            button = page.get_by_test_id("case-" + kind + "-1")
            if kind != "runtime":
                button.click()
            expect(button).to_have_attribute("aria-pressed", "true")
            expect(page.get_by_test_id("case-reason-hint")).to_contain_text("지도 제안")
            expect(row).to_have_count(1)
            href = f"{base}/submissions/{sid}?assignment_id={assignment}&case_filter={kind}%3A1#review-case-1"
            expect(row.locator(f'a[href="{href}"]')).to_be_visible()
            expect(page.get_by_test_id("case-batch-guidance")).to_have_count(0)
            assert parse_qs(urlsplit(page.url).query)["case_filter"] == [kind + ":1"]
            if capture:
                panel.screenshot(path=str(Path(capture) / f"python-{kind}.png"))
            if kind == "overflow":
                page.set_viewport_size({"width": 360, "height": 800})
                page.emulate_media(color_scheme="dark")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if capture:
                    panel.screenshot(path=str(Path(capture) / "python-reason-dark.png"))
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.emulate_media(color_scheme="light")
        fallback = page.locator('footer details a[href*="legacy=1"]').get_attribute("href")
        assert parse_qs(urlsplit(fallback).query)["case_filter"] == ["mismatch:1"]
        saved = page.url
        page.goto(origin + fallback)
        review = page.locator("#case-review")
        expect(review).to_contain_text("줄바꿈")
        expect(review.locator("tbody tr")).to_have_count(1)
        expect(page.get_by_test_id("case-batch-guidance")).to_have_count(0)

        correct = (ROOT / "src/autograde/workshops/python_bicycle/instructor/solution.py").read_bytes()
        new, result = demo["submit"](clients[0], assignment, bundles, correct)
        assert result["score"] == 100 and new != receipts["mismatch"]
        page.goto(saved)
        expect(panel).to_contain_text("재제출로 만점 1명")
        expect(row).to_have_count(0)
        expect(page.get_by_test_id("case-mismatch-1")).to_have_count(0)
        expect(page.get_by_test_id("case-reason-hint")).to_have_count(0)
        page.get_by_test_id("case-filter-clear").click()
        expect(row).to_have_count(3)
        expect(page.get_by_test_id("case-resolved-1")).to_contain_text("1명")
        if capture:
            page.set_viewport_size({"width": 1440, "height": 1000})
            page.emulate_media(color_scheme="light")
            panel.screenshot(path=str(Path(capture) / "python-reason-corrected.png"))
        # Controlled, bounded delay in the isolated grader, only on one public case.
        slow = b"import time\nn = int(input())\nif n == 30:\n    time.sleep(3)\nprint(0)\n"
        delay, result = demo["submit"](clients[1], assignment, bundles, slow)
        assert delay != receipts["runtime"]
        result = teacher.request(endpoint + urlencode(dict(query, case_filter="timeout:1")))
        assert [r["submission_id"] for r in result["rows"]] == [delay]
        page.goto(origin + "/app?" + urlencode(dict(course_key=course, assignment_id=assignment, case_filter="timeout:1")))
        expect(page.get_by_test_id("case-timeout-1")).to_have_attribute("aria-pressed", "true")
        expect(page.get_by_test_id("case-reason-hint")).to_contain_text("종료 조건")
        expect(row).to_have_count(1)
        href = f"{base}/submissions/{delay}?assignment_id={assignment}&case_filter=timeout%3A1#review-case-1"
        expect(row.locator(f'a[href="{href}"]')).to_be_visible()
        if capture:
            panel.screenshot(path=str(Path(capture) / "python-timeout.png"))
        assert not errors, errors
