"""Opt-in browser acceptance against the installed, disposable HTTPS service."""
from datetime import datetime
import os
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlsplit
import zipfile


def rehearse(browser_config, root, teacher, portal, course, assignment, code, pin, check_zip, check_files,
             enroll_inline=None, *, renew=False):
    from playwright.sync_api import expect, sync_playwright

    channel, evidence = browser_config
    real_expiry = os.environ.get("AUTOGRADE_REAL_EXPIRY") == "1"
    if real_expiry:
        assert renew and enroll_inline, "Real expiry needs an installed portal with browser renewal"
    origin = portal.server.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1"
    course_url = f"{origin}/student/api/course/{course}/assignments/{assignment}"
    progress = root / "source/web/src/features/student/PendingReceipt.tsx"
    live_receipt = progress.is_file() and b"WebSubmissionProgress" in progress.read_bytes()
    decoder = progress.with_name("practicePackage.ts")
    resume_file = decoder.is_file() and b"165485336486cc4c3c1d3cd7a1bbc4f22e2bd6da2b86639c7c28ab12f5f82310" in decoder.read_bytes()
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def profile():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            ctx.set_default_timeout(15_000)
            return ctx

        faculty = profile()
        name, value = teacher.cookie.split("=", 1)
        faculty.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        owner = faculty.new_page()
        assert owner.goto(f"{origin}/courses/{course}/instructor/assignments/{assignment}").ok

        def toggle(testid, enable):
            owner.bring_to_front()
            form = owner.get_by_test_id(testid)
            state = form.locator('input[name="state"]')
            expect(state).to_have_value("on" if enable else "off")
            if enable:
                form.locator('input[name="confirm"]').check()
            form.get_by_role("button").click()
            expect(state).to_have_value("off" if enable else "on")

        # Earlier installed releases only have the two independent switches.
        combined = owner.get_by_test_id("browser-setup").count() > 0
        toggle("practice-sharing", True)
        url = owner.locator("[data-handoff-url]").input_value()
        assert url == f"{origin}/app/student?course_key={course}&assignment={assignment}"
        student = profile().new_page()
        assert student.goto(url).ok
        student.locator("form input[name=student_key]").fill("990002")
        student.locator("form input[name=password]").fill(pin)
        student.locator("form:has(input[name=student_key]) button").first.click()
        student.get_by_role("button", name="나중에 선택하고 닫기").click()
        button = student.get_by_test_id("web-submission-open")
        expect(student.get_by_test_id("practice-download")).to_be_visible()
        expect(button).to_have_count(0)
        expect(student.get_by_test_id("practice-open")).to_have_count(0)
        with student.expect_download() as download:
            student.get_by_test_id("practice-download").click()
        package = Path(download.value.path())
        check_zip(root, code, package.read_bytes())
        html = evidence / "practice.html"
        with zipfile.ZipFile(package) as archive:
            html.write_bytes(archive.read("Autograde-Python-Lab.html"))
        if combined:
            # Verify file-only permission independently, then start the new
            # instructor flow with neither permission previously granted.
            toggle("practice-sharing", False)
        toggle("web-submission", True)
        if combined:
            student.bring_to_front()
            assert student.goto(url).ok
            expect(button).to_be_visible()
            expect(student.get_by_test_id("practice-download")).to_have_count(0)
            expect(student.get_by_test_id("practice-open")).to_have_count(0)
            toggle("web-submission", False)
            _grant_browser(owner, evidence)
        if renew:
            notice = owner.locator("[data-handoff-notice]").input_value()
            assert all(s in notice for s in ("브라우저에서 실습", "예제 실행", "제출 전 확인하기", "이 코드로 공식 제출"))
            print("Instructor handoff · verified live browser practice announcement", flush=True)
        owner.locator("#web-submission").screenshot(path=evidence / "instructor.png")
        ids = []
        with browser.new_context(offline=True, service_workers="block", locale="ko-KR") as offline:
            lab = offline.new_page()
            lab.goto(html.as_uri())
            assert not lab.evaluate("navigator.onLine")
            for source, passed, grade, width in (("partial.py", 2, 60, 375), ("solution.py", 3, 100, 1366)):
                lab.bring_to_front()
                payload = (code / source).read_bytes() + b"\n# Browser classroom\n"
                lab.locator("#source").fill(payload.decode())
                lab.locator("#run").click()
                expect(lab.locator("#count")).to_have_text(f"{passed} / 3 통과", timeout=25_000)
                lab.locator("#export").click()
                with lab.expect_download() as saved:
                    lab.locator("#modal .solid").click()
                assert saved.value.suggested_filename == "main.py"
                exported = Path(saved.value.path())
                assert exported.read_bytes() == payload
                student.bring_to_front()
                student.set_viewport_size(dict(width=width, height=900))
                student.emulate_media(color_scheme="dark" if width < 500 else "light")
                # A submission from the list must load the first scoped snapshot from scratch.
                recover_score = live_receipt and grade == 100
                target = f"{origin}/app/student?course_key={course}" if recover_score else url
                assert student.goto(target).ok
                exercise = student
                if recover_score:
                    expect(student.get_by_role("combobox", name="표시할 과제")).to_be_visible()
                    exercise = student.locator(f'article[data-assignment="{assignment}"]')
                    expect(exercise.get_by_test_id("web-submission-open")).to_have_text("웹에서 다시 제출")
                if combined and not ids:
                    expect(student.get_by_test_id("practice-open")).to_be_visible()
                    student.get_by_role("navigation", name="수업 메뉴").get_by_role("link", name="내 점수").click()
                    card = student.locator(f'article[data-score-assignment="{assignment}"]')
                    expect(card).to_contain_text("브라우저에서 실습")
                    start = card.get_by_test_id("score-open-assignment")
                    expect(start).to_have_text("과제 열기")
                    card.screenshot(path=evidence / "score-start.png")
                    start.click()
                    expect(student).to_have_url(url)
                    expect(student.locator(f'article[data-assignment="{assignment}"]').get_by_test_id("practice-open")).to_be_visible()
                open_submission = exercise.get_by_test_id("web-submission-open")
                open_submission.click()
                exercise.get_by_test_id("web-submission-file").set_input_files(
                    dict(name="main.py" if resume_file and not ids else "나의 답안.py",
                         mimeType="text/x-python", buffer=exported.read_bytes()))
                expect(exercise.get_by_test_id("web-submission-preview")).to_have_text(payload.decode())
                if resume_file and not ids:
                    payload = _resume_file(student, payload, course_url, evidence)
                send = exercise.get_by_test_id("web-submission-send")
                expect(send).to_be_disabled()
                exercise.get_by_test_id("web-submission-confirm").check()
                assert student.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                student.screenshot(path=evidence / f"submit-{width}.png", full_page=True)
                if grade == 100:
                    open_submission.locator("..").screenshot(path=evidence / "review.png")
                if combined and not ids:
                    receipt = _recover_first_submission(student, course_url + "/submissions", send, evidence)
                elif recover_score:
                    receipt = _recover_first_score(student, course_url, assignment, send)
                else:
                    with student.expect_response(course_url + "/submissions") as response:
                        send.click()
                    assert response.value.status == 202, response.value.status
                    receipt = response.value.json()["result"]
                sid = receipt["submission_id"]
                assert not receipt["replayed"] and sid not in ids
                ids.append(sid)
                expect(student.get_by_test_id("web-submission-receipt")).to_have_attribute("data-submission-id", sid)
                scores = student.locator(f'article[data-score-assignment="{assignment}"] dd')
                expect(scores.nth(0)).to_have_text(f"{grade} / 100점", timeout=60_000)
                expect(scores.nth(1)).to_have_text("—" if grade == 60 else "60 / 100점")
                student.screenshot(path=evidence / f"score-{width}.png", full_page=True)
                assert student.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                article = student.locator(f'article[data-score-assignment="{assignment}"]')
                if grade == 60:
                    article.get_by_role("button", name=re.compile("^평가 항목")).first.click()
                    criteria = article.locator("details[data-status]")
                    # The five graded cases are accompanied by a syntax precheck.
                    expect(criteria).to_have_count(6)
                    expect(article.locator("details[data-status][open]")).to_have_count(2)
                    hint = criteria.filter(has_text="31분을 이용하면")
                    expect(hint.locator("h5").last).to_be_visible()
                    hint.screenshot(path=evidence / "hint.png")
                else:
                    expect(article.get_by_text("+40점", exact=True)).to_be_visible()
                    article.screenshot(path=evidence / "improved.png")
                overview = student.request.get(course_url).json()["result"]["overview"]
                assert not overview["assignments"][0]["accepted_at"]
                latest, = overview["latest"]
                assert latest["submission_id"] == sid
                if combined:
                    assert [row["submission_id"] for row in overview["history"]] == ids[::-1]
                csv, archive = check_files(teacher, course, "latest", (sid, grade, latest["code_version"]), payload,
                                           student_key="990002", count=2)
                (evidence / f"grades-{grade}.csv").write_bytes(csv)
                (evidence / f"submissions-{grade}.zip").write_bytes(archive)
                print(f"Browser · offline {passed}/3 → web {grade}/100, prior score, CSV and main.py verified", flush=True)
        if enroll_inline:
            editor_pin = enroll_inline()
            if real_expiry:
                student.bring_to_front()
                assert student.goto(url).ok
                student.get_by_test_id("practice-open").click()
                student.get_by_test_id("practice-editor-code").fill(_SEAT_DRAFT)
                expect(student.get_by_test_id("practice-editor-code")).to_have_value(_SEAT_DRAFT)
                assert student.request.get(course_url).status == 200
            student_portal = root / "source/web/src/features/student/StudentPortal.tsx"
            _rehearse_editor(profile(), teacher, course, assignment, code, editor_pin,
                             check_files, evidence, url, course_url, toggle, renew, student if real_expiry else None,
                             custom_input=(root / "source/src/autograde/python_faculty.py").is_file(),
                             review_logout=b'data-testid="logout-review"' in student_portal.read_bytes())
            if real_expiry:
                # The other profile has logged out. Sign in at the original
                # seat without reloading the page or clearing its storage.
                toggle("web-submission", True)
                student.bring_to_front()
                _seat_login(student, "990003", editor_pin)
                student.get_by_test_id("practice-open").click()
                next_source = student.get_by_test_id("practice-editor-code")
                expect(next_source).to_be_visible()
                assert _SEAT_DRAFT not in next_source.input_value()
                assert student.request.get(course_url).json()["result"]["student_key"] == "990003"
                student.get_by_test_id("practice-editor-close").click()
                student.get_by_role("button", name="로그아웃", exact=True).click()
                expect(student.locator("form input[name=student_key]")).to_be_visible()
                assert student.request.get(course_url).status == 401
                toggle("web-submission", False)
                student.bring_to_front()
                assert student.goto(url).ok
                _seat_login(student, "990002", pin)
                print("Real expiry · separate student on the expired seat saw only a new starter, original grade retained", flush=True)
        else:
            toggle("web-submission", False)
        student.bring_to_front()
        assert student.goto(url).ok
        expect(student.get_by_test_id("practice-download")).to_be_visible()
        expect(button).to_have_count(0)
        expect(student.get_by_test_id("practice-open")).to_have_count(0)
        latest, = student.request.get(course_url).json()["result"]["overview"]["latest"]
        assert latest["submission_id"] == ids[-1]
        toggle("practice-sharing", False)
        assert not errors
        print("Web submission withdrawal preserved the last grade and independent ZIP access", flush=True)


