"""Real Python practice file -> isolated grading -> matching teacher export."""
from contextlib import contextmanager
import base64
import io
import json
import os
from pathlib import Path
import re
import runpy
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
SIGNAL = "가장 긴 연속 수신 기록"


@contextmanager
def _offline_lab(browser, path):
    from playwright.sync_api import expect

    url = Path(path).resolve(strict=True).as_uri()
    requests = []
    with browser.new_context(offline=True, locale="ko-KR", service_workers="block") as context:
        context.on("request", lambda r: requests.append(True)
                   if r.url != url and not r.url.startswith("blob:") else None)
        context.on("weberror", lambda _: requests.append(True))
        page = context.new_page()
        page.goto(url)
        assert not page.evaluate("navigator.onLine")
        expect(page.locator("#title")).to_have_text(SIGNAL)
        yield page
        assert not requests


def _save_answer(lab, target, *, corrected):
    from playwright.sync_api import expect

    code = lab.locator("#source")
    if corrected:
        before = "            current += 1\n"
        after = before + "        else:\n            current = 0\n"
        original = code.input_value()
        assert original.count(before) == 1
        code.fill(original.replace(before, after))
    lab.locator("#run").click()
    expect(lab.locator("#count")).to_have_text("3 / 3 통과" if corrected else "2 / 3 통과", timeout=16_000)
    expect(lab.locator("#actual")).to_have_text("2" if corrected else "3")
    lab.locator("#export").click()
    expect(lab.locator("#body")).to_contain_text("공용 PC")
    with lab.expect_download() as saved:
        lab.locator("#modal .solid").click()
    assert saved.value.suggested_filename == "main.py"
    saved.value.save_as(target)
    assert target.read_bytes() == code.input_value().encode("utf-8")
    return target


def _preview(page, path):
    from playwright.sync_api import expect

    ui = page.locator
    with page.expect_file_chooser() as dialog:
        ui("#importCode").click()
    dialog.value.set_files(path)
    expect(ui("#importPreview")).to_be_visible()
    expect(ui("#importTarget")).to_contain_text(SIGNAL)
    assert ui("#importSource").text_content() == path.read_text(encoding="utf-8")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _invalid_files(page, starter):
    from playwright.sync_api import expect

    ui = page.locator
    for name, payload, error in (
        ("main.py.txt", b"print(1)", "확장자가 .py인"),
        ("empty.py", b"\n \t", "파일이 비어 있습니다"),
        ("utf.py", b"\xff\xfe", "UTF-8로 저장한"),
        ("nul.py", b"hello\x00world", "제어 문자"),
        ("too-large.py", b"x" * (512 * 1024 + 1), "512 KiB를 넘습니다"),
    ):
        ui("#codeFile").set_input_files({"name": name, "mimeType": "text/plain", "buffer": payload})
        expect(ui("#importStatus")).to_contain_text(error)
        expect(ui("#importPreview")).to_be_hidden()
        expect(ui("#code")).to_have_value(starter)


def _review(page, receipts, answers):
    from playwright.sync_api import expect

    link = page.locator("#exitSemester")
    page.locator("#end").click()
    expect(page.locator("#draftSection")).to_be_hidden()
    expect(link).to_have_attribute("href", page.locator("#panel2 [data-link=semester]").get_attribute("href"))
    with page.context.expect_page() as popup:
        link.click()
    report = popup.value
    try:
        expect(report).to_have_url(link.get_attribute("href"))
        expect(report.locator("body")).to_contain_text("학기 과제 정산")
        with report.expect_download() as result:
            report.get_by_role("link", name="전체 학생 제출물 ZIP").click()
        with zipfile.ZipFile(result.value.path()) as bundle:
            students = json.loads(bundle.read("manifest.json"))["students"]
            cells = {record["student_key"]: record["cells"][0] for record in students}
            assert {key: cell["score"] for key, cell in cells.items()} == {
                "990001": 100, "990002": 60, "990003": 100,
            }
            latest = cells["990003"]
            assert latest["submission_id"] == receipts[-1]
            assert bundle.read(latest["directory"] + "/main.py") == answers[-1].read_bytes()

        # Compare each receipt's own archive, not just the latest score.
        base = report.url.removesuffix("/semester-results")
        for sid, answer in zip(receipts, answers, strict=True):
            url = base + "/submissions/" + sid
            assert report.goto(url).ok
            target = url + "/download.zip"
            assert report.locator('a[download]').evaluate_all(
                "(nodes,url)=>nodes.some(link=>link.href===url)", target)
            response = report.request.get(target)
            assert response.ok
            with zipfile.ZipFile(io.BytesIO(response.body())) as bundle:
                assert bundle.read("main.py") == answer.read_bytes()
    finally:
        report.close()
        page.locator("#cancel").click()


