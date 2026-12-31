"""Run the real Next.js student UI on loopback with synthetic student responses."""
import argparse
import json
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


START = "2026-10-30T03:00:00Z"
TICK = "2026-10-30T03:00:15Z"
COURSE = "/student/api/course/come2201"
REPORT = COURSE + "/assignments/assignment_01/report"
SEAT = "20260001"
AUTH = dict(csrf="synthetic_csrf", api_base_url="https://example.test:20000")
GROUP = dict(course_key="come2201", code="COME2201", name="실습 모의 수업", section="01",
             status="matched", request_status="matched", enrolled=True, eligible=True, can_withdraw=False)


def snapshot(graded, updated):
    task = dict(assignment_id="assignment_01", assignment_key="week03", title="신호 측정")
    rows = []
    if graded:
        rows.append(dict(**task, submission_id="receipt_01", received_at="2026-10-30T02:59:50Z",
                         code_version="b" * 64, version=1, max_score=10, state="published" if updated else "running",
                         published_at=TICK if updated else None, score=10 if updated else None))
    task.update(environment_package="python-3.12", practice_zip=True, report_enabled=True,
                due_at="2026-10-30T03:10:00Z" if graded else TICK, opens_at=None, accepted_at=None)
    return dict(**AUTH, student_key=SEAT, course=GROUP, server_time=TICK if updated else START,
                links={"assignments": "/courses/come2201/assignments"},
                overview=dict(assignments=[task], latest=rows, history=rows, assignments_truncated=False,
                              latest_truncated=False, history_truncated=False, limit=100))


def fixture(path, graded, updated):
    if path == COURSE:
        return snapshot(graded, updated)
    if path == "/student/api/bootstrap":
        return dict(**AUTH, authenticated=True, student=dict(student_key=SEAT, verified=True), courses=[GROUP],
                    expires_at="2026-10-30T03:10:00Z", server_time=START)
    if path == REPORT:
        return dict(student_key=SEAT, course_key="come2201", assignment_id="assignment_01",
                    schema_version=1, editable=True, title="신호 측정", template_version=1,
                    head="", commit="", history=[], submissions=[],
                    blocks=[dict(id="part_0", title="목적", prompt="목표를 적으세요.", markdown="",
                                 required=True, evidence=None)])
    if path == "/student/api/privacy":
        keys = "version title purpose items retention choice withdrawal scope contact".split()
        policy = {name: "synthetic " + name for name in keys}
        return dict(student_key=SEAT, csrf=AUTH["csrf"], policy=policy,
                    consents=[dict(student_key=SEAT, course_key="come2201", course_name=GROUP["name"],
                                   decision="declined", revision=1, updated_at=START,
                                   research_allowed=False, history=[], policy=policy)])
    return None


def check(browser, origin, scenario, width):
    graded = scenario == "graded"
    scores = scenario == "scores"
    posts, errors = [], []
    updated = False

    def serve(route):
        req = route.request
        path = urlsplit(req.url).path
        if not req.url.startswith(origin + "/"):
            errors.append("external request")
            return route.abort()
        if req.method == "GET" and (path == "/app/student" or path.startswith("/app/_next/")):
            return route.continue_()
        if req.method == "POST":
            posts.append(parse_qs(req.post_data or "").get("action", [None])[0])
        result = fixture(path, graded, updated)
        if result is None or req.method != ("POST" if path == REPORT else "GET"):
            errors.append("unexpected request")
            return route.abort()
        return route.fulfill(json=dict(ok=True, result=result))

    with browser.new_context(viewport=dict(width=width, height=800), locale="ko-KR", service_workers="block") as ctx:
        ctx.route("**/*", serve)
        page = ctx.new_page()
        page.set_default_timeout(6000)
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        page.clock.install(time="2026-10-30T02:59:00Z")
        page.clock.pause_at(START)
        page.goto(origin + "/app/student?course_key=come2201" + ("&view=scores" if scores else ""))
        selector = page.locator('select:has(option[value="open"])')
        choice = "pending" if graded else "open"
        if not scores:
            selector.select_option(choice)
        opener = page.get_by_test_id("score-report-open" if scores else "report-open")
        opener.click()
        field = page.get_by_test_id("report-markdown")
        expect(field).to_be_editable()
        # Type 1 s before the first course poll, inside the 1.4 s autosave delay.
        page.clock.fast_forward(14_000)
        draft = "저장 전 관찰 기록"
        field.fill(draft)
        updated = True
        with page.expect_response(origin + COURSE):
            page.clock.fast_forward(1_000)
        if graded:
            expect(page.locator("[data-assignment]")).to_contain_text("평가 결과 보기")
            expect(field).to_be_editable()
        else:
            expect(field).not_to_be_editable()
            expect(page.get_by_test_id("report-editor")).to_contain_text("닫기 전에 복사")
        expect(field).to_have_value(draft)
        field.select_text()
        assert field.evaluate("el => el.selectionEnd - el.selectionStart") == len(draft)
        page.get_by_test_id("report-close").click()
        page.get_by_role("button", name="취소", exact=True).click()
        expect(field).to_have_value(draft)
        page.get_by_test_id("report-close").click()
        page.get_by_role("button", name="저장하지 않고 닫기", exact=True).click()
        expect(field).to_have_count(0)
        if scores:
            expect(opener).to_be_focused()
        else:
            expect(page.locator("[data-assignment]")).to_have_count(0)
            expect(selector).to_have_value(choice)
            expect(selector).to_be_focused()
        assert posts == ["load"] and not errors, (posts, errors)
        return dict(width=width, scenario=scenario, report_loads=1, writes=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--next-port", type=int, required=True)
    args = parser.parse_args()
    if not __debug__ or not 1024 <= args.next_port <= 65535:
        parser.error("Use normal Python assertions and a loopback Next.js port in 1024..65535.")
    origin = f"http://127.0.0.1:{args.next_port}"
    with sync_playwright() as kit:
        with kit.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            checks = [check(browser, origin, scenario, width)
                      for width in (1366, 375) for scenario in ("deadline", "graded", "scores")]
            print(json.dumps(dict(passed=True, chrome=browser.version, synthetic=True, checks=checks)))


if __name__ == "__main__":
    main()
