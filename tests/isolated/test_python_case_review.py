"""Synthetic, production Next.js and server-rendered case review across a real resubmission."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from classroom_https import ROOT
from python_class_load import exercise_python_class
from test_python_https_classroom import _export, classroom_tls, faculty  # noqa: F401


def _observe_class(channel, session, assignment, teacher, exercise):
    """Read the instructor portal while the real HTTPS clients submit twice."""
    from playwright.sync_api import expect, sync_playwright

    web, _, course, *_ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == '127.0.0.1'
    capture = os.environ.get("AUTOGRADE_CASE_REVIEW_PREVIEW")
    with sync_playwright() as pw, ThreadPoolExecutor(max_workers=1) as pool:
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            context = browser.new_context(locale="ko-KR", ignore_https_errors=True, service_workers="block",
                                          viewport={"width": 1360, "height": 920})
            context.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            name, value = teacher.cookie.split("=", 1)
            context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
            page = context.new_page()
            replies, errors = [], []
            page.on("pageerror", lambda _: errors.append("script"))
            page.on("response", lambda r: replies.append(r) if "/results?" in r.url else None)
            page.goto(origin + "/app?" + urlencode(dict(course_key=course, assignment_id=assignment)))
            summary = page.get_by_test_id("results-summary")
            expect(summary).to_contain_text("제출 학생 0명")
            pending = pool.submit(exercise)
            panel = page.get_by_test_id("grading-progress")
            # Read the value and max of the native progress control. Wait for
            # a partial wave and avoid mistaking enrollment changes for grades.
            partial = panel.locator("progress:not([value='0'])")
            expect(partial).to_be_visible(timeout=90000)
            if capture:
                panel.screenshot(path=Path(capture) / "faculty-class.png")
            expect(page.get_by_test_id("update-notice")).to_be_visible()
            expect(summary).to_contain_text("갱신 전 목록 요약")
            # Dispatch browser events during both waves, including the wait
            # before the deadline. The load harness has its own hard timeouts.
            while not pending.done():
                page.wait_for_timeout(250)
            result = pending.result()
            students = result["students"]
            # The initial and final wave have the same number of completions.
            # Compare against the current server version before applying it.
            endpoint = f"/instructor/api/v1/courses/{course}/results?"
            final = teacher.request(endpoint + urlencode(dict(assignment_id=assignment, progress_only=1)))
            with page.expect_response(lambda r: "progress_only=1" in r.url, timeout=20000) as checked:
                pass
            assert checked.value.json()["version"] == final["version"]
            expect(panel).to_contain_text(f"채점 완료 {students}건")
            expect(panel).to_contain_text("채점 대기 0건")
            expect(panel).to_contain_text("채점 중 0건")
            assert not errors and all(r.ok for r in replies)
            assert all("progress_only=1" in r.url for r in replies[1:])
            samples = [r.json() for r in replies[1:]]
            assert samples and all(not ({"rows", "summary", "assignments", "case_insights"} & row.keys()) for row in samples)
            counts = [row["grading_progress"] for row in samples]
            assert any(p["waiting"] and p["running"] and p["completed"] for p in counts)
            assert all(p["waiting"] + p["running"] + p["completed"] == p["submitted"] <= students for p in counts)
            full = teacher.request(endpoint + urlencode(dict(assignment_id=assignment)))
            assert full["grading_progress"] == final["grading_progress"]
            size = lambda obj: len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())
            print("Progress snapshots", len(samples), "final aggregate bytes", size(final),
                  "full page bytes", size(full), flush=True)
            page.get_by_test_id("update-notice").get_by_role("button", name="최신 결과 반영").click()
            expect(summary).to_contain_text(f"제출 학생 {students}명")
            expect(page.get_by_test_id("current-score").first).to_contain_text("100 / 100점")
            expect(page.get_by_test_id("previous-best").first).to_contain_text("60 / 100점")
            return result
        finally:
            browser.close()


def test_resolved_cohort_includes_every_published_student_once(classroom_tls, request):
    """The dashboard must page over the whole cohort, not aggregate one displayed page."""
    demo, _, session, teacher, base = classroom_tls
    _, _, course, _, _, admin, _ = session
    students = request.config.getoption("--classroom-size")
    due = datetime.now(timezone.utc) + timedelta(seconds=90)
    assignment = demo["publish"](teacher, base, course, admin, due_at=due.isoformat())
    def exercise():
        return exercise_python_class(session, assignment, connect=demo["connect"], students=students,
                                     concurrent_login=request.config.getoption("--classroom-concurrent-login"))
    browser = request.config.getoption("--python-editor-browser")
    report = _observe_class(browser, session, assignment, teacher, exercise) if browser else exercise()
    path = f"/instructor/api/v1/courses/{course}/results?"
    query = dict(assignment_id=assignment, page_size=13, case_filter="resolved:3")
    ids = set()
    for page in range(1, (students + 12) // 13 + 1):
        data = teacher.request(path + urlencode({**query, "page": page}))
        assert data["total"] == students
        assert data["version"] == query.setdefault("version", data["version"])
        summary = data["case_insights"]
        assert summary["total"] == summary["improved"] == summary["perfect"] == students
        for case in summary["cases"]:
            assert case["compared"] == students
            assert case["resolved"] == (students if case["index"] in (3, 4) else 0)
            assert not case["regressed"] and not case["repeated"]
        for row in data["rows"]:
            assert row["submission_id"] not in ids and row["submission_count"] == 2
            assert row["score"] == 100 and row["previous_best"]["score"] == 60
            ids.add(row["submission_id"])
    assert len(ids) == students
    for kind in ("repeated", "regressed", "failed"):
        assert teacher.request(path + urlencode({**query, "case_filter": kind + ":3"}))["total"] == 0
    _export(teacher, base, submitted=students, missing=3)
    print("Verified paginated comparison", json.dumps(report, sort_keys=True), flush=True)


def _project(page, release, screenshot, expected, *, check_switch=False):
    """Only share the new tab. The student's row must stay in the originating tab."""
    from playwright.sync_api import expect

    entry = page.get_by_test_id("case-teach")
    expect(entry).to_be_visible()
    original = page.url
    with page.expect_popup() as opened:
        entry.click()
    lecture = opened.value
    try:
        lecture.wait_for_load_state()
        assert lecture.url == f"{release}/teach/{expected}"
        assert lecture.evaluate("window.opener === null && document.referrer === ''")
        assert not lecture.locator("script,form,table,input,iframe").count()
        assert not re.search(r"99000[1-3]|bsub_|시연 교수자|최고점|csrf|학생 명단", lecture.content())
        expect(lecture.get_by_test_id("lesson-topic")).to_contain_text("무료 시간을 단 1분")
        expect(lecture.get_by_test_id("lesson-input")).to_have_text("31")
        hint = lecture.get_by_test_id("lesson-hint")
        output = lecture.get_by_test_id("lesson-output")
        expect(output.locator("pre")).not_to_be_visible()
        expect(hint.locator("p")).not_to_be_visible()
        hint.locator("summary").press("Enter")
        expect(hint.locator("p")).to_be_visible()
        if screenshot and check_switch:
            lecture.screenshot(path=str(Path(screenshot) / "teaching-topic.png"), full_page=True)
        output.locator("summary").click()
        expect(output.locator("pre")).to_have_text("500")
        if check_switch:
            for width in (320, 375, 390, 768, 1024, 1280):
                lecture.set_viewport_size({"width": width, "height": 800})
                assert lecture.evaluate("document.documentElement.scrollWidth <= innerWidth")
            lecture.get_by_role("link", name="평가 요소 4").click()
            expect(lecture.get_by_test_id("lesson-topic")).to_contain_text("여러 구간")
            expect(lecture.get_by_test_id("lesson-input")).to_have_count(0)
            expect(lecture.get_by_test_id("lesson-output")).to_have_count(0)
            assert "2000" not in lecture.locator("main").inner_text()
            assert "세 구간을 채운 뒤" not in lecture.content()
            lecture.emulate_media(color_scheme="dark")
            lecture.get_by_test_id("lesson-hint").locator("summary").click()
            expect(lecture.get_by_test_id("lesson-hint")).to_contain_text("40분과 41분")
            if screenshot:
                lecture.screenshot(path=str(Path(screenshot) / "teaching-guide.png"), full_page=True)
            lecture.go_back()
            expect(lecture.get_by_test_id("lesson-topic")).to_contain_text("무료 시간을 단 1분")
    finally:
        lecture.close()
    assert page.url == original


