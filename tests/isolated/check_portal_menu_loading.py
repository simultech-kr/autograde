"""Measure the actual instructor shell before/after authorization on the loopback roles fixture."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright


WIDTHS = (1366, 1920, 1101, 1100, 768, 640, 375, 320)


def geometry(page):
    return page.evaluate("""() => {
      const box = selector => {
        const {x, y, width, height} = document.querySelector(selector).getBoundingClientRect();
        return [x,y,width,height].map(Math.round);
      };
      return {header:box('header.ag-faculty'), main:box('main').slice(0,3),
        heading:box('main h1').slice(0,2), picker:box('.course-switch'),
        utility:box('.ag-utility summary'), overflow:document.documentElement.scrollWidth - innerWidth};
    }""")


def restricted(page):
    assert not page.locator('[data-task], #course-select, [data-result-list]').count()
    assert page.locator('header .ag-primary a').all_text_contents() == ["담당 수업"]
    assert not page.locator('header [aria-label=계정]').count()


def authorization_transitions(page, url, course, *, widths=WIDTHS, out=None):
    """Use a disposable page. Let the actual login answer through or simulate only a 403."""
    rows = []
    query = urlencode({"course_key": course})
    pending = []
    page.route(url + "/instructor/api/v1/classroom/bootstrap", lambda r: pending.append(r))
    page.route(url + "/instructor/api/v1/bootstrap", lambda r: pending.append(r))
    for screen, path in (("results", "/app"), ("classroom", "/app/classroom")):
        for width in widths:
            page.set_viewport_size({"width": width, "height": 900})
            page.emulate_media(color_scheme="dark" if width in (768, 375) else "light",
                               forced_colors="active" if width == 1100 else "none")
            for allowed in (True, False):
                with page.expect_request(lambda r: urlsplit(r.url).path.endswith("/bootstrap")):
                    page.goto(url + path + "?" + query, wait_until="domcontentloaded")
                expect(page.locator("main h1")).to_be_visible()
                restricted(page)
                before = geometry(page)
                capture = out is not None and screen == "results" and width in (1366, 375) and allowed
                if capture:
                    page.screenshot(path=out / f"checking-{width}.png")
                request, = pending
                pending.clear()
                if allowed:
                    request.continue_()
                    expect(page.locator("#course-select")).to_be_visible()
                    expect(page.locator("#course-select")).to_have_value(course)
                    expect(page.locator("[data-task=results]")).to_have_count(1)
                    if width <= 1100:
                        expect(page.locator(".ag-task-menu")).not_to_have_attribute("open", "")
                    if screen == "results":
                        expect(page.locator('[data-testid="last-success"]')).to_be_visible()
                else:
                    request.fulfill(status=403, json={"error": {"code": "forbidden"}})
                    expect(page.locator('main [role="alert"]').first).to_be_visible()
                    restricted(page)
                after = geometry(page)
                if capture:
                    page.screenshot(path=out / f"ready-{width}.png")
                row = dict(screen=screen, width=width, allowed=allowed, before=before, after=after)
                rows.append(row)
                assert max(before["overflow"], after["overflow"]) <= 0, row
                for k in ("main", "heading", "header", "picker", "utility"):
                    assert all(abs(x-y) <= 1 for x, y in zip(before[k], after[k], strict=True)), (k, row)
    return rows


def run(port, out):
    assert 1024 <= port <= 65535
    url = f"http://127.0.0.1:{port}"
    out.mkdir()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(http_credentials={
            "origin": url, "username": "reviewer", "password": "synthetic-next-pilot-password"
        }, service_workers="block")
        context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url+"/") else r.abort())
        page = context.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        rows = authorization_transitions(page, url, "come2201", out=out)
        browser.close()
    assert not errors, errors
    (out / "geometry.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(f"{len(rows)} authorization transitions verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args()
    run(args.port, args.output)
