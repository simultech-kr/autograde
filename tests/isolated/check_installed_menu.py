"""Exercise an installed disposable class after its third submission, over HTTPS.

Called by check_setup_first_class inside the live reverse proxy. Reuse only the
two synthetic sessions in separate ephemeral profiles. No saved browser state,
screenshots, raw HTTP traces or real student details go in the receipt.
"""
from hashlib import sha256
import json
import re
from urllib.parse import urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright


WIDTHS = (1366, 1101, 1100, 768, 375, 320)
COURSE_WIDTHS = (320, 640, 641, 660, 680, 701, 768, 830, 1101, 1366)
COURSE_NAMES = ("소프트웨어설계", "분산 시스템 소프트웨어 설계와 데이터베이스 응용 프로젝트 심화 실습")
SHORT_SIZES = ((1366, 768), (1101, 640), (1280, 720))


def _resize(page, width):
    page.set_viewport_size({"width": width, "height": 940})
    page.emulate_media(color_scheme="dark" if width in (1101, 320) else "light",
                       forced_colors="active" if width == 1100 else "none")
    page.evaluate("window.scrollTo(0,0)")
    page.evaluate("document.fonts.ready.then(()=>true)")


def _layout(page, width, selector):
    # Measure the text origins as well as button edges. A change of the
    # active link must not shift the next link by a border or wrapped badge.
    state = page.evaluate("""selector => {
        const box = el => {
            const {x,y,width,height} = el.getBoundingClientRect();
            return [x,y,width,height].map(Math.round);
        };
        const links = Array.from(document.querySelectorAll(selector));
        return {
            overflow: document.documentElement.scrollWidth-innerWidth,
            rows: links.map(a=>[a.dataset.task || (a.tagName === 'SELECT' ? 'switch' : a.textContent.trim()), ...box(a)]),
            grid: links.filter(a=>a.dataset.task).map(a=>{
                const cs = getComputedStyle(a);
                return [cs.display, cs.gridTemplateColumns, ...box(a.querySelector('span')).slice(0,2)];
            })
        };
    }""", selector)
    assert state["overflow"] <= 1 and state["rows"], (width, selector)
    for _, x, _, w, h in state["rows"]:
        assert x >= 0 and x + w <= width + 1 and h >= 44, (width, selector, x, w, h)
    return state


def _teacher(page, course, key, reference):
    details = page.locator(".ag-task-menu")
    summary = details.locator("summary")
    expect(details.locator("a[aria-current=page]")).to_have_attribute("data-task", key)
    expect(page.locator(".course-switch select")).to_have_value(course)
    for width in WIDTHS:
        _resize(page, width)
        compact = width <= 1100
        expect(summary).to_be_visible(visible=compact)
        home = details.locator("a[data-task=home]")
        if compact:
            expect(home).to_be_hidden()
            summary.focus()
            page.keyboard.press("Enter")
        expect(home).to_be_visible()
        top = _layout(page, width, "header .ag-primary a, header .course-switch select, "
                      "header .course-switch button, header .ag-utility summary")
        side = _layout(page, width, ".ag-task-menu nav a[data-task]")
        tasks = [r[0] for r in side["rows"]]
        assert len(tasks) == len(set(tasks)) >= 10 and {"assignments", "semester-results", "results"} <= set(tasks)
        # R10.49.51 used flex on both pages. The reserved badge column must
        # already be present even when this instructor has one active class.
        for row, (display, tracks, _, _) in zip(side["rows"], side["grid"], strict=True):
            assert display == "grid" and tracks.startswith("18px ") and tracks.endswith(" 28px"), (key, width)
            assert row[-1] == 44, (key, width, row[0], row[-1])
        current = (top["rows"], side["rows"], side["grid"])
        previous = reference.setdefault(width, current)
        for zone, rows, old in zip(("top", "tasks", "labels"), current, previous, strict=True):
            if rows != old:
                diff = next((i for i, pair in enumerate(zip(rows, old)) if pair[0] != pair[1]), None)
                raise AssertionError(("menu moved", key, width, zone, diff, len(rows), len(old)))
        if compact:
            home.focus()
            page.keyboard.press("Escape")
            expect(home).to_be_hidden()
            expect(summary).to_be_focused()
    _resize(page, WIDTHS[0])
    expect(details.locator("a[data-task=home]")).to_be_visible()


