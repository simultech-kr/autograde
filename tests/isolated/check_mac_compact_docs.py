"""Check packaged, completely offline instructor pages without touching the system clipboard."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect


def check(resources, review, dest):
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    dest.mkdir(mode=0o700, exist_ok=False)
    records = json.loads((review / "review.json").read_bytes())["components"]
    expected = {}
    for rel in {n for row in records if "mac-app" in row["targets"] for n in row["notices"]}:
        key = Path(rel).stem
        raw = (review / "notices" / (key + ".txt")).read_bytes()
        assert sha256(raw).hexdigest() == key
        # The HTML parser normalises CRLF. Bind each display to its original
        # file digest even when two source files differ only by line endings.
        expected["t" + key] = raw.decode().replace("\r\n", "\n").replace("\r", "\n")
    assert len(expected) == 309
    errors, network = [], []
    reports = []
    with sync_playwright() as playwright:
        engine = playwright.chromium.launch(channel="chrome", headless=True)
        for theme, width in [("light", 1200), ("dark", 390), ("dark", 1024), ("light", 320)]:
            context = engine.new_context(viewport={"width": width, "height": 900}, color_scheme=theme,
                                         offline=True, service_workers="block")
            page = context.new_page()
            page.set_default_timeout(3500)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: network.append(req.resource_type)
                    if urlsplit(req.url).scheme in ("https", "http") else None)
            page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
                value: { writeText: async value => {window.lastCopy = value} }
            })""")
            page.goto((resources/"QuizBrief.html").as_uri())
            expect(page.locator("h1")).to_contain_text("5분")
            expect(page.locator("#answer")).to_be_hidden()
            for key in ("attempt", "revision"):
                if key == "revision":
                    page.locator("#toggle").click()
                    expect(page.locator("#answer")).to_be_visible()
                field = page.locator("#"+key)
                text = field.input_value()
                assert text.startswith("    ") and ("run = 0" in text) == (key == "revision")
                page.locator(f'button[data-copy="{key}"]').click()
                assert page.evaluate("window.lastCopy") == text
            page.click("#toggle")
            expect(page.locator("#answer")).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if width in (1200,390):
                page.evaluate("window.scrollTo(0,0)")
                page.screenshot(path=dest/f"guide-{theme}.png", animations="disabled")
            page.goto((resources/"Notices.html").as_uri())
            rows = page.locator("details:visible")
            expect(rows).to_have_count(374)
            articles = page.locator("article")
            expect(articles).to_have_count(len(expected))
            assert dict(articles.evaluate_all("els => els.map(x => [x.id, x.querySelector('pre span').textContent])")) == expected
            page.select_option("#scope","kept")
            expect(rows).to_have_count(54)
            page.select_option("#state","missing")
            expect(rows).to_have_count(1)
            expect(rows).to_contain_text("client-only")
            page.select_option("#scope","removed")
            expect(rows).to_have_count(4)
            page.select_option("#state","")
            expect(rows).to_have_count(108)
            page.fill("#q","not-one-of-the-actual-dependencies")
            expect(rows).to_have_count(0)
            expect(page.locator("#count")).to_contain_text("없습니다")
            page.select_option("#scope","kept")
            page.select_option("#group","mac-web")
            page.fill("#q","React")
            react = rows.filter(has=page.get_by_text("react", exact=True))
            expect(react).to_have_count(1)
            for _ in range(2):
                react.locator("summary").click()
                expect(react.locator("pre").first).to_contain_text("MIT")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if width in (1200,390):
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(path=dest/f"notices-{theme}.png", animations="disabled")
                react.locator("summary").click()
                expect(react.locator("pre")).to_have_count(0)
            reports.append({"width":width, "theme":theme})
            context.close()
        engine.close()
    assert not network and not errors, (errors, network)
    return {"screens": reports, "browser_errors": len(errors), "network": len(network),
            "clipboard":"simulated", "source_rows":374, "notice_texts":309,
            "retained_web":54, "absent_web_paths":108, "retained_missing":1,
            "files":{k:sha256((resources/k).read_bytes()).hexdigest() for k in ("Notices.html","QuizBrief.html")}}


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    for name in ("resources", "review", "evidence"):
        parser.add_argument("--"+name, required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.resources.resolve(strict=True), args.review, args.evidence), indent=2, sort_keys=True))
