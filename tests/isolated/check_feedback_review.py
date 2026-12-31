"""Review the offline institutional inventory in Chrome. No service or account required."""
import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright


TEMPLATE = Path(__file__).resolve().parents[2] / "scripts/institution_feedback_review.html"
DOWNLOADS = {"notices.zip", "issues.csv"}
VIEWS = {"software.cdx.json", "report.json"}


def _read(folder):
    """Only run the repository template with a literal, non-executable report."""
    raw = (folder / "START.html").read_text(encoding="utf-8")
    template = TEMPLATE.read_text(encoding="utf-8")
    report = json.loads((folder / "report.json").read_bytes())
    if "revision" in report:
        sys.path.insert(0, str(TEMPLATE.parents[1]))
        try:
            from scripts.institution_evidence_view import inventory_template
            template = inventory_template(template)
        finally:
            sys.path.pop(0)
    before, after = template.split("@REPORT_JSON@")
    assert raw.startswith(before) and raw.endswith(after)
    payload = raw[len(before):-len(after)]
    assert "<" not in payload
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
            links = list(expected["notices"])
            if expected.get("proof"):
                links.append("evidence.html#proof-" + expected["evidence"])
            assert [unquote(item) for item in found["links"]] == links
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


def _transfer(page, report):
    rows = [r for r in report["components"] if r["issues"]]
    assert rows
    get = page.locator
    get("#check").click()
    get("#entries summary").first.click()
    get("#entries .todo button").first.click()
    expect(get("#meter")).to_have_js_property("value", 1)
    get("#pending").click()
    assert get("#entries details").count() == min(20, len(rows)-1)
    get("#check").click()
    with page.expect_download() as event:
        get("#filtered").click()
    table = list(csv.reader(io.StringIO(event.value.path().read_bytes().decode("utf-8-sig"))))
    assert len(table) == len(rows)+1
    assert table[1][-1] == "표시함" and all(row[-1] == "미확인" for row in table[2:])
    assert [row[6] for row in table[1:]] == [r["evidence"] for r in rows]
    assert all(not cell.lstrip().startswith(("=", "+", "-", "@")) for row in table for cell in row)
    with page.expect_download() as event:
        get("#save").click()
    payload = event.value.path().read_bytes()
    data = json.loads(payload)
    assert data["checked"] == [{"i": 0, "row": rows[0]}]
    page.reload()
    expect(get("#meter")).to_have_js_property("value", 0)
    def restore(raw):
        get("#load").set_input_files({"name":"review.json", "mimeType":"application/json", "buffer":raw})
    restore(payload)
    expect(get("#meter")).to_have_js_property("value", 1)
    restore(payload)
    expect(get("#transfer")).to_contain_text("0건을 추가")
    for bad in (payload[:8], payload + b" " * (2 << 20), payload.replace(report["sha256sums"].encode(),b"wrong"),
                payload.replace(b'"i":0',b'"i":1'), payload.replace(b'"i":0',b'"i":1,"i":0')):
        restore(bad)
        expect(get("#transfer")).to_have_attribute("data-alert","yes")
        expect(get("#meter")).to_have_js_property("value", 1)
    if "revision" in report:
        assert data["evidence"] == report["revision"]["decisions_sha256"]
        restore(payload.replace(data["evidence"].encode(), b"stale-inputs"))
        expect(get("#transfer")).to_have_attribute("data-alert","yes")
        expect(get("#meter")).to_have_js_property("value", 1)
    get("#check").click()
    get("#entries summary").first.click()
    expect(get("#entries .todo button").first).to_have_attribute("aria-pressed","true")
    get("#entries .todo button").first.click()
    expect(get("#meter")).to_have_js_property("value", 0)
    get("#q").fill("nonexistent-item-123abcdef")
    expect(get("#filtered")).to_be_disabled()
    get("#reset").click()


def _targets(page, folder):
    assert page.locator('a[href="check-files.html"]').is_visible()
    assert (folder / "check-files.html").resolve(strict=True) == folder / "check-files.html"
    assert page.locator('a[href="check-files.html"]').get_attribute("target") == "_blank"
    for name, edition in (("표준판","standard"), ("Google 선택판","google")):
        for machine, os_name in (("Mac arm64","macos-arm64"),("Ubuntu x86-64","ubuntu-amd64")):
            target=f"{name} · {machine}"
            page.locator("#target").select_option(value=target)
            expect(page.locator("#kit-title")).to_contain_text(target)
            for locator, filename in (("#kit-cdx","software.cdx.json"),("#kit-csv","issues.csv")):
                expected = folder / "targets" / edition / os_name / filename
                assert expected.resolve(strict=True) == expected
                assert page.locator(locator).evaluate("el=>el.href") == expected.as_uri()
            page.set_viewport_size({"width": 320, "height": 920})
            _fits(page)
            page.set_viewport_size({"width": 1366, "height": 920})
            with page.expect_download() as event:
                page.locator("#kit-csv").click()
            assert event.value.path().read_bytes() == expected.read_bytes()
            page.locator("#reset").click()
            expect(page.locator("#environment")).to_be_hidden()
            assert page.locator("#kit-csv").get_attribute("href") is None


def check(folder, output):
    folder = folder.resolve(strict=True)
    assert not output.resolve().is_relative_to(folder)
    report = _read(folder)
    rows = report["components"]
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        ctx = browser.new_context(offline=True, service_workers="block", locale="ko-KR")
        ctx.on("weberror", lambda event: errors.append(str(event.error)))
        ctx.on("request", lambda req: errors.append("non-local resource") if urlsplit(req.url).scheme not in ("file","blob") else None)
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
        if not page.locator("#downloads").evaluate("el => el.open"):
            page.locator("#downloads summary").click()
        for file in sorted(VIEWS):
            with page.expect_popup() as event:
                page.locator(f'nav a[href="{file}"]').click()
            opened = event.value
            opened.wait_for_load_state()
            assert opened.url == (folder / file).as_uri()
            assert opened.evaluate("window.opener === null")
            opened.close()
        _targets(page,folder)
        _transfer(page,report)
        if not page.locator("#downloads").evaluate("el => el.open"):
            page.locator("#downloads summary").click()
        links = page.locator("a[download][href]")
        assert set(links.evaluate_all("links=>links.map(a=>a.getAttribute('href'))")) == DOWNLOADS
        for link in links.all():
            with page.expect_download(timeout=7000) as event:
                link.click()
            item = event.value
            assert item.suggested_filename == link.get_attribute("href")
            assert sha256(item.path().read_bytes()).digest() == sha256((folder / item.suggested_filename).read_bytes()).digest()
        assert not errors, errors
        print(json.dumps(dict(passed=True, offline=True, chrome=browser.version, release=report["release"],
                              widths=[320, 375, 768, 1366], layouts=16, downloads=len(DOWNLOADS)+6, components=len(rows),
                              target_pairs=4, rejected_checklists=6 if "revision" in report else 5, marks_restored=True,
                              needs_review=counts[1], unlinked=counts[2], browser=len(report["browser"])), sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", dest="folder", type=Path, required=True)
    parser.add_argument("--screenshots", dest="output", type=Path, required=True)
    if not __debug__:
        parser.error("Run without -O")
    check(**vars(parser.parse_args()))
