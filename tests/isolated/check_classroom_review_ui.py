"""Exercise a locally rebuilt Classroom review, not a production system."""
import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


WIDTHS = (320, 375, 700, 701, 768, 910, 911, 1100, 1366)
THEMES = ("light", "dark")


def fits(page):
    assert page.evaluate("""() => {
        const doc = document.documentElement;
        return doc.scrollWidth <= innerWidth &&
          [...document.querySelectorAll('button, select, dialog[open], .filemark, .columns, .row *')]
          .filter(e => e.clientWidth).every(e => e.scrollWidth <= e.clientWidth + 1) &&
          document.querySelector('.filemark').getBoundingClientRect().height <= 28
    }""")


def download(page, target):
    with page.expect_download() as event:
        target.click()
    item = event.value
    raw = item.path().read_bytes()
    item.delete()
    return raw


def check(root, output):
    raw = (root / "review.json").read_bytes()
    report = json.loads(raw)
    output.mkdir(mode=0o700)
    events, documents = [], set()
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        context = browser.new_context(offline=True, locale="ko-KR", service_workers="block")
        context.on("request", lambda r: events.append("external") if not r.url.startswith(("file:", "blob:")) else None)
        page = context.new_page()
        page.set_default_timeout(6000)
        page.on("pageerror", lambda e: events.append("script"))
        page.on("console", lambda msg: events.append("console") if msg.type == "error" else None)
        page.goto((root / "START.html").as_uri())
        profile = page.locator("#profile")
        cats = page.locator("#categories button")
        search = page.locator("#search")
        rows = page.locator("#rows .row")
        panel = page.locator("dialog")
        assert profile.locator("option").count() == len(report["profiles"]) == cats.count() == 6
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 860})
                anchor = None
                for key, data in report["profiles"].items():
                    profile.select_option(key)
                    assert data["name"] == page.locator("#filename").inner_text()
                    assert int(cats.nth(2).locator("span").inner_text()) == len(data["review_ids"])
                    positions = cats.evaluate_all("(bs) => bs.map(b => [b.offsetLeft,b.offsetTop,b.offsetWidth,b.offsetHeight])")
                    anchor = anchor or positions
                    assert positions == anchor
                    fits(page)
                if (width, theme) in ((1366, "light"), (375, "dark")):
                    page.screenshot(path=output / f"catalog-{width}.png")
        for key, data in report["profiles"].items():
            profile.select_option(key)
            cpu = data["grader_cpu"]
            page.locator("#fingerprint").click()
            assert data["zip_sha256"] in panel.inner_text() and report["graders"][cpu]["sha256"] in panel.inner_text()
            panel.locator("button").click()
            assert not panel.is_visible()
            page.locator("#downloads").click()
            assert download(page, panel.locator("a").nth(0)) == raw
            assert download(page, panel.locator("a").nth(1)) == (root / f"grader-linux-{cpu}.cdx.json").read_bytes()
            page.keyboard.press("Escape")
            for index, count in enumerate((107, 18, len(data["review_ids"]), 8, 17, 4)):
                cats.nth(index).click()
                assert page.locator("#count").inner_text() == f"{count}개 항목"
                assert rows.count() == min(10, count)
                fits(page)
                rows.first.click()
                assert panel.is_visible()
                fits(page)
                page.keyboard.press("Escape")
                assert rows.first.evaluate("el=>el === document.activeElement")
        cats.nth(0).click()
        page.locator("#next").click()
        assert page.locator("#page").inner_text() == "2 / 11"
        page.locator("#prev").click()
        search.fill("no-results-expected")
        assert page.locator("#empty").is_visible() and page.locator("#csv").is_disabled()
        page.locator("#clear").click()
        search.fill("bash")
        profile.select_option("standard/ubuntu-amd64")
        assert search.input_value() == "bash"
        rows.filter(has_text="bash").first.click()
        panel.locator("summary").click()
        assert "5.2.15-2" in panel.inner_text()
        page.keyboard.press("Escape")
        cats.nth(1).click()
        search.fill("packaging")
        assert rows.count() == 1
        text = download(page, page.locator("#csv")).decode("utf-8-sig")
        exported = list(csv.reader(StringIO(text)))
        assert len(exported) == 2 and exported[1][3] == "packaging" and exported[1][-1] == "승인 대기"
        assert exported[1][0] == report["profiles"]["standard/ubuntu-amd64"]["name"]
        rows.first.click()
        assert panel.locator("a").count() == 3 and "별도 확보" in panel.inner_text()
        for link in panel.locator("a").all():
            href = link.get_attribute("href")
            with context.expect_page() as event:
                link.click()
            opened = event.value
            opened.wait_for_load_state()
            assert opened.url == (root / href).as_uri() and opened.locator("body").inner_text().strip()
            opened.close()
            documents.add(href)
        page.emulate_media(color_scheme="light")
        page.set_viewport_size({"width": 375, "height": 760})
        panel.evaluate("el=>el.scrollTop=0")
        fits(page)
        page.screenshot(path=output / "supplement-375.png")
        page.keyboard.press("Escape")
        cats.nth(2).click()
        csvfile = download(page, page.locator("#csv")).decode("utf-8-sig")
        records = list(csv.reader(StringIO(csvfile)))[1:]
        assert len(records) == 33 and any(r[3] == "'@next/font" for r in records)
        assert all(r[4] for r in records) and any(r[4] == "버전 미확인" for r in records)
        search.fill("component-0001")
        assert rows.count() == 1 and "버전 미확인" in rows.first.inner_text()
        rows.first.click()
        assert report["server_review"]["component-0001"]["sha256"] in panel.inner_text()
        page.keyboard.press("Escape")
        page.locator("#guide").click()
        assert "원문" in panel.inner_text()
        fits(page)
        page.keyboard.press("Escape")
        assert not events, events
        context.close()
    result = dict(chrome=version, release=report["release"], sha256=sha256((root / "SHA256SUMS").read_bytes()).hexdigest(),
                  offline=True, widths=WIDTHS, themes=THEMES, profiles=6, menu_placements=108,
                  profile_category_pairs=36, csv_filter=True, schema_downloads=6,
                  text_links_opened=len(documents), errors=events, production_approved=False)
    (output / "browser.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    check(args.root.resolve(strict=True), args.output)
