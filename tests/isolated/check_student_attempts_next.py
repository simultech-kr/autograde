"""Check published attempt history on a production Next build with disposable SQLite.

Start a separate loopback Next server from web/ after npm run build:
    node node_modules/next/dist/bin/next start -H 127.0.0.1 -p 18185
From the repository root with Playwright and Chrome installed:
    PYTHONPATH=src python3.12 -B tests/isolated/check_student_attempts_next.py --next-port 18185

Uses real synthetic student sessions, claims, submission receipts and publication.
Only the grader's verdicts are supplied here. No student code is executed.
Add --second-minute to hold the verdict for over a minute on the server clock.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import socket
import sys
import time
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_nextjs_pilot as pilot
from check_student_portal_fixture import STUDENT_KEY, STUDENT_PASSWORD, accept_assignment


def seed(fixture):
    state, api = fixture.state, fixture.services[pilot.COURSE]
    credential = state.get_student_password_credential(student_key=STUDENT_KEY, course_key=pilot.COURSE)
    original = state.get_bundle_assignment(fixture.assignment(0))
    fields = ("starter_path", "starter_digest", "starter_size_bytes", "assessment_path",
              "assessment_digest", "runner_image", "rubric_version", "opens_at", "due_at")
    receipts = {}
    for assignment, policy, scores in (
        ("python_attempts", "immediate", (6, 10, 6)),
        ("python_total", "score_only", (10, 6)),
        ("python_reopen_1280", "immediate", (10, None)),
        ("python_reopen_375", "immediate", (10, None)),
    ):
        state.register_bundle_assignment_release(
            assignment_id=assignment, assignment_key=assignment, course_key=pilot.COURSE,
            title="Python 반복문" if policy == "immediate" else "Python 조건문",
            release_id="v1", ready=True, max_score=10, result_policy=policy,
            **{field: getattr(original, field) for field in fields})
        token = accept_assignment(api, credential, assignment)
        receipts[assignment] = []
        for version, score in enumerate(scores, 1):
            folder = fixture.root / f"{assignment}-{version}"
            folder.mkdir()
            (folder / "main.py").write_text(f"print({version})\n")
            bundle = fixture.bundles.create_from_directory(folder, kind="submission")
            with bundle.path.open("rb") as source:
                receipt = api.submit_bundle(token, folder.name, assignment, source, bundle.compressed_bytes)
            sid = receipt["submission"]["submission_id"]
            receipts[assignment].append(sid)
            state.transition_bundle_submission(sid, "queued")
            state.transition_bundle_submission(sid, "running")
            if score is None:
                continue  # Publish only after the browser has reopened the results page.
            message = f"반복문 {version}차 판정" if policy == "immediate" else "비공개 판정"
            state.record_bundle_graded_result(
                sid, result_id=f"result_{assignment}_{version}", score=score, max_score=10,
                rubric={"case_4": {"status": "passed" if score == 10 else "partial",
                                   "score": score, "max_score": 10, "feedback": message,
                                   "hint": "범위의 끝값을 확인하세요."}})
            state.publish_bundle_result(sid)
    return receipts


def check_browser(browser, upstream, origin, receipts, state, *, width, scheme, first_login, interval,
                  delayed=None, screenshots=None):
    """Emulate the same-origin front door without sending student cookies to Next."""
    requests, errors = [], []

    def route_request(route):
        request = route.request
        path = urlsplit(request.url).path
        if request.url.startswith(origin + "/app/") and request.method == "GET":
            response = upstream.get(request.url[len(origin):], max_redirects=0)
            route.fulfill(response=response)
        elif request.url.startswith(origin + "/student/api/"):
            if "/submissions/" in path:
                requests.append(path.rsplit("/", 1)[-1])
            route.continue_()
        else:
            errors.append(f"blocked request to {path}")
            route.abort()

    with browser.new_context(viewport={"width": width, "height": 850}, color_scheme=scheme,
                             service_workers="block", reduced_motion="reduce") as context:
        context.route("**/*", route_request)
        page = context.new_page()
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        portal = origin + "/app/student"
        page.goto(portal)
        page.locator("[name=student_key]").fill(STUDENT_KEY)
        page.locator("[name=password]").fill(STUDENT_PASSWORD)
        page.locator("form").get_by_role("button", name="로그인", exact=True).click()
        page.get_by_role("navigation", name="학생 메뉴").wait_for()
        if first_login:  # The choice persists for the second browser session.
            page.get_by_role("dialog").get_by_role("button", name="동의하지 않습니다", exact=True).click()
            expect(page.get_by_role("dialog")).to_have_count(0)

        def results(assignment):
            page.goto(f"{portal}?course_key={pilot.COURSE}&view=scores&assignment={assignment}")
            card = page.locator(f'article[data-score-assignment="{assignment}"]')
            expect(card.get_by_role("status")).to_have_text("결과 공개")
            expect(card.locator("dl dd")).to_have_text(["6 / 10점", "10 / 10점"])
            expect(page.locator("[data-score-assignment]")).to_have_count(1)
            return card

        def feedback(parent, panel_id, version):
            parent.locator(f'button[aria-controls="{panel_id}"]').click()
            panel = parent.locator(f"#{panel_id}")
            expect(panel).to_be_visible()
            expect(panel.locator("h4")).to_contain_text(f"버전 {version}")
            expect(panel.locator("summary").first).to_contain_text("평가 항목 4")
            if version == 2:  # Passed criteria are initially folded.
                panel.locator("summary").first.click()
            expect(panel.get_by_text(f"반복문 {version}차 판정", exact=True)).to_be_visible()
            assert panel.inner_text().count("차 판정") == 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        first, best, latest = receipts["python_attempts"]
        card = results("python_attempts")
        expect(card).to_contain_text("버전 3")
        expect(card.locator("[data-score-change]")).to_have_text("직전 버전 2 대비 -4점")
        link = card.locator("a[data-previous-best]")
        expect(link).to_have_attribute("href", f"#history-{best}")
        expect(link).to_have_text("버전 2 보기")
        assert requests == []
        feedback(card, f"feedback-{latest}", 3)
        link.click()
        previous = page.locator(f"#history-{best}")
        expect(previous.locator("[data-score-change]")).to_have_text("직전 버전 1 대비 +4점")
        expect(previous.locator("summary").first).to_be_in_viewport()
        feedback(previous, f"history-feedback-{best}", 2)
        initial = page.locator(f"#history-{first}")
        initial.locator("summary").first.click()
        expect(initial.locator("[data-score-change]")).to_have_count(0)
        feedback(initial, f"history-feedback-{first}", 1)
        assert requests == [latest, best, first]

        # Score-only policy must cover old attempts as well as the latest one.
        total = results("python_total")
        expect(total).to_contain_text("총점만 공개")
        total.locator("a[data-previous-best]").click()
        older = page.locator(f'#history-{receipts["python_total"][0]}')
        expect(older).to_contain_text("총점만 공개")
        expect(page.locator('button[aria-controls*="feedback-"]')).to_have_count(0)
        assert "비공개 판정" not in page.content()
        assert requests == [latest, best, first]

        # Re-enter a scoped score link after IDE submission without a web POST
        # or a stored receipt. Reload again while the grade is still pending.
        assignment = f"python_reopen_{width}"
        sid = receipts[assignment][-1]
        page.goto(f"{portal}?course_key={pilot.COURSE}&view=scores&assignment={assignment}")
        card = page.locator(f'article[data-score-assignment="{assignment}"]')
        for refresh in (False, True):
            if refresh:
                page.reload()
            expect(card.get_by_role("status")).to_have_text("채점 중")
            expect(card.locator("dl dd")).to_have_text(["점수 미확정", "10 / 10점"])
            expect(page.get_by_text(f"{interval}초마다 자동 갱신", exact=False)).to_be_visible()
            expect(page.locator("[data-score-assignment]")).to_have_count(1)
        if delayed is not None:
            # Keep a real result tab open across the boundary. Do not alter
            # SQLite dates, the browser clock, or any student API response.
            received = datetime.fromisoformat(state.get_bundle_submission(sid).received_at).timestamp()
            scoped = f"/student/api/course/{pilot.COURSE}/assignments/{assignment}"
            reads = []
            def observe(request):
                if urlsplit(request.url).path == scoped:
                    reads.append((request.method, time.time() - received))
            page.on("request", observe)
            page.wait_for_timeout(max(0, (62 - (time.time() - received)) * 1000))
            with page.expect_response(lambda response: urlsplit(response.url).path == scoped, timeout=3500):
                expect(card).to_contain_text("동시에 제출한 답안")
            expect(card.get_by_role("status")).to_have_text("채점 중")
            expect(card.locator("dl dd")).to_have_text(["점수 미확정", "10 / 10점"])
            expect(page.get_by_text("1초마다 자동 갱신", exact=False)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert reads and all(method == "GET" for method, _ in reads)
            assert 60 < reads[-1][1] < 120
            delayed[width] = {"last_running_read_age_seconds": round(reads[-1][1], 3),
                              "reads_after_60s": sum(age > 60 for _, age in reads)}
            page.remove_listener("request", observe)
            if screenshots:
                page.screenshot(path=screenshots / f"waiting-{width}.png", full_page=True)
        state.record_bundle_graded_result(sid, result_id=f"result_{assignment}_2", score=6, max_score=10,
                                         rubric={"case_4": {"status": "partial", "score": 6, "max_score": 10}})
        state.publish_bundle_result(sid)
        published = time.monotonic()
        expect(card.get_by_role("status")).to_have_text("결과 공개", timeout=(interval + 3) * 1000)
        expect(card.locator("dl dd")).to_have_text(["6 / 10점", "10 / 10점"])
        elapsed = round(time.monotonic() - published, 3)
        expect(page.get_by_text("15초마다 자동 갱신", exact=False)).to_be_visible()
        if delayed is not None:
            actions = page.get_by_role("group", name="수업 조회", exact=True)
            expect(actions.get_by_role("button", name="상태 새로고침")).to_be_visible()
            expect(actions.get_by_role("link", name="이 수업 전체 점수 보기")).to_be_visible()
            widths = [320, 360, 700, 701, 768, 1024, width]
            for test_width in widths:
                page.set_viewport_size({"width": test_width, "height": 850})
                measurements = actions.evaluate("""group => {
                    const [link, refresh] = [...group.children].map(node => node.getBoundingClientRect());
                    const [current, best] = [...document.querySelectorAll("article[data-score-assignment] dl dt")]
                        .map(node => node.getBoundingClientRect());
                    return {width: innerWidth, overflow: document.documentElement.scrollWidth - innerWidth,
                            y: Math.abs(link.top - refresh.top), gap: refresh.left - link.right,
                            height: Math.min(link.height, refresh.height),
                            labels: Math.abs(current.top - best.top)};
                }""")
                assert measurements["width"] == test_width and measurements["overflow"] == 0, measurements
                assert measurements["y"] <= 1 and measurements["gap"] >= 6, measurements
                assert measurements["height"] >= 44, measurements
                if test_width >= 375:
                    assert measurements["labels"] <= 1, measurements
            delayed[width]["aligned_widths"] = widths
        if screenshots:
            page.screenshot(path=screenshots / f"score-{width}.png", full_page=True)
        assert requests == [latest, best, first]
        assert not errors, errors
        return elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--next-port", type=int, default=18185)
    parser.add_argument("--legacy-refresh", action="store_true", help="Check the pre-recovery 15-second interval.")
    parser.add_argument("--second-minute", action="store_true", help="Exercise real polling after 60 seconds.")
    parser.add_argument("--screenshots", type=Path, help="New directory for synthetic screenshots.")
    args = parser.parse_args()
    if args.legacy_refresh and args.second_minute:
        parser.error("Use the current release to verify second-minute polling.")
    if not 1024 <= args.next_port <= 65535:
        parser.error("--next-port must be 1024..65535")
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=False)
    delayed = {} if args.second_minute else None
    with sync_playwright() as pw, TemporaryDirectory(prefix="autograde-next-attempts-") as root:
        upstream = pw.request.new_context(base_url=f"http://127.0.0.1:{args.next_port}", timeout=10_000)
        health = upstream.get("/app/healthz", max_redirects=0)
        assert health.ok and health.json()["service"] == "autograde-instructor-web"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        origin = pilot.WEB_ORIGIN = pilot.API_ORIGIN = f"http://127.0.0.1:{port}"
        pilot.STUDENTS = 1
        fixture = pilot.PilotFixture(Path(root), starter_files={"main.py": "# Python\n"})
        receipts = seed(fixture)
        elapsed = {}
        # The reopened fixture is already running on the grader. Queued
        # receipts use 3 seconds, active jobs 1 second, stable scores 15.
        interval = 15 if args.legacy_refresh else 1
        with pilot.serving(fixture.portal, origin, port), pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            for index, (width, scheme) in enumerate(((1280, "light"), (375, "dark"))):
                elapsed[width] = check_browser(browser, upstream, origin, receipts, fixture.state,
                    width=width, scheme=scheme, first_login=index == 0, interval=interval,
                    delayed=delayed, screenshots=args.screenshots)
        upstream.dispose()
    print(json.dumps({"ok": True, "scores": [6, 10, 6], "previous_best": 10,
                      **({"second_minute": delayed} if delayed is not None else {}),
                      "reopened_poll_seconds": interval, "publish_to_score_seconds": elapsed,
                      "feedback_order": [3, 2, 1], "score_only": True, "widths": [1280, 375]}))


if __name__ == "__main__":
    main()