def _resume_file(student, payload, course_url, evidence):
    """Reload an actual offline export and require consent for the edited bytes."""
    from playwright.sync_api import expect
    get = student.get_by_test_id
    practice = get("practice-file-open")
    editor = get("practice-editor")
    source = get("practice-editor-code")
    calls = []

    def collect(req):
        if req.method == "POST":
            calls.append((req.url, set(parse_qs(req.post_data or "", keep_blank_values=True))))

    student.on("request", collect)
    try:
        expect(practice).to_be_visible()
        expect(get("practice-open")).to_have_count(0)
        get("web-submission-confirm").check()
        student.screenshot(path=evidence / "reopen-file.png", full_page=True)
        with student.expect_response(course_url + "/practice.zip") as package:
            practice.click()
        assert package.value.status == 200
        expect(editor).to_be_visible(timeout=15000)
        expect(source).to_have_value(payload.decode())
        notices = editor.locator("summary").filter(has_text="Python 실행 환경과 오픈소스 고지").locator("..")
        expect(notices.locator("details")).to_have_count(14)
        expect(notices.locator("summary").last).to_contain_text("BLAKE2")
        edited = payload + "\n# 저장한 main.py에서 계속 실습\n".encode()
        source.fill(edited.decode())
        get("practice-editor-run").click()
        expect(get("practice-editor-results")).to_have_text("2 / 3 통과", timeout=25_000)
        student.screenshot(path=evidence / "reopen-edited.png")
        get("practice-editor-use").click()
        expect(editor).to_have_count(0)
        assert get("web-submission-preview").text_content() == edited.decode()
        expect(get("web-submission-confirm")).not_to_be_checked()
        expect(get("web-submission-send")).to_be_disabled()
        assert calls == [(course_url + "/practice.zip", {"csrf"})], "Unexpected request during local practice"
        print("Reopened main.py · exported source, 14 notices, local edit, no upload and renewed confirmation", flush=True)
        return edited
    finally:
        student.remove_listener("request", collect)


