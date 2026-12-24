"""Exercise the exact Mac double-click entry point against a new disposable class."""
import hashlib
import io
import json
import os
from pathlib import Path
import platform
from queue import Empty, Queue
import re
import signal
import stat
import subprocess
import sys
import time
from threading import Thread
from urllib.parse import urlsplit
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _browser_handoffs(child):
    # Consume the browser handoff in memory. A failure must never print the tab key.
    address = Queue()

    def watch():
        for line in child.stdout:
            if re.fullmatch(r"http://127\.0\.0\.1:\d+/#[-\w]{43}", line.strip()):
                address.put(line.strip())
        address.put(None)

    Thread(target=watch, daemon=True).start()
    return address


def _start_page(address, page, *, timeout=180):
    try:
        url = address.get(timeout=timeout)
        if not url:
            pytest.fail("Offline launcher exited before opening the class", pytrace=False)
        page.route("**/*", lambda route: route.continue_() if
                   route.request.url.startswith(url.partition("#")[0]) else route.abort())
        page.goto(url)
    except Empty:
        pytest.fail("Offline classroom startup timed out", pytrace=False)
    except Exception:
        pytest.fail("Could not open the local rehearsal tab", pytrace=False)


def _compare_student_attempts(page, output):
    """Open only the disposable student's own portal from the packaged console."""
    from playwright.sync_api import expect

    link = page.locator("#studentScores")
    expect(link).to_be_visible()
    target = urlsplit(link.get_attribute("href"))
    assert target.scheme == "http" and target.hostname == "127.0.0.1" and target.port
    assert not target.query and target.path.endswith("/results") and target.fragment.startswith("current-bsub_")
    assert target.fragment == "current-" + page.locator("#receiptNumber").text_content()
    origin = f"http://127.0.0.1:{target.port}"
    pin = page.evaluate("async () => (await request('pin')).value")
    with page.context.expect_page() as opened:
        link.click()
    student = opened.value
    try:
        student.set_default_timeout(8000)
        assert student.url.partition("/courses/")[0] == origin
        student.locator("input[name=student_key]").fill("990003")
        student.locator("input[name=password]").fill(pin)
        student.get_by_role("button", name="내 점수 확인").click()
        student.locator("[data-privacy-later]").click()
        card = student.locator("#" + target.fragment)
        expect(card.locator(".portal-score")).to_have_text("100 / 100점")
        expect(card.locator(".attempt-change")).to_have_text("직전 버전 1 대비 +40점")
        card.screenshot(path=output / "score-comparison.png")
        card.get_by_text("이전 최고점 제출 보기", exact=True).click()
        expect(student.locator(".attempt-total")).to_have_text("60 / 100점")
        expect(student.locator(".attempt-feedback").first).to_contain_text("수정 필요")
        expect(student.locator(".attempt-feedback").first).to_contain_text("1 // 10")
        student.locator("main").screenshot(path=output / "first-public-feedback.png")
        student.get_by_text("다음 버전 2 →", exact=True).click()
        expect(student.locator(".attempt-total")).to_have_text("100 / 100점")
        assert student.url.endswith("/" + target.fragment.removeprefix("current-"))
        student.locator("main").screenshot(path=output / "second-public-feedback.png")
        student.get_by_role("button", name="로그아웃").click()
        expect(student.locator(".attempt-total")).to_have_count(0)
    finally:
        student.close()


