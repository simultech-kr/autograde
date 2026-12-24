"""Run the reviewed, standalone handout without network access or a live class."""
import os
from pathlib import Path
import runpy

import pytest


@pytest.mark.parametrize("width,height,scheme", [(1280, 785, "light"), (390, 844, "dark"), (320, 740, "light")])
def test_offline_teacher_material(pytestconfig, tmp_path, width, height, scheme):
    requested = os.environ.get("AUTOGRADE_WALKTHROUGH_DIR")
    if not requested:
        pytest.skip("Set AUTOGRADE_WALKTHROUGH_DIR to the directory with the reviewed recordings")
    from playwright.sync_api import sync_playwright

    root = Path(requested).resolve(strict=True)
    lessons = root / "rehearsal-r8.1/0.5.34"
    release = os.environ.get("AUTOGRADE_WALKTHROUGH_RELEASE", "R8.3")
    expected = {"R8.3": 62, "R8.4": 66, "R8.5": 66, "R8.6": 72, "R8.9": 74}[release]
    trial = root / f"institution-{release.lower()}"
    if release in {"R8.6", "R8.9"}:
        trial = trial / "verified"
        lessons = trial / "0.5.34"
    build = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_python_walkthrough.py"))
    render = build["render"]
    with pytest.raises(ValueError, match="requires review"):
        render(lessons, trial, release="R8.2")
    handout = tmp_path / "Autograde-Python-Classroom.html"
    approved = render(lessons, trial, release=release)
    assert (trial / handout.name).read_bytes() == approved
    handout.write_bytes(approved)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=pytestconfig.getoption("--python-editor-browser") or "chromium")
        context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme, offline=True)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("request", lambda r: errors.append("network request") if r.url.startswith(("http:", "https:")) else None)
        page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        page.goto(handout.as_uri())
        tabs = page.locator("nav button")
        assert tabs.count() == {"R8.5": 4, "R8.6": 5, "R8.9": 6}.get(release, 3)
        lesson = page.frame_locator("#s0")
        scenes = lesson.locator("nav button")
        scenes.first.wait_for()
        assert scenes.count() == 9
        for index in range(9):
            scenes.nth(index).click()
            assert lesson.locator("article:visible").count() == 1
            _fits(lesson)
            if index == 3:
                for minutes, price in ((40, "500원"), (41, "1,000원")):
                    lesson.locator(f'.options button[value="{minutes}"]').click()
                    assert lesson.locator("#old").inner_text() == "500원"
                    assert lesson.locator("#correct").inner_text() == price

        tabs.first.press("ArrowRight")
        feedback_index = 1
        if release == "R8.9":
            sharing = page.frame_locator("#s1")
            sharing.get_by_text("학생 공지 열기", exact=True).click()
            sharing.get_by_text("응답이 끊겼다면", exact=True).click()
            sharing.get_by_text("로그인 상태 확인", exact=True).click()
            assert "로그인을 확인했습니다" in sharing.get_by_role("status").inner_text()
            sharing.get_by_text("마감된 경우", exact=True).click()
            assert sharing.locator("#status").inner_text() == "수령 마감"
            assert not sharing.locator("input, a, form").count()
            sharing.get_by_text("진행 중인 예제로 돌아가기", exact=True).click()
            sharing.get_by_text("코드 발급과 IDE 연결 시연", exact=True).click()
            assert sharing.locator(".file").all_text_contents() == ["README.md", "main.py"]
            _fits(sharing)
            tabs.nth(1).press("ArrowRight")
            feedback_index = 2
        feedback = page.frame_locator(f"#s{feedback_index}")
        for index in range(3):
            feedback.locator("nav button").nth(index).click()
            assert f"0{index + 1} / 03" in feedback.locator("#caption").inner_text()
            _fits(feedback)

        tabs.nth(feedback_index).press("ArrowRight")
        server = feedback_index + 1
        if release in {"R8.6", "R8.9"}:
            from playwright.sync_api import expect

            teaching = page.frame_locator(f"#s{server}")
            expect(teaching.get_by_test_id("lesson-input")).to_have_text("31")
            teaching.get_by_text("힌트 보기").click()
            teaching.get_by_text("예상 출력 보기").click()
            expect(teaching.get_by_test_id("lesson-output").locator("pre")).to_have_text("500")
            teaching.get_by_role("button", name="평가 요소 4").click()
            expect(teaching.get_by_test_id("lesson-output")).to_have_count(0)
            expect(teaching.get_by_test_id("lesson-input")).to_have_count(0)
            teaching.get_by_text("힌트 보기").click()
            expect(teaching.get_by_test_id("lesson-hint")).to_contain_text("40분과 41분")
            _fits(teaching)
            tabs.nth(server).press("ArrowRight")
            server += 1
        report = page.frame_locator(f"#s{server}")
        report.locator("h1").wait_for()
        assert release in page.locator("header small").inner_text()
        if release in {"R8.4", "R8.5"}:
            assert report.get_by_role("heading", name="성적 공개 취소").is_visible()
        if release == "R8.6":
            assert report.get_by_role("heading", name="수업 설명 화면").is_visible()
        if release == "R8.9":
            expect(report.get_by_role("heading", name="수업 시작")).to_be_visible()
            expect(report.get_by_text("기존 서버의 Nginx 설정은 그대로 유지", exact=False)).to_be_visible()
        scores = report.locator(".steps strong")
        assert scores.all_text_contents() == ["60점", "100점", "60점", "60점"]
        for size in (320, 375, 390, 430, 431, 530, 740, 741, 795, 900, 1024, 1280):
            page.set_viewport_size({"width": size, "height": height})
            assert scores.evaluate_all("""items => items.every(item =>
                item.offsetHeight <= 1.1 * parseFloat(getComputedStyle(item).lineHeight) &&
                item.scrollWidth <= item.clientWidth + 1)"""), size
            _fits(report)
            _fits(page)
        page.set_viewport_size({"width": width, "height": height})
        for row in range(4):
            report.locator(".panel summary").nth(row).click()
        assert report.locator("details[open] li:visible").count() == expected
        report.locator("footer summary").click()
        _fits(report)
        if release in {"R8.5", "R8.6", "R8.9"}:
            tabs.nth(server).press("End")
            room = page.frame_locator(f"#s{server + 1}")
            room.locator("#ubuntu").wait_for()
            assert room.locator("#ubuntu").is_checked()
            for label, count in (("Ubuntu", 40), ("Mac", 60)):
                room.get_by_text(f"{label} · {count}명", exact=True).click()
                assert room.get_by_label(f"{label} · {count}명").is_checked()
                assert room.locator("main:visible").count() == 1
                assert f"{count}명의 제출 {count * 2}건" in room.locator("h1:visible").inner_text()
                assert room.locator("dd:visible").all_text_contents() == [
                    "100점", "60점", "100점", "60점", "100점", "100점"]
                assert room.locator("tbody tr:visible").count() == 5
                room.locator("summary:visible").click()
                assert room.locator("details code:visible").count() == 4
                for size in (320, 375, 390, 430, 660, 701, 740, 835, 836, 1024, 1061, 1280):
                    page.set_viewport_size({"width": size, "height": height})
                    _fits(room)
                    _fits(page)
                page.set_viewport_size({"width": width, "height": height})
            room.locator("#mac").press("ArrowLeft")
            assert room.locator("#room-ubuntu").is_visible()
        tabs.last.press("Home")
        first_release = {"R8.6": "R8.6", "R8.9": "오프라인 시연"}.get(release, "R8.1")
        assert first_release in page.locator("header small").inner_text()
        assert lesson.locator("article:visible").get_attribute("data-name") == "학기 정산"
        assert not errors
        context.close()
        browser.close()


def _fits(scope):
    assert scope.locator("html").evaluate("el => el.scrollWidth <= el.clientWidth")
