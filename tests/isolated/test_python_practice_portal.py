"""One classroom, separate Chrome profiles, no mock responses or live students."""
import re
import shutil
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest

from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import (COURSE_SHELL, LEGACY_SHELL, NOTE, PAGE, PRESET,
                                       _expected_lesson, _practice, _stock_lab, _unpack_page)


def _share(page, enabled):
    from playwright.sync_api import expect

    page.bring_to_front()
    form = page.get_by_test_id("practice-sharing")
    state = form.locator('input[name="state"]')
    expect(state).to_have_value("on" if enabled else "off")
    if enabled:
        form.locator('input[name="confirm"]').check()
    form.get_by_role("button").click()
    expect(state).to_have_value("off" if enabled else "on")


def _download(page, card, url, lesson, stock):
    from playwright.sync_api import expect

    page.bring_to_front()
    button = card.get_by_test_id("practice-download")
    expect(button).to_be_visible()
    with page.expect_response(url) as sent, page.expect_download() as saved:
        button.click()
    response = sent.value
    assert response.ok and response.request.method == "POST"
    headers = response.headers
    assert headers["content-type"] == "application/zip"
    assert headers["content-disposition"].startswith("attachment;")
    assert headers["cache-control"] == "no-store" and headers["x-content-type-options"] == "nosniff"
    assert saved.value.suggested_filename.endswith(".zip")
    assert lesson["title"] in saved.value.suggested_filename
    expect(card.get_by_role("status").filter(has_text="브라우저 다운로드")).to_be_visible()
    return _check_package(saved.value, stock, lesson)


def _check_package(saved, stock, lesson):
    with ZipFile(saved.path()) as archive:
        assert archive.namelist() == [PAGE]
        html = archive.read(PAGE)
    # Compare both the entire public JSON and the byte-for-byte trusted runtime.
    assert NOTE.encode() not in html and b'<b id="not-markup">' not in html
    shell, exercises = _unpack_page(html)
    assert _unpack_page(stock.read_bytes())[0] == LEGACY_SHELL and shell == COURSE_SHELL
    assert exercises == [lesson]
    return html


def _course(page, url, shared):
    result = page.request.get(url)
    assert result.ok
    course = result.json()["result"]
    assignment, = course["overview"]["assignments"]
    assert assignment.get("practice_zip", False) is shared
    assert not assignment["accepted_at"] and not assignment["has_submission"]
    return course["csrf"]