def _review_remaining_student(browser, page):
    """Follow the kit's own teacher link, without using the presenter's clipboard."""
    from playwright.sync_api import expect

    page.locator('[data-next="2"]').click()
    link = page.locator('#panel2 [data-link="insights"]').get_attribute("href")
    target = urlsplit(link)
    assert target.scheme == "http" and target.hostname == "127.0.0.1" and target.port
    assert target.fragment == "case-insights"
    origin = f"http://127.0.0.1:{target.port}"
    context = browser.new_context(locale="ko-KR", service_workers="block", http_credentials={
        "origin": origin, "username": "instructor",
        "password": page.evaluate("async () => (await request('teacher')).value"),
    })
    try:
        context.route("**/*", lambda route: route.continue_() if
                      route.request.url.startswith(origin + "/") else route.abort())
        teacher = context.new_page()
        teacher.set_default_timeout(8000)
        teacher.goto(link)
        entry = teacher.get_by_test_id("case-teach")
        expect(entry).to_be_visible()
        with teacher.expect_popup() as opened:
            entry.click()
        lecture = opened.value
        try:
            expect(lecture.get_by_test_id("lesson-input")).to_have_text("31")
            assert not re.search(r"99000[1-3]|bsub_|학생 명단", lecture.content())
            lecture.get_by_text("예상 출력 보기").click()
            expect(lecture.get_by_test_id("lesson-output").locator("pre")).to_have_text("500")
            lecture.get_by_role("link", name="평가 요소 4").click()
            expect(lecture.get_by_test_id("lesson-output")).to_have_count(0)
            assert "세 구간을 채운 뒤" not in lecture.content()
        finally:
            lecture.close()
        comparison = teacher.get_by_test_id("case-comparison-3")
        expect(comparison).to_contain_text("직전과 비교 2명")
        teacher.get_by_role("link", name="테스트 3 실패 → 통과 2명 보기").click()
        row = teacher.locator("#case-review tbody tr")
        expect(row).to_have_count(2)
        for key in ("990001", "990003"):
            expect(row.filter(has_text=key)).to_contain_text("100 / 100")
        expect(row.filter(has_text="990002")).to_have_count(0)
        teacher.get_by_role("link", name="테스트별 현황으로").click()
        teacher.get_by_role("link", name="테스트 3 실패 1명 보기").click()
        expect(row).to_have_count(1)
        expect(row).to_contain_text("990002")
        expect(row).to_contain_text("60 / 100")
        row.get_by_role("link", name=re.compile("제출 코드와 이력 보기")).click()
        expect(teacher.locator("body")).to_contain_text("main.py")
    finally:
        context.close()