def _grant_browser(owner, evidence):
    """Turn on both permissions through the instructor's two explicit confirmations."""
    from playwright.sync_api import expect

    panel = owner.locator("#browser-setup")
    form = panel.get_by_test_id("browser-setup")
    expect(panel.get_by_role("heading")).to_contain_text("0/2")
    for field in ("confirm_practice", "confirm_web"):
        confirm = form.locator(f'input[name="{field}"]')
        expect(confirm).not_to_be_checked()
        confirm.check()
    panel.screenshot(path=evidence / "browser-setup.png")
    form.get_by_role("button").click()
    expect(panel.get_by_role("heading")).to_contain_text("2/2")
    expect(form).to_have_count(0)
    for control in ("practice-sharing", "web-submission"):
        expect(owner.get_by_test_id(control).locator('input[name="state"]')).to_have_value("off")
    panel.screenshot(path=evidence / "browser-ready.png")
    print("Browser setup · separate ZIP and file permissions, then both enabled with one confirmation form", flush=True)


def _recover_first_score(student, course_url, assignment, send):
    """Drop only the initial assignment GET after acceptance. Stay on the same page until publication."""
    from playwright.sync_api import expect

    endpoint = course_url + "/submissions"
    actions = []

    def observe(request):
        if request.method == "POST" or request.is_navigation_request():
            actions.append((request.method, request.url))

    def drop_read(route):
        if route.request.method == "GET":
            route.abort("connectionreset")
        else:
            route.continue_()

    student.on("request", observe)
    student.route(course_url, drop_read, times=1)
    try:
        with (student.expect_response(lambda r: r.url == course_url and r.request.method == "GET" and r.ok,
                                      timeout=60_000),
              student.expect_event("requestfailed", predicate=lambda r: r.url == course_url and r.method == "GET"),
              student.expect_response(endpoint) as accepted):
            send.click()
        assert accepted.value.status == 202
        receipt = accepted.value.json()["result"]
        progress = student.get_by_test_id("web-submission-receipt")
        expect(progress).to_have_attribute("data-submission-id", receipt["submission_id"])
        expect(progress.get_by_role("status")).to_contain_text("100 / 100점", timeout=60_000)
        progress.get_by_role("button", name="점수와 이전 최고점 보기", exact=True).click()
        title = student.locator(f'article[data-score-assignment="{assignment}"] h3[id="score-title-{assignment}"]')
        expect(title).to_be_focused()
        assert actions == [("POST", endpoint)]
        print("Browser score recovery · dropped first GET, one POST, 100/100 and score focus verified", flush=True)
        return receipt
    finally:
        student.unroute(course_url, drop_read)
        student.remove_listener("request", observe)


