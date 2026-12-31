"""Exercise the R10.49.42 offline installation guide in Chrome. No real clipboard or server."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


NAME = "Autograde-Python-Setup-R10.49.42"


def check(folder, browser, screens):
    sizes = [(1366, 880, "light"), (375, 812, "dark"), (320, 712, "light")]
    for width, height, scheme in sizes:
        with browser.new_context(offline=True, viewport={"width": width, "height": height},
                                 locale="ko-KR", service_workers="block", color_scheme=scheme) as context:
            errors = []
            context.on("weberror", lambda exc: errors.append(str(exc.error)))
            context.on("request", lambda req: errors.append(req.url)
                       if not req.url.startswith(("file:", "data:")) else None)
            page = context.new_page()
            page.set_default_timeout(5000)
            page.goto((folder / "START.html").as_uri())

            def capture(label):
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, label)
                if screens:
                    page.screenshot(path=screens / f"{label}-{width}.png")

            expect(page.locator("#edition")).to_have_text("표준판")
            expect(page.locator("header")).to_contain_text("신규 설치 평가판 · R10.49.42")
            capture("setup")
            page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
            for edition, label in (("google", "Google 연동판"), ("standard", "표준판")):
                page.locator(f"input[value={edition}]").check()
                expect(page.locator("#edition")).to_have_text(label)
                command = "bash prepare.sh " + edition
                expect(page.locator("#command")).to_have_text(command)
                page.locator("#copy").click()
                assert page.evaluate("getSelection().toString()") == command
            for link in page.locator("a[href]").all():
                href = link.get_attribute("href")
                if href.startswith("#"):
                    expect(page.locator(href)).to_have_count(1)
                else:
                    assert href in ("Python-Class.html", "recovery/RECOVER.md") and (folder / href).is_file()
            page.locator('nav a[href="#lab"]').click()
            assert page.url.endswith("#lab")
            expect(page.locator("#lab")).to_contain_text("한 번만")
            page.locator("#proxy summary").click()
            expect(page.locator("#proxy")).to_contain_text("Retry-After: 2")
            page.locator("#lab").evaluate("el=>el.scrollIntoView()")
            capture("lab")
            page.locator('nav a[href="#course"]').click()
            expect(page.locator("#course details")).to_have_count(6)
            for step in page.locator("#course summary").all():
                step.click()
            expect(page.locator("#course")).to_contain_text("installation/Autograde-Institution-Python/START-HERE.md")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_role("link", name="시연 자료 열기 →").click()
            expect(page.locator("nav button")).to_have_count(6)
            expect(page.locator("header")).to_contain_text("R10.49.41")
            for button in page.locator("nav button").all():
                button.click()
                page.wait_for_function("Array.from(document.images).every(i => !i.src || i.naturalWidth > 0)")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            expect(page.locator("article:visible")).to_contain_text("R10.49.42")
            capture("retry")
            page.get_by_role("link", name="저장 대기 안내로 돌아가기").click()
            assert page.url == (folder / "START.html").as_uri() + "#lab"
            assert not context.cookies() and not errors, errors
    return {"widths": [w for w, _, _ in sizes], "slides": 6, "external_requests": 0, "chrome": browser.version}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--screens", type=Path)
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or args.kit.is_symlink() or args.kit.stat().st_size > 32 << 20:
        parser.error("Use isolated Python (-IB) and a verified ZIP")
    import io
    data = args.kit.read_bytes()
    if sha256(data).hexdigest() != args.sha256:
        parser.error("The ZIP differs from the reviewed file")
    if args.screens:
        args.screens.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="새 시험 장비 ") as tmp:
        folder = Path(tmp).resolve()
        with ZipFile(io.BytesIO(data)) as package:
            for name in ("START.html", "Python-Class.html", "recovery/RECOVER.md"):
                path = folder / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(package.read(NAME + "/" + name))
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            result = check(folder, browser, args.screens)
            print(json.dumps(dict(result, sha256=args.sha256, production_approved=False)))


if __name__ == "__main__":
    main()