def test_offline_package_start_and_repeat_without_registry(request, tmp_path):
    wheel = request.config.getoption("--python-offline-wheel")
    payload = request.config.getoption("--python-offline-payload")
    channel = request.config.getoption("--python-editor-browser")
    if not (wheel and payload and channel):
        pytest.skip("Use --python-offline-wheel, --python-offline-payload and --python-editor-browser")
    assert sys.platform == "darwin" and platform.machine() == "arm64"
    import termios

    from playwright.sync_api import expect, sync_playwright

    output = tmp_path / "teacher.zip"
    subprocess.run(["python3.12", "-I", str(ROOT / "examples/python-workshop/build_kit.py"),
                    "--wheel", str(Path(wheel).resolve()), "--offline-macos-arm64", str(Path(payload).resolve()),
                    "--output", str(output)], cwd=tmp_path, check=True, timeout=40)
    folder = tmp_path / "교수자 수업 자료"
    with zipfile.ZipFile(output) as kit:
        assert len([p for p in kit.namelist() if p.endswith(".whl")]) == 10
        kit.extractall(folder)
        for entry in kit.infolist():
            (folder / entry.filename).chmod(stat.S_IMODE(entry.external_attr >> 16))
    assert not (folder / "server/.venv").exists()
    # No egress via inherited proxies or pip config. The CLI must use a local
    # Docker daemon and all guest grading runs still use --network none.
    proxy = "http://127.0.0.1:1"
    env = dict(os.environ, BROWSER="/bin/echo %s", HTTP_PROXY=proxy, HTTPS_PROXY=proxy,
               ALL_PROXY=proxy, NO_PROXY="localhost,127.0.0.1", PIP_INDEX_URL=proxy)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            page = browser.new_page(locale="ko-KR")
            master, slave = os.openpty()
            # This test has no terminal emulator reading the master. Echoing
            # R can leave macOS waiting to drain the TTY at process exit.
            attrs = termios.tcgetattr(slave)
            attrs[3] &= ~termios.ECHO
            termios.tcsetattr(slave, termios.TCSANOW, attrs)
            with (os.fdopen(master, "wb", buffering=0) as keyboard, os.fdopen(slave, "r") as terminal,
                  subprocess.Popen([folder / "Start.command"], cwd=tmp_path, env=env, stdin=terminal,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                   start_new_session=True) as child):
                try:
                    terminal.close()
                    handoffs = _browser_handoffs(child)
                    _start_page(handoffs, page)
                    expect(page.locator("#submitted")).to_have_text("2")
                    page.locator('[data-next="1"]').click()
                    page.locator("#first").click()
                    expect(page.locator("#score")).to_contain_text("60점", timeout=150_000)
                    expect(page.locator("#feedback")).to_contain_text("예상한 정수")
                    print("Offline first submission verified", flush=True)
                    # Close the whole browser context, then reopen from the
                    # shipped launcher, with no cookies or sessionStorage.
                    page.close()
                    keyboard.write(b"R\n")
                    page = browser.new_page(locale="ko-KR")
                    _start_page(handoffs, page, timeout=12)
                    expect(page.locator("#panel1")).to_be_visible()
                    expect(page.locator("#current")).to_have_text("1회 제출 · 이번 60점")
                    expect(page.locator("#first")).to_be_disabled()
                    expect(page.locator("#feedback")).to_contain_text("예상한 정수")
                    assert page.evaluate("location.hash === '' && location.search === ''")
                    print("Reopened same class through the terminal", flush=True)
                    # Use the freshly assembled kit's actual student editor.
                    # The one-click solution uses a different expression.
                    page.locator("#editGuided").click()
                    editor = page.locator("#code")
                    expect(editor).to_be_visible(timeout=20_000)
                    expect(editor).to_have_value(re.compile(r"blocks = extra_minutes // 10"))
                    partial = editor.input_value()
                    assert partial.count("extra_minutes // 10") == 1
                    edited = partial.replace("extra_minutes // 10", "(extra_minutes + 9) // 10")
                    expect(page.locator("#second")).to_be_hidden()
                    expect(page.locator("#checks details[open]")).to_contain_text("1 // 10")
                    editor.fill(edited)
                    expect(page.locator("#revisionNote")).to_be_visible()
                    page.locator("#submitCode").click()
                    expect(page.locator("#score")).to_contain_text("100점 · 이전 최고 60점", timeout=150_000)
                    expect(page.locator("#revisionNote")).to_be_hidden()
                    expect(page.locator("#checks summary").filter(has_text="20/20점")).to_have_count(5)
                    page.close()
                    keyboard.write(b"R\n")
                    page = browser.new_page(locale="ko-KR")
                    _start_page(handoffs, page, timeout=12)
                    page.locator("#openWork").click()
                    expect(page.locator("#code")).to_have_value(edited)
                    expect(page.locator("#current")).to_have_text("2회 제출 · 이번 100점 · 이전 최고 60점")
                    print("Edited answer and both results verified after a new browser session", flush=True)
                    expect(page.locator("#full")).to_have_text("2")
                    _compare_student_attempts(page, tmp_path)
                    _review_remaining_student(browser, page)
                    page.locator("#end").click()
                    page.locator("#confirm").click()
                    expect(page.locator("#message")).to_contain_text("종료")
                    assert child.wait(timeout=30) == 0
                finally:
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGTERM)
                        child.wait(timeout=40)
        finally:
            browser.close()
    root = folder / "server"
    installer = root / "scripts/prepare-python-demo.command"
    stamp = (root / ".venv/.installed").stat().st_mtime_ns
    second = subprocess.run([installer, "--prepare-only"], env=env, cwd=tmp_path, text=True,
                            capture_output=True, timeout=60, check=True)
    assert "동봉한" in second.stdout and "네트워크 사용" not in second.stdout
    assert "Loaded image:" not in second.stdout
    assert (root / ".venv/.installed").stat().st_mtime_ns == stamp
    print("Verified new user kit", hashlib.sha256(output.read_bytes()).hexdigest())


