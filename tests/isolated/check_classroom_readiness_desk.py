"""Exercise the installed classroom report reader in offline Chrome with synthetic inputs only."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_classroom_readiness as bundle, check_classroom_readiness as probe
finally:
    sys.path.pop(0)


def sample(*, grade=True, errors=None):
    errors = errors or {}
    rows = []
    for area, group in probe.LABELS.items():
        for key in group:
            code = errors.get((area, key), "ok")
            if area == "python" and not grade:
                code = "not_requested"
            rows.append(probe._row(area, key, code))
    return dict(schema=probe.SCHEMA, checked_at="2026-01-01T00:00:00Z",
                production_approved=False, python_requested=grade, ok=not bool(errors), checks=rows)


def encoded(doc):
    return json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode()


def run(page):
    upload = page.locator("#open")
    def load(data):
        upload.set_input_files(dict(name="sample.json", mimeType="application/json", buffer=data))

    for width in (320, 375, 768, 1366):
        page.set_viewport_size(dict(width=width, height=820))
        page.emulate_media(color_scheme="dark" if width in {320, 768} else "light")
        page.locator("#grade").check()
        expect(page.locator("#command")).to_contain_text("--python-check")
        page.locator("#grade").uncheck()
        expect(page.locator("#command")).not_to_contain_text("--python-check")
        page.locator("#preview").click()
        expect(page.locator("#origin")).to_contain_text("연습용")
        expect(page.locator("#checks .line")).to_have_count(2)
        expect(page.locator("#caption")).to_contain_text("CSS HTTP 404")
        page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
        expect(page.locator("#checks .line")).to_have_count(22)
        page.evaluate("window.dispatchEvent(new Event('afterprint'))")
        expect(page.locator("#checks .line")).to_have_count(2)
        for name, count in (("internal", 8), ("https", 8), ("public", 5), ("python", 1), ("all", 22)):
            page.locator(f'[data-filter="{name}"]').click()
            expect(page.locator("#checks .line")).to_have_count(count)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.locator("#clear").click()
        expect(page.locator("#report")).to_be_hidden()
        load(encoded(sample(grade=False)))
        expect(page.locator("#status")).to_contain_text("채점 생략")
        load(encoded(sample(errors={("public", "certificate"): "certificate_warning"})))
        expect(page.locator("#checks .line")).to_have_count(1)
        expect(page.locator("#checks mark")).to_have_text("주의")
        load(encoded(sample(errors={("https", "api_route"): "proxy_api_route"})))
        expect(page.locator("#steps")).to_contain_text("18080")
        expect(page.locator("#age")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.locator("#clear").click()
    good = sample()
    broken = sample()
    broken["checks"][1]["label"] = "PRIVATE"
    repeated = sample()
    repeated["checks"][1] = repeated["checks"][0]
    for data in (encoded(broken), encoded(repeated), b"{}", b"a"*65537, b"\xff",
                 encoded(dict(good, production_approved=True)), encoded(dict(good, ok=False)),
                 encoded(good).replace(b'"ok":true', b'"ok":false,"ok":true')):
        load(encoded(good))
        expect(page.locator("#status")).to_have_text("22개 항목 통과")
        load(data)
        expect(page.locator("#alert")).to_be_visible()
        expect(page.locator("#report")).to_be_hidden()
        assert "PRIVATE" not in page.locator("body").text_content()
    print("PASS · 4 widths, all filters, print, unrequested grading, warning, error and invalid report recovery")


def check(archive):
    from zipfile import ZipFile
    bundle.build(archive, check=True)
    with TemporaryDirectory(prefix="교수자 점검 ") as work, sync_playwright() as pw:
        with ZipFile(archive) as kit:
            assert set(kit.namelist()) == set(bundle.files())
            kit.extractall(work)
        browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        try:
            page = browser.new_page(offline=True)
            errors = []
            page.on("request", lambda req: errors.append("network") if req.url.startswith(("https:", "http:")) else None)
            page.on("pageerror", lambda error: errors.append("JS"))
            page.goto((Path(work).resolve() / "START.html").as_uri())
            run(page)
            assert not errors
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    check(parser.parse_args().archive)