def _project_precheck(page, release, screenshot):
    """Use the selected student's cohort to open a completely synthetic lesson."""
    from playwright.sync_api import expect

    entry = page.get_by_test_id("precheck-teach")
    expect(entry).to_have_accessible_name("문법 점검 예시 열기")
    original = page.url
    with page.expect_popup() as opened:
        entry.click()
    lecture = opened.value
    try:
        lecture.wait_for_load_state()
        assert lecture.url == release + "/teach/precheck"
        assert lecture.evaluate("window.opener === null && document.referrer === ''")
        assert not lecture.locator("script,form,table,iframe,a").count()
        assert not re.search(r"99000[1-3]|bsub_|시연 교수자|최고점|csrf|학생 명단|if True|무료 시간을", lecture.content())
        topics = lecture.get_by_test_id("python-precheck")
        expect(topics).to_be_visible()
        current = topics.locator("article:visible")
        expect(current).to_have_count(1)
        correction = current.locator("details pre")
        expect(correction).not_to_be_visible()
        current.get_by_text("힌트 보기", exact=True).press("Enter")
        expect(current.locator("details[open] p")).to_be_visible()
        current.get_by_text("수정 예시 보기", exact=True).click()
        expect(correction).to_contain_text("if n > 5:")
        if screenshot:
            lecture.screenshot(path=str(Path(screenshot) / "python-precheck.png"), full_page=True)
        lecture.set_viewport_size({"width": 320, "height": 780})
        lecture.emulate_media(color_scheme="dark")
        for label in ("들여쓰기", "괄호", "제출 파일"):
            topics.get_by_text(label, exact=True).click()
            expect(topics.get_by_role("radio", name=label)).to_be_checked()
            expect(current).to_have_count(1)
            expect(correction).not_to_be_visible()
            current.get_by_text("수정 예시 보기", exact=True).click()
            expect(correction).to_be_visible()
            assert lecture.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        lecture.close()
    assert page.url == original