def _check_expected_score_correction(teacher, draft):
    """Follow the exercise in section 3 of the packaged faculty guide."""
    from playwright.sync_api import expect

    teacher.get_by_text("테스트·배점 직접 편집", exact=True).click()
    field = teacher.locator("#negative_score")
    save = teacher.locator("form[data-form-kind=tests] button[type=submit]")
    field.fill("0")
    save.click()
    expect(teacher.locator("[data-draft-revision]")).to_have_text("2")
    teacher.locator("[name=trusted_code]").check()
    teacher.locator('form[action$="/checks"] button[type=submit]').click()
    panel = teacher.locator("[data-check-breakdown]")
    deadline = time.monotonic() + 90
    while not panel.is_visible() and time.monotonic() < deadline:
        teacher.wait_for_timeout(1000)
        teacher.goto(draft)
    expect(panel).to_contain_text("기대 점수는 0점이고 실제 점수는 60점")
    expect(panel.locator("li").first).to_contain_text("60 / 60점")
    expect(teacher.locator('form[action$="/publish"]')).to_have_count(0)
    panel.get_by_role("link", name="오답 기대 점수 수정").click()
    expect(field).to_be_focused()
    field.fill("60")
    save.click()
    expect(teacher.locator("[data-draft-revision]")).to_have_text("3")
    expect(teacher.locator("#draft-validation table")).to_have_count(0)
    expect(teacher.locator("[name=trusted_code]")).not_to_be_checked()


def _publish_lesson(browser, page, data, capture, *, correction=False):
    from playwright.sync_api import expect

    link = page.locator('[data-link="reuse"]').get_attribute("href")
    target = urlsplit(link)
    assert target.scheme == "http" and target.hostname == "127.0.0.1" and target.port
    origin = f"http://127.0.0.1:{target.port}"
    context = browser.new_context(locale="ko-KR", service_workers="block", http_credentials={
        "origin": origin, "username": "instructor",
        "password": page.evaluate("async () => (await request('teacher')).value"),
    })
    try:
        context.route("**/*", lambda route: route.continue_() if
                      route.request.url.startswith(origin + "/") else route.abort())
        teacher = context.new_page()
        assert teacher.goto(link).ok
        upload = teacher.locator('form[action$="/assignments/import"]')
        filename = "signed-sum-all.zip" if correction else "02-signal-all.zip"
        upload.locator('input[type=file]').set_input_files(
            dict(name=filename, mimeType="application/zip", buffer=data))
        if correction:
            upload.locator("[name=due_at]").fill("2039-12-05T19:30")
        else:
            upload.locator("[name=no_deadline]").check()
        upload.locator('button[type=submit]').click()
        teacher.wait_for_url("**/drafts/**")
        draft = teacher.url.split("?")[0]
        if correction:
            _check_expected_score_correction(teacher, draft)
        teacher.locator("[name=trusted_code]").check()
        teacher.locator('form[action$="/checks"] button[type=submit]').click()
        publish = teacher.locator('form[action$="/publish"]')
        deadline = time.monotonic() + 120
        while not publish.is_visible() and time.monotonic() < deadline:
            teacher.wait_for_timeout(1200)
            teacher.goto(draft)
        with context.expect_page(timeout=8000) as opened:
            teacher.locator("[data-student-preview-link]").click(timeout=5000)
        preview = opened.value
        expect(preview.locator("[data-preview-before]")).to_contain_text(
            "연습 예제 1개" if correction else "연습 예제 2개")
        expect(preview.locator("[data-preview-result]")).to_contain_text("60 / 100점")
        expect(preview.locator("[data-preview-result]")).to_contain_text(
            "합이 음수인 경우의 부호" if correction else "실패한 시점에 현재 구간 길이를")
        private = ("-10 1", "print(abs") if correction else ("86 92 74 30 73 89 43", "떨어진 두 구간", "76 41 71 82 97 70")
        for hidden in private:
            assert hidden not in preview.content()
        preview.locator("main").screenshot(path=capture / ("sum-preview.png" if correction else "preview.png"))
        preview.close()
        publish.locator("[name=confirm]").check(timeout=3000)
        publish.locator('button[type=submit]').click()
        expect(teacher.locator("#draft-publish")).to_contain_text("공개 완료")
        if correction:
            with teacher.expect_popup() as opened:
                teacher.get_by_test_id("practice-teach").click()
            practice = opened.value
            expect(practice.get_by_test_id("lesson-input")).to_have_text("2 3")
            practice.get_by_text("예상 출력 보기").click()
            expect(practice.get_by_test_id("lesson-output").locator("pre")).to_have_text("5")
            assert "-10 1" not in practice.content() and "부호 확인" not in practice.content()
            practice.close()
    finally:
        context.close()


