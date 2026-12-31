"""Exercise the offline supplier screen, never starting a service or touching the media."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright


def check(folder):
    page_uri = (folder / "index.html").as_uri()
    data = json.loads((folder / "inventory.json").read_bytes())
    assert data["production_approved"] is False and len(data["profiles"]) == 6
    seen = set()
    issues = []
    layouts = downloads = 0
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        ctx = browser.new_context(offline=True, service_workers="block", locale="ko-KR")
        ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(folder.as_uri() + "/") else r.abort())
        ctx.on("request", lambda r: issues.append("request") if not r.url.startswith(folder.as_uri() + "/") else None)
        page = ctx.new_page()
        page.set_default_timeout(4500)
        page.on("pageerror", lambda e: issues.append(str(e)[:80]))
        page.on("console", lambda m: issues.append(m.type) if m.type == "error" else None)
        page.goto(page_uri)
        edition, target = page.locator("#edition"), page.locator("#target")
        bom = page.locator("#bom")
        expect(bom).to_be_hidden()
        for key, profile in data["profiles"].items():
            target.select_option("")
            edition.select_option(profile["edition"])
            assert bom.get_attribute("href") is None
            expect(page.locator("#result")).to_be_hidden()
            target.select_option(profile["target"])
            expect(bom).to_have_attribute("href", profile["bom"])
            count = profile["python"] + profile["npm"]
            expect(page.locator(".entry")).to_have_count(count)
            assert page.locator("#query").input_value() == ""
            with page.expect_download() as item:
                bom.click()
            download = item.value
            body = download.path().read_bytes()
            assert download.suggested_filename == key + ".cdx.json"
            assert sha256(body).hexdigest() == profile["bom_sha256"]
            assert json.loads(body)["metadata"]["component"]["hashes"][0]["content"] == profile["installer_sha256"]
            download.delete()
            downloads += 1
            # Exercise actual disclosure links for every dependency, including nested notices.
            page.locator(".entry").evaluate_all("nodes=>nodes.forEach(row=>row.open=true)")
            expect(page.locator(".entry > div")).to_have_count(count)
            hrefs = page.locator('a[href^="notices/"]').evaluate_all('links=>links.map(a=>a.getAttribute("href"))')
            for href in hrefs:
                assert re.fullmatch(r"notices/[0-9a-f]{64}\.txt", href)
                if href not in seen:
                    assert sha256((folder / href).read_bytes()).hexdigest() == Path(href).stem
                    seen.add(href)
            page.locator('[data-kind="pypi"]').click()
            expect(page.locator(".entry")).to_have_count(profile["python"])
            page.locator("#query").fill("google-auth")
            expect(page.locator(".entry")).to_have_count(int(profile["edition"] == "google"))
            page.locator("#clear").click()
            page.locator('[data-kind="missing"]').press("Enter")
            expect(page.locator(".entry")).to_have_count(5)
            wanted = {data["packages"][p]["name"] for p in profile["missing_direct_notice"]}
            assert set(page.locator(".entry summary span:first-child").all_text_contents()) == wanted
            page.locator(".entry summary").first.press("Enter")
            expect(page.locator(".entry div")).to_contain_text("동일 버전")
            for width, theme in product((320, 390, 740, 741, 1024, 1366), ("light", "dark")):
                page.set_viewport_size(dict(width=width, height=850))
                page.emulate_media(color_scheme=theme)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (key, width)
                assert page.locator("#filters button").evaluate_all(
                    "nodes=>nodes.every(n=>n.getBoundingClientRect().height>=44)")
                layouts += 1
            page.locator("#query").fill("no-package-matches")
            expect(page.locator(".entry")).to_have_count(0)
            page.locator("#labLabel").click()
            expect(page.locator("#lab a")).to_have_count(14)
        with page.expect_download() as item:
            page.locator("#inventory").click()
        download = item.value
        assert download.path().read_bytes() == (folder / "inventory.json").read_bytes()
        download.delete()
        assert page.url == page_uri
        assert len(seen) == data["original_texts"]
        assert page.evaluate("!localStorage.length && !sessionStorage.length") and not issues, issues
        return dict(chrome=browser.version, downloads=downloads, notice_texts_verified=len(seen),
                    offline=True, layouts=layouts, passed=True, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("folder", type=Path)
    print(json.dumps(check(cli.parse_args().folder.resolve(strict=True)), sort_keys=True, indent=2))
