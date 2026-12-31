"""Check the compiled instructor shells on a disposable loopback Next server.

Run with -IB, --port PORT and --output NEW_DIRECTORY. Bootstrap responses are
synthetic. No login, live API call, submission or administrative action is used.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


SCREENS = {
    "results": ("/app", "/instructor/api/v1/bootstrap", "제출·채점 현황"),
    "classroom": ("/app/classroom", "/instructor/api/v1/classroom/bootstrap", "실습 교실"),
}
EMPTY = ("admin", "unassigned", "classic-only")
QUERIES = {
    "bad-course": "?course_key=gone&assignment_id=lost&student=PRIVATE",
    "bad-assignment": "?course_key=come2201&assignment_id=bad%21&student=PRIVATE",
}


def bootstrap(case):
    if case == "denied":
        return 403, {"error": {"code": "access_denied", "message": "접근 권한이 없습니다."}}

    def item(key, label, href):
        return {"id": key, "label": label, "href": href}

    portal = [item("portal", "담당 수업", "/instructor")]
    if case in ("admin", "classic-only", *QUERIES):
        portal.append(item("admin", "교과목·분반 관리", "/instructor/admin"))
    tasks = []
    courses = []
    if case in ("classic-only", *QUERIES):
        tasks = [{"label": "수업", "items": [
            item(key, label, "/instructor?task=" + key)
            for key, (_, _, label) in SCREENS.items()
        ]}]
    if case in QUERIES:
        courses = [{
            "course_key": "come2201", "name": "소프트웨어 설계", "code": "COME2201",
            "section": "01분반", "status": "active",
            "navigation": [{"label": "수업", "items": [
                item("home", "수업 개요", "/courses/come2201/instructor"),
                item("classroom", "실습 교실", "/courses/come2201/instructor/classroom"),
                item("results", "제출·채점 현황", "/app?course_key=come2201"),
            ]}],
        }]
    return 200, {
        "contract_version": "1", "request_id": "synthetic-check", "server_time": "2026-10-10T04:50:00Z",
        "principal": {"id": "synthetic-instructor", "display_name": "예시 교수자", "mode": "personal"},
        "csrf": "synthetic", "capabilities": ["results.read", "classroom.read"],
        "courses": courses, "task_navigation": tasks,
        "portal_navigation": [{"label": "포털", "items": portal},
                              {"label": "계정", "items": [item("account", "내 계정", "/instructor/account")]}],
    }


def check(page, screen, case):
    path, _, heading = SCREENS[screen]
    panel = page.get_by_test_id("course-start" if case in EMPTY else "api-error")
    expect(panel).to_be_visible()
    expect(panel).to_have_attribute("role", "status" if case in EMPTY else "alert")
    expect(page.locator("main h1")).to_have_text(heading)
    expect(panel.locator("h2")).to_be_visible()
    assert not page.locator(
        '[data-stream], [data-result-list], [data-testid=refresh-results], [data-testid=last-success], '
        '[role=dialog], a[href*="PRIVATE"], a[href*="assignment_id="], a[href*="course_key=gone"]'
    ).count()
    text = page.locator("main").inner_text()
    assert all(stale not in text for stale in ("PRIVATE", "다시 연결", "실시간 연결 확인 중", "자동 확인"))

    picker = "/instructor?task=" + screen
    expected = {
        "admin": ["/instructor/admin#course-registration", "/instructor/admin"],
        "unassigned": ["/instructor"],
        "classic-only": [picker],
        "bad-course": [picker],
        "bad-assignment": [path + "?course_key=come2201", picker],
        "denied": ["/instructor"],
    }[case]
    assert panel.locator("a").evaluate_all("links => links.map(a => a.getAttribute('href'))") == expected
    select = page.locator("#course-select")
    if case in ("unassigned", "denied"):
        assert not page.locator('a[href^="/instructor/admin"]').count()
    if case == "denied":
        assert not page.locator('#course-select, [data-task], a[href*="/api/v1/entry"]').count()
    elif case in EMPTY:
        assert not page.locator("form.course-switch, #course-select, [data-testid=course-switch]").count()
        status = page.get_by_test_id("empty-switch")
        rail = page.get_by_test_id("empty-course-menu")
        if page.viewport_size["width"] <= 640:
            expect(status).to_be_hidden()
        else:
            expect(status).to_be_visible()
        if case == "classic-only":
            expect(rail).to_have_count(0)
            expect(page.locator("[data-task=results]")).to_have_attribute("href", picker)
        else:
            expect(rail).to_contain_text("분반을 등록" if case == "admin" else "담당 분반이 배정")
            assert not rail.locator("a, button, [tabindex]").count()
            if page.viewport_size["width"] <= 1100:
                expect(rail).to_be_hidden()
                assert not page.locator("main").evaluate(
                    "m => m.getBoundingClientRect().top > document.querySelector('header').getBoundingClientRect().bottom + 1"
                )
            else:
                expect(rail).to_be_visible()
    else:
        expect(select).to_be_enabled()
        expect(select).to_have_value("come2201" if case == "bad-assignment" else "")
        expect(page.get_by_test_id("recover-course")).to_have_attribute("href", picker)
        for key in SCREENS:
            expect(page.locator(f"[data-task={key}]")).to_have_count(1)

    page.evaluate("document.fonts.ready.then(() => true)")
    geometry = panel.evaluate("""panel => {
      const rect = e => {
        const {left, width, right, height} = e.getBoundingClientRect();
        return [left, width, right, height].map(Math.round);
      };
      return {overflow: document.documentElement.scrollWidth - innerWidth,
        main: rect(document.querySelector('main')).slice(0, 2),
        panel: rect(panel).slice(0, 2), actions: Array.from(panel.querySelectorAll('a'), rect)};
    }""")
    assert geometry["overflow"] <= 0, geometry
    for left, width, right, height in geometry["actions"]:
        assert left >= 0 and right <= page.viewport_size["width"] and min(width, height) >= 44, geometry
    first = panel.locator("a").first
    first.focus()
    expect(first).to_be_focused()
    return geometry


def run(browser, origin):
    rows, images = [], {}
    for screen, (path, endpoint, _) in SCREENS.items():
        for case in (*EMPTY, *QUERIES, "denied"):
            if case == "classic-only" and screen == "classroom":
                continue  # Only the results bootstrap filters classic courses out.
            context = browser.new_context(service_workers="block")
            calls, blocked, errors = [], [], []
            status, body = bootstrap(case)

            def intercept(route):
                request = route.request
                url = urlsplit(request.url)
                if request.method == "GET" and request.url.startswith(origin + "/"):
                    if url.path == endpoint and not url.query:
                        calls.append(endpoint)
                        return route.fulfill(status=status, json=body, headers={"Cache-Control": "no-store"})
                    if url.path in (path, "/favicon.ico", "/app/favicon.ico") or url.path.startswith(
                        ("/app/_next/static/", "/_next/static/")
                    ):
                        return route.continue_()
                blocked.append((request.method, url.path))
                route.abort()

            context.route("**/*", intercept)
            page = context.new_page()
            page.set_default_timeout(8000)
            page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
            try:
                for width in (320, 1366):
                    for theme in ("light", "dark"):
                        page.set_viewport_size({"width": width, "height": 900})
                        page.emulate_media(color_scheme=theme)
                        start = len(calls)
                        page.goto(origin + path + QUERIES.get(case, ""), wait_until="domcontentloaded")
                        geometry = check(page, screen, case)
                        assert calls[start:] == [endpoint], calls
                        assert not blocked and not errors, (blocked, errors)
                        rows.append(dict(screen=screen, case=case, width=width, theme=theme, **geometry))
                        if (screen, case, width, theme) in (
                            ("results", "admin", 1366, "light"),
                            ("classroom", "bad-assignment", 320, "dark"),
                        ):
                            name = f"{screen}-{case}-{width}-{theme}.png"
                            images[name] = page.screenshot(full_page=True, animations="disabled")
            except Exception as exc:
                raise AssertionError((screen, case, width, theme, blocked, errors)) from exc
            finally:
                context.close()
    for width in (320, 1366):
        layouts = {(tuple(r["main"]), tuple(r["panel"])) for r in rows if r["width"] == width}
        assert len(layouts) == 1, (width, layouts)
    return rows, images


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__ or not 1 <= args.port <= 65535 or args.output.exists():
        parser.error("Use a valid loopback port, a new directory and Python without -O.")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            rows, images = run(browser, f"http://127.0.0.1:{args.port}")
            version = browser.version
        finally:
            browser.close()
    report = dict(passed=True, mocked_bootstrap=True, production_approved=False,
                  browser=version, screen_checks=len(rows), checks=rows,
                  images={name: sha256(data).hexdigest() for name, data in images.items()})
    args.output.mkdir(mode=0o700)
    for name, data in images.items():
        (args.output / name).write_bytes(data)
    (args.output / "summary.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"passed": True, "screen_checks": len(rows), "mocked_bootstrap": True}))


if __name__ == "__main__":
    main()