def _save_console_answer(page, text, label):
    from playwright.sync_api import expect

    ui = page.locator
    expect(ui("#saveCodeTarget")).to_contain_text(label)
    expect(ui("#saveCodeWarning")).to_contain_text("공용 PC")
    assert ui("#saveCodeDialog").evaluate("e => e.scrollWidth <= e.clientWidth")
    with page.expect_download() as saved:
        ui("#saveCodeConfirm").click()
    assert saved.value.suggested_filename == "main.py"
    assert saved.value.path().read_bytes() == text.encode("utf-8")
    expect(ui("#saveCodeDialog")).to_be_hidden()


def _check_pending_exports(page, assignment, other):
    from playwright.sync_api import expect

    ui = page.locator
    sent = []
    page.on("request", lambda req: sent.append(req.url) if "/submit-" in req.url else None)
    page.set_viewport_size({"width": 320, "height": 700})
    page.emulate_media(color_scheme="dark")
    ui('[data-step="1"]').click()
    expect(ui("#code")).to_be_visible()
    signal = "print('수정 <script> & 공백')\n# 🚲\n"
    studio = "# 두 번째 편집본\nprint(42)\n"
    ui("#code").fill(signal)
    ui("#lesson").select_option(other)
    ui('[data-step="1"]').click()
    ui("#openWork").click()
    expect(ui("#code")).to_be_visible(timeout=15_000)
    label = ui("#title").text_content()
    assert label and label not in (SIGNAL, "과제 확인 중")
    ui("#code").fill(studio)
    ui("#end").click()
    pending = ui("#saveDrafts button")
    expect(pending).to_have_count(2)
    assert ui("#exit").evaluate("e=>e.scrollWidth<=e.clientWidth")
    for title, text in ((SIGNAL, signal), (label, studio)):
        pending.filter(has_text=title).click()
        _save_console_answer(page, text, title)
        expect(ui("#exit")).to_be_visible()
    ui("#cancel").click()
    expect(ui("#code")).to_have_value(studio)
    ui("#lesson").select_option(assignment)
    expect(ui("#code")).to_have_value(signal)
    expect(ui("#current")).to_have_text("2회 제출 · 이번 100점 · 이전 최고 60점")
    assert not sent


