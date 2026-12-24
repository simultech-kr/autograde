"""Exercise the self-contained R9.0 faculty handout without an installation or sibling files."""
import os
from pathlib import Path
import runpy

import pytest


@pytest.fixture(scope="module")
def handout(tmp_path_factory):
    directory = os.environ.get("AUTOGRADE_WALKTHROUGH_DIR")
    if not directory:
        pytest.skip("Set AUTOGRADE_WALKTHROUGH_DIR to the reviewed Python recordings directory")
    source = Path(directory).resolve(strict=True) / "institution-r9.0/verified"
    render = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_python_walkthrough.py"))["render"]
    target = tmp_path_factory.mktemp("offline") / "Autograde-Python-Classroom.html"
    payload = (source / target.name).read_bytes()
    assert payload == render(source / "0.5.34", source, release="R9.0")
    target.write_bytes(payload)
    return target.as_uri()


def _fits(page, frame):
    for scope in (page, frame):
        assert scope.locator("html").evaluate("el => el.scrollWidth <= el.clientWidth"), page.viewport_size


def _correction(frame, expect):
    expect(frame.locator(".kicker")).to_contain_text("부호가 있는 두 정수의 합")
    expect(frame.locator(".intro")).to_contain_text("학생의 성적은 바뀌지 않습니다")
    expected = frame.locator("#expected")
    message = frame.locator("#message")
    validate = frame.locator("#validate")
    expect(expected).to_have_value("0")
    expect(frame.locator(".row strong")).to_have_text(["60 / 60점", "0 / 40점"])
    expect(frame.locator(".sum strong")).to_have_text("60 / 100점")
    validate.click()
    expect(message).to_contain_text("60")
    expect(message).not_to_contain_text("검증 통과")
    for invalid in ("", "-1", "1.5", "100"):
        expected.fill(invalid)
        validate.click()
        expect(expected).to_have_attribute("aria-invalid", "true")
        expect(expected).to_be_focused()
        expect(message).to_contain_text("99점까지 정수")
    expected.fill("60")
    expected.press("Enter")
    expect(message).to_contain_text("검증 통과")
    expect(message).to_contain_text("캠퍼스 자전거 대여료")
    expect(expected).not_to_have_attribute("aria-invalid", "true")
    expected.fill("0")
    expect(message).not_to_contain_text("검증 통과")
    expected.fill("60")
    validate.click()
    expect(message).to_contain_text("검증 통과")
    frame.locator("#reset").click()
    expect(expected).to_have_value("0")
    expect(message).not_to_contain_text("검증 통과")


def _practice(frame, expect):
    expect(frame.get_by_test_id("lesson-hint")).to_have_count(0)
    expect(frame.locator("nav button")).to_have_count(3)
    answer = frame.get_by_test_id("lesson-output").locator("pre")
    for n, (minutes, fee) in enumerate((("30", "0"), ("50", "1000"), ("31", "500")), 1):
        selected = frame.get_by_role("button", name=f"연습 예제 {n}", exact=True)
        expect(selected).to_have_attribute("aria-pressed", "true")
        expect(frame.get_by_test_id("lesson-input")).to_have_text(minutes)
        expect(answer).to_be_hidden()
        frame.get_by_text("예상 출력 보기").click()
        expect(answer).to_be_visible()
        expect(answer).to_have_text(fee)
        selected.press("ArrowRight")
    expect(frame.get_by_test_id("lesson-input")).to_have_text("30")
    expect(answer).to_be_hidden()


def _handoff(frame, expect):
    for label in ("학생 공지 열기", "응답이 끊겼다면", "로그인 상태 확인"):
        frame.get_by_text(label, exact=True).click()
    expect(frame.get_by_role("status")).to_contain_text("로그인을 확인했습니다")
    frame.get_by_text("마감된 경우", exact=True).click()
    expect(frame.locator("#status")).to_have_text("수령 마감")
    expect(frame.locator("form, input, a")).to_have_count(0)
    frame.get_by_text("진행 중인 예제로 돌아가기", exact=True).click()
    frame.get_by_text("코드 발급과 IDE 연결 시연", exact=True).click()
    expect(frame.locator(".file")).to_have_text(["README.md", "main.py"])


def _lecture(frame, expect):
    expect(frame.get_by_test_id("lesson-input")).to_have_text("31")
    frame.get_by_text("힌트 보기").click()
    frame.get_by_text("예상 출력 보기").click()
    expect(frame.get_by_test_id("lesson-output").locator("pre")).to_have_text("500")
    frame.get_by_role("button", name="평가 요소 4").click()
    for key in ("lesson-input", "lesson-output"):
        expect(frame.get_by_test_id(key)).to_have_count(0)
    frame.get_by_text("힌트 보기").click()
    expect(frame.get_by_test_id("lesson-hint")).to_contain_text("40분과 41분")


def _switch_report(frame, expect):
    expect(frame.get_by_role("heading", name="첫 제출 전 연습")).to_be_visible()
    expect(frame.locator(".steps strong")).to_have_text(["60점", "100점", "60점", "60점"])
    expect(frame.locator("footer")).to_contain_text("R8.9 → R9.0 → R8.9")
    rows = frame.locator(".panel details")
    expect(rows).to_have_count(4)
    for i, count in enumerate((19, 20, 19, 20)):
        row = rows.nth(i)
        row.locator("summary").click()
        expect(row.locator("li:visible")).to_have_count(count)
        expect(row).to_contain_text("첫 제출 전 공개 연습 예제")
        if count == 20:
            expect(row).to_contain_text("연습 화면 경로 해제와 새 검증 기록 보존")
    expect(frame.locator("details[open] li:visible")).to_have_count(78)
    frame.locator("footer summary").click()


