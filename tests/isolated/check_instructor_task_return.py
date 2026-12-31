"""Test classroom, result filters and recovery on the loopback roles fixture.

Start scripts/check_student_portal_fixture.py --scenario roles --port PORT
--next-port NEXT. No submissions, commands or writes to classroom data.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

COURSE = "course_key=come2201"
TASK = COURSE + "&assignment_id=qa_feedback"
ROOM = "/app/classroom?" + TASK
RESULTS = "/app?" + TASK


def check(browser, url, output, width):
    with browser.new_context(
        viewport={"width": width, "height": 960},
        color_scheme="dark" if width <= 375 else "light", reduced_motion="reduce", service_workers="block",
        http_credentials={"origin": url, "username": "reviewer", "password": "synthetic-next-pilot-password"},
    ) as client:
        errors, reads, streams = [], [], []

        def route(request):
            req = request.request
            if req.method not in ("GET", "HEAD") or not req.url.startswith(url + "/"):
                errors.append((req.method, urlsplit(req.url).path))
                request.abort()
                return
            if urlsplit(req.url).path.endswith(("/classroom", "/submissions", "/results")) and "/courses/" in req.url:
                reads.append(req.url)
            request.continue_()

        client.route("**/*", route)
        page = client.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("response", lambda r: streams.append(r.status)
                if urlsplit(r.url).path.endswith("/classroom/events") else None)
        by_id = page.get_by_test_id

        def capture(name):
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            page.screenshot(path=output / f"{name}-{width}.png", animations="disabled")

        def task(name):
            return page.locator(f'nav.portal-navigation [data-task="{name}"]')

        def open_task(name, path):
            link = task(name)
            expect(link).to_have_attribute("href", path)
            if not link.is_visible():
                page.locator("details.ag-task-menu > summary").click()
            link.click()
            expect(page).to_have_url(url + path)

        def menu():
            return page.locator("nav.portal-navigation [data-task]").evaluate_all("els=>els.map(el=>el.dataset.task)")

        page.goto(url + "/app?" + COURSE)
        assignment = by_id("assignment-select")
        rows = by_id("result-row")
        expect(rows.first).to_be_visible()
        items = menu()
        assert "classroom" in items and "results" in items
        assignment.select_option("qa_feedback")
        expect(task("classroom")).to_have_attribute("href", ROOM)
        assignment.select_option("qa_complete")
        expect(task("classroom")).to_have_attribute("href", ROOM.replace("qa_feedback", "qa_complete"))
        page.go_back()
        expect(assignment).to_have_value("qa_feedback")
        by_id("student-search").fill("20260001")
        by_id("apply-filters").click()
        expect(rows).to_have_count(1)
        open_task("classroom", ROOM)
        live = page.locator("[data-stream=live]")
        students = page.locator("button[data-student]")
        selected = page.get_by_label("공식 제출 확인 과제")
        search = page.get_by_label("학생 검색")
        status = page.get_by_label("제출 상태", exact=True)
        expect(live).to_be_visible()
        expect(selected).to_have_value("qa_feedback")
        expect(students).to_have_count(25)
        assert menu() == items
        capture("room")

        search.fill("no-such-student")
        status.select_option("submitted")
        expect(students).to_have_count(0)
        reset = page.get_by_role("button", name="검색·필터 초기화")
        expect(reset).to_be_visible()
        capture("no-matches")
        reset.click()
        expect(search).to_be_focused()
        expect(students).to_have_count(25)
        status.select_option("unsubmitted")
        expect(students).to_have_count(24)
        search.fill("20260002")
        expect(students).to_have_count(1)
        expect(task("results")).to_have_attribute("href", RESULTS)
        assert "20260002" not in page.url
        selected.select_option("qa_complete")
        expect(status).to_have_value("all")
        expect(search).to_have_value("20260002")
        expect(task("results")).to_have_attribute("href", RESULTS.replace("qa_feedback", "qa_complete"))
        page.go_back()
        expect(selected).to_have_value("qa_feedback")
        expect(search).to_have_value("")
        expect(students).to_have_count(25)
        open_task("results", RESULTS)
        expect(assignment).to_have_value("qa_feedback")
        expect(by_id("student-search")).to_have_value("")
        # Results use a paginated table. Only the classroom shows all cards.
        expect(rows).to_have_count(20)
        expect(page.get_by_text("학생 × 과제 25건", exact=False)).to_be_visible()

        for screen in ("/app", "/app/classroom"):
            page.goto(url + screen + "?" + COURSE + "&assignment_id=gone")
            alert = page.locator("main [role=alert]")
            expect(alert).to_be_visible()
            assert menu() == items
            expect(alert.get_by_text("교수자 인증")).to_have_count(0)
            expect(students).to_have_count(0)
            expect(rows).to_have_count(0)
            expect(task("home")).to_have_attribute("href", "/courses/come2201/instructor")
            if screen == "/app/classroom":
                capture("recovery")
                back = alert.get_by_role("link", name="과제 다시 선택")
            else:
                back = by_id("recover-assignment")
            expect(back).to_have_attribute("href", screen + "?" + COURSE)
            back.click()
            expect(selected if screen == "/app/classroom" else assignment).to_have_value("")
            expect(students.first if screen == "/app/classroom" else rows.first).to_be_visible()

        # The chooser persists for a valid section, even if a task was removed.
        by_id("course-select").select_option("come3105")
        by_id("course-switch").click()
        expect(page).to_have_url(url + "/app/classroom?course_key=come3105")
        expect(live).to_be_visible()
        expect(selected).to_have_value("")
        expect(task("results")).not_to_have_attribute("href", RESULTS)
        assert menu() == items
        page.go_back()
        expect(task("home")).to_have_attribute("href", "/courses/come2201/instructor")
        expect(students).to_have_count(25)
        assert reads, "fixture should make real course API requests"

        for screen in ("/app", "/app/classroom"):
            for params, scope in ((TASK + "&assignment_id=other", "assignment"),
                                  (COURSE + "&assignment_id=bad%2Fname", "assignment"),
                                  ("assignment_id=qa_feedback", "course"),
                                  (TASK + "&course_key=come3105", "course")):
                count = len(reads)
                page.goto(url + screen + "?" + params)
                alert = page.locator("main [role=alert]")
                expect(alert).to_be_visible()
                expect(students).to_have_count(0)
                expect(rows).to_have_count(0)
                expect(alert.get_by_text("교수자 인증")).to_have_count(0)
                if scope == "assignment":
                    assert menu() == items
                else:
                    expect(task("home")).to_have_count(0)
                assert len(reads) == count, "ambiguous link must not query any class records"
        assert not errors, errors
        assert streams and all(code == 200 for code in streams), (width, streams)
        return {"width": width, "stable_tasks": len(items), "streams": streams, "ambiguous_links": 8, "ok": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__ or not 1024 <= args.port <= 65535:
        parser.error("Enable assertions and use a non-privileged local port")
    args.output.mkdir()
    origin = f"http://127.0.0.1:{args.port}"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        report = {"synthetic": True, "chrome": browser.version,
                  "checks": [check(browser, origin, args.output, w) for w in (1366, 375, 320)]}
        browser.close()
    (args.output / "check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
