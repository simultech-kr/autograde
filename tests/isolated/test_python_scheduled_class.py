"""A teacher-made lesson opens at its real server time. Uses a disposable HTTPS site only."""
import csv
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import unescape
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import shutil
from time import monotonic
from zipfile import ZipFile

import pytest

from test_mac_static_portal import _attempt, _submit_preview
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, _expected_lesson, _stock_lab
from test_python_practice_portal import _download


def _check_gradebook(instructor, base, title, receipt, solution):
    path = base + "/semester-results"
    links = [unescape(url) for url in re.findall(r'href="([^"]+)"', instructor.request(path).decode())]

    def download(name):
        return instructor.request(next(link for link in links if link.startswith(f"{path}/{name}?") and "scope=all" in link))

    grades = download("grades.csv")
    header, *rows = csv.reader(StringIO(grades.decode("utf-8-sig"), newline=""), strict=True)
    assert header == ["학번", "이름", title, "총점"] and len(rows) == 3
    with ZipFile(BytesIO(download("submissions.zip"))) as archive:
        assert archive.read("grades.csv") == grades
        manifest = json.loads(archive.read("manifest.json"))
        students = {row["student_key"]: row["cells"][0] for row in manifest["students"]}
        assert set(students) == {"990001", "990002", "990003"}
        for row, student in zip(rows, manifest["students"], strict=True):
            assert row[:2] == [student["student_key"], student["name"]]
            if student["student_key"] == "990003":
                assert list(map(float, row[2:])) == [100, 100]
            else:
                assert row[2:] == ["", ""]
        latest = students.pop("990003")
        assert latest["submission_id"] == receipt and latest["score"] == 100
        assert archive.read(latest["directory"] + "/main.py") == solution
        assert all(not item["has_receipt"] and item["score"] is None for item in students.values())


def _offline_submission(browser, root, html, student, scope, assignment, source):
    """Move the student's actual offline download into the portal's file picker."""
    from playwright.sync_api import expect

    exercise = root / PAGE
    exercise.write_bytes(html)
    offline = browser.new_context(offline=True, service_workers="block")
    local = offline.new_page()
    local.goto(exercise.as_uri())
    expect(local.locator("#source")).not_to_have_value("")
    local.locator("#source").fill(source)
    local.locator("#run").click()
    expect(local.locator("#count")).to_have_text("1 / 1 통과", timeout=30000)
    local.locator("#export").click()
    with local.expect_download() as saved:
        local.get_by_role("button", name="파일 저장", exact=True).click()
    assert saved.value.suggested_filename == "main.py"
    answer = root / "main.py"
    saved.value.save_as(answer)
    assert answer.read_bytes() == source.encode()
    offline.close()
    student.bring_to_front()
    student.get_by_test_id("web-submission-open").click()
    student.get_by_test_id("web-submission-file").set_input_files(answer)
    return _submit_preview(student, scope, assignment, source, 70, "—")