def _verified_presenter(request):
    path = request.config.getoption("--python-presenter")
    expected = request.config.getoption("--python-presenter-sha256")
    if not path:
        pytest.skip("Opt in with --python-presenter and an independently pinned --python-presenter-sha256")
    data = Path(path).read_bytes()
    assert expected and hashlib.sha256(data).hexdigest() == expected
    return zipfile.ZipFile(io.BytesIO(data))


def _receipt_walkthrough(tab):
    from playwright.sync_api import expect

    expect(tab).to_have_title("마감 직전의 재제출 · Autograde")
    expect(tab.locator("nav button")).to_have_count(5)
    expect(tab.locator("#prev")).to_be_disabled()
    scenes = [
        ("학생 화면", "접수번호와 시각"),
        ("교수자 화면", "기다리는 학생들만"),
        ("학생 화면", "마감 전에 접수된 답안은 계속 채점합니다"),
        ("학생 화면", "이번 제출은 100점, 이전 최고점은 60점"),
        ("교수자 화면 · 40명 동시 제출", "두 차례 제출 후 학기 정산"),
    ]
    for index, (role, evidence) in enumerate(scenes):
        expect(tab.locator("#role")).to_have_text(role)
        expect(tab.locator("#counter")).to_contain_text(f"{index + 1} / 5")
        expect(tab.locator("nav button").nth(index)).to_have_attribute("aria-current", "step")
        scene = tab.locator("article:visible")
        expect(scene).to_have_count(1)
        expect(scene).to_contain_text(evidence)
        if index < 4:
            for device, width in (("PC", 1280), ("모바일", 320)):
                tab.set_viewport_size({"width": width, "height": 850})
                toggle = tab.locator("#size")
                if toggle.inner_text().startswith(device):
                    toggle.click()
                expected = "wide" if device == "PC" else "narrow"
                expect(scene.locator("img." + expected)).to_be_visible()
                assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
        else:
            expect(tab.locator("#size")).to_be_hidden()
            expect(scene.locator(".cohort b")).to_have_text(["40명", "각 80건", "3명"])
            expect(tab.locator("#next")).to_have_text("처음으로")
        tab.locator("#next").click()
    expect(tab.locator("#counter")).to_contain_text("1 / 5")
    assert tab.locator("article img").evaluate_all(
        "imgs => imgs.length === 9 && imgs.every(i => i.src.startsWith('data:image/png;base64,')"
        " && i.complete && i.naturalWidth > 0 && i.alt)"
    )


