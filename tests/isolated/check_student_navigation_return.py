"""Exercise history and course boundaries in Chrome with a temporary real Python portal.

Start the Next production build on loopback first. From the repository root:
PYTHONPATH=src python3.12 -B tests/isolated/check_student_navigation_return.py --next-port 18285 --output NEW_DIR
Only synthetic courses, students, publications and scores are used. No grading or external login.
"""
from __future__ import annotations

import argparse
from datetime import timedelta
import json
from pathlib import Path
import re
import socket
import sys
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_nextjs_pilot as pilot
from check_student_portal_fixture import STUDENT_KEY, STUDENT_PASSWORD, seed
from autograde.student_material_catalog import PAGE_SIZE


A, B = pilot.COURSE, pilot.OTHER_COURSE
B_TASK = pilot.PilotFixture.assignment(0, B)
TERM = "보충읽기"


def populate(fixture):
    seed(fixture, scenario="workbench")
    members = fixture.portal.members.store
    members.request_courses(members.account(STUDENT_KEY), [B])
    # Both sections are intentionally under the same course title. The workbench
    # includes one active urgent task, three published tasks and a pending receipt.
    for index in range(1, 5):
        fixture.release(index)
    materials = fixture.portal.student_materials
    pdf = (b"%PDF-1.4\n% Synthetic navigation test\n1 0 obj\n"
           b"<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n")
    for course, section in ((A, "01"), (B, "02")):
        fixture.courses.update_course(course, name="실습 설계", year=2026, semester="2", section=section)
        for number in range(PAGE_SIZE + 1):
            row = materials.create(course, title=f"{section}분반 {TERM} {number:02}", instructions="합성 자료",
                                   opens_at=fixture.now - timedelta(hours=1),
                                   closes_at=fixture.now + timedelta(days=2), actor="synthetic test")
            row = materials.upload(course, row["material_id"], revision=row["revision"], data=pdf,
                                   filename=STUDENT_KEY + ".pdf", actor="synthetic test")
            materials.publish(course, row["material_id"], revision=row["revision"], actor="synthetic test")


def verify_target(page, portal, capture):
    selector = page.get_by_role("combobox", name="현재 수업")
    # A link sent without a course still identifies exactly one assignment after explicit selection.
    page.goto(portal + "?view=scores&assignment=qa_feedback")
    expect(page.get_by_role("heading", name="과제 링크의 수업을 확인해 주세요")).to_be_visible()
    expect(page.locator("[data-score-assignment]")).to_have_count(0)
    selector.select_option(A)
    score = page.locator('[data-score-assignment="qa_feedback"]')
    expect(score.locator("dl dd").first).to_have_text("35 / 100점")
    expect(page.locator("[data-score-assignment]")).to_have_count(1)
    assert parse_qs(urlsplit(page.url).query)["assignment"] == ["qa_feedback"]
    # A deliberate course change from this scoped result must not carry A's assignment to B.
    selector.select_option(B)
    expect(selector).to_have_value(B)
    params = parse_qs(urlsplit(page.url).query, keep_blank_values=True)
    assert params == {"course_key": [B], "view": ["scores"]}, params
    expect(page.locator('[aria-label="성적 종류"]')).to_be_visible()
    expect(page.locator(f'[data-score-assignment="{B_TASK}"]')).to_be_visible()
    expect(score).to_have_count(0)
    expect(page.locator("[data-unavailable-assignment]")).to_have_count(0)
    capture("target")
    page.go_back()
    expect(selector).to_have_value(A)
    expect(score.locator("dl dd").first).to_have_text("35 / 100점")


def verify_assignment(page, portal, capture):
    page.goto(portal + "?course_key=" + A)
    state = page.get_by_role("combobox", name="표시할 과제")
    state.select_option("completed")
    issued = page.locator("article[data-assignment]")
    expect(issued).to_have_count(3)
    selected = page.locator('[data-assignment="qa_feedback"]')
    selected.get_by_role("button", name=re.compile("평가 결과 보기")).click()
    expect(page.locator('[data-score-assignment="qa_feedback"]')).to_be_visible()
    page.go_back()
    expect(state).to_have_value("completed")
    expect(issued).to_have_count(3)
    expect(selected).to_be_visible()
    expect(selected).to_be_focused()
    expect(page.locator('[data-assignment="qa_queued"]')).to_have_count(0)
    capture("assignment")
    page.get_by_role("combobox", name="현재 수업").select_option(B)
    expect(state).to_have_value("all")
    expect(page.locator(f'[data-assignment="{B_TASK}"]')).to_be_visible()
    page.go_back()
    expect(state).to_have_value("completed")
    expect(issued).to_have_count(3)


def verify_home(page, portal, capture):
    page.goto(portal)
    work = page.get_by_role("button", name=re.compile("^진행 가능"))
    work.click()
    tasks = page.locator('main ul li:has(h3):has(button[aria-label])')
    expect(tasks).to_have_count(6)
    page.get_by_role("button", name=re.compile("실습 [0-9]+개 더 보기")).click()
    expect(tasks).to_have_count(7)
    last = tasks.nth(6).get_by_role("button")
    label = last.get_attribute("aria-label")
    last.click()
    expect(page.get_by_role("heading", name="선택한 실습 과제")).to_be_visible()
    page.go_back()
    expect(work).to_have_attribute("aria-pressed", "true")
    expect(tasks).to_have_count(7)
    expect(last).to_have_attribute("aria-label", label)
    expect(last).to_be_focused()
    expect(tasks.nth(6).locator("h3")).to_be_in_viewport(ratio=1)
    expect(last).to_be_in_viewport(ratio=1)
    expect(page.get_by_role("button", name="간단히 보기")).to_be_visible()
    capture("home")


