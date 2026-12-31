"""Exercise the generated file:// review with networking disabled; no application server."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("""[...document.querySelectorAll('dialog[open],button,select,input,td')].every(
          el => el.scrollWidth <= el.clientWidth + 1)""")


def download(page, expected):
    with page.expect_download() as event:
        page.click("#download")
    actual = read_csv(event.value.path())
    assert actual == expected
    event.value.delete()


def save_attachment(page, root, filename):
    link = page.locator(f'a[download="{filename}"], a[download][href="{filename}"]')
    with page.expect_download() as saved:
        link.click()
    assert saved.value.suggested_filename == filename
    content = saved.value.path().read_bytes()
    assert content == (root / filename).read_bytes()
    assert page.url == (root / "START.html").as_uri()
    saved.value.delete()
    return content


def examine(browser, root, out, width, scheme):
    context = browser.new_context(offline=True, service_workers="block", color_scheme=scheme,
                                  viewport={"width": width, "height": 930}, accept_downloads=True)
    page = context.new_page()
    page.set_default_timeout(4500)
    problems = []
    context.on("request", lambda req: problems.append(req.url) if urlsplit(req.url).scheme
               not in ("file", "data", "blob", "about") else None)
    page.on("pageerror", lambda err: problems.append(str(err)))
    page.on("console", lambda msg: problems.append(msg.text) if msg.type == "error" else None)
    page.goto((root / "START.html").as_uri())
    report = json.loads((root / "review.json").read_bytes())
    all_rows = read_csv(root / "components.csv")
    follow_up = read_csv(root / "follow-up.csv")
    assert len(follow_up) == 6
    assert sum(int(r[4]) for r in follow_up[1:]) == 11
    assert len(all_rows) == len(report["components"]) + 1 == 629
    assert page.locator("#rows tr").count() == 15
    assert page.locator("#prev").is_disabled()
    layout(page)
    page.screenshot(path=out / f"review-{width}.png")
    page.click("#next")
    assert "16–30" in page.inner_text("#status")
    download(page, all_rows)
    page.click("#prev")
    first = page.locator(".name").first
    first.press("Enter")
    assert page.locator("dialog[open]").is_visible()
    assert page.inner_text("#component") == report["components"][0]["name"]
    layout(page)
    with context.expect_page() as popup:
        page.locator("#notices a").first.click()
    original = popup.value
    original.wait_for_load_state()
    assert original.url == (root / report["components"][0]["notices"][0]).as_uri()
    assert len(original.inner_text("body")) > 40
    original.close()
    page.keyboard.press("Escape")
    assert not page.locator("#detail").is_visible() and first.evaluate("e => document.activeElement === e")
    page.locator('[data-filter="notice"]').click()
    assert page.locator("#groups button").count() == 5
    assert page.locator("#rows tr").count() == 11
    if "faculty" in report:
        save_attachment(page, root, "follow-up.csv")
    group = page.locator("#groups button").filter(has_text="client-only")
    group.click()
    assert page.locator("#rows tr").count() == 4
    assert page.locator(".name").all_text_contents() == ["client-only"] * 4
    layout(page)
    download(page, [all_rows[0], *[row for row in all_rows[1:] if row[2] == "client-only"]])
    page.evaluate("scrollTo(0, 0)")
    page.screenshot(path=out / f"missing-{width}.png")
    page.locator(".name").first.click()
    assert page.locator("#notices a").count() == 0
    page.click("#close")
    group.click()
    assert page.locator("#rows tr").count() == 11
    for key in report["labels"]:
        page.select_option("#target", key)
        subset = [r for r in report["components"] if key in r["targets"]]
        for flag in ("all", "version", "review", "notice"):
            tile = page.locator(f'[data-filter="{flag}"]')
            tile.click()
            assert tile.get_attribute("aria-pressed") == "true"
            expected = [r for r in subset if flag == "all" or flag in r["flags"]]
            assert int(tile.locator("b").inner_text()) == len(expected)
            assert page.locator("#rows tr").count() == min(15, len(expected))
        layout(page)
    page.fill("#query", "unknown<script>")
    assert page.locator("#empty").is_visible() and page.locator("#download").is_disabled()
    page.click("#again")
    assert page.input_value("#target") == page.input_value("#query") == ""
    page.fill("#query", "PyODiDe")
    assert page.locator("#rows tr").count() and "Pyodide" in page.locator(".name").all_text_contents()
    page.click("#clear")
    for summary in ("#lab summary", "#proof summary"):
        page.click(summary)
        layout(page)
    if "faculty" in report:
        workbook = report["release"] == "R10.49.43"
        faculty_files = 9 if workbook else 6
        assert f"교수자 시연 자료 {faculty_files}개" in page.inner_text("#proof")
        save_attachment(page, root, "components.csv")
        save_attachment(page, root, "README.md")
        bom = json.loads(save_attachment(page, root, "software.cdx.json"))
        assert bom["compositions"] == [{"aggregate": "incomplete"}]
        desktop, = [row for row in bom["components"] if row["bom-ref"] == "mac-app"]
        assert sum(p["bom-ref"].startswith("faculty/") for p in desktop["components"]) == faculty_files
        if workbook:
            assert "교수자용 ZIP은 학생에게 배포하지 마세요." in page.inner_text("#proof")
            hashes = {p["hashes"][0]["content"] for p in desktop["components"] if p["bom-ref"].startswith("workbook/")}
            assert len(hashes) == 2 and hashes == set(report["workbook"]["files"].values())
        if "sections" in report:
            assert "이전 기관판 " + report["sections"]["performance_release"] in page.inner_text("#proof")
            assert sum(p["bom-ref"].startswith("room/") for p in desktop["components"]) == 7
            if workbook or report["release"] == "R10.49.41":
                assert "공통 수업 파일 367개" in page.inner_text("#proof")
                assert len(desktop["components"]) == (19 if workbook else 14)
                tour, = [p for p in desktop["components"] if p["bom-ref"].startswith("walkthrough/")]
                assert tour["hashes"][0]["content"] == report["practice"]["sha256"]
                assert report["practice"]["sha256"] in page.inner_text("#proof")
            else:
                assert len(desktop["components"]) == 13
        else:
            assert len(desktop["components"]) == 6
    assert all((root / href).is_file() for href in page.locator('a[href]:not([href^="data:"])').evaluate_all(
        "links=>links.map(a=>a.getAttribute('href'))"))
    assert not problems, problems
    context.close()
    return {"width": width, "scheme": scheme, "external_requests": 0, "exceptions": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("screenshots", type=Path)
    args = parser.parse_args()
    args.screenshots.mkdir(parents=True, exist_ok=True)
    if not __debug__:
        raise SystemExit("Checks must run with assertions enabled.")
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", headless=True,
                                                    chromium_sandbox=True) as browser:
        results = [examine(browser, args.folder.resolve(), args.screenshots, width, scheme)
                   for width, scheme in [(1366, "light"), (320, "dark"), (375, "light"), (768, "dark")]]
        print(json.dumps({"chrome": browser.version, "views": results}))


if __name__ == "__main__":
    main()