def test_student_python_practice_withdrawal(classroom_tls, request, tmp_path):
    """Share, correct, withdraw and still grade the offline student's own main.py."""
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select a local Chrome with --python-editor-browser")
    from playwright.sync_api import expect, sync_playwright

    demo, _, session, instructor, base = classroom_tls
    web, api, course, _, pins, admin, bundles = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1"
    stock = _stock_lab(tmp_path)
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(stock, installed)
    workshop = demo["build_workshop"](PRESET)
    correction = _expected_lesson(workshop)
    original = correction | {"task": workshop["document"]["description"]}
    assignment = demo["publish"](instructor, base, course, admin, preset=PRESET)
    detail = origin + base + "/assignments/" + assignment
    scope = f"{origin}/student/api/course/{course}/assignments/{assignment}"
    download = scope + "/practice.zip"
    errors = []

    def layouts(page, panel, role):
        for width, mode in [(320, "light"), (375, "dark"), (1280, "light")]:
            page.set_viewport_size({"width": width, "height": 920})
            page.emulate_media(color_scheme=mode)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            panel.screenshot(path=tmp_path / f"{role}-practice-{width}.png")

    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def profile():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            ctx.set_default_timeout(15_000)
            return ctx

        faculty_profile = profile()
        name, value = instructor.cookie.split("=", 1)
        faculty_profile.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        teacher = faculty_profile.new_page()
        assert teacher.goto(detail).ok
        layouts(teacher, teacher.locator("#practice-sharing"), "teacher")
        link = teacher.locator("[data-handoff-url]").input_value()
        assert link == f"{origin}/app/student?course_key={course}&assignment={assignment}"

        student = profile().new_page()
        assert student.goto(link).ok
        student.locator("form input[name=student_key]").fill("990003")
        student.locator("form input[name=password]").fill(pins["990003"])
        student.locator("form:has(input[name=student_key]) button").first.click()
        student.get_by_role("button", name="나중에 선택하고 닫기").click()
        card = student.locator(f'article[data-assignment="{assignment}"]')
        button = card.get_by_test_id("practice-download")
        expect(card).to_contain_text(original["title"])
        expect(button).to_have_count(0)
        csrf = _course(student, scope, False)

        def denied(page, token=csrf, source=origin):
            result = page.request.post(download, headers={"Origin": source}, form={"csrf": token})
            assert result.status in (401, 403, 404, 409)
            assert "application/json" in result.headers["content-type"]
            assert not result.json()["ok"]

        denied(student)
        _share(teacher, True)
        denied(teacher)
        denied(student, token="wrong")
        denied(student, source="https://example.invalid")
        assert _course(student, scope, True) == csrf
        student.bring_to_front()
        assert student.reload().ok
        expect(button).to_be_visible()
        layouts(student, card, "student")
        first = _download(student, card, download, original, stock)

        # A student who kept the old tab should get the corrected description,
        # never the old ZIP or the teacher's private revision note.
        teacher.get_by_role("link", name="설명 수정·이력", exact=True).click()
        teacher.locator("#content").fill(correction["task"])
        teacher.locator("input[name=change_note]").fill(NOTE)
        teacher.locator("input[name=confirm]").check()
        teacher.get_by_role("button", name="설명 새 버전 저장").click()
        expect(teacher.get_by_text("설명 버전 1 저장 완료")).to_be_visible()
        teacher.get_by_role("link", name="과제 운영 화면으로").click()
        current = _download(student, card, download, correction, stock)
        assert first != current
        # The standalone page uses a direct course login and a different
        # cookie. Its own form works, but it cannot stand in for a Next login.
        direct = profile().new_page()
        catalog = f"{origin}/courses/{course}/assignments"
        assert direct.goto(catalog).ok
        direct.locator("form input[name=student_key]").fill("990001")
        direct.locator("form input[name=password]").fill(pins["990001"])
        direct.locator("form:has(input[name=student_key]) button").first.click()
        direct.locator("[data-privacy-later]").click()
        form = direct.locator(f'form[action$="/assignments/{assignment}/practice.zip"]')
        denied(direct, token=form.locator("input[name=csrf]").input_value())
        with direct.expect_download() as fetched:
            form.get_by_role("button", name=re.compile("연습 ZIP 받기$")).click()
        assert _check_package(fetched.value, stock, correction) == current
        _share(teacher, False)
        assert direct.goto(catalog).ok
        expect(form).to_have_count(0)
        student.bring_to_front()
        stale_saves = []
        student.on("download", lambda _: stale_saves.append(True))
        with student.expect_response(download) as withdrawn:
            button.click()
        assert withdrawn.value.status == 404
        expect(card.get_by_role("alert")).to_contain_text("더 이상 받을 수 없습니다")
        denied(student)
        _course(student, scope, False)
        assert student.reload().ok
        expect(card).to_contain_text(original["title"])
        expect(button).to_have_count(0)
        assert not stale_saves

        path = tmp_path / PAGE
        path.write_bytes(current)
        saved = _practice(browser, path, correction)
        student.bring_to_front()
        card.get_by_role("button", name=re.compile("수령 코드 발급$")).click()
        code = student.locator("code").filter(has_text=re.compile("^AK1-")).inner_text()
        client = demo["redeem"](api, code, assignment, starter_source=correction["starter"].encode())
        try:
            _, grade = demo["submit"](client, assignment, bundles, saved)
            assert grade["score"] == grade["max_score"] == 100
            student.get_by_role("button", name="코드 지우기").click()
            student.get_by_role("button", name="상태 새로고침").first.click()
            card.get_by_role("button", name=re.compile("평가 결과 보기$")).click()
            scores = student.locator(f'article[data-score-assignment="{assignment}"]')
            expect(scores.locator("dd").first).to_have_text("100 / 100점")
            assert not errors
        finally:
            client.request("/v1/sessions/current", method="DELETE", expected=(204,))