def _case_link(listing, base, receipt):
    target = f'{base}/submissions/{receipt}'
    return listing.locator(f'a[href="{target}#review-case-3"], a[href^="{target}?assignment_id="][href$="#review-case-3"]')


def _follow_case_link(page, listing, base, receipt, status):
    """A specific test should be in view even when its whole group starts collapsed."""
    from playwright.sync_api import expect

    origin = page.url
    link = _case_link(listing, base, receipt)
    link.click()
    target = page.get_by_test_id("submission-feedback").locator("#review-case-3")
    expect(target).to_be_visible()
    expect(target).to_be_in_viewport()
    destination = urlsplit(page.url)
    assert destination.path == f"{base}/submissions/{receipt}"
    assert destination.fragment == "review-case-3"
    source = urlsplit(origin)
    if source.path == "/app":
        expected = parse_qs(source.query)
        expected.pop("course_key")
        assert parse_qs(destination.query) == expected
        expect(page.locator("[data-parent-link]")).to_have_attribute("href", source.path + "?" + source.query)
    item = page.locator("details.review-item[open]").filter(has=page.locator("#review-case-3"))
    expect(item.locator("summary")).to_contain_text("테스트 3")
    expect(item.locator("summary .review-tag")).to_have_text(status)
    if status != "실패":
        expect(page.locator("details.review-group[open] #review-case-3")).to_be_visible()
    expect(target).to_contain_text("무료 시간을 단 1분")
    expect(page.locator("body")).to_contain_text("main.py")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.go_back()
    expect(link).to_be_visible()
    assert page.url == origin