def test_presenter_offline_teaching_pages(request, tmp_path):
    """Verify handoff links and the appropriate teaching flow in each unpacked presenter."""
    with _verified_presenter(request) as delivery:
        guide, = (name for name in delivery.namelist() if name.endswith("/START-HERE.html"))
        prefix = guide.removesuffix("START-HERE.html")
        if not any(name.endswith(("/Python-Lesson.html", "/Autograde-Python-Classroom.html"))
                   for name in delivery.namelist()) and b"Python-Lesson.html" not in delivery.read(guide):
            pytest.skip("Older presenter without a teaching tab")
        delivery.extractall(tmp_path)
    root = tmp_path / prefix
    files = {f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file()}
    checks = (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    listed = {name: digest for digest, name in (line.split("  ", 1) for line in checks)}
    assert len(listed) == len(checks)
    assert set(listed) == files - {"SHA256SUMS"}
    for name, digest in listed.items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest

    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(offline=True, locale="ko-KR")
        errors = []
        context.on("request", lambda req: errors.append("network") if req.url.startswith(("https:", "http:")) else None)
        context.on("weberror", lambda exc: errors.append(type(exc).__name__))
        home = context.new_page()
        home.set_default_timeout(6000)
        home.goto((root / "START-HERE.html").as_uri())
        for href in home.locator("a").evaluate_all("els => els.map(e => e.getAttribute('href'))"):
            assert href.split("#")[0] in files
        practice = "Python-Practice.html" in files
        if practice:
            expect(home.get_by_role("group", name="설치 없이 시연하기").get_by_role("link")).to_have_text(
                ["연습 예제 열기↗", "교수자 시연 열기↗", "수업 설명 열기↗"])
            for summary in home.locator("details summary").all():
                summary.click()
            expect(home.locator("details[open]")).to_have_count(4)
        for width in (320, 375, 780, 1350):
            home.set_viewport_size({"width": width, "height": 840})
            assert home.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        topics = ["Python-Lesson.html", "Autograde-Python-Classroom.html"]
        if practice:
            topics += ["Python-Practice.html", "Python-Demo.html", "Python-Preview.html"]
        receipt = "Autograde-Python-Receipt-R9.2.html"
        if receipt in files or "교수자 실습판 R9.3" in home.locator("body").inner_text():
            assert practice and receipt in files
            expect(home.get_by_role("link", name="접수와 채점 5장면 보기")).to_have_attribute("href", receipt)
            web, ide = home.locator(".modes section").all()
            expect(web.locator("code")).to_have_text("Start.command")
            expect(web).to_contain_text("브라우저 편집기는 시연 전용")
            expect(ide.locator("code")).to_have_text("Start-IDE.command")
            expect(ide).to_contain_text("수령 코드를 입력")
            expect(home.locator(".live")).to_contain_text("학생이 기관 포털에서 수령 코드를 발급받고 IDE에서 제출")
            bank = home.locator("details[open]").filter(has_text="Python 실습 선택")
            expect(bank).to_contain_text("과제 관리 → 새 과제 등록 → Python 실습 선택")
            expect(bank).to_contain_text("02 가장 긴 연속 수신 기록")
            expect(bank).to_contain_text("이 실습으로 초안 만들기")
            topics.append(receipt)
        feedback = "Autograde-Python-Feedback-R9.5.html"
        if feedback in files or "교수자 실습판 R9.5" in home.locator("body").inner_text():
            assert feedback in files
            expect(home.get_by_role("link", name="교수자 시연 열기")).to_have_attribute("href", feedback)
            topics.append(feedback)
        for topic in topics:
            with home.expect_popup() as opened:
                home.locator(f'a[href="{topic}"]').click()
            tab = opened.value
            tab.wait_for_load_state()
            assert tab.evaluate("window.opener === null")
            if topic == receipt:
                _receipt_walkthrough(tab)
            elif topic == feedback:
                tab.set_viewport_size({"width": 320, "height": 840})
                tab.emulate_media(color_scheme="dark")
                stage = tab.locator("#stage")
                grade = stage.locator(".grade b")
                expect(grade).to_have_text("0 / 100")
                tab.get_by_role("link", name="main.py:1:8").click()
                expect(tab.locator("#source-line-1")).to_be_focused()
                tab.locator(".next").click()
                expect(grade).to_have_text("60 / 100")
                tab.get_by_role("button", name="3초", exact=True).click()
                expect(tab.locator("output")).to_contain_text("다시")
                tab.get_by_role("button", name="2초", exact=True).click()
                expect(tab.locator("output")).to_contain_text("맞습니다")
                assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
                tab.locator(".next").click()
                expect(grade).to_have_text("100 / 100")
                expect(stage).to_contain_text("이전 최고점 60점")
                expect(stage).not_to_contain_text("실패한 시점에 현재")
                tab.locator(".next").click()
                expect(grade).to_have_text("0 / 100")
            elif topic == "Python-Practice.html":
                expect(tab.locator("nav button")).to_have_count(3)
                expect(tab.get_by_test_id("lesson-hint")).to_have_count(0)
                output = tab.get_by_test_id("lesson-output").locator("pre")
                for n, (minutes, fee) in enumerate((("30", "0"), ("50", "1000"), ("31", "500")), 1):
                    button = tab.get_by_role("button", name=f"연습 예제 {n}", exact=True)
                    expect(button).to_have_attribute("aria-pressed", "true")
                    expect(tab.get_by_test_id("lesson-input")).to_have_text(minutes)
                    expect(output).to_be_hidden()
                    tab.get_by_text("예상 출력 보기").click()
                    expect(output).to_be_visible()
                    expect(output).to_have_text(fee)
                    for width, scheme in ((320, "dark"), (375, "light"), (1280, "light")):
                        tab.set_viewport_size({"width": width, "height": 840})
                        tab.emulate_media(color_scheme=scheme)
                        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth"), (n, width)
                    button.press("ArrowRight")
                expect(tab.get_by_test_id("lesson-input")).to_have_text("30")
                expect(output).to_be_hidden()
                tab.get_by_role("button", name="연습 예제 3").click()
                expect(tab.get_by_test_id("lesson-input")).to_have_text("31")
                expect(output).to_be_hidden()
            elif topic in ("Python-Demo.html", "Python-Preview.html"):
                expect(tab).to_have_title("Autograde · Python " + (
                    "입문 수업" if topic == "Python-Demo.html" else "과제 미리보기와 재제출"))
            elif topic == "Python-Lesson.html":
                expect(tab.get_by_test_id("lesson-input")).to_have_text("31")
                tab.get_by_text("힌트 보기").click()
                tab.get_by_text("예상 출력 보기").click()
                expect(tab.get_by_test_id("lesson-output").locator("pre")).to_have_text("500")
                tab.get_by_role("button", name="평가 요소 4").click()
                expect(tab.get_by_test_id("lesson-output")).to_have_count(0)
                tab.locator("button[data-topic='4']").press("ArrowLeft")
                expect(tab.get_by_test_id("lesson-input")).to_have_text("31")
                expect(tab.locator("details[open]")).to_have_count(0)
            else:
                count = tab.locator("nav button").count()
                if "8단계 시연" in home.locator("body").inner_text():
                    assert count == 8 and practice
                    expect(home.locator("body")).to_contain_text("실패 → 통과")
                    expect(home.locator(".resources a[download]")).to_have_count(1)
                    score = tab.frame_locator("#s0")
                    score.locator("#expected").fill("60")
                    score.locator("#validate").click()
                    expect(score.locator("#message")).to_contain_text("검증 통과")
                    tab.get_by_role("button", name="과제 수령", exact=True).click()
                    share = tab.frame_locator("#s2")
                    share.get_by_text("학생 공지 열기").click()
                    share.get_by_text("로그인 시연", exact=True).click()
                    share.get_by_text("코드 발급과 IDE 연결 시연", exact=True).click()
                    expect(share.locator(".file")).to_have_text(["README.md", "main.py"])
                    tab.get_by_role("button", name="수업 설명", exact=True).click()
                    expect(tab.frame_locator("#s5").get_by_test_id("lesson-input")).to_have_text("31")
                elif practice or "6개 탭" in home.locator("body").inner_text():
                    assert count == 6
                    tab.get_by_role("button", name="과제 공유", exact=True).click()
                    share = tab.frame_locator("#s1")
                    share.get_by_text("학생 공지 열기").click()
                    share.get_by_text("로그인 시연", exact=True).click()
                    share.get_by_text("코드 발급과 IDE 연결 시연", exact=True).click()
                    expect(share.locator(".file")).to_have_text(["README.md", "main.py"])
                    tab.get_by_role("button", name="수업 설명", exact=True).click()
                    expect(tab.frame_locator("#s3").get_by_test_id("lesson-input")).to_have_text("31")
                    parent = ".resources" if practice else "details"
                    expect(home.locator(f'{parent} a[href="Python-Preview.html"]')).to_have_count(1)
                elif "5개 탭" in home.locator("body").inner_text():
                    assert count == 5
                    tab.get_by_role("button", name="수업 설명", exact=True).click()
                    expect(tab.frame_locator("#s2").get_by_test_id("lesson-input")).to_have_text("31")
                else:
                    assert count == 4
                tab.locator("nav button").last.click()
                lesson = tab.frame_locator(f"#s{count - 1}")
                expect(lesson.locator("#room-ubuntu h1")).to_be_visible()
                lesson.get_by_text("Mac · 60명", exact=True).click()
                expect(lesson.get_by_label("Mac · 60명")).to_be_checked()
                expect(lesson.locator("h1:visible")).to_contain_text("120건")
            tab.close()
        assert not errors
        browser.close()


def test_presenter_transfer_import_and_live_feedback(request, tmp_path):
    """Test the actual two nested ZIPs and an offline class, without checkout imports."""
    with _verified_presenter(request) as delivery:
        assert sys.platform == "darwin" and platform.machine() == "arm64"
        from playwright.sync_api import expect, sync_playwright

        guide, = (name for name in delivery.namelist() if name.endswith("/START-HERE.html"))
        prefix = guide.removesuffix("START-HERE.html")
        assert b"Python-Lessons-Teacher.zip" in delivery.read(guide)
        correction = (delivery.read(prefix + "signed-sum-all.zip")
                      if prefix + "Python-Practice.html" in delivery.namelist() else None)
        offline = delivery.read(prefix + "Autograde-Python-Offline-macOS-arm64.zip")
        with zipfile.ZipFile(io.BytesIO(delivery.read(prefix + "Python-Lessons-Teacher.zip"))) as lessons:
            lesson = lessons.read("02-signal-all.zip")
    with zipfile.ZipFile(io.BytesIO(lesson)) as assignment:
        def answer(name):
            with zipfile.ZipFile(io.BytesIO(assignment.read(name + ".zip"))) as archive:
                return archive.read("main.py").decode()
        starter, partial, solution = map(answer, ("starter", "negative", "solution"))
        tests = json.loads(assignment.read("document.json"))["tests"]
    folder = tmp_path / "실습용 설치"
    with zipfile.ZipFile(io.BytesIO(offline)) as kit:
        kit.extractall(folder)
        for item in kit.infolist():
            (folder / item.filename).chmod(stat.S_IMODE(item.external_attr >> 16))
    proxy = "http://127.0.0.1:1"
    env = dict(os.environ, BROWSER="/bin/echo %s", HTTP_PROXY=proxy, HTTPS_PROXY=proxy,
               ALL_PROXY=proxy, NO_PROXY="localhost,127.0.0.1", PIP_INDEX_URL=proxy, PYTHONPATH="")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(locale="ko-KR", viewport={"width": 1366, "height": 900}, color_scheme="light")
        ui = page.locator
        with subprocess.Popen([folder / "Start.command"], cwd=tmp_path, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                              start_new_session=True) as child:
            try:
                _start_page(_browser_handoffs(child), page)
                expect(ui("#submitted")).to_have_text("2")
                _publish_lesson(browser, page, lesson, tmp_path)
                ui("#reloadLessons").click()
                expect(ui("#lesson option")).to_have_count(2)
                ui("#lesson").select_option(index=1)
                expect(ui("#title")).to_have_text("가장 긴 연속 수신 기록")
                ui('[data-next="1"]').click()
                ui("#openWork").click()
                expect(ui("#code")).to_have_value(starter)
                ui("#code").fill(partial)
                ui("#submitCode").click()
                expect(ui("#score")).to_have_text("이번 제출 60점", timeout=120_000)
                expect(ui("#checks details[open]")).to_contain_text(tests[3]["hint"])
                expect(ui("#checks")).not_to_contain_text("undefined")
                expect(ui("#checks")).to_contain_text("0/20점")
                expect(ui("#checks")).to_contain_text("20/20점")
                assert ui("#code").evaluate("e=>e.scrollHeight<=e.clientHeight+1")
                for test in tests:
                    if not test["public"]:
                        expect(ui("#checks")).not_to_contain_text(test["input"].strip())
                ui("#editor summary").click()
                page.screenshot(path=tmp_path / "partial.png", full_page=True)
                ui("#code").fill(solution)
                ui("#submitCode").click()
                expect(ui("#score")).to_have_text("이번 제출 100점 · 이전 최고 60점", timeout=120_000)
                expect(ui("#checks")).not_to_contain_text(tests[3]["hint"])
                expect(ui("#checks")).not_to_contain_text("undefined")
                assert ui("#code").evaluate("e=>e.scrollHeight<=e.clientHeight+1")
                page.screenshot(path=tmp_path / "revised.png", full_page=True)
                print("Verified 02-signal in the presenter kit", tmp_path, flush=True)
                if correction:
                    ui('[data-step="0"]').click()
                    expect(ui('[data-link="reuse"]')).to_be_visible()
                    _publish_lesson(browser, page, correction, tmp_path, correction=True)
                    print("Verified expected-score correction and pre-submission practice", flush=True)
                ui("#end").click()
                ui("#confirm").click()
                expect(ui("#message")).to_contain_text("종료")
                assert child.wait(timeout=30) == 0
            finally:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGTERM)
                    child.wait(timeout=40)
                browser.close()