def test_python_editor_deadline(classroom_tls, request, tmp_path):
    """The actual portal crosses a server deadline with an unsubmitted Python draft."""
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select a local Chrome with --python-editor-browser")
    from playwright.sync_api import expect, sync_playwright
    from python_web_classroom import _grant_browser

    demo, _, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1"
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    end = (datetime.now(timezone.utc) + timedelta(seconds=60)).replace(microsecond=0)
    assignment = demo["publish"](instructor, base, course, admin, due_at=end.isoformat(), preset=PRESET)
    local_end = end.astimezone(timezone(timedelta(hours=9))).strftime("%H:%M:%S KST")
    requests, errors = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def profile():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR", timezone_id="UTC")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.set_default_timeout(15_000)
            return ctx

        faculty_profile = profile()
        name, value = instructor.cookie.split("=", 1)
        faculty_profile.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        teacher = faculty_profile.new_page()
        assert teacher.goto(origin + base + "/assignments/" + assignment).ok
        _grant_browser(teacher, tmp_path)
        student = profile().new_page()
        student.on("request", lambda req: requests.append(req.url) if req.method == "POST" else None)
        assert student.goto(f"{origin}/app/student?course_key={course}").ok
        student.locator("form input[name=student_key]").fill("990003")
        student.locator("form input[name=password]").fill(pins["990003"])
        student.locator("form:has(input[name=student_key]) button").first.click()
        student.get_by_role("button", name="나중에 선택하고 닫기").click()
        student.get_by_label("표시할 과제").select_option("open")
        get = student.get_by_test_id
        student.set_viewport_size({"width": 320, "height": 880})
        student.get_by_role("button", name="어두운 테마").click()
        get("practice-open").click()
        source = get("practice-editor-code")
        draft = "x = int(input())\nprint(x)  # 마지막 수정\n"
        source.fill(draft)
        expect(get("practice-editor-deadline")).to_contain_text(local_end)
        expect(get("practice-editor-deadline")).to_contain_text("공식 제출")
        expect(get("practice-editor-time")).to_contain_text("로그인")
        for width in (320, 1280):
            if width == 1280:
                get("practice-editor-close").click()
                student.get_by_role("button", name="밝은 테마").click()
                student.set_viewport_size({"width": width, "height": 880})
                get("practice-open").click()
                expect(source).to_have_value(draft)
                source.focus()
            editor = get("practice-editor")
            assert editor.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            expect(source).to_be_focused()
            expect(source).to_be_in_viewport()
            student.screenshot(path=tmp_path / f"deadline-{width}.png")
        get("practice-editor-use").click()
        expect(get("web-submission-deadline")).to_contain_text(local_end)
        expect(get("web-submission-preview")).to_have_text(draft)
        expect(get("web-submission-confirm")).not_to_be_checked()
        expect(get("web-submission-open")).to_have_count(0, timeout=65_000)
        data = student.request.get(f"{origin}/student/api/course/{course}").json()["result"]
        row, = data["overview"]["assignments"]
        assert row["assignment_id"] == assignment and "web_submission_revision" not in row
        assert not data["overview"]["latest"]
        recovery = get("practice-recovery")
        recovery.locator("summary").click()
        expect(recovery.locator("textarea")).to_have_value(draft)
        assert not recovery.locator("textarea").is_editable()
        expect(student.get_by_label("표시할 과제")).to_have_value("open")
        recovery.screenshot(path=tmp_path / "deadline-recovery.png")
        student.get_by_role("button", name="로그아웃", exact=True).click()
        expect(student.locator("form input[name=student_key]")).to_be_visible()
        expect(recovery).to_have_count(0)
        assert not errors and not any(url.endswith("/submissions") for url in requests)


