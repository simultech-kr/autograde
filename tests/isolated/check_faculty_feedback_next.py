"""Instructor results → classroom → IDE request in Chrome with local SQLite and SSE.

After building web/ and starting Next on loopback, from the repository root:
PYTHONPATH=src python3.12 -B tests/isolated/check_faculty_feedback_next.py --next-port 18185
Synthetic Python submissions only. Supply grader decisions without executing student code.
"""
import argparse
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_nextjs_pilot as pilot
from check_student_portal_fixture import STUDENT_KEY, accept_assignment


def check(browser, upstream, origin, fixture, width, scheme, captures):
    fixture.courses.update_course(pilot.COURSE, name="Python 프로그래밍 · 모의 수업")
    state, api = fixture.state, fixture.services[pilot.COURSE]
    original = state.get_bundle_assignment(fixture.assignment(0))
    assignment = "python_loop"
    fields = ("starter_path", "starter_digest", "starter_size_bytes", "assessment_path",
              "assessment_digest", "runner_image", "rubric_version", "opens_at", "due_at")
    state.register_bundle_assignment_release(
        assignment_id=assignment, assignment_key=assignment, course_key=pilot.COURSE,
        title="반복문으로 합계 구하기", release_id="v1", ready=True, max_score=100, result_policy="immediate",
        **{field: getattr(original, field) for field in fields})

    def capture(page, name):
        if captures:
            page.screenshot(path=captures / f"{width}-{name}.png", animations="disabled")

    credential = state.get_student_password_credential(student_key=STUDENT_KEY, course_key=pilot.COURSE)
    token = accept_assignment(api, credential, assignment)
    api.report_classroom_event(token, dict(client_session_id="synthetic-teaching-01", sequence=1,
        kind="workspace_opened", assignment_id=assignment,
        environment={"os": "macos", "remote_name": "none", "ide": "autograde"}))

    def submit(index, score):
        folder = fixture.root / f"python-feedback-{index}"
        folder.mkdir()
        (folder / "main.py").write_text(f"print({index})\n")
        bundle = fixture.bundles.create_from_directory(folder, kind="submission")
        with bundle.path.open("rb") as source:
            result = api.submit_bundle(token, folder.name, assignment, source, bundle.compressed_bytes)
        sid = result["submission"]["submission_id"]
        for step in ("queued", "running"):
            state.transition_bundle_submission(sid, step)
        state.record_bundle_graded_result(sid, result_id=f"grade_{index}", score=score, max_score=100)
        state.publish_bundle_result(sid)
        return sid

    submit(1, 90)
    latest = submit(2, 60)
    errors, commands = [], []

    def route_request(route):
        req = route.request
        path = urlsplit(req.url).path
        if req.url.startswith(origin + "/app") and req.method == "GET":
            # Only Next assets and page HTML use the separate, cookie-less client.
            route.fulfill(response=upstream.get(req.url[len(origin):], max_redirects=0))
        elif req.url.startswith(origin + pilot.API_PREFIX + "/"):
            if req.method == "POST":
                assert path.endswith("/commands")
                commands.append(req.post_data_json["expected_submission_id"])
            route.continue_(headers={**req.headers, "authorization": pilot.basic("teacher")})
        else:
            errors.append(f"unexpected route {path}")
            route.abort()

    with browser.new_context(viewport={"width": width, "height": 850}, color_scheme=scheme,
                             locale="ko-KR", service_workers="block", reduced_motion="reduce") as context:
        context.route("**/*", route_request)
        context.on("weberror", lambda error: errors.append(str(error.error)))
        context.set_default_timeout(8000)
        results = context.new_page()
        base = origin + f"/app?course_key={pilot.COURSE}&assignment_id="
        results.goto(base + assignment)
        link = results.get_by_test_id("submission-classroom")
        expect(link).to_be_visible()
        expect(results.get_by_test_id("current-score")).to_contain_text("60 / 100점")
        expect(results.get_by_test_id("previous-best")).to_contain_text("90 / 100점")
        href = link.get_attribute("href")
        assert href.endswith("#submission=" + latest) and STUDENT_KEY not in href
        link.evaluate("a => a.scrollIntoView({block:'center'})")
        capture(results, "1-results")
        with context.expect_page() as opened:
            link.click()
        classroom = opened.value
        dialog = classroom.get_by_role("dialog")
        expect(dialog).to_be_visible()
        expect(dialog.get_by_test_id("classroom-current-score")).to_have_text("60 / 100점")
        expect(dialog.get_by_test_id("classroom-previous-best")).to_contain_text("90 / 100점")
        for field in ("classroom-current-score", "classroom-previous-best"):
            expect(dialog.get_by_test_id(field)).to_be_in_viewport(ratio=1)
        assert not urlsplit(classroom.url).fragment and classroom.evaluate("window.opener === null")
        assert not commands
        assert classroom.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth + 1")
        capture(classroom, "2-student")
        version = dialog.get_by_text("코드 버전 보기", exact=True).first
        raw = dialog.locator("details code").first
        expect(raw).to_be_hidden()
        version.click()
        expect(raw).to_be_visible()
        assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth + 1")
        version.click()
        dialog.get_by_role("button", name="IDE 요청", exact=True).click()
        dialog.get_by_label("학생 안내").fill("반복문의 마지막 값을 확인해 보세요.")
        expect(dialog.get_by_role("button", name="학생에게 요청", exact=True)).to_be_in_viewport(ratio=1)
        capture(classroom, "3-guidance")
        dialog.get_by_role("button", name="학생에게 요청", exact=True).click()
        expect(dialog.get_by_text("요청을 접수했습니다.", exact=False)).to_be_visible()
        assert commands == [latest]
        # A real stream update must close the dialog, not silently retarget a new attempt.
        submit(3, 100)
        expect(dialog).not_to_be_visible(timeout=10000)
        warning = classroom.get_by_text("선택한 제출을 최신 기록에서 확인할 수 없습니다.", exact=False)
        expect(warning).to_be_visible()
        expect(warning).to_be_focused()
        expect(warning).to_be_in_viewport(ratio=1)
        capture(classroom, "4-resubmitted")
        classroom.goto(origin + href)
        expect(warning).to_be_visible()
        expect(dialog).not_to_be_visible()
        assert commands == [latest]
        classroom.get_by_role("link", name="이 과제 최신 결과 보기").click()
        expect(classroom.get_by_test_id("current-score")).to_contain_text("100 / 100점")
        expect(classroom.get_by_test_id("previous-best")).to_contain_text("90 / 100점")
        classroom.get_by_test_id("submission-classroom").evaluate("a => a.scrollIntoView({block:'center'})")
        capture(classroom, "5-updated")
        classroom.close()
        results.bring_to_front()
        results.goto(base + "deleted_assignment")
        back = results.get_by_text("이 분반 전체 과제 보기", exact=True)
        expect(back).to_be_visible()
        expect(results.get_by_test_id("result-row")).to_have_count(0)
        back.click()
        row = results.get_by_test_id("result-row").filter(has_text="반복문으로 합계 구하기")
        expect(row.get_by_test_id("current-score")).to_contain_text("100 / 100점")
        expect(row.get_by_test_id("previous-best")).to_contain_text("90 / 100점")
        assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--next-port", type=int, required=True)
    parser.add_argument("--captures", type=Path, help="New directory for screenshots of synthetic students")
    args = parser.parse_args()
    if not __debug__ or not 1024 <= args.next_port <= 65535:
        parser.error("Use Python with assertions and a loopback Next port in 1024..65535")
    if args.captures:
        args.captures.mkdir(mode=0o700)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        upstream = pw.request.new_context(base_url=f"http://127.0.0.1:{args.next_port}", timeout=10000)
        health = upstream.get("/app/healthz", max_redirects=0)
        assert health.ok and health.json()["service"] == "autograde-instructor-web"
        pilot.STUDENTS = 1
        for width, scheme in ((1280, "light"), (375, "dark")):
            with TemporaryDirectory(prefix="autograde-next-feedback-") as root:
                with socket.socket() as listener:
                    listener.bind(("127.0.0.1", 0))
                    port = listener.getsockname()[1]
                origin = pilot.WEB_ORIGIN = pilot.API_ORIGIN = f"http://127.0.0.1:{port}"
                fixture = pilot.PilotFixture(Path(root), starter_files={"main.py": "# Python\n"})
                with pilot.serving(fixture.portal, origin, port):
                    check(browser, upstream, origin, fixture, width, scheme, args.captures)
        upstream.dispose()
    print(json.dumps({"ok": True, "scores": [90, 60, 100], "widths": [1280, 375],
                      "stale_link_refused": True, "requests_per_run": 1, "missing_assignment_recovered": True}))


if __name__ == "__main__":
    main()