@pytest.mark.parametrize("combined", [False, True], ids=["separate", "combined"])
def test_professor_import_authorize_then_student_submits(classroom_tls, request, tmp_path, combined):
    """Exercise real scheduled permissions with a reviewed instructor export, never arbitrary Python."""
    channel = request.config.getoption("--python-editor-browser")
    path = os.getenv("AUTOGRADE_TEST_AUTHOR_ZIP")
    if not channel or not path:
        pytest.skip("Supply the 70/30 lesson export and Chrome for the timed publication rehearsal")
    from playwright.sync_api import sync_playwright, expect
    source = Path(path)
    assert source.is_file() and source.stat().st_size < 65536 and __debug__
    raw = source.read_bytes()
    assert sha256(raw).hexdigest() == 'fc86dc9a085d2c02cbc0f4ebb27ae69b38d2b1d9222ccd4419a4aa59a649e8dc'
    with ZipFile(BytesIO(raw)) as archive:
        doc = json.loads(archive.read("document.json"))
        lesson = _expected_lesson(dict(document=doc, starter=archive.read("starter.zip"))) | {"task": doc["description"]}
        codes = {}
        for key in ('solution', 'negative'):
            with ZipFile(BytesIO(archive.read(key + '.zip'))) as code:
                codes[key] = code.read("main.py").decode()

    _, _, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin)
    stock = _stock_lab(tmp_path)
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(stock, installed)
    errors = []

    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def new_page():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block",
                                      locale="ko-KR", timezone_id="UTC")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            ctx.set_default_timeout(12_000)
            return ctx.new_page()

        owner = new_page()
        name, value = instructor.cookie.split("=", 1)
        owner.context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        assert owner.goto(origin + base + "/assignments/import").ok
        owner.locator("#assignment-archive").set_input_files(
            dict(name="Autograde-Instructor-Python.zip", mimeType="application/zip", buffer=raw))
        owner.locator("[data-import-preview]").click()
        expect(owner.locator("[data-import-summary]")).to_contain_text(doc["title"])
        owner.locator('form:has(#assignment-archive) [name=no_deadline]').check()
        owner.get_by_role("button", name="비공개 초안으로 가져오기", exact=True).click()
        expect(owner).to_have_url(re.compile("/drafts/[^/?#]+"))
        edit = owner.url
        key = edit.split("/")[-1]
        assert admin.get_draft(course, key)["visibility"] == "draft"
        # Save the time as a teacher using the form (KST even in a UTC browser).
        clock = timezone(timedelta(hours=9))
        start = (datetime.now(clock) + timedelta(seconds=104)).replace(second=0, microsecond=0)
        form = owner.locator("form[data-form-kind=problem]")
        form.locator("[name=opens_at]").fill(start.strftime("%Y-%m-%dT%H:%M"))
        form.locator("button[type=submit]").click()
        expect(owner.locator("[data-draft-revision]")).to_have_text("2")
        owner.locator("[name=trusted_code]").check()
        owner.locator('form[action$="/checks"] button[type=submit]').click()
        until = monotonic() + 45
        while not (draft := admin.get_draft(course, key))["can_publish"]:
            assert monotonic() < until and (draft["latest_check"] or {}).get("status") != "failed"
            owner.wait_for_timeout(200)
        assert [x["score"] for x in draft["latest_check"]["details"]["cases"]] == [100, 70]
        assert owner.goto(edit).ok
        publish = owner.locator('form[action$="/publish"]')
        if combined:
            expect(publish.locator('[value=ide]')).to_be_checked()
            expect(publish.locator('[name=confirm_web]')).to_be_disabled()
            publish.locator('[name=confirm]').check()
            publish.locator('[value=schedule]').check()
            expect(publish.locator('[name=confirm]')).not_to_be_checked()
            publish.locator('[name=confirm_practice]').check()
            assert not publish.evaluate("f => f.checkValidity()")
            publish.locator('[name=confirm_web]').check()
            for width in (320, 768, 1280):
                owner.set_viewport_size({"width": width, "height": 930})
                assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")
                publish.screenshot(path=tmp_path / f"publish-{width}.png")
        publish.locator("[name=confirm]").check()
        publish.locator("button[type=submit]").click()
        if combined:
            expect(owner).to_have_url(re.compile(r"/assignments/[^?#]+#student-handoff$"))
        else:
            owner.get_by_test_id("browser-setup-link").click()
        assignment = admin.get_draft(course, key)["published_assignment_id"]
        assert assignment
        panel = owner.locator("#browser-setup")
        expect(panel).to_contain_text(start.strftime("%Y-%m-%d %H:%M KST"))
        for width in (320, 375, 1280):
            owner.set_viewport_size({"width": width, "height": 930})
            assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            panel.screenshot(path=tmp_path / f"schedule-{width}.png")
        reserve = owner.get_by_test_id("browser-reservation")
        if combined:
            expect(reserve.locator("[name=reservation]")).to_have_value("cancel")
        for command in (() if combined else ("schedule", "cancel", "schedule")):
            expect(reserve.locator("[name=reservation]")).to_have_value(command)
            for checkbox in reserve.locator("input[type=checkbox]").all():
                assert not checkbox.is_checked()
                checkbox.check()
            reserve.get_by_role("button").click()
            expect(reserve.locator("[name=reservation]")).to_have_value("cancel" if command == "schedule" else "schedule")
        notice = owner.locator("[data-handoff-notice]").input_value()
        assert start.strftime("%Y-%m-%d %H:%M KST") in notice and "브라우저에서 실습" in notice
        assert "-10 1" not in notice and "instructor" not in notice
        link = owner.locator("[data-handoff-url]").input_value()
        assert link == f"{origin}/app/student?course_key={course}&assignment={assignment}"
        panel.screenshot(path=tmp_path / "scheduled.png")
        roster = owner.get_by_test_id("opening-results")
        expect(roster).to_be_hidden()
        assert roster.get_attribute("href") is None
        owner.evaluate("window.checkSameTeacherPage = true")
        catalog = owner.context.new_page()
        assert catalog.goto(origin + base + "/assignments?visibility=scheduled").ok
        expect(catalog.get_by_test_id("catalog-browser-setup")).to_contain_text("브라우저 실습 예약됨")
        catalog.close()

        student = new_page()
        # A student with a misconfigured clock still waits for the server.
        student.add_init_script("const clock = Date.now.bind(Date); Date.now = () => clock() + 7200000")
        assert student.goto(link).ok
        student.locator("form input[name=student_key]").fill("990003")
        student.locator("form input[name=password]").fill(pins["990003"])
        student.locator("form:has(input[name=student_key]) button").first.click()
        student.get_by_role("button", name="나중에 선택하고 닫기").click()
        parent = origin + "/student/api/course/" + course
        scope = parent + "/assignments/" + assignment
        course_data = student.request.get(parent).json()["result"]
        assert "reserved_opens_at" not in course_data["overview"]
        pending = student.request.get(scope).json()["result"]["overview"]
        assert pending["reserved_opens_at"] and not any(pending[k] for k in ("assignments", "latest", "history"))
        assert doc["title"] not in json.dumps(pending, ensure_ascii=False)
        waiting = student.get_by_test_id("reserved-opening")
        expect(waiting).to_contain_text("실습 시작 전입니다")
        expect(waiting).to_contain_text("KST 시작")
        expect(waiting.get_by_role("timer")).to_contain_text("남음")
        assert doc["title"] not in student.locator("body").inner_text()
        student.evaluate("window.checkSameStudentPage = true")
        for width in (320, 1280):
            student.set_viewport_size({"width": width, "height": 940})
            assert student.evaluate("document.documentElement.scrollWidth <= innerWidth")
            waiting_panel = waiting.locator("..")
            assert waiting_panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            waiting_panel.screenshot(path=tmp_path / f"waiting-{width}.png")
        assert all(not task.get("practice_zip") and not task.get("web_submission_revision")
                   for task in course_data["overview"]["assignments"])
        token = course_data["csrf"]
        for endpoint, values in (
            (scope + "/practice.zip", {}),
            (scope + "/submissions", dict(request_id="b"*32, revision="0"*64, source="cHJpbnQoMSk")),
            (parent + "/claims", {"assignment_id": assignment}),
        ):
            res = student.request.post(endpoint, headers={"Origin": origin}, form=dict(csrf=token, **values))
            assert res.status in (403, 404, 409), (endpoint.rsplit("/", 1)[1], res.status)
            assert res.json()["ok"] is False
        assert student.get_by_test_id("practice-open").count() == 0
        seconds = (start - datetime.now(clock)).total_seconds()
        assert 0 < seconds < 110
        print("Blocked practice, official submission and IDE claim. Waiting for opening:", int(seconds), flush=True)
        card = student.locator(f'article[data-assignment="{assignment}"]')
        expect(card).to_contain_text(doc["title"], timeout=int(seconds * 1000) + 6500)
        delay = (datetime.now(clock) - start).total_seconds()
        assert 0 <= delay < 7 and student.evaluate("window.checkSameStudentPage === true")
        expect(waiting).to_have_count(0)
        owner.bring_to_front()
        expect(roster).to_be_visible(timeout=6000)
        assert owner.evaluate("window.checkSameTeacherPage === true")
        assert roster.get_attribute("href") == f"{base}/submissions?assignment_id={assignment}"
        expect(reserve.locator("button[type=submit]")).to_be_disabled()
        expect(owner.locator("[data-handoff-notice]")).to_have_count(0)
        owner.get_by_test_id("assignment-opening").screenshot(path=tmp_path / "opened.png")
        student.bring_to_front()
        # The filename replaces the middle dot. The lesson itself must retain its complete title.
        html = _download(student, card, scope + "/practice.zip", lesson, stock,
                         expected_filename="Autograde-실습 01 _ 정수 덧셈-연습.zip")
        if combined:
            result, first = _offline_submission(browser, tmp_path, html, student, scope, assignment, codes["negative"])
        else:
            result, first = _attempt(student, scope, assignment, codes["negative"], 1, 70, "—", total=1)
        result.screenshot(path=tmp_path / "partial.png")
        result.get_by_role("button", name="평가 항목·수정 힌트 보기").click()
        expect(result).to_contain_text(doc["tests"][1]["hint"])
        assert "-10 1" not in result.inner_text() and "print(abs(" not in result.inner_text()
        result.screenshot(path=tmp_path / "hint.png")
        result.get_by_text("과제로 돌아가기", exact=True).click()
        if combined:
            expect(student.get_by_test_id("practice-submitted-open")).to_contain_text("버전 1")
            card.screenshot(path=tmp_path / "resume.png")
        result, last = _attempt(student, scope, assignment, codes["solution"], 1, 100, "70 / 100점", total=1,
                                resume=codes["negative"] if combined else None)
        assert first != last and not errors, errors
        expect(result.get_by_text("+30점", exact=True)).to_be_visible()
        result.screenshot(path=tmp_path / "corrected.png")
        owner.bring_to_front()
        with owner.context.expect_page() as selected:
            roster.click()
        results = selected.value
        results.wait_for_load_state()
        # The canonical roster URL redirects to the Next dashboard on this
        # server. Check both that portal and its explicit HTML fallback.
        expect(results.get_by_test_id("assignment-select")).to_have_value(assignment)
        expect(results.get_by_test_id("results-summary")).to_contain_text("제출 학생 1명")
        expect(results.get_by_test_id("result-row")).to_have_count(3)
        expect(results.get_by_test_id("current-score").first).to_contain_text("100 / 100점")
        expect(results.get_by_test_id("previous-best").first).to_contain_text("70 / 100점")
        expect(results.get_by_test_id("case-resolved-2")).to_contain_text("1명")
        results.get_by_test_id("case-insights").screenshot(path=tmp_path / "resolved.png")
        results.get_by_test_id("case-resolved-2").click()
        expect(results.get_by_test_id("result-row")).to_have_count(1)
        expect(results.get_by_test_id("result-row")).to_contain_text("990003")
        results.locator("[data-result-list]").screenshot(path=tmp_path / "roster.png")
        assert results.goto(f"{origin}{base}/submissions?assignment_id={assignment}&legacy=1").ok
        summary = results.locator("[data-result-assignment-summary]")
        expect(summary).to_have_count(1)
        expect(summary).to_have_attribute("data-assignment-id", assignment)
        expect(summary).to_have_attribute("data-submitted", "1")
        expect(summary).to_contain_text(doc["title"])
        latest = results.locator('[data-result-key][data-submitted="yes"]')
        expect(latest).to_have_count(1)
        expect(latest).to_have_attribute("data-publication", "published")
        expect(latest).to_contain_text("100")
        assert not errors, errors
        _check_gradebook(instructor, base, doc["title"], last, codes["solution"].encode())
        print("Official results received in the teacher roster, automatic opening delay:", round(delay, 3))
        from autograde import python_web_policy
        records = dict(synthetic=True, production_approved=False, browser=browser.version,
                       public_examples=1, private_cases=1, real_clock=True, early_access_denied=True,
                       opening_delay_seconds=round(delay, 3), waiting_notice=True, teacher_saw_submission=True,
                       gradebook_source_checked=True, enrolled=3, submitted=1, missing=2,
                       reservation_cancelled_and_recreated=not combined, original_title=doc["title"],
                       published_with_browser=combined, submitted_offline_file=combined,
                       exact_file_resumed=combined,
                       author_zip_sha256=sha256(raw).hexdigest(),
                       policy_sha256=sha256(Path(python_web_policy.__file__).read_bytes()).hexdigest(),
                       public_passes=[1, 1], scores=[70, 100], previous_best=70,
                       feedback_visible=True, private_input_hidden=True, distinct_receipts=first != last,
                       screens={f.name: sha256(f.read_bytes()).hexdigest() for f in sorted(tmp_path.glob("*.png"))})
        (tmp_path / "lesson.json").write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n")
        print("Scheduled class opened. One public case, official 70 → 100. Distinct submission IDs.", flush=True)