def test_python_editor_multidraft_renewal(classroom_tls, request, tmp_path):
    """Renew two drafts, race a real grant change and submit only the chosen one."""
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select a local Chrome with --python-editor-browser")
    from io import BytesIO
    from playwright.sync_api import expect, sync_playwright
    from autograde import python_web_policy
    from python_web_classroom import _grant_browser

    demo, _, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1"
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    first = demo["publish"](instructor, base, course, admin, preset=PRESET)
    second = demo["publish"](instructor, base, course, admin)
    with ZipFile(BytesIO(demo["build_workshop"](PRESET)["grading"])) as grading:
        answer = grading.read("solution/main.py").decode() + "\n# first draft\n"
    draft = "print('두 번째 과제 수정 중')\n"
    course_url = f"{origin}/student/api/course/{course}"
    login_url = origin + "/student/api/login"
    errors, posts = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def profile():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            ctx.set_default_timeout(20_000)
            return ctx

        faculty_profile = profile()
        name, value = instructor.cookie.split("=", 1)
        faculty_profile.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        teacher = faculty_profile.new_page()
        for task in (first, second):
            assert teacher.goto(origin + base + "/assignments/" + task).ok
            _grant_browser(teacher, tmp_path)
        student = profile().new_page()
        # Manage the original polling timers as well as the renewed ones.
        student.clock.install()
        student.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
        assert student.goto(f"{origin}/app/student?course_key={course}").ok
        student.locator("form input[name=student_key]").fill("990003")
        student.locator("form input[name=password]").fill(pins["990003"])
        student.locator("form:has(input[name=student_key]) button").first.click()
        student.get_by_role("button", name="나중에 선택하고 닫기").click()
        first_card = student.locator(f'article[data-assignment="{first}"]')
        second_card = student.locator(f'article[data-assignment="{second}"]')
        first_card.get_by_test_id("practice-open").click()
        first_get, second_get = first_card.get_by_test_id, second_card.get_by_test_id
        first_get("practice-editor-code").fill(answer)
        first_get("practice-editor-use").click()
        first_get("web-submission-confirm").check()
        expect(first_get("web-submission-send")).to_be_enabled()
        second_get("practice-open").click()
        second_get("practice-editor-code").fill(draft)

        def renew(step):
            # Only the browser clock advances. Each real login rotates both
            # credentials and the server time offset used by the portal.
            before = student.request.get(course_url).json()["result"]["csrf"]
            student.clock.set_fixed_time(datetime.now(timezone.utc) + timedelta(seconds=510 * step))
            second_get("practice-editor-renew").click()
            second_get("practice-editor-password").fill(pins["990003"])
            posts.clear()
            with student.expect_response(login_url) as response:
                second_get("practice-editor-renew-submit").click()
            assert response.value.ok and response.value.json()["result"]["csrf"] != before

        renew(1)
        expect(second_get("practice-editor-code")).to_have_value(draft, timeout=20_000)
        expect(second_get("practice-editor-time")).to_contain_text(re.compile("9분|10분"))
        expect(first_get("practice-open")).to_contain_text("이어서 실습")
        expect(first_get("web-submission-preview")).to_have_count(0)
        expect(first_get("web-submission-confirm")).to_have_count(0)
        assert posts == [login_url, f"{course_url}/assignments/{second}/practice.zip"]

        def rotate_grant(route):
            # Hold the real login once. The instructor changes the second
            # assignment revision before the portal can recheck the course.
            for state in ("off", "on"):
                revision, _, _ = python_web_policy.status(admin, course, second)
                python_web_policy.change(admin, course, second, dict(state=state, revision=revision, confirm="yes"))
            route.continue_()

        student.route(login_url, rotate_grant, times=1)
        renew(2)
        recovery = second_get("practice-recovery")
        recovery.locator("summary").click()
        expect(recovery.locator("textarea")).to_have_value(draft)
        expect(recovery.locator("textarea")).not_to_be_editable()
        expect(first_get("practice-recovery")).to_have_count(0)
        assert posts == [login_url]
        assert not student.request.get(course_url).json()["result"]["overview"]["history"]
        assert student.evaluate("localStorage.length===0 && sessionStorage.length===0")
        recovery.screenshot(path=tmp_path / "renewal-changed-draft.png")

        first_get("practice-open").click()
        expect(first_get("practice-editor-code")).to_have_value(answer, timeout=20_000)
        first_get("practice-editor-use").click()
        assert first_get("web-submission-preview").text_content() == answer
        expect(first_get("web-submission-send")).to_be_disabled()
        first_get("web-submission-confirm").check()
        submit = f"{course_url}/assignments/{first}/submissions"
        with student.expect_response(submit) as response:
            first_get("web-submission-send").click()
        assert response.value.status == 202
        expect(student.locator(f'[data-score-assignment="{first}"] dd').first).to_have_text("100 / 100점", timeout=60_000)
        history, = student.request.get(course_url).json()["result"]["overview"]["history"]
        assert history["assignment_id"] == first and history["submission_id"] == response.value.json()["result"]["submission_id"]
        assert posts == [login_url, f"{course_url}/assignments/{first}/practice.zip", submit]
        student.get_by_role("button", name="로그아웃", exact=True).click()
        expect(student.locator("form input[name=student_key]")).to_be_visible()
        assert not errors


