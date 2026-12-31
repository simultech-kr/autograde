"""Compare actual role fixture screens at breadcrumb and short-screen boundaries.

Run with check_student_portal_fixture.py --scenario roles and built Next.
--baseline records observations for an older build without certifying that build.
"""
from argparse import ArgumentParser
import json
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

WIDTHS = (320, 375, 640, 641, 660, 680, 700, 701, 768, 830, 900, 1100, 1101, 1366, 1920)
LABELS = ("실습 과제", "학습 자료", "내 점수")
NAMES = ("소프트웨어설계", "분산 시스템 소프트웨어 설계와 데이터베이스 응용 프로젝트 심화 실습")
COURSE = "/courses/come2201/instructor"


def settle(page):
    page.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))")


def scope(page, origin, errors):
    page.on("pageerror", lambda e: errors.append(type(e).__name__))
    page.set_default_timeout(8000)
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin+"/") else route.abort())


def student(page, origin, title, out, baseline):
    def rename(route):
        response = route.fetch()
        if "json" not in response.headers.get("content-type", ""):
            return route.fulfill(response=response)

        def update(value):
            if isinstance(value, dict):
                if "name" in value and value.get("course_key") == "come2201":
                    value["name"] = title
                for item in value.values():
                    update(item)
            elif isinstance(value, list):
                for item in value:
                    update(item)
        data = response.json()
        update(data)
        route.fulfill(response=response, json=data)

    page.route(origin + "/student/api/**", rename)
    page.goto(origin + "/app/student")
    form = page.locator("form:has(input[name=student_key])")
    form.locator("input[name=student_key]").fill("20260001")
    form.locator("input[name=password]").fill("synthetic portal password 1")
    form.locator("button").first.click()
    page.get_by_role("button", name="나중에 선택하고 닫기").click()
    page.get_by_role("button", name="수업 열기").first.click()
    tabs = page.locator('main nav[aria-label="수업 메뉴"]')
    expect(tabs).to_be_visible()
    result = {}
    for i, label in enumerate(LABELS):
        tabs.locator("a").nth(i).click()
        expect(tabs.locator('a[aria-current=page]')).to_have_text(label)
        expect(page.locator("main h1").first).to_have_text(title)
        expect(tabs.locator("a")).to_have_text(list(LABELS))
        expect(page.locator('nav[aria-label="학생 메뉴"] a')).to_have_count(4)
        expect(page.locator("main [data-parent-link]")).to_have_attribute(
            "href", "/app/student?course_key=come2201" if i else "/app/student")
        for w in WIDTHS:
            page.set_viewport_size(dict(width=w, height=900))
            page.emulate_media(color_scheme="dark" if w in (320, 641, 830, 1101) else "light",
                               forced_colors="active" if w == 900 else "none")
            page.evaluate("scrollTo(0,0)")
            settle(page)
            state = page.evaluate("""() => {
                const rect = el => {const {x,y,width,height}=el.getBoundingClientRect();
                    return [x,y,width,height].map(v=>Math.round(v*100)/100)};
                return {menus:[...document.querySelectorAll('nav[aria-label="학생 메뉴"] a,main nav[aria-label="수업 메뉴"] a')].map(rect),
                        overflow:document.documentElement.scrollWidth-innerWidth,
                        heading:rect(document.querySelector("main h1"))[1]};
            }""")
            assert len(state["menus"]) == 7 and all(box[3] >= 44 for box in state["menus"]), (w, label)
            assert state["overflow"] <= 1, (w, label, state)
            previous = result.setdefault(w, [])
            if not baseline and previous:
                assert previous[0] == state, (title, label, w, previous[0], state)
            previous.append(state)
            if w == 680 and title == NAMES[0] and i <= 1:
                page.screenshot(path=out/("practice.png" if not i else "materials.png"))
            if w == 830 and title == NAMES[1] and i == 2:
                page.screenshot(path=out/"long-course.png")
    page.locator("main [data-parent-link]").click()
    expect(tabs.locator('a[aria-current=page]')).to_have_text(LABELS[0])
    return {w: [s["menus"][4][1] for s in states] for w, states in result.items()}