def exercise_signal(page, start, lab_path, directory, *, instructor=False):
    """Accept both a checked-out classroom and an independently launched demo ZIP."""
    from playwright.sync_api import Error, expect

    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    ui = page.locator
    deliveries = []

    def record(request):
        if request.url.rsplit("/", 1)[-1].startswith("submit-"):
            deliveries.append(request.post_data_buffer)

    page.on("request", record)
    try:
        page.goto(start)
    except Error:
        pytest.fail("The signal rehearsal did not open", pytrace=False)
    expect(ui("#title")).to_have_text(SIGNAL, timeout=15_000)
    assignment = ui("#lesson").input_value()
    assert assignment
    expect(ui("#submitted")).to_have_text("2")
    expect(ui("#full")).to_have_text("1")
    ui('[data-next="1"]').click()
    ui("#openWork").click()
    expect(ui("#brief")).to_contain_text(SIGNAL, timeout=15_000)
    starter = ui("#code").input_value()
    assert "return -1" in starter
    expect(ui("#first")).to_be_hidden()
    expect(ui("#receipt")).to_be_hidden()
    student = ui("#roster tr").filter(has_text="990003").locator("td")
    receipts = []

    with _offline_lab(page.context.browser, lab_path) as lab:
        first = _save_answer(lab, folder / "main.py", corrected=False)
        _invalid_files(page, starter)
        ui("#codeFile").set_input_files({"name": "main.py", "mimeType": "text/plain",
                                         "buffer": b"def visits(records):\n    return records\n"})
        expect(ui("#importWarning")).to_contain_text("다른 과제")
        expect(ui("#importWarning")).to_contain_text("longest_run")
        ui("#cancelImport").click()
        expect(ui("#code")).to_have_value(starter)
        page.set_viewport_size({"width": 375, "height": 812})
        page.emulate_media(color_scheme="dark")
        _preview(page, first)
        expect(ui("#code")).to_have_value(starter)
        ui("#cancelImport").click()
        expect(ui("#code")).to_have_value(starter)
        page.set_viewport_size({"width": 1280, "height": 900})
        page.emulate_media(color_scheme="light")
        _preview(page, first)
        page.screenshot(path=folder / "preview.png")
        ui("#applyImport").click()
        expect(ui("#code")).to_have_value(first.read_text(encoding="utf-8"))
        ui("#undoImport").click()
        expect(ui("#code")).to_have_value(starter)
        _preview(page, first)
        ui("#applyImport").click()
        expect(ui("#receipt")).to_be_hidden()
        ui("#saveCode").click()
        ui("#saveCodeCancel").click()
        expect(ui("#code")).to_have_value(first.read_text(encoding="utf-8"))
        ui("#saveCode").click()
        _save_console_answer(page, first.read_text(encoding="utf-8"), SIGNAL)
        ui("#end").click()
        expect(ui("#saveDrafts button")).to_have_count(1)
        page.screenshot(path=folder / "before-exit.png")
        ui("#cancel").click()
        assert not deliveries
        ui("#submitCode").click()
        expect(ui("#current")).to_have_text("1회 제출 · 이번 60점", timeout=160_000)
        expect(ui("#checks details[open]")).to_contain_text("현재 구간 길이를 0으로")
        expect(ui("#checks summary").filter(has_text=" · 0/20점")).to_have_count(2)
        for secret in ("86 92 74 30", "76 41 71 82"):
            expect(ui("#checks")).not_to_contain_text(secret)
        expect(student).to_have_text(["990003", "채점 완료", "60점", "—"])
        receipts.append(ui("#receiptNumber").text_content())
        ui("#submissionCard").evaluate("el=>el.scrollIntoView({block:'start'})")
        page.screenshot(path=folder / "student-feedback.png")
        expect(ui("aside")).to_be_in_viewport()
        ui("#backToCode").click()
        expect(ui("#code")).to_be_focused()
        expect(ui("#importCode")).to_be_in_viewport()

        second = _save_answer(lab, folder / "main (1).py", corrected=True)
        _preview(page, second)
        ui("#applyImport").click()
        expect(ui("#revisionNote")).to_be_visible()
        expect(ui("#receiptNumber")).to_have_text(receipts[0])
        assert deliveries == [first.read_bytes()]
        ui("#submitCode").click()
        expect(ui("#current")).to_have_text("2회 제출 · 이번 100점 · 이전 최고 60점", timeout=160_000)
        expect(ui("#score")).to_have_text("이번 제출 100점 · 이전 최고 60점")
        expect(ui("#checks summary").filter(has_text="20/20점")).to_have_count(5)
        expect(ui("#revisionNote")).to_be_hidden()
        expect(ui("#checks")).not_to_contain_text("현재 구간 길이를 0으로")
        expect(student).to_have_text(["990003", "만점", "100점", "60점"])
        expect(ui("#full")).to_have_text("2")
        receipts.append(ui("#receiptNumber").text_content())
        assert len(set(receipts)) == 2 and all(re.fullmatch(r"bsub_[A-Za-z0-9_-]+", sid) for sid in receipts)
        ui("#submissionCard").evaluate("el=>el.scrollIntoView({block:'start'})")
        page.screenshot(path=folder / "resubmitted.png")

    page.reload()
    expect(ui("#openWork:visible, #code:visible")).to_have_count(1)
    if ui("#openWork").is_visible():
        ui("#openWork").click()
    expect(ui("#code")).to_have_value(second.read_text(encoding="utf-8"))
    expect(ui("#receiptNumber")).to_have_text(receipts[1])
    assert deliveries == [first.read_bytes(), second.read_bytes()]
    ui('[data-next="2"]').click()
    expect(ui("#panel2")).to_be_visible()
    for name, suffix in (("history", "/submissions?assignment_id=" + assignment),
                         ("insights", "/assignments/" + assignment + "#case-insights"),
                         ("semester", "/semester-results")):
        link = ui(f'#panel2 [data-link="{name}"]')
        expect(link).to_be_visible()
        assert link.get_attribute("href").endswith(suffix)
    if instructor:
        _review(page, receipts, [first, second])
    return dict(practice=[2, 3], scores=[60, 100], previous=60, distinct_receipts=True,
                reopened=True, instructor_archives=instructor)