@pytest.mark.parametrize("width,height,scheme", [(1280, 785, "light"), (390, 844, "dark"), (320, 740, "light")])
def test_faculty_tour(pytestconfig, handout, width, height, scheme):
    from playwright.sync_api import expect, sync_playwright

    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=pytestconfig.getoption("--python-editor-browser") or "chrome")
        context = browser.new_context(offline=True, locale="ko-KR", color_scheme=scheme, service_workers="block",
                                      viewport={"width": width, "height": height})
        context.on("request", lambda req: errors.append("network") if req.url.startswith(("http:", "https:")) else None)
        context.on("weberror", lambda exc: errors.append(type(exc).__name__))
        page = context.new_page()
        page.set_default_timeout(6000)
        page.goto(handout)
        choices = page.locator("#choose")
        tabs = page.locator("nav button[aria-pressed]")
        frames = page.locator("iframe")
        expect(frames).to_have_count(8)
        assert frames.evaluate_all("""items => items.every((f, i) => f.id === 's' + i &&
            f.title.trim() && f.getAttribute('sandbox') === 'allow-scripts' && !f.hasAttribute('src'))""")
        expect(tabs).to_have_count(8)
        assert choices.locator("option").evaluate_all("items => items.map(e => e.value)") == list(map(str, range(8)))

        def active(index):
            expect(page.locator("iframe:visible")).to_have_attribute("id", f"s{index}")
            expect(page.locator("nav button[aria-pressed=true]")).to_have_count(1)
            expect(tabs.nth(index)).to_have_attribute("aria-pressed", "true")
            expect(tabs.nth(index)).to_have_attribute("aria-controls", f"s{index}")
            expect(choices).to_have_value(str(index))
            caption = "모의 수업" if index < 6 else "설치 시험 기록"
            expect(page.locator("header small")).to_have_text(f"{caption} · R9.0")
            return page.frame_locator(f"#s{index}")

        def next_step(index):
            page.locator("#next").click()
            return active(index)

        start = active(0)
        expect(page.locator("#previous")).to_be_disabled()
        _correction(start, expect)
        _fits(page, start)
        practice = next_step(1)
        _practice(practice, expect)
        _fits(page, practice)
        page.locator("#previous").click()
        active(0)
        if width < 1050:
            choices.select_option("2")
        else:
            tabs.first.press("ArrowRight")
            active(1)
            tabs.nth(1).press("ArrowRight")
        sharing = active(2)
        _handoff(sharing, expect)
        _fits(page, sharing)
        demo = next_step(3)
        scenes = demo.locator("nav button")
        expect(scenes).to_have_count(9)
        for i in range(9):
            scenes.nth(i).click()
            expect(demo.locator("article:visible")).to_have_count(1)
            if i == 3:
                for minutes, fee in ((40, "500원"), (41, "1,000원")):
                    demo.locator(f'.options button[value="{minutes}"]').click()
                    expect(demo.locator("#old")).to_have_text("500원")
                    expect(demo.locator("#correct")).to_have_text(fee)
            _fits(page, demo)
        feedback = next_step(4)
        for i in range(3):
            feedback.locator("nav button").nth(i).click()
            expect(feedback.locator("#caption")).to_contain_text(f"0{i+1} / 03")
            _fits(page, feedback)
        lecture = next_step(5)
        _lecture(lecture, expect)
        _fits(page, lecture)
        report = next_step(6)
        _switch_report(report, expect)
        for size in (320, 430, 431, 741, 1049, 1050, 1280):
            page.set_viewport_size({"width": size, "height": height})
            active(6)
            assert choices.is_visible() == (size < 1050)
            assert tabs.first.is_visible() == (size >= 1050)
            _fits(page, report)
            assert report.locator(".steps strong").evaluate_all("""scores => scores.every(el =>
                el.offsetHeight <= parseFloat(getComputedStyle(el).lineHeight) + 1 &&
                el.scrollWidth <= el.clientWidth + 1)"""), size

        tabs.nth(6).press("End")
        room = active(7)
        expect(room.locator("#ubuntu")).to_be_checked()
        for label, count in (("Ubuntu", 40), ("Mac", 60)):
            room.get_by_text(f"{label} · {count}명", exact=True).click()
            expect(room.get_by_label(f"{label} · {count}명")).to_be_checked()
            expect(room.locator("h1:visible")).to_contain_text(f"{count}명의 제출 {count * 2}건")
            expect(room.locator("main:visible .ok")).to_have_text("20개 항목 통과")
            expect(room.locator("dd:visible")).to_have_text(["100점", "60점", "100점", "60점", "100점", "100점"])
            expect(room.locator("tbody tr:visible")).to_have_count(5)
            room.locator("summary:visible").click()
            expect(room.locator("details code:visible")).to_have_count(4)
            for size in (320, 375, 700, 701, 1049, 1050, 1280):
                page.set_viewport_size({"width": size, "height": height})
                _fits(page, room)
        room.locator("#mac").press("ArrowLeft")
        expect(room.locator("#room-ubuntu")).to_be_visible()
        tabs.last.press("Home")
        active(0)
        tabs.first.press("ArrowUp")
        active(7)
        expect(page.locator("#next")).to_have_text("처음으로")
        page.locator("#next").click()
        active(0)
        expect(page.locator("#previous")).to_be_disabled()
        tabs.nth(3).click()
        expect(active(3).locator("article:visible")).to_have_attribute("data-name", "학기 정산")
        assert page.url == handout and len(context.pages) == 1
        assert not errors
        context.close()
        browser.close()