def _student(page, origin, course, assignment):
    # Dismiss only the session reminder. Do not record a consent decision.
    close = page.get_by_role("button", name="나중에 선택하고 닫기")
    page.add_locator_handler(close, lambda: close.click())
    assert page.goto(origin + "/app/student?" + urlencode({"course_key": course})).ok
    tabs = page.locator('main nav[aria-label="수업 메뉴"]')
    labels = ["실습 과제", "학습 자료", "내 점수"]
    expect(tabs.locator("a")).to_have_text(labels)
    reference = {}
    for index, label in enumerate(labels):
        tabs.locator("a").nth(index).click()
        expect(tabs.locator("a[aria-current=page]")).to_have_text(label)
        expect(page.locator('nav[aria-label="학생 메뉴"] a')).to_have_count(4)
        if label == "내 점수":
            scores = page.locator(f'article[data-score-assignment="{assignment}"] dl').first
            expect(scores.locator("dd").nth(0)).to_have_text("60 / 100점")
            expect(scores.locator("dd").nth(1)).to_have_text("100 / 100점")
        for width in WIDTHS:
            _resize(page, width)
            coords = [_layout(page, width, f'nav[aria-label="{name}"] a')["rows"]
                      for name in ("학생 메뉴", "수업 메뉴")]
            assert coords == reference.setdefault(width, coords), ("student tabs moved", label, width)
        _resize(page, WIDTHS[0])


def _visible_selection(page, task):
    current = page.locator('.ag-task-menu nav a[aria-current=page]')
    expect(current).to_have_attribute("data-task", task)
    page.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))")
    state = current.evaluate("""a => {
      const nav=a.closest('nav'), row=a.getBoundingClientRect(), bounds=nav.getBoundingClientRect();
      return {visible:row.top>=Math.max(bounds.top,0)-1 && row.bottom<=Math.min(bounds.bottom,innerHeight)+1,
              tall:row.height>=44, scroll:nav.scrollTop, doc:window.scrollY,
              overflow:document.documentElement.scrollWidth-innerWidth};
    }""")
    assert state["visible"] and state["tall"] and state["doc"] == 0 and state["overflow"] <= 1, (task, state)
    return state["scroll"]


def _short_screens(page, origin, course):
    base = origin + f"/courses/{course}/instructor"
    rail = page.locator(".ag-task-menu nav")
    keys = rail.locator("a[data-task]").evaluate_all("links=>links.map(a=>a.dataset.task)")
    assert "settings" in keys
    offsets = []
    for width, height in SHORT_SIZES:
        page.set_viewport_size({"width": width, "height": height})
        assert page.goto(base).ok
        rail.locator('[data-task="settings"]').click()
        expect(page).to_have_url(base + "/settings")
        assert rail.locator("a[data-task]").evaluate_all("links=>links.map(a=>a.dataset.task)") == keys
        offsets.append(_visible_selection(page, "settings"))
        page.set_viewport_size({"width": 1100, "height": height})
        expect(rail).to_be_hidden()
        page.set_viewport_size({"width": width, "height": height})
        expect(rail).to_be_visible()
        _visible_selection(page, "settings")
    # Activate the separate React implementation. Only the active item may
    # trigger automatic movement, not an ordinary render after manual scrolling.
    page.set_viewport_size({"width": 1366, "height": 340})
    assert page.goto(origin + "/app?" + urlencode({"course_key": course})).ok
    offsets.append(_visible_selection(page, "results"))
    page.set_viewport_size({"width": 1366, "height": 320})
    offsets.append(_visible_selection(page, "results"))
    assert max(offsets[:len(SHORT_SIZES)]) > 0 and offsets[-1] > 0
    rail.evaluate("el=>el.scrollTop=0")
    page.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))")
    assert rail.evaluate("el=>el.scrollTop") == 0
    return dict(settings_sizes=[list(size) for size in SHORT_SIZES], settings_checks=2*len(SHORT_SIZES),
                results_heights=[340, 320], current_visible=True, page_scroll_px=0, manual_scroll_retained=True)


def _long_names(page, origin, course):
    # Use the real cookie, grades and membership. Only override this course's
    # display name in the browser response, never mutate the archived class.
    endpoint = origin + "/student/api/bootstrap"
    title = None

    def rename(route):
        assert route.request.method == "GET" and route.request.url == endpoint
        response = route.fetch(max_redirects=0)
        assert response.status == 200
        data = response.json()
        assert data["result"]["authenticated"]
        target, = (c for c in data["result"]["courses"] if c["course_key"] == course)
        target["name"] = title
        route.fulfill(response=response, json=data)

    page.route(endpoint, rename)
    try:
        for title in COURSE_NAMES:
            assert page.goto(origin + "/app/student?" + urlencode({"course_key": course})).ok
            tabs = page.locator('main nav[aria-label="수업 메뉴"]')
            expect(tabs).to_be_visible()
            reference = {}
            for i, label in enumerate(("실습 과제", "학습 자료", "내 점수")):
                tabs.locator("a").nth(i).click()
                expect(tabs.locator("a[aria-current=page]")).to_have_text(label)
                expect(page.locator("main h1").first).to_have_text(title)
                for width in COURSE_WIDTHS:
                    _resize(page, width)
                    location = [_layout(page, width, f'nav[aria-label="{name}"] a')["rows"]
                                for name in ("학생 메뉴", "수업 메뉴")]
                    assert list(map(len, location)) == [4, 3]
                    assert location == reference.setdefault(width, location), (width, label)
    finally:
        page.unroute_all(behavior="wait")
    return dict(widths=list(COURSE_WIDTHS), display_names=len(COURSE_NAMES),
                simulated_labels=True, layouts=len(COURSE_NAMES)*3*len(COURSE_WIDTHS), shifted=0)


