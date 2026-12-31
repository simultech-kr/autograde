"""Watch one real Python resubmission cross the deadline on two Next.js portals."""
import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Event
from urllib.parse import urlencode, urlsplit

import pytest

from classroom_https import ROOT
from python_class_load import _answers, _timestamp
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401


def _extension(out, proxy, api, client, assignment, archive, digest, key, earlier):
    assert urlsplit(api.public_base_url).hostname == "127.0.0.1"
    assert client.authorization.startswith("Bearer ")
    # Only the temporary classroom's synthetic access token crosses this pipe.
    # Do not put credentials into command arguments, environment or output.
    env = {"PATH": os.environ["PATH"], "NODE_EXTRA_CA_CERTS": str(proxy.ca_path),
           "NODE_PATH": str(ROOT / "extensions/vscode/node_modules")}
    options = dict(origin=api.public_base_url, assignment=assignment, digest=digest, prior=earlier,
                   access=client.authorization.removeprefix("Bearer "), key=key,
                   archive=base64.b64encode(archive).decode("ascii"))
    child = subprocess.Popen(["node", Path(__file__).with_name("watch_classroom_receipt.cjs"), Path(out).resolve()],
                             env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        with child.stdin:
            json.dump(options, child.stdin)
        return child
    except BaseException:
        child.kill()
        child.wait()
        raise


def test_live_submission_receipt_and_progress(classroom_tls, request, monkeypatch):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Requires Chrome or Chromium and a disposable HTTPS classroom")
    from playwright.sync_api import expect, sync_playwright

    demo, proxy, session, teacher, base = classroom_tls
    web, api, course, _, pins, admin, bundles = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1"
    due = datetime.now(timezone.utc) + timedelta(seconds=45)
    assignment = demo["publish"](teacher, base, course, admin, due_at=due.isoformat())
    client = demo["connect"](web, api, course, "990001", pins["990001"], assignment)
    partial = ROOT / "src/autograde/workshops/python_bicycle/instructor/partial.py"
    earlier, first = demo["submit"](client, assignment, bundles, partial.read_bytes())
    assert first["score"] == 60
    archive, digest, token = _answers(1)[1][0]
    capture = os.environ.get("AUTOGRADE_CASE_REVIEW_PREVIEW")
    long_wait = request.config.getoption("--classroom-long-wait")
    extension = request.config.getoption("--classroom-extension-out")
    assert not extension or long_wait, "The IDE polling check requires --classroom-long-wait"
    watcher = None
    errors = []

    # Only delay the real worker at the two phase boundaries. The service owns
    # every state transition, timestamp, HTTP reply and isolated grading result.
    processor = web.readiness_check.workers[0].registry.processor(course)
    start, run = Event(), Event()
    original_start, original_run = processor._grade, processor.grader.grade

    def start_after_observation(submission):
        assert start.wait(220 if long_wait else 90), "Timed out observing the queued receipt"
        return original_start(submission)

    def run_after_observation(**kwargs):
        assert run.wait(100), "Timed out observing active grading"
        return original_run(**kwargs)

    monkeypatch.setattr(processor, "_grade", start_after_observation)
    monkeypatch.setattr(processor.grader, "grade", run_after_observation)

    def portal():
        context = browser.new_context(locale="ko-KR", ignore_https_errors=True, service_workers="block",
                                      viewport={"width": 1280, "height": 920})
        context.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
        context.on("weberror", lambda _: errors.append("browser script error"))
        context.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
        return context

    def check_width(page, panel, stem):
        for width in (1280, 360):
            page.set_viewport_size({"width": width, "height": 920})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            if capture:
                panel.screenshot(path=Path(capture) / f"{stem}-{width}.png")
        page.set_viewport_size({"width": 1280, "height": 920})

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            faculty_context = portal()
            name, value = teacher.cookie.split("=", 1)
            faculty_context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
            dashboard = faculty_context.new_page()
            assert dashboard.goto(origin + "/app?" + urlencode(dict(course_key=course, assignment_id=assignment))).ok
            rows = dashboard.get_by_test_id("result-row")
            old_row = rows.filter(has=dashboard.locator(f'a[href="{base}/submissions/{earlier}?assignment_id={assignment}"]'))
            expect(old_row.get_by_test_id("current-score")).to_contain_text("60 / 100점")
            progress = dashboard.get_by_test_id("grading-progress")
            notice = dashboard.get_by_test_id("update-notice")
            expect(progress).to_have_count(0)

            # The second browser profile gets no instructor cookies. Sign in
            # through the normal course login and stay on the same score card.
            student = portal().new_page()
            path = "/app/student?" + urlencode(dict(course_key=course, view="scores", assignment=assignment))
            assert student.goto(origin + path).ok
            student.locator("form input[name=student_key]").fill("990001")
            student.locator("form input[name=password]").fill(pins["990001"])
            student.locator("form:has(input[name=student_key]) button").first.click()
            student.get_by_role("button", name="나중에 선택하고 닫기").click()
            card = student.locator(f'article[data-score-assignment="{assignment}"]')
            scores = card.locator("dd")
            expect(scores.first).to_have_text("60 / 100점")
            # Allow slower cold starts to finish while preserving a real deadline.
            minimum = datetime.now(timezone.utc) + timedelta(seconds=20)
            if due < minimum:
                due = minimum
                admin.extend_deadline(course, assignment, due, "합성 실습의 마감 중 채점 확인")
            mutations = []
            student.on("request", lambda r: mutations.append(r.method) if r.method != "GET" else None)
            if extension:
                watcher = _extension(extension, proxy, api, client, assignment, archive, digest, token, earlier)
                line = watcher.stdout.readline()
                assert line, "The extension failed to submit the synthetic archive"
                sid = json.loads(line)["submission_id"]
            else:
                accepted = client.request(f"/v1/assignments/{assignment}/submissions", archive=archive,
                                          idempotency_key=token, expected=(202,))
                sid = accepted["submission"]["submission_id"]
                assert not accepted["replayed"] and sid != earlier
                assert accepted["submission"]["source_sha256"] == digest
            receipt = admin.state.get_bundle_receipt(sid)
            assert _timestamp(receipt.accepted_at) < _timestamp(receipt.due_at) == due

            # The aggregate follows the new submission. The old row stays
            # pinned until the instructor explicitly opens the pending list.
            expect(progress).to_contain_text("채점 대기 1건", timeout=18000)
            expect(progress).to_contain_text("채점 완료 0건")
            expect(notice).to_be_visible()
            expect(old_row.get_by_test_id("current-score")).to_contain_text("60 / 100점")
            check_width(dashboard, progress, "faculty-queued")
            progress.get_by_test_id("show-pending").click()
            expect(rows).to_have_count(1)
            expect(rows.locator(f'a[href="{base}/submissions/{sid}?assignment_id={assignment}&status=pending"]')).to_be_visible()
            expect(rows.get_by_test_id("current-score")).to_contain_text("점수 미확정")
            expect(rows.get_by_test_id("previous-best")).to_contain_text("60 / 100점")
            expect(card.get_by_role("status")).to_have_text("채점 대기", timeout=25000)
            expect(card).to_contain_text("공식 제출 접수 완료 · 버전 2")
            expect(card).to_contain_text("접수번호 " + sid)
            expect(card).to_contain_text("같은 답안을 다시 제출할 필요는 없습니다")
            assert card.locator("time").get_attribute("datetime") == admin.state.get_bundle_submission(sid).received_at
            expect(scores).to_have_text(["점수 미확정", "60 / 100점"])
            check_width(student, card, "student-queued")

            if long_wait:
                # No fake browser or server clock. Observe the real HTTP poll
                # without clicking refresh, resubmitting or replacing the grade.
                expect(progress.get_by_test_id("grading-activity")).to_contain_text("2분 이상 1건", timeout=155000)
                expect(progress.get_by_test_id("grading-advice")).to_contain_text("작업자 상태", timeout=18000)
                expect(progress.get_by_test_id("grading-advice").locator("a")).to_have_count(0)
                expect(card).to_contain_text("이 화면을 떠나도 접수는 유지됩니다", timeout=30000)
                expect(card).to_contain_text("접수번호 " + sid)
                expect(card).to_contain_text("마감 전 공식 제출 접수 완료")
                expect(scores).to_have_text(["점수 미확정", "60 / 100점"])
                assert (datetime.now(timezone.utc) - _timestamp(receipt.accepted_at)).total_seconds() >= 120
                assert not mutations and not errors
                check_width(dashboard, progress, "faculty-delayed")
                check_width(student, card, "student-delayed")
                print("HTTPS: receipt still queued at 120s, no repeat POST, teacher sees worker advice", flush=True)

            start.set()
            expect(progress).to_contain_text("채점 중 1건", timeout=18000)
            if long_wait:
                expect(progress.get_by_test_id("grading-activity")).to_contain_text("채점 실행 1건")
                expect(progress.get_by_test_id("grading-advice")).not_to_contain_text("작업자")
                check_width(dashboard, progress, "faculty-running")
            expect(notice).to_be_visible()
            expect(card.get_by_role("status")).to_have_text("채점 중", timeout=25000)
            expect(card).to_contain_text("마감 전 공식 제출 접수 완료", timeout=55000)
            expect(scores).to_have_text(["점수 미확정", "60 / 100점"])
            assert datetime.now(timezone.utc) >= due
            check_width(student, card, "student-after-deadline")

            run.set()
            expect(progress).to_contain_text("채점 완료 1건", timeout=65000)
            expect(progress).to_contain_text("채점 대기 0건")
            expect(progress).to_contain_text("채점 중 0건")
            expect(progress.get_by_test_id("grading-activity")).to_have_count(0)
            expect(rows.get_by_test_id("current-score")).to_contain_text("점수 미확정")
            notice.get_by_role("button", name="최신 결과 반영").click()
            expect(rows).to_have_count(0)
            expect(notice).to_have_count(0)
            expect(dashboard.get_by_text("표시할 결과가 없습니다")).to_be_visible()
            dashboard.get_by_test_id("status-select").select_option("published")
            expect(rows).to_have_count(1)
            expect(rows.get_by_test_id("current-score")).to_contain_text("100 / 100점")
            expect(rows.get_by_test_id("previous-best")).to_contain_text("60 / 100점")
            expect(rows).to_contain_text("누적 제출 2회")
            expect(scores).to_have_text(["100 / 100점", "60 / 100점"], timeout=25000)
            expect(card).to_contain_text("자동채점 만점")
            expect(card.locator("time")).to_have_count(0)
            check_width(student, card, "student-published")
            final = client.request(f"/v1/submissions/{sid}/result")["result"]
            assert final["submission_id"] == sid and final["source_sha256"] == digest
            assert final["score"] == 100 and _timestamp(final["published_at"]) >= due
            assert final["previous_best"]["submission_id"] == earlier
            if watcher:
                assert watcher.wait(timeout=45) == 0
                monitored = json.loads(watcher.stdout.readline())
                assert monitored["posts"] == monitored["result_reads"] == 1 and monitored["slow_intervals"] >= 3
                assert monitored["current"] == final["score"] and monitored["previous"] == first["score"]
                print("IDE over HTTPS", json.dumps(monitored, sort_keys=True), flush=True)
            assert not mutations and not errors, (mutations, errors)
            print("HTTPS: queued, running across deadline, published; both portals and the two scores matched")
        finally:
            start.set()
            run.set()
            if watcher is not None:
                if watcher.poll() is None:
                    watcher.kill()
                    watcher.wait()
                watcher.stdout.close()
            browser.close()
