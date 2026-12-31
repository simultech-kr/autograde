"""Review the offline institutional inventory in Chrome. No service or account required."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright


TEMPLATE = Path(__file__).resolve().parents[2] / "scripts/institution_review.html"
DOWNLOADS = {"notices.zip", "issues.csv"}
VIEWS = {"software.cdx.json", "report.json"}


def _read(folder):
    """Only run the repository template with a literal, non-executable report."""
    raw = (folder / "START.html").read_text(encoding="utf-8")
    before, after = TEMPLATE.read_text(encoding="utf-8").split("@REPORT_JSON@")
    assert raw.startswith(before) and raw.endswith(after)
    payload = raw[len(before):-len(after)]
    assert "<" not in payload
    report = json.loads((folder / "report.json").read_bytes())
    assert json.loads(payload) == report and report["production_approved"] is False
    assert report["license_review_complete"] is False and report["components"]
    paths = {name for row in report["components"] for name in row["notices"]}
    for path in paths | DOWNLOADS | VIEWS:
        file = (folder / path).resolve(strict=True)
        assert file == folder / path and file.is_file() and file.is_relative_to(folder)
        assert path in DOWNLOADS | VIEWS or (path.startswith("notices/") and path.endswith(".txt"))
    return report


def _fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("summary:visible, input:visible, select:visible, button:visible, a:visible").evaluate_all(
        "els => els.every(el => el.getBoundingClientRect().height >= 44)")


def _all_pages(page, rows):
    """Check pagination and every displayed filename against its own row."""
    start = 0
    while True:
        shown = page.locator("#entries details").evaluate_all("""els => els.map(el => ({
            name:el.querySelector("b").firstChild.textContent,
            links:[...el.querySelectorAll("a")].map(a=>a.getAttribute("href")),
            protected:[...el.querySelectorAll("a")].every(a=>a.target==="_blank" && a.rel.includes("noopener"))
        }))""")
        assert shown and len(shown) <= 20
        for found, expected in zip(shown, rows[start:start+len(shown)], strict=True):
            assert found["name"] == expected["name"] and found["protected"]
            assert [unquote(item) for item in found["links"]] == expected["notices"]
        start += len(shown)
        if start == len(rows):
            assert page.locator("#next").is_disabled()
            break
        page.locator("#next").click()
    page.locator("#reset").click()


def _filter(page, rows):
    for kind, field, desired in (("check", "issues", True), ("absent", "notices", False)):
        page.locator("#"+kind).click()
        matches = [r for r in rows if bool(r[field]) is desired]
        assert page.locator("#"+kind).get_attribute("aria-pressed") == "true"
        assert page.locator("#entries details").count() == min(len(matches), 20)
        if matches:
            page.locator("#entries summary").first.focus()
            page.keyboard.press("Enter")
            assert page.locator("#entries details[open]").count() == 1
            if kind == "check":
                assert page.locator("#entries .info .warn li").first.inner_text() == matches[0]["issues"][0]
    page.locator("#reset").click()
    named = next(r for r in rows if r["targets"] and r["notices"])
    target = named["targets"][0]
    page.locator("#group").select_option(value=named["group"])
    page.locator("#target").select_option(value=target)
    page.locator("#q").fill(named["notices"][0])
    assert page.locator("#entries details").count() >= 1
    page.locator("#entries summary").first.click()
    first = page.locator("#entries .info a").first
    assert unquote(first.get_attribute("href")) == named["notices"][0]
    with page.expect_popup() as popup:
        first.click()
    opened = popup.value
    opened.wait_for_load_state()
    assert opened.url == first.get_attribute("href") or opened.url == first.evaluate("a=>a.href")
    assert opened.evaluate("window.opener === null")
    opened.close()
    page.locator("#q").fill("missing-item-" + "z" * 40)
    assert page.locator("#empty").is_visible() and page.locator("#entries details").count() == 0
    page.locator("#reset").click()
    assert page.locator("#all").get_attribute("aria-pressed") == "true"
    assert page.locator("#q").evaluate("el=>el === document.activeElement")


def check(folder, output):
    folder = folder.resolve(strict=True)
    assert not output.resolve().is_relative_to(folder)
    report = _read(folder)
    rows = report["components"]
    output.mkdir(parents=True, exist_ok=False)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        ctx = browser.new_context(offline=True, service_workers="block", locale="ko-KR")
        ctx.on("weberror", lambda event: errors.append(str(event.error)))
        ctx.on("request", lambda req: errors.append("non-local resource") if urlsplit(req.url).scheme != "file" else None)
        page = ctx.new_page()
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto((folder / "START.html").as_uri())
        assert page.locator("#error").is_hidden(), errors
        assert page.locator("#release").inner_text() == report["release"]
        assert page.locator("#pin").text_content() == report["sha256sums"]
        assert page.locator("#browser li").count() == len(report["browser"])
        assert page.locator("script").count() == 2
        counts = (len(rows), sum(bool(r["issues"]) for r in rows), sum(not r["notices"] for r in rows))
        assert page.locator(".metrics strong").all_text_contents() == list(map(str, counts))
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            for width in (320, 375, 768, 1366):
                page.set_viewport_size({"width": width, "height": 920})
                for expanded in (False, True):
                    page.locator("details").evaluate_all(
                        "(els, opened)=>els.forEach(e=>e.open=opened)", expanded)
                    _fits(page)
                    if (width, theme, expanded) in ((1366, "light", False), (375, "dark", True)):
                        page.screenshot(path=output / f"review-{width}.png")
        page.set_viewport_size({"width": 1366, "height": 920})
        page.emulate_media(color_scheme="light")
        _all_pages(page, rows)
        _filter(page, rows)
        for file in sorted(VIEWS):
            with page.expect_popup() as event:
                page.locator(f'nav a[href="{file}"]').click()
            opened = event.value
            opened.wait_for_load_state()
            assert opened.url == (folder / file).as_uri()
            assert opened.evaluate("window.opener === null")
            opened.close()
        links = page.locator("a[download]")
        assert set(links.evaluate_all("links=>links.map(a=>a.getAttribute('href'))")) == DOWNLOADS
        for link in links.all():
            with page.expect_download(timeout=7000) as event:
                link.click()
            item = event.value
            assert item.suggested_filename == link.get_attribute("href")
            assert sha256(item.path().read_bytes()).digest() == sha256((folder / item.suggested_filename).read_bytes()).digest()
        assert not errors, errors
        print(json.dumps(dict(passed=True, offline=True, chrome=browser.version, release=report["release"],
                              widths=[320, 375, 768, 1366], layouts=16, downloads=len(DOWNLOADS), components=len(rows),
                              needs_review=counts[1], unlinked=counts[2], browser=len(report["browser"])), sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    check(**vars(parser.parse_args()))