def test_classroom_practice_burst(classroom_tls, request, tmp_path):
    """Synchronized HTTPS downloads from individually authenticated students."""
    if not request.config.getoption("--classroom-concurrent-login"):
        pytest.skip("Select --classroom-concurrent-login for the full class download wave")
    from concurrent.futures import ThreadPoolExecutor
    from hashlib import sha256
    from threading import Barrier
    from time import monotonic

    from python_class_load import _enroll, _seconds

    size = request.config.getoption("--classroom-size")
    assert 20 <= size <= 60
    demo, _, session, teacher, base = classroom_tls
    web, _, course, _, existing, admin, _ = session
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    assignment = demo["publish"](teacher, base, course, admin, preset=PRESET)
    detail = f"{base}/assignments/{assignment}"
    scope = f"/student/api/course/{course}/assignments/{assignment}"
    pins = _enroll(web.facade.instructor.students, course, size, existing)
    expected = sha256(teacher.request(detail + "/downloads/practice.zip")).digest()

    def share(state):
        form = re.search(rb'<form [^>]*data-testid="practice-sharing".*?</form>',
                         teacher.request(detail), re.S)[0]
        fields = {key: demo["field"](form, key) for key in ("csrf", "revision", "state")}
        assert fields["state"] == state
        if state == "on":
            fields["confirm"] = "yes"
        teacher.request(detail + "/practice-sharing", form=fields, expected=(303,))

    share("on")

    def login(entry):
        student, pin = entry
        client = demo["Browser"](web)
        token = client.request("/student/api/bootstrap")["result"]["csrf"]
        client.request("/student/api/login", form=dict(student_key=student, password=pin, csrf=token))
        projection = client.request(scope)["result"]
        assert projection["student_key"] == student
        task, = projection["overview"]["assignments"]
        assert task["practice_zip"] and not task["accepted_at"] and not task["has_submission"]
        return client, {"csrf": projection["csrf"]}

    barrier = Barrier(size, timeout=30)

    def collect(seat):
        client, fields = seat
        barrier.wait()
        start = monotonic()
        payload = client.request(scope + "/practice.zip", form=fields)
        elapsed = monotonic() - start
        assert sha256(payload).digest() == expected
        return elapsed

    def denied(seat):
        client, fields = seat
        response = client.request(scope + "/practice.zip", form=fields, expected=(404,))
        assert response["error"]["code"] == "practice_not_available"

    with ThreadPoolExecutor(max_workers=size) as pool:
        seats = list(pool.map(login, pins.items()))
        cookies = {sha256(client.cookie.encode()).digest() for client, _ in seats}
        assert len(cookies) == size
        times = list(pool.map(collect, seats))
        share("off")
        list(pool.map(denied, seats))
    print("HTTPS practice ZIP", len(times), "verified downloads and withdrawals",
          _seconds(times), "429 retries", sum(client.retries_429 for client, _ in seats), flush=True)
