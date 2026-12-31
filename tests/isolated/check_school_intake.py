"""Exercise the offline reader with real local comparison receipts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright, expect


def check(home, reports, capture=None, *, previous_reports=None):
    release = json.loads((home / "comparison.json").read_bytes())["release"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        for width in (320, 375, 768, 1366):
            p = browser.new_page(offline=True, viewport={"width": width, "height": 900},
                                 color_scheme="dark" if width in (375, 768) else "light")
            p.set_default_timeout(3500)
            errors = []
            p.on("pageerror", lambda exc: errors.append(str(exc)))
            p.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            p.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
            p.goto((home / "START.html").as_uri())
            portal = release == "R10.49.29"
            if portal:
                p.locator('a[href="CHECK.html"]').click()
                expect(p.locator('nav a[href="START.html"]')).to_be_visible()
                expect(p.locator('nav a[href="../START.html"]')).to_be_visible()
                assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            receipt = release == "R10.49.28"
            if receipt or release == "R10.49.27":
                expect(p.locator("article > h1")).to_contain_text(release)
                assert p.locator("article button").count() == (10 if receipt else 9)
                assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if capture:
                    p.screenshot(path=capture / f"upgrade-{width}.png")
                for i in range(1, 5):
                    p.locator(f'nav a[href="#step{i}"]').click()
                    assert p.url.endswith("#step" + str(i))
                if receipt:
                    for section in ("recovery", "install", "verify"):
                        p.locator(f'nav a[href="#{section}"]').press("Enter")
                        assert p.url.endswith("#" + section)
                        expect(p.locator("#" + section)).to_be_in_viewport()
                    expect(p.locator("#recovery")).to_contain_text("접수번호만 조회")
                    expect(p.locator("#verify a")).to_have_attribute("href", "CHECK.html")
                    # Exercise every copy control without using the host clipboard.
                    p.evaluate("""Object.defineProperty(navigator, 'clipboard', {configurable:true,
                        value:{writeText: async t => {window.lastCommand = t}}})""")
                    for i, button in enumerate(p.locator("article button").all()):
                        assert "undefined" not in button.inner_text()
                        button.press("Enter")
                        expect(p.locator("article [role=status]").nth(i)).to_contain_text("복사했습니다")
                        assert p.evaluate("window.lastCommand") == p.locator("pre").nth(i).text_content()
                    assert "server/standard.tar.gz" in p.evaluate("window.lastCommand")
                # Exercise the offline path when clipboard permission is unavailable.
                p.evaluate("Object.defineProperty(navigator, 'clipboard', { value: undefined })")
                p.locator("article button").nth(1).click()
                expect(p.locator("article [role=status]").nth(1)).to_contain_text("Ctrl+C")
                selected = p.evaluate("getSelection().toString()")
                assert selected == p.locator("pre").nth(1).text_content() and " upgrade-plan" in selected
                p.locator('header a[href="CHECK.html"]').click()
                expect(p.locator("#refs")).to_contain_text("변경된 파일 7개" if receipt else "파일 15개를 수정하고 2개를 추가")
                expect(p.locator("footer")).to_contain_text("R10.49.27" if receipt else "R10.49.25")
                expect(p.locator('nav a[href="START.html"]')).to_be_visible()
                expect(p.locator('#edition')).to_contain_text("일반형")
            expect(p.locator("nav")).to_contain_text(release)
            status = p.locator("#status")
            upload = p.locator("#file")
            assert p.locator("#refs article").count() == 4 and p.locator("#items li").count() == 32
            if release == "R10.49.25":
                expect(p.locator("#refs")).to_contain_text("서버 모듈 2개를 수정하고 파일 3개를 추가")
                expect(p.locator("footer")).to_contain_text("R10.49.24")
            if capture:
                p.screenshot(path=capture / f"intake-{width}.png")
            for machine, host in (("macos-arm64", "mac"), ("ubuntu-amd64", "ubuntu")):
                p.locator("#machine").select_option(machine)
                for edition in ("standard", "google"):
                    p.locator("#edition").select_option(edition)
                    expect(status).to_have_attribute("data-state", "idle")
                    assert p.evaluate("document.querySelector('#file').files.length") == 0
                    assert "--edition " + edition in p.locator("#cmd").text_content()
                    assert p.locator("#refs article").count() == 4
                    assert p.locator("#items li").count() == 32
                    upload.set_input_files(reports / f"{host}-{edition}" / "report.json")
                    expect(status).to_have_attribute("data-state", "match")
                    opposite = "standard" if edition == "google" else "google"
                    upload.set_input_files(reports / f"{host}-{opposite}" / "report.json")
                    expect(status).to_contain_text("다른 설치판")
                    if portal:
                        expect(status).to_contain_text("Google" if opposite == "google" else "표준판")
                        other_host = "ubuntu" if host == "mac" else "mac"
                        upload.set_input_files(reports / f"{other_host}-{edition}" / "report.json")
                        expect(status).to_contain_text("Ubuntu" if host == "mac" else "Mac")
                        expect(status).to_have_attribute("data-state", "alert")
                        expect(p.locator("#machine")).to_have_value(machine)
                        expect(p.locator("#edition")).to_have_value(edition)
                        changed = (reports / f"{host}-{edition}" / "report.json").read_bytes() + b" "
                        upload.set_input_files({"name": "report.json", "mimeType": "application/json", "buffer": changed})
                    else:
                        upload.set_input_files(reports / "drift" / "report.json")
                    expect(status).to_contain_text("기준과 다릅니다")
                    if release in ("R10.49.24", "R10.49.25"):
                        old = (reports / f"{host}-{edition}" / "report.json").read_bytes().replace(
                            release.encode(), b"R10.49.24" if release == "R10.49.25" else b"R10.49.23")
                        upload.set_input_files({"name": "report.json", "mimeType": "application/json", "buffer": old})
                        expect(status).to_contain_text("기준과 다릅니다")
                    if previous_reports:
                        original = previous_reports / f"{host}-{edition}" / "report.json"
                        prior = json.loads(original.read_bytes())
                        assert prior["scope"] == edition + "/" + machine and prior["passed"] is True
                        assert prior["release"] != release
                        upload.set_input_files(reports / f"{host}-{edition}" / "report.json")
                        expect(status).to_have_attribute("data-state", "match")
                        upload.set_input_files(original)
                        expect(status).to_contain_text("기준과 다릅니다")
            for data in (b"", b"<svg onload=alert('PRIVATE_CANARY')>", b"x" * 65537):
                upload.set_input_files({"name": "report.json", "mimeType": "application/json", "buffer": data})
                expect(status).to_have_attribute("data-state", "alert")
                assert "PRIVATE_CANARY" not in p.content()
            for detail in p.locator("summary").all():
                detail.focus()
                p.keyboard.press("Enter")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            for link in p.locator("a").all():
                href = link.get_attribute("href")
                dest = (home / href).resolve(strict=True)
                if portal and href == "../START.html":
                    assert home.name == "server" and dest == home.parent / "START.html" and dest.is_file()
                else:
                    assert dest.is_file() and dest.is_relative_to(home)
            if receipt or release == "R10.49.27":
                p.locator('footer a[href="START.html"]').click()
                expect(p.locator("article > h1")).to_contain_text(release)
            assert not errors, errors
            p.close()
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for item in ("home", "reports", "capture"):
        parser.add_argument("--" + item, type=Path, required=item != "capture")
    parser.add_argument("--previous-reports", type=Path, help="Also reject real passing receipts from a prior release")
    args = parser.parse_args()
    check(args.home.resolve(), args.reports.resolve(), args.capture, previous_reports=args.previous_reports)
    print(json.dumps(dict(offline=True, widths=[320, 375, 768, 1366], receipts=4, passed=True)))