def test_instructor_case_review(classroom_tls, request):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Requires a local browser and the HTTPS classroom")
    from playwright.sync_api import sync_playwright, expect

    demo, _, session, teacher, base = classroom_tls
    web, api, course, _, pins, admin, bundles = session
    assignment = demo["publish"](teacher, base, course, admin)
    clients = [demo["connect"](web, api, course, student, pin, assignment) for student, pin in pins.items()]
    partial, blocked, improved = clients
    examples = ROOT / "src/autograde/workshops/python_bicycle/instructor"
    wrong = (examples / "partial.py").read_bytes()
    correct = (examples / "solution.py").read_bytes()
    sid, result = demo["submit"](partial, assignment, bundles, wrong)
    assert result["score"] == 60
    stop, result = demo["submit"](blocked, assignment, bundles, b"if True\n    print(0)\n")
    assert result["score"] == 0
    demo["submit"](improved, assignment, bundles, wrong)
    fixed, _ = demo["submit"](improved, assignment, bundles, correct)
    origin = web.public_base_url
    release = origin + base + "/assignments/" + assignment
    screenshot = os.environ.get("AUTOGRADE_CASE_REVIEW_PREVIEW")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            context = browser.new_context(locale="ko-KR", ignore_https_errors=True, service_workers="block",
                                          viewport={"width": 1360, "height": 920})
            context.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            name, value = teacher.cookie.split("=", 1)
            context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
            page = context.new_page()
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda _: errors.append("pageerror"))
            page.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            page.goto(release)
            expect(page.get_by_test_id("precheck-teach")).to_have_attribute(
                "href", f"{base}/assignments/{assignment}/teach/precheck")
            _project(page, release, screenshot, 3)
            link = page.get_by_role("link", name="테스트 3 실패 1명 보기")
            expect(link).to_be_visible()
            route = link.get_attribute("href")
            assert parse_qs(urlsplit(route).query) == {"assignment_id": [assignment], "case_filter": ["failed:3"]}
            link.click()
            row = page.get_by_test_id("result-row")
            expect(row).to_have_count(1)
            assert urlsplit(page.url).path == "/app"
            expect(_case_link(row, base, sid)).to_be_visible()
            expect(row.get_by_test_id("submission-download")).to_have_attribute("href", f"{base}/submissions/{sid}/download.zip")
            expect(page.get_by_test_id("case-failed-3")).to_have_attribute("aria-pressed", "true")
            panel = page.get_by_test_id("case-insights")
            expect(panel).to_contain_text("재제출로 만점 1명")
            expect(_case_link(row, base, sid)).to_be_in_viewport()
            _project(page, release, screenshot, 3, check_switch=True)
            expect(page.get_by_test_id("case-failed-3")).to_have_attribute("aria-pressed", "true")
            if screenshot:
                page.screenshot(path=str(Path(screenshot) / "instructor-cases.png"))
                page.screenshot(path=str(Path(screenshot) / "dashboard.png"), full_page=True)
            page.get_by_test_id("case-blocked-3").click()
            expect(_case_link(row, base, stop)).to_be_visible()
            expect(row).to_have_count(1)
            _follow_case_link(page, row, base, stop, "미검사")
            page.go_back()
            expect(_case_link(row, base, sid)).to_be_visible()
            page.set_viewport_size({"width": 360, "height": 780})
            page.emulate_media(color_scheme="dark")
            expect(panel).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if screenshot:
                panel.screenshot(path=str(Path(screenshot) / "mobile-cases.png"))
            page.get_by_test_id("case-filter-clear").click()
            expect(row).to_have_count(3)
            expect(row.locator(f'a[href="{base}/submissions/{sid}?assignment_id={assignment}"]')).to_be_visible()
            fallback = page.locator('footer details a[href*="legacy=1"]').get_attribute("href")
            assert parse_qs(urlsplit(fallback).query) == {"assignment_id": [assignment], "legacy": ["1"]}
            page.get_by_test_id("case-failed-3").click()
            expect(row).to_have_count(1)
            fallback = page.locator('footer details a[href*="legacy=1"]').get_attribute("href")
            assert parse_qs(urlsplit(fallback).query)["case_filter"] == ["failed:3"]
            page.goto(origin + fallback)
            review = page.locator("#case-review")
            expect(review.locator("tbody tr")).to_have_count(1)
            _project(page, release, screenshot, 3)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if screenshot:
                review.screenshot(path=str(Path(screenshot) / "legacy-cases.png"))
            _follow_case_link(page, review, base, sid, "실패")
            page.goto(origin + route)
            original = _case_link(row, base, sid)
            expect(original).to_be_visible()
            fresh, result = demo["submit"](partial, assignment, bundles, correct)
            assert fresh != sid and result["score"] == 100
            notice = page.get_by_test_id("update-notice")
            expect(notice).to_be_visible(timeout=16000)
            expect(original).to_be_visible()
            expect(row.get_by_test_id("submission-download")).to_have_attribute("href", f"{base}/submissions/{sid}/download.zip")
            expect(panel).to_contain_text("재제출로 만점 1명")
            notice.get_by_role("button", name="최신 결과 반영").click()
            expect(page.get_by_test_id("case-filter-clear")).to_be_visible()
            expect(page.get_by_test_id("result-row")).to_have_count(0)
            expect(panel).to_contain_text("재제출로 만점 2명")
            expect(notice).not_to_be_visible()
            expect(page.get_by_test_id("case-resolved-3")).to_contain_text("2명")
            page.goto(origin + route + "&legacy=1")
            expect(review).to_contain_text("해당하는 공개 결과가 없습니다")
            # The second learner submitted a real syntax error. A correction
            # removes the last current precheck failure, including stale URLs.
            page.goto(origin + urlsplit(route).path + "?" + urlencode(
                dict(assignment_id=assignment, case_filter="precheck")))
            expect(page.get_by_test_id("case-precheck")).to_have_attribute("aria-pressed", "true")
            expect(row).to_have_count(1)
            expect(row.locator(f'a[href="{base}/submissions/{stop}?assignment_id={assignment}&case_filter=precheck"]')).to_be_visible()
            page.set_viewport_size({"width": 1320, "height": 960})
            page.emulate_media(color_scheme="light")
            _project_precheck(page, release, screenshot)
            repaired, result = demo["submit"](blocked, assignment, bundles, correct)
            assert repaired != stop and result["score"] == 100
            page.reload()
            expect(panel).to_contain_text("재제출로 만점 3명")
            expect(row).to_have_count(0)
            expect(page.get_by_test_id("precheck-teach")).to_have_count(0)
            page.get_by_test_id("case-filter-clear").click()
            expect(row).to_have_count(3)
            expect(page.get_by_test_id("precheck-teach")).to_have_count(0)
            assert page.goto(release + "/teach/precheck").status == 404
            expect(page.get_by_test_id("python-precheck")).to_have_count(0)
            assert not page.locator("script,form,table").count()
            # Exercise real graded transitions on the same test. Only one learner
            # in each group, despite two of them having identical final scores.
            regressed, result = demo["submit"](partial, assignment, bundles, wrong + b"\n# changed\n")
            assert result["score"] == 60
            demo["submit"](blocked, assignment, bundles, wrong)
            repeated, result = demo["submit"](blocked, assignment, bundles, wrong + b"\n# retry\n")
            assert result["score"] == 60
            page.goto(release)
            changes = page.get_by_test_id("case-comparison-3")
            expect(changes).to_contain_text("직전과 비교 3명")
            if screenshot:
                page.locator("#case-insights").screenshot(path=str(Path(screenshot) / "assignment-comparison.png"))
            changes.get_by_role("link", name="테스트 3 실패 → 통과 1명 보기").click()
            expect(page.get_by_test_id("case-resolved-3")).to_have_attribute("aria-pressed", "true")
            expect(_case_link(row, base, fixed)).to_be_visible()
            expect(row).to_have_count(1)
            expect(changes).to_contain_text("직전 제출과 비교 3명")
            _follow_case_link(page, row, base, fixed, "통과")
            if screenshot:
                panel.screenshot(path=str(Path(screenshot) / "retry-groups.png"))
            for kind, latest in (("repeated", repeated), ("regressed", regressed)):
                page.get_by_test_id(f"case-{kind}-3").click()
                expect(_case_link(row, base, latest)).to_be_visible()
                expect(row).to_have_count(1)
                expect(page.get_by_test_id(f"case-{kind}-3")).to_have_attribute("aria-pressed", "true")
                assert parse_qs(urlsplit(page.url).query)["case_filter"] == [f"{kind}:3"]
            page.set_viewport_size({"width": 320, "height": 780})
            page.emulate_media(color_scheme="dark")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if screenshot:
                panel.screenshot(path=str(Path(screenshot) / "retry-groups-narrow.png"))
            href = page.locator('footer details a[href*="legacy=1"]').get_attribute("href")
            page.goto(origin + href)
            expect(review).to_contain_text("직전 제출")
            expect(_case_link(review, base, regressed)).to_be_visible()
            _project(page, release, screenshot, 3)
            page.goto(release)
            expect(changes).to_contain_text("연속 실패 1명")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.goto(origin + route.replace("failed%3A3", "failed%3A50"))
            expect(page.get_by_test_id("case-filter-clear")).to_be_visible()
            expect(page.get_by_test_id("case-teach")).to_have_count(0)
            expect(row).to_have_count(0)
            page.goto(origin + route.replace("failed%3A3", "failed%3A50") + "&legacy=1")
            expect(review).to_contain_text("선택한 테스트가 없거나")
            expect(page.get_by_test_id("case-teach")).to_have_count(0)
            assert not errors, errors
            print("Verified 3 synthetic learners, case filters, pinned source, mobile, resubmission and legacy fallback")
        finally:
            browser.close()