def _recover_first_submission(student, endpoint, send, evidence):
    """Let the server accept the answer once, then drop its response before Chrome sees it."""
    from playwright.sync_api import expect

    requests, accepted = [], []

    def lose_once(route):
        request = route.request
        assert request.method == "POST"
        fields = parse_qs(request.post_data or "", keep_blank_values=True, strict_parsing=True)
        requests.append(set(fields))
        if len(requests) == 1:
            assert requests[0] == {"csrf", "request_id", "revision", "source"}
            assert all(len(values) == 1 and values[0] for values in fields.values())
            response = route.fetch(max_redirects=0)
            assert response.status == 202
            accepted.append((fields["csrf"], fields["request_id"], response.json()["result"]))
            response.dispose()
            route.abort("connectionreset")
            return
        # Never let a second file POST through, even if the client regresses.
        csrf, request_id, _ = accepted[0]
        if len(requests) == 2 and fields == {"csrf": csrf, "request_id": request_id, "action": ["lookup"]}:
            route.continue_()
        else:
            route.abort()

    student.route(endpoint, lose_once)
    try:
        with student.expect_event("requestfailed", predicate=lambda r: r.url == endpoint and r.method == "POST"):
            send.click()
        lookup = student.get_by_test_id("web-receipt-lookup")
        expect(lookup).to_be_visible()
        expect(lookup).to_be_enabled()
        expect(student.get_by_test_id("web-submission-receipt")).to_have_count(0)
        assert len(requests) == 1 and len(accepted) == 1
        student.get_by_test_id("web-receipt-issue").screenshot(path=evidence / "receipt-recovery.png")
        with student.expect_response(endpoint) as recovered:
            lookup.click()
        assert recovered.value.status == 200
        assert len(requests) == 2 and requests[1] == {"csrf", "request_id", "action"}
        original = accepted[0][2]
        receipt = recovered.value.json()["result"]
        assert receipt["replayed"] and receipt["submission_id"] == original["submission_id"]
        assert receipt["received_at"] == original["received_at"]
        print("Browser recovery · original receipt retrieved by request ID without sending source again", flush=True)
        return original
    finally:
        student.unroute(endpoint, lose_once)


