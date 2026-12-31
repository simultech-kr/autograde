"""Opt-in current Next build, HTTPS and real admission instead of a mocked 429.

Run with pytest on this path explicitly. Older archived acceptance suites must
continue to test the behavior their own builds actually provided.
"""
from dataclasses import replace
from io import BytesIO
import re
import shutil
import time
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import pytest

from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, PRESET, _stock_lab


@pytest.mark.parametrize("policy, phrase, dropped", [
    ("immediate", "채점이 끝나면 점수와 피드백", False),
    ("immediate", "채점이 끝나면 점수와 피드백", True),
    ("after_deadline", "마감이 연장되면 공개도 늦어집니다", False),
    ("score_only", "점수만 공개됩니다", False),
])
def test_python_file_policy_and_last_receipt(classroom_tls, request, tmp_path, monkeypatch,
                                             policy, phrase, dropped):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select --python-editor-browser chrome")
    from playwright.sync_api import expect, sync_playwright
    from python_web_classroom import _grant_browser

    demo, _, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1"
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    draft = admin.create_python_workshop(course, creation_key="upload-disclosure-" + policy, preset=PRESET)
    draft = admin.update_draft(course, draft["draft_id"], draft["revision"], result_policy=policy,
                               due_at="2099-12-17T04:50:00Z")
    job = admin.queue_check(course, draft["draft_id"], draft["revision"], True)
    deadline = time.monotonic() + 120
    while job["status"] in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(.2)
        job = admin.get_check(course, job["job_id"])
    assert job["status"] == "succeeded"
    assignment = admin.publish(course, draft["draft_id"], draft["revision"]).assignment_id
    with ZipFile(BytesIO(demo["build_workshop"](PRESET)["grading"])) as grading:
        first = grading.read("solution/main.py").decode() + "\n# accepted upload\n"
    second = "print('rejected replacement')\n"
    scope = f"{origin}/student/api/course/{course}/assignments/{assignment}"
    endpoint = scope + "/submissions"
    # Limit only this temporary course. The same SQLite checks used by real
    # submissions must reject the second attempt after the first is graded.
    service = web.facade.services[course]
    monkeypatch.setattr(service, "submission_policy", replace(service.submission_policy, max_daily_per_student=1))
    errors, posts = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def profile():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.set_default_timeout(20_000)
            return ctx

        staff = profile()
        name, value = instructor.cookie.split("=", 1)
        staff.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        teacher = staff.new_page()
        assert teacher.goto(f"{origin}{base}/assignments/{assignment}").ok
        _grant_browser(teacher, tmp_path)
        notice = teacher.locator("[data-handoff-notice]").input_value()
        assert phrase in notice and "100점 만점" in notice

        student = profile().new_page()
        get = student.get_by_test_id
        student.on("request", lambda r: posts.append(r.method) if r.url == endpoint else None)
        assert student.goto(f"{origin}/app/student?course_key={course}&assignment={assignment}").ok
        student.locator("form input[name=student_key]").fill("990003")
        student.locator("form input[name=password]").fill(pins["990003"])
        student.locator("form:has(input[name=student_key]) button").first.click()
        student.get_by_role("button", name="나중에 선택하고 닫기").click()
        expect(get("assignment-grading")).to_contain_text(phrase)
        expected = get("assignment-grading").inner_text()
        assert "100점 만점" in expected

        def send(source, *, disconnect=False):
            get("web-submission-open").click()
            get("web-submission-file").set_input_files(
                dict(name="main.py", mimeType="text/x-python", buffer=source.encode()))
            expect(get("web-submission-preview")).to_have_text(source)
            expect(get("web-submission-grading")).to_have_text(expected)
            expect(get("web-submission-confirm")).not_to_be_checked()
            get("web-submission-confirm").check()
            if disconnect:
                # Unlike a lost 202, the first upload never reaches the server.
                # Looking it up must neither retransmit source nor consume an attempt.
                attempts = []

                def cut_first(route):
                    attempts.append(route.request.post_data)
                    if len(attempts) == 1:
                        route.abort("connectionreset")
                    else:
                        route.continue_()

                student.route(endpoint, cut_first)
                get("web-submission-send").click()
                lookup = get("web-receipt-lookup")
                expect(lookup).to_be_enabled()
                expect(get("web-receipt-review")).to_have_count(0)
                get("web-receipt-issue").get_by_role("link", name="이 과제 제출 기록과 점수 확인").click()
                expect(get("web-submission-preview")).to_have_count(0)
                expect(lookup).to_be_enabled()
                assert len(attempts) == 1
                with student.expect_response(endpoint) as missing:
                    lookup.click()
                assert missing.value.status == 404
                assert missing.value.json()["error"]["code"] == "receipt_not_found"
                query = parse_qs(attempts[1], keep_blank_values=True)
                assert query["action"] == ["lookup"] and "source" not in query
                assert query["request_id"] == parse_qs(attempts[0])["request_id"]
                get("web-receipt-review").click()
                expect(get("web-submission-preview")).to_have_text(source)
                expect(get("web-submission-confirm")).not_to_be_checked()
                expect(get("web-submission-send")).to_be_disabled()
                assert len(attempts) == 2 and not student.request.get(scope).json()["result"]["overview"]["history"]
                get("web-submission-confirm").check()
            with student.expect_response(endpoint) as response:
                get("web-submission-send").click()
            if disconnect:
                assert len(attempts) == 3 and attempts[0] == attempts[2]
                student.unroute(endpoint, cut_first)
                expect(get("web-receipt-issue")).to_have_count(0)
            return response.value

        accepted = send(first, disconnect=dropped)
        assert accepted.status == 202
        sid = accepted.json()["result"]["submission_id"]
        expect(get("web-submission-receipt")).to_have_attribute("data-submission-id", sid)
        if policy == "after_deadline":
            expect(get("web-submission-receipt")).to_contain_text("공개 대기", timeout=60_000)
            row, = student.request.get(scope).json()["result"]["overview"]["latest"]
            assert row["submission_id"] == sid and row.get("score") is None and row.get("published_at") is None
            assert not row.get("rubric") and not row.get("diagnostics")
            assert "100 / 100점" not in student.locator("body").inner_text()
            assert not errors and posts == ["POST"]
            return
        result = student.locator(f'article[data-score-assignment="{assignment}"]')
        expect(result.locator("dd").first).to_have_text("100 / 100점", timeout=60_000)
        if policy == "score_only":
            row, = student.request.get(scope).json()["result"]["overview"]["latest"]
            assert row["submission_id"] == sid and row["score"] == 100
            assert row["feedback_policy"] == "score_only"
            expect(result.get_by_role("button", name=re.compile("^평가 항목"))).to_have_count(0)
            assert not errors and posts == ["POST"]
            return
        result.get_by_text("복습하러 가기", exact=True).click()
        reopen = get("practice-submitted-open")
        expect(reopen).to_contain_text("제출한 파일로 수정 · 버전 1")
        rejected = send(second)
        assert rejected.status == 429 and rejected.json()["error"]["code"] == "submission_limit_exceeded"
        expect(student.get_by_text("채점 대기 또는 하루 제출 한도에 도달했습니다.", exact=False)).to_be_visible()
        expect(get("web-submission-confirm")).not_to_be_checked()
        expect(get("web-receipt-lookup")).to_have_count(0)
        student.get_by_role("button", name="선택 취소", exact=True).click()
        get("web-submission-open").click()
        expect(reopen).to_contain_text("제출한 파일로 수정 · 버전 1")
        expect(get("restore-server-submission")).to_have_count(0)
        reopen.click()
        expect(get("practice-editor-code")).to_have_value(first)
        assert posts == ["POST"] * (4 if dropped else 2), "Reopening must not query source or resubmit"
        assert student.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        overview = student.request.get(scope).json()["result"]["overview"]
        for section in ("history", "latest"):
            assert [row["submission_id"] for row in overview[section]] == [sid]
        assert overview["latest"][0]["score"] == 100
        assert not errors
        print("HTTPS · one accepted upload, one daily-limit refusal, version 1 reopened locally, score unchanged")