def test_python_lab_handoff(request, isolated_image, isolated_runtime, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import expect, sync_playwright

    lab_file = os.getenv("AUTOGRADE_PYTHON_LAB_HTML")
    if not lab_file:
        builder = runpy.run_path(str(ROOT / "examples/python-workshop/browser/build_lab.py"))
        cache = builder["OUTPUT"] / "runtime"
        if not cache.is_dir():
            pytest.skip("Run browser/build_lab.py --download or set AUTOGRADE_PYTHON_LAB_HTML")
        lab_file = builder["build"](tmp_path, cache)

    demo = runpy.run_path(str(SCRIPTS / "demo_python_class.py"))
    console = runpy.run_path(str(SCRIPTS / "python_demo_console.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        assignment = demo["rehearse_lab"](*session)
        lesson = console["Lesson"](session, assignment, demo["claim"], console["DemoSeat"](None),
                                   demo["submit_example"], demo["StudentWork"], guided=False)
        for action in ("/partial", "/solution", "/submit-partial", "/submit-solution"):
            assert lesson.invoke(action, assignment)[0] in (403, 404, 409)
        with console["console"](lesson) as start, pw.chromium.launch(channel=channel) as browser:
            web = lesson.web.public_base_url
            page = browser.new_page(locale="ko-KR", viewport={"width": 1280, "height": 900},
                                    service_workers="block",
                                    http_credentials=dict(origin=web, username="instructor", password=session[3]))
            page.set_default_timeout(10_000)
            origin = start.partition("#")[0]
            errors = []
            page.context.on("weberror", lambda _: errors.append("script error"))
            page.context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(
                (origin, web + "/courses/" + lesson.course + "/instructor/")) else route.abort())
            exercise_signal(page, start, lab_file, tmp_path, instructor=True)
            auth = "Basic " + base64.b64encode(("instructor:" + session[3]).encode()).decode()
            other = demo["publish"](demo["Browser"](session[0], auth), f"/courses/{session[2]}/instructor",
                                    session[2], session[5], preset=demo["LAB_PRESETS"]["studio"])
            page.locator("#refresh").click()
            expect(page.locator("#lesson option")).to_have_count(2)
            _check_pending_exports(page, assignment, other)
            page.locator("#end").click()
            page.locator("#confirm").click()
            expect(page.locator("#message")).to_contain_text("종료")
            assert lesson.ended.is_set() and not errors