def verify_materials(page, portal, capture):
    page.goto(portal + "?course_key=" + A + "&view=materials")
    query = page.get_by_role("searchbox", name="자료 검색")
    format_box = page.get_by_role("combobox", name="파일 형식")
    query.fill(TERM)
    format_box.select_option("pdf")
    expect(page.get_by_text(f"검색 결과 {PAGE_SIZE + 1}개 중", exact=False)).to_be_visible()
    pages = page.get_by_role("navigation", name="자료 목록 페이지")
    pages.get_by_role("button", name="다음 자료").click()
    expect(pages).to_contain_text("2 / 2페이지")
    items = page.locator('section[aria-labelledby=student-materials-heading] article h3')
    expect(items).to_have_count(1)
    title = items.first.inner_text()
    assert title.startswith("01분반 " + TERM)
    # The URL and history must not expose the student's raw search text.
    assert not page.evaluate("q => (decodeURIComponent(location.href)+JSON.stringify(history.state)).includes(q)", TERM)
    page.get_by_role("navigation", name="수업 메뉴").get_by_role("link", name="내 점수").click()
    expect(page.locator("[aria-label='성적 종류']")).to_be_visible()
    page.go_back()
    expect(query).to_have_value(TERM)
    expect(format_box).to_have_value("pdf")
    expect(pages).to_contain_text("2 / 2페이지")
    expect(items).to_have_text([title])
    capture("materials")
    page.get_by_role("combobox", name="현재 수업").select_option(B)
    expect(query).to_have_value("")
    expect(format_box).to_have_value("all")
    expect(pages).to_contain_text("1 / 2페이지")
    expect(items).to_have_count(PAGE_SIZE)
    assert all(value.startswith("02분반 ") for value in items.all_inner_texts())
    capture("materials-switch")
    page.go_back()
    expect(query).to_have_value(TERM)
    expect(pages).to_contain_text("2 / 2페이지")
    expect(items).to_have_text([title])


CASES = {"target": verify_target, "assignment": verify_assignment, "home": verify_home, "materials": verify_materials}


def exercise(upstream, browser, origin, width, scheme, output, checks):
    errors = []

    def proxy(route):
        request = route.request
        if request.url.startswith(origin + "/app/") and request.method == "GET":
            route.fulfill(response=upstream.get(request.url[len(origin):], max_redirects=0))
        elif request.url.startswith(origin + "/student/api/"):
            route.continue_()
        else:
            errors.append("unexpected request " + urlsplit(request.url).path)
            route.abort()

    with browser.new_context(viewport=dict(width=width, height=850), color_scheme=scheme,
                             reduced_motion="reduce", service_workers="block") as context:
        context.route("**/*", proxy)
        page = context.new_page()
        page.set_default_timeout(7000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        portal = origin + "/app/student"
        page.goto(portal)
        page.locator("[name=student_key]").fill(STUDENT_KEY)
        page.locator("[name=password]").fill(STUDENT_PASSWORD)
        page.locator("form").get_by_role("button", name="로그인", exact=True).click()
        with page.expect_response(origin + "/student/api/privacy/dismiss") as dismissal:
            page.get_by_role("button", name="나중에 선택하고 닫기").click()
        assert dismissal.value.ok

        def capture(name):
            assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
            assert "OTHER_STUDENT" not in page.locator("main").inner_text()
            page.screenshot(path=output / f"{name}-{width}.png")

        for name in checks:
            CASES[name](page, portal, capture)
            assert not errors, errors
            print(f"PASS {name} {width} {scheme}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--next-port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=CASES, help="Run one route during development")
    args = parser.parse_args()
    if not __debug__ or not 1024 <= args.next_port <= 65535:
        parser.error("Enable Python assertions and use a loopback Next port")
    checks = [args.case] if args.case else list(CASES)
    args.output.mkdir(mode=0o700)
    with sync_playwright() as pw, TemporaryDirectory(prefix="autograde-student-return-") as root:
        upstream = pw.request.new_context(base_url=f"http://127.0.0.1:{args.next_port}", timeout=10000)
        health = upstream.get("/app/healthz", max_redirects=0)
        assert health.ok and health.json()["service"] == "autograde-instructor-web"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        origin = pilot.WEB_ORIGIN = pilot.API_ORIGIN = f"http://127.0.0.1:{port}"
        pilot.STUDENTS = 2
        fixture = pilot.PilotFixture(Path(root))
        populate(fixture)
        with pilot.serving(fixture.portal, origin, port), pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            for width, scheme in ((1280, "light"), (375, "dark")):
                exercise(upstream, browser, origin, width, scheme, args.output, checks)
            result = dict(ok=True, chrome=browser.version, synthetic=True, checks=checks, widths=[1280, 375])
        upstream.dispose()
    (args.output / "check.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
