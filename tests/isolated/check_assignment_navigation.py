"""Verify assignment scope across Next and Python using the loopback roles fixture.

Start scripts/check_student_portal_fixture.py --scenario roles against a production
Next build. Supply the fixture --port and a new --output directory. Synthetic only.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOM = "/app/classroom?course_key=come2201"
RESULTS = "/app?course_key=come2201"
TASK = "&assignment_id=qa_feedback"
LEGACY = "/courses/come2201/instructor/classroom?legacy=1"
CLASS = "/app/student?course_key=come2201"
SCORES = CLASS + "&view=scores"
TARGET = "&assignment=qa_feedback"
TABS = ["실습 과제", "학습 자료", "내 점수"]


def fit(page):
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")


def task(page, name):
    return page.locator(f'nav.portal-navigation a[data-task="{name}"]')


def follow(page, name, href):
    link = task(page, name)
    expect(link).to_have_attribute("href", href)
    if not link.is_visible():
        page.locator(".ag-task-menu > summary").click()
    link.click()


def instructor(page, origin, width, images):
    selector = page.get_by_role("combobox", name="공식 제출 확인 과제")
    switched = page.get_by_test_id("classroom-legacy")

    def classroom():
        expect(page).to_have_url(origin + ROOM + TASK)
        expect(task(page, "classroom")).to_have_attribute("aria-current", "page")
        expect(selector).to_have_value("qa_feedback")
        expect(page.get_by_test_id("classroom-assignment-selection")).to_contain_text("반복자 실습")
        expect(switched).to_have_attribute("href", LEGACY + TASK)
        expect(task(page, "results")).to_have_attribute("href", RESULTS + TASK)
        expect(task(page, "home")).to_have_attribute("href", "/courses/come2201/instructor")
        fit(page)

    page.goto(origin + "/courses/come2201/instructor")
    follow(page, "classroom", "/courses/come2201/instructor/classroom")
    expect(page).to_have_url(origin + ROOM)
    expect(switched).to_be_visible()
    expect(selector).to_have_value("")
    expect(task(page, "results")).to_have_attribute("href", RESULTS)
    selector.select_option("qa_feedback")
    classroom()
    title = page.get_by_test_id("classroom-assignment-selection")
    expect(page.locator('[data-stream="live"]')).to_be_visible()
    if width == 390:
        expect(title).to_be_visible()
    if width == 1440:
        expect(title).to_be_hidden()
        controls = [selector, page.get_by_role("button", name="다시 연결", exact=True), switched]
        boxes = [el.bounding_box() for el in controls]
        assert all(box and box["height"] >= 44 for box in boxes)
        assert max(box["y"] for box in boxes) - min(box["y"] for box in boxes) <= 1
        page.evaluate("window.scrollTo(0, 0)")
        images["instructor-1440.png"] = page.screenshot(animations="disabled")
    switched.click()
    expect(page).to_have_url(origin + LEGACY + TASK)
    expect(task(page, "classroom")).to_have_attribute("aria-current", "page")
    expect(page.locator("[data-cr-assignment]")).to_have_value("qa_feedback")
    expect(page.locator("[data-cr-next]")).to_have_attribute("href", ROOM + TASK)
    old_results = "/courses/come2201/instructor/submissions?legacy=1" + TASK
    expect(page.locator("[data-cr-results]")).to_have_attribute("href", old_results)
    expect(task(page, "results")).to_have_attribute("href", old_results)
    fit(page)
    page.locator("[data-cr-next]").click()
    classroom()
    follow(page, "results", RESULTS + TASK)
    expect(page).to_have_url(origin + RESULTS + TASK)
    expect(page.get_by_test_id("result-row").first).to_be_visible()
    expect(task(page, "results")).to_have_attribute("aria-current", "page")
    expect(page.get_by_test_id("assignment-select")).to_have_value("qa_feedback")
    fit(page)
    follow(page, "classroom", ROOM + TASK)
    classroom()
    page.get_by_test_id("course-select").select_option("come3105")
    page.get_by_test_id("course-switch").click()
    expect(page).to_have_url(origin + "/app/classroom?course_key=come3105")
    expect(switched).to_have_attribute("href", "/courses/come3105/instructor/classroom?legacy=1")
    expect(selector).to_have_value("")
    expect(task(page, "results")).to_have_attribute("href", "/app?course_key=come3105")
    expect(page.get_by_test_id("classroom-assignment-selection")).to_have_count(0)
    fit(page)
    return ["room", "legacy", "room", "results", "room", "other-section-cleared"]


def student(page, origin, width, images):
    page.goto(origin + CLASS + TARGET)
    form = page.locator("form:has(input[name=student_key])")
    form.locator("[name=student_key]").fill("20260001")
    form.locator("[name=password]").fill("synthetic portal password 1")
    form.get_by_role("button", name="로그인", exact=True).click()
    page.get_by_role("button", name="나중에 선택하고 닫기").click()

    tabs = page.locator('main nav[aria-label="수업 메뉴"]')
    back = page.locator("main [data-parent-link]")
    scope = page.locator("#student-assignment-scope")
    score = page.locator("[data-score-assignment=qa_feedback]")
    missing = page.locator("[data-unavailable-assignment]")

    def active(index):
        expect(tabs.locator("a")).to_have_text(TABS)
        expect(tabs.locator('a[aria-current="page"]')).to_have_text(TABS[index])
        expect(tabs.locator("a").nth(1)).to_have_attribute("href", CLASS + "&view=materials")
        fit(page)

    def practice():
        expect(page).to_have_url(origin + CLASS + TARGET)
        expect(page.locator("[data-assignment=qa_feedback]")).to_be_visible()
        expect(page.locator("[data-assignment]")).to_have_count(1)
        expect(scope).to_contain_text("반복자 실습")
        expect(tabs.locator("a").last).to_have_attribute("href", SCORES + TARGET)
        active(0)

    def scores():
        tabs.locator("a").last.click()
        expect(page).to_have_url(origin + SCORES + TARGET)
        expect(score.locator("dl dd")).to_have_text(["35 / 100점", "95 / 100점"])
        expect(page.locator("[data-score-assignment]")).to_have_count(1)
        expect(back).to_have_attribute("href", CLASS + TARGET)
        expect(tabs.locator("a").first).to_have_attribute("href", CLASS + TARGET)
        expect(scope).to_contain_text("반복자 실습")
        active(2)

    practice()
    scores()
    if width == 390:
        tabs.evaluate("node => node.scrollIntoView({block:'start',behavior:'instant'})")
        images["student-390.png"] = page.screenshot(animations="disabled")
    back.click()
    practice()
    scores()
    tabs.locator("a").first.click()
    practice()
    page.get_by_role("link", name="이 수업 전체 과제 보기").click()
    expect(page).to_have_url(origin + CLASS)
    expect(scope).to_have_count(0)
    expect(page.locator("[data-assignment=qa_complete]")).to_be_visible()
    expect(tabs.locator("a").last).to_have_attribute("href", SCORES)
    tabs.locator("a").last.click()
    expect(page).to_have_url(origin + SCORES)
    expect(score).to_be_visible()
    expect(page.locator("[data-score-assignment=qa_complete]")).to_be_visible()
    active(2)
    for query, expected in (("qa_unknown", "qa_unknown"), ("qa_feedback&assignment=qa_complete", "")):
        page.goto(origin + SCORES + "&assignment=" + query)
        expect(missing).to_have_text("이 링크의 과제를 확인할 수 없습니다")
        expect(page.locator("[data-score-assignment]")).to_have_count(0)
        expect(back).to_have_attribute("href", CLASS + "&assignment=" + expected)
        active(2)
        back.click()
        expect(page).to_have_url(origin + CLASS + "&assignment=" + expected)
        expect(missing).to_be_visible()
        expect(page.locator("[data-assignment]")).to_have_count(0)
        expect(page.locator("[data-score-assignment]")).to_have_count(0)
        active(0)
    return ["login-scoped", "latest-35-best-95", "back", "tabs", "all", "missing", "duplicate"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.absolute()
    if (not __debug__ or not 1024 <= args.port <= 65535 or os.path.lexists(output)
            or output.parent.resolve(strict=True) != output.parent):
        parser.error("Use a loopback fixture port and a new output folder with assertions enabled.")
    origin = f"http://127.0.0.1:{args.port}"
    auth = {"origin": origin, "username": "reviewer", "password": "synthetic-next-pilot-password"}
    images, observations = {}, {}
    with sync_playwright() as kit, kit.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        for width in (390, 1440):
            runs = observations[str(width)] = {}
            for check in (instructor, student):
                failures = []
                with browser.new_context(viewport={"width": width, "height": 960}, locale="ko-KR",
                                         http_credentials=auth if check is instructor else None,
                                         service_workers="block", reduced_motion="reduce") as ctx:
                    ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
                    page = ctx.new_page()
                    page.on("pageerror", lambda _: failures.append("pageerror"))
                    page.set_default_timeout(8000)
                    runs[check.__name__] = check(page, origin, width, images)
                    assert not failures
    assert len(images) == 2
    summary = dict(passed=True, production_approved=False, synthetic=True, chrome=version,
                   checks=observations, screenshots={name: sha256(data).hexdigest() for name, data in images.items()})
    os.umask(0o077)
    output.mkdir(mode=0o700)
    for name, data in images.items():
        (output / name).write_bytes(data)
    (output / "check.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("PASS: classroom, legacy, results, section change and scoped student scores, 390/1440px")


if __name__ == "__main__":
    main()