_SEAT_DRAFT = "print('이전 사용자의 미제출 실습 990002')"


def _seat_login(page, key, pin):
    page.locator("form input[name=student_key]").fill(key)
    page.locator("form input[name=password]").fill(pin)
    page.locator("form:has(input[name=student_key]) button").first.click()
    page.get_by_role("button", name="나중에 선택하고 닫기").click()


def _rehearse_editor(ctx, teacher, course, assignment, code, pin, check_files, evidence, url, course_url, toggle, renew,
                     idle_seat=None, *, custom_input=False, review_logout=False):
    """Real login → local examples → confirmation → score → edit the same draft, no file picker."""
    from playwright.sync_api import expect
    student = ctx.new_page()
    if renew and idle_seat is None:
        # Install before the portal registers polling timers. Otherwise a
        # mocked clearInterval cannot cancel a native pre-login interval and
        # the test can send a stale session check after the password rotates.
        student.clock.install()
    student.bring_to_front()
    student.set_viewport_size(dict(width=1440, height=950))
    student.emulate_media(color_scheme="light")
    response = student.goto(url)
    assert response.ok and response.headers["x-frame-options"] == "DENY"
    assert "wasm-unsafe-eval" not in response.headers["content-security-policy"]

    def login():
        student.locator('input[name=student_key]').fill("990003")
        student.locator('form input[name=password]').fill(pin)
        student.locator('form:has(input[name=student_key]) button').first.click()
    if idle_seat is None:
        login()
    else:
        started = time.monotonic()
        with student.expect_response("**/student/api/login") as first_login:
            login()
        session = first_login.value.json()["result"]
        original_expiry = datetime.fromisoformat(session["expires_at"])
        lifetime = (original_expiry - datetime.fromisoformat(session["server_time"])).total_seconds()
        assert 595 < lifetime <= 600
        print("Real expiry · student logins active, waiting for the 10-minute boundary with unmodified clocks", flush=True)
    student.get_by_role("button", name="나중에 선택하고 닫기").click()
    get = student.get_by_test_id
    editor = get("practice-editor")
    source = get("practice-editor-code")
    open_lab = get("practice-open")
    records, posts, downloads = [], [], []
    student.on("download", lambda _: downloads.append(True))
    student.on("request", lambda req: posts.append(urlsplit(req.url).path) if req.method == "POST" else None)
    paths = urlsplit(course_url).path
    expect(open_lab).to_be_visible()
    expect(open_lab).to_contain_text("브라우저에서 실습")
    student.screenshot(path=evidence / "inline-start.png", full_page=True)
    for index, (filename, passed, grade) in enumerate([("partial.py", 2, 60), ("solution.py", 3, 100)]):
        posts.clear()
        with student.expect_response(course_url + "/practice.zip") as package:
            open_lab.click()
        assert package.value.status == 200
        expect(editor).to_be_visible()
        expect(source).to_be_visible()
        if not index:
            # A locally cancelled run must terminate the frame before trying again.
            source.fill("while True:\n    pass\n")
            get("practice-editor-run").click()
            get("practice-editor-stop").click()
            expect(student.locator('iframe[src="/app/python-lab/frame"]')).to_have_count(0)
        else:
            assert source.input_value() == records[0][-1].decode()
        payload = (code / filename).read_bytes() + "\n# 브라우저 실습 답안\n".encode()
        source.fill(payload.decode())
        if custom_input:
            get("practice-editor-custom").click()
            stdin = get("practice-editor-input")
            expect(stdin).to_be_focused()
            stdin.fill("41\n")
            get("practice-editor-run").click()
            expect(get("practice-editor-results")).to_have_text("실행 완료 · 채점 안 함", timeout=20_000)
            output = get("practice-editor-output")
            assert output.text_content().strip() == ("1000" if index else "500")
            assert posts == [paths + "/practice.zip"] and not downloads
            expect(student.locator('iframe[src="/app/python-lab/frame"]')).to_have_count(0)
            editor.screenshot(path=evidence / f"custom-{grade}.png")
            stdin.fill("31\n")
            expect(output).to_have_count(0)
            get("practice-editor-examples").click()
            expect(stdin).to_have_count(0)
            expect(source).to_have_value(payload.decode())
            print("Student Python · custom input 41, local output", "1000" if index else "500",
                  "without submission, stale output cleared", flush=True)
        with student.expect_response("**/app/python-lab/frame") as sandbox:
            get("practice-editor-run").click()
        assert sandbox.value.status == 200
        csp = sandbox.value.headers["content-security-policy"]
        assert "connect-src 'none'" in csp and "worker-src blob:" in csp and "wasm-unsafe-eval" in csp
        expect(get("practice-editor-results")).to_have_text(f"{passed} / 3 통과", timeout=20000)
        expect(get("practice-editor-case")).to_have_count(3)
        expect(student.locator('iframe[src="/app/python-lab/frame"]')).to_have_count(0)
        assert editor.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        student.screenshot(path=evidence / f"inline-editor-{grade}.png")
        assert not downloads and posts == [paths + "/practice.zip"]
        if not index:
            student.set_viewport_size(dict(width=375, height=812))
            student.emulate_media(color_scheme="dark")
            assert editor.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            student.screenshot(path=evidence / "inline-mobile.png")
            student.set_viewport_size(dict(width=1440, height=950))
            student.emulate_media(color_scheme="light")
        get("practice-editor-use").click()
        expect(editor).to_have_count(0)
        preview = get("web-submission-preview")
        expect(preview).to_be_visible()
        assert preview.text_content() == payload.decode()
        send = get("web-submission-send")
        expect(send).to_be_disabled()
        assert posts == [paths + "/practice.zip"]
        get("web-submission-confirm").check()
        student.screenshot(path=evidence / f"inline-preview-{grade}.png", full_page=True)
        with student.expect_response(course_url + "/submissions") as accepted:
            send.click()
        assert accepted.value.status == 202
        receipt = accepted.value.json()["result"]
        sid = receipt["submission_id"]
        assert not receipt["replayed"] and sid not in [r[0] for r in records]
        assert posts == [paths + "/practice.zip", paths + "/submissions"] and not downloads
        expect(get("web-submission-receipt")).to_have_attribute("data-submission-id", sid)
        article = student.locator(f'article[data-score-assignment="{assignment}"]')
        scores = article.locator("dd")
        expect(scores.nth(0)).to_have_text(f"{grade} / 100점", timeout=60000)
        expect(scores.nth(1)).to_have_text("—" if not index else "60 / 100점")
        overview = student.request.get(course_url).json()["result"]["overview"]
        assert not overview["assignments"][0]["accepted_at"]
        latest, = overview["latest"]
        assert latest["submission_id"] == sid and latest["score"] == grade
        record = (sid, grade, latest["code_version"])
        records.append((*record, payload))
        csv, archive = check_files(teacher, course, "latest", record, payload, student_key="990003", count=3)
        (evidence / f"inline-grades-{grade}.csv").write_bytes(csv)
        (evidence / f"inline-submissions-{grade}.zip").write_bytes(archive)
        if not index:
            article.get_by_role("button", name=re.compile("^평가 항목")).first.click()
            expect(article.locator("details[data-status][open]")).to_have_count(2)
        else:
            expect(article.get_by_text("+40점", exact=True)).to_be_visible()
        student.screenshot(path=evidence / f"inline-score-{grade}.png", full_page=True)
        assert student.evaluate("localStorage.length===0 && sessionStorage.length===0")
        if not index:
            article.get_by_text("과제로 돌아가기", exact=True).click()
            expect(open_lab).to_contain_text("이어서 실습")
        print(f"Browser editor · {passed}/3 public, {grade}/100 official, separate consent, original source verified", flush=True)
    assert student.goto(url).ok
    expect(open_lab).to_contain_text("브라우저에서 실습")
    open_lab.click()
    expect(source).to_be_visible()
    assert "브라우저 실습 답안" not in source.input_value()
    draft = "print('제출하지 않은 연습 코드')"
    source.fill(draft)
    student.evaluate("window.dispatchEvent(new Event('blur'))")
    expect(editor).to_be_hidden()
    student.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(source).to_be_visible()
    expect(source).to_have_value(draft)
    if renew:
        prior = student.request.get(course_url).json()["result"]["csrf"]
        if idle_seat is None:
            # The quick suite only advances the browser clock. Authentication
            # and the server's session deadline still use the real HTTPS service.
            from datetime import timedelta, timezone
            student.clock.set_fixed_time(datetime.now(timezone.utc) + timedelta(seconds=510))
        else:
            expect(get("practice-editor-renew")).to_have_count(0)
        expect(get("practice-editor-renew")).to_be_visible(timeout=445_000 if idle_seat else 5000)
        if idle_seat is not None:
            elapsed = time.monotonic() - started
            assert 416 <= elapsed <= 451, elapsed
            print(f"Real expiry · renewal offered after {elapsed:.1f} seconds", flush=True)
        expect(editor.get_by_role("alert").filter(has_text=re.compile(r"로그인 종료 시 (?:미제출 코드는|코드가) 사라집니다\."))).to_be_visible(
            timeout=80_000 if idle_seat else 5000)
        if idle_seat is not None:
            elapsed = time.monotonic() - started
            assert 476 <= elapsed <= 510, elapsed
            print(f"Real expiry · save warning visible after {elapsed:.1f} seconds", flush=True)
        student.screenshot(path=evidence / "renewal-warning.png")
        get("practice-editor-renew").click()
        posts.clear()
        for valid in (False, True):
            get("practice-editor-password").fill(pin if valid else pin + "1")
            with student.expect_response("**/student/api/login") as login_response:
                get("practice-editor-renew-submit").click()
            assert login_response.value.status == (200 if valid else 403)
            if not valid:
                expect(editor.get_by_text("비밀번호를 확인하고 다시 입력하세요.")).to_be_visible()
                expect(get("practice-editor-password")).to_have_value("")
                expect(source).to_have_value(draft)
        expect(get("practice-editor-time")).to_contain_text(re.compile("9분|10분"), timeout=20000)
        expect(source).to_have_value(draft)
        expect(get("practice-editor-renew")).to_have_count(0)
        expect(student.get_by_role("button", name="나중에 선택하고 닫기")).to_have_count(0)
        assert posts == ["/student/api/login"] * 2 + [paths + "/practice.zip"]
        renewed = student.request.get(course_url).json()["result"]
        assert renewed["csrf"] != prior and renewed["overview"]["latest"][0]["submission_id"] == records[-1][0]
        print("Browser editor · expiry warning, failed and successful reauthentication, rotated CSRF and retained code", flush=True)
        if idle_seat is not None:
            # The login request itself can take a moment. Check both monotonic
            # elapsed time and server time before asserting the post-expiry state.
            assert datetime.fromisoformat(login_response.value.json()["result"]["expires_at"]) > original_expiry
            while (left := started + 605 - time.monotonic()) > 0:
                student.wait_for_timeout(min(15, left) * 1000)
            after = student.request.get(course_url).json()["result"]
            assert datetime.fromisoformat(after["server_time"]) > original_expiry
            assert after["csrf"] == renewed["csrf"] and after["student_key"] == "990003"
            assert [row["submission_id"] for row in after["overview"]["history"]] == [r[0] for r in reversed(records)]
            expect(source).to_have_value(draft)
            assert idle_seat.request.get(course_url).status == 401
            idle_seat.bring_to_front()
            expect(idle_seat.locator("form input[name=student_key]")).to_be_visible(timeout=20_000)
            expect(idle_seat.get_by_test_id("practice-editor-code")).to_have_count(0)
            assert idle_seat.evaluate("localStorage.length===0 && sessionStorage.length===0")
            assert _SEAT_DRAFT not in idle_seat.content()
            print(f"Real expiry · after {time.monotonic()-started:.1f} seconds renewed draft intact, unattended seat anonymous", flush=True)
    toggle("web-submission", False)
    student.bring_to_front()
    expect(get("practice-recovery").locator("summary")).to_be_visible(timeout=25000)
    get("practice-recovery").locator("summary").click()
    recovered = get("practice-recovery").locator("textarea")
    expect(recovered).to_have_value(draft)
    assert not recovered.is_editable()
    expect(editor).to_have_count(0)
    expect(get("web-submission-open")).to_have_count(0)
    print("Browser editor · draft preserved on revalidation and read-only on withdrawal", flush=True)
    student.get_by_role("button", name="로그아웃", exact=True).click()
    if review_logout:
        review = student.get_by_test_id("logout-review")
        expect(review).to_contain_text("작성 중인 답안 1개")
        expect(review).not_to_contain_text(draft)
        review.get_by_role("button", name="이 탭의 작업을 지우고 로그아웃").click()
    expect(student.locator("form input[name=student_key]")).to_be_visible()
    assert student.request.get(course_url).status == 401
    ctx.close()
    print("Browser editor · fresh page cleared code and logout invalidated session", flush=True)