def faculty(page, origin, out, baseline):
    states = []
    for width, height in ((1366, 768), (1101, 640), (1280, 720), (1440, 840), (1440, 841), (1366, 960)):
        page.set_viewport_size(dict(width=width, height=height))
        page.goto(origin + COURSE)
        rail = page.locator(".ag-task-menu nav.portal-navigation")
        expect(rail).to_be_visible()
        items = rail.locator("a[data-task]")
        keys = items.evaluate_all("els=>els.map(e=>e.dataset.task)")
        assert keys[-1] == "settings"
        rail.locator('[data-task="settings"]').click()
        expect(page).to_have_url(origin + COURSE + "/settings")
        expect(rail.locator('[aria-current="page"]')).to_have_attribute("data-task", "settings")
        settle(page)
        assert items.evaluate_all("els=>els.map(e=>e.dataset.task)") == keys
        if width == 1366 and height == 768:
            page.screenshot(path=out/"faculty.png")
        states.append(position(rail, "settings", width, height, baseline))
        if not baseline:
            page.set_viewport_size(dict(width=1100, height=height))
            expect(rail).to_be_hidden()
            page.set_viewport_size(dict(width=width, height=height))
            expect(rail).to_be_visible()
            settle(page)
            states.append(position(rail, "resize", width, height, baseline))
    # A short desktop window also clips the Next results item in the unmodified layout.
    page.set_viewport_size(dict(width=1366, height=340))
    page.goto(origin + "/app?course_key=come2201")
    expect(rail.locator('[aria-current="page"]')).to_have_attribute("data-task", "results")
    settle(page)
    states.append(position(rail, "results", 1366, 340, baseline))
    if not baseline:
        page.set_viewport_size(dict(width=1366, height=960))
        settle(page)
        page.set_viewport_size(dict(width=1366, height=320))
        settle(page)
        states.append(position(rail, "results-resize", 1366, 320, baseline))
        # Scrolling away voluntarily must not be cancelled by a new render.
        rail.evaluate("el=>el.scrollTop=0")
        settle(page)
        assert rail.evaluate("el=>el.scrollTop") == 0
    return states


def position(rail, name, width, height, baseline):
    state = rail.evaluate("""el=>{
        const rect=el.getBoundingClientRect();
        const box=el.querySelector('a[aria-current="page"]').getBoundingClientRect();
        return {top:box.top,bottom:box.bottom,railScroll:el.scrollTop,pageScroll:scrollY,
                visible:box.top>=Math.max(0,rect.top)-1&&box.bottom<=Math.min(innerHeight,rect.bottom)+1,
                overflow:document.documentElement.scrollWidth-innerWidth}
    }""")
    if not baseline:
        assert state["visible"] and state["pageScroll"] == 0 and state["overflow"] <= 1, (name, width, height, state)
        if name == "settings" and (width, height) == (1366, 768):
            assert state["railScroll"] == 0, state
    return dict(screen=name, width=width, height=height, **state)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    assert 1024 <= args.port <= 65535
    root = args.output
    root.mkdir(mode=0o700)
    origin = "http://127.0.0.1:" + str(args.port)
    errors = []
    with sync_playwright() as kit:
        browser = kit.chromium.launch(channel="chrome", chromium_sandbox=True)
        report = {"chrome": browser.version, "synthetic": True, "baseline": args.baseline,
                  "courseLabels": NAMES, "tabOrder": LABELS, "widths": WIDTHS, "student": []}
        for title in NAMES:
            page = browser.new_page()
            scope(page, origin, errors)
            report["student"].append(student(page, origin, title, root, args.baseline))
            page.unroute_all(behavior="wait")
            page.close()
        page = browser.new_page(http_credentials={"origin":origin, "username":"reviewer",
                                                  "password":"synthetic-next-pilot-password"})
        scope(page, origin, errors)
        report["faculty"] = faculty(page, origin, root, args.baseline)
        browser.close()
    assert not errors, errors
    report["shiftedStudentLayouts"] = sum(len(set(a)) > 1 for group in report["student"] for a in group.values())
    report["clippedFacultySelections"] = sum(not row["visible"] for row in report["faculty"])
    (root/"report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("student", report["shiftedStudentLayouts"], "faculty", report["clippedFacultySelections"])


if __name__ == "__main__":
    main()