def check_installed_menu(root, web, teacher, student, course, assignment, *, check_access=False, check_fit=False):
    """Only use the temporary HTTPS host created by the installation trial."""
    if not __debug__:
        raise RuntimeError("Assertions required")
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{3,4}", origin) and 1024 <= urlsplit(origin).port <= 65535
    assert teacher.server is web and student.server is web and teacher.cookie != student.cookie
    assert re.fullmatch(r"[A-Za-z0-9_-]+", course) and re.fullmatch(r"[A-Za-z0-9_-]+", assignment)
    assert (root / "source/web/.next/BUILD_ID").is_file()
    problems, reference = [], {}
    extra = {}
    assert not check_fit or check_access

    def route(request_route):
        req = request_route.request
        if req.url.startswith(origin + "/") and (req.method == "GET" or (
                req.method == "POST" and req.url == origin + "/student/api/privacy/dismiss")):
            request_route.continue_()
        else:
            problems.append("unexpected request")
            request_route.abort()

    with sync_playwright() as playwright, playwright.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        for session in (teacher, student):
            with browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR",
                                     viewport={"width": WIDTHS[0], "height": 940}) as context:
                context.set_default_timeout(12000)
                context.route("**/*", route)
                context.on("weberror", lambda _: problems.append("page error"))
                context.on("response", lambda response: problems.append("server error") if response.status >= 500 else None)
                name, value = session.cookie.split("=", 1)
                context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
                page = context.new_page()
                if session is student:
                    _student(page, origin, course, assignment)
                    if check_fit:
                        extra["student_fit"] = _long_names(page, origin, course)
                    continue
                base = origin + f"/courses/{course}/instructor"
                assert page.goto(base).ok
                _teacher(page, course, "home", reference)
                page.locator(".ag-task-menu a[data-task=assignments]").click()
                expect(page).to_have_url(base + "/assignments")
                _teacher(page, course, "assignments", reference)
                page.locator(".ag-task-menu a[data-task=results]").click()
                expect(page).to_have_url(re.compile(re.escape(origin + "/app?") + ".*"))
                row = page.get_by_test_id("result-row").filter(has_text=assignment)
                expect(row.get_by_test_id("current-score").locator("strong")).to_have_text("60")
                expect(row.get_by_test_id("previous-best").locator("strong")).to_have_text("100")
                _teacher(page, course, "results", reference)
                page.locator(".ag-task-menu a[data-task=home]").click()
                expect(page).to_have_url(base)
                if check_fit:
                    extra["faculty_fit"] = _short_screens(page, origin, course)
                if check_access:
                    from check_portal_menu_loading import authorization_transitions
                    rows = authorization_transitions(page, origin, course, widths=WIDTHS)
                    assert len(rows) == 4 * len(WIDTHS)
                    extra["access"] = dict(
                        screens=["results", "classroom"], widths=list(WIDTHS), transitions=len(rows),
                        delayed_live_success=True, simulated_denial=403, restricted_links_hidden=True,
                        max_heading_movement_px=max(abs(a-b) for r in rows
                                                    for a, b in zip(r["before"]["heading"], r["after"]["heading"])),
                        max_main_movement_px=max(abs(a-b) for r in rows
                                                 for a, b in zip(r["before"]["main"], r["after"]["main"])),
                        geometry_sha256=sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest())
        assert not problems, problems[:3]
        return dict(chrome=browser.version, synthetic=True, widths=list(WIDTHS), screens=6,
                    layouts=6 * len(WIDTHS), task_count=len(reference[WIDTHS[0]][1]),
                    teacher_layout_sha256=sha256(json.dumps(reference, sort_keys=True).encode()).hexdigest(),
                    fixed_grid=True, menu_keyboard=True, student_tabs=True, scores=[60, 100], **extra)
