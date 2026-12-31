"""Exercise the .44–.46 offline installation guides in Chrome. No real clipboard or server."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


NAME = "Autograde-Python-Setup-R10.49.44"


def zoom_contrast(label):
    # The earlier transparent caption inherited the dark theme's foreground
    # but still exposed the screenshot button's white background.
    def luminance(rgb):
        assert rgb.startswith("rgb(") and rgb.endswith(")"), rgb
        channels = [int(channel) / 255 for channel in rgb[4:-1].split(",")]
        return sum(weight * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
                   for weight, v in zip((.2126, .7152, .0722), channels, strict=True))

    colors = label.evaluate("""el => {
      let layer = el;
      while (layer.parentElement && getComputedStyle(layer).backgroundColor === 'rgba(0, 0, 0, 0)') {
        layer = layer.parentElement;
      }
      return [getComputedStyle(el).color, getComputedStyle(layer).backgroundColor];
    }""")
    dark, bright = sorted(map(luminance, colors))
    return (bright + .05) / (dark + .05)


def check(folder, browser, screens, version="R10.49.44"):
    sizes = [(1366, 880, "light"), (375, 812, "dark"), (320, 712, "light")]
    contrast = {}
    for width, height, scheme in sizes:
        with browser.new_context(offline=True, viewport={"width": width, "height": height},
                                 locale="ko-KR", service_workers="block", color_scheme=scheme) as context:
            errors = []
            context.on("weberror", lambda exc: errors.append(str(exc.error)))
            context.on("request", lambda req: errors.append(req.url)
                       if not req.url.startswith(("file:", "data:")) else None)
            page = context.new_page()
            page.set_default_timeout(5000)
            page.add_init_script("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
            page.goto((folder / "START.html").as_uri())

            def capture(label):
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, label)
                if screens:
                    page.screenshot(path=screens / f"{label}-{width}.png")

            expect(page.locator("#edition")).to_have_text("표준판")
            expect(page.locator("header")).to_contain_text("기관 평가판 · " + version)
            capture("setup")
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
                    assert href in ("Python-Class.html", "recovery/RECOVER.md", "CHECK.html", "BACKUP.html")
                    assert (folder / href).is_file()
            if version in ("R10.49.45", "R10.49.46"):
                page.locator('nav a[href="#backup"]').click()
                page.locator('#backup a[href="BACKUP.html"]').click()
                if version == "R10.49.46":
                    expect(page.locator(".level1")).to_contain_text("R10.49.46")
                    expect(page.locator(".level1")).to_contain_text("기관 설치 ID")
                expect(page.locator(".level2")).to_have_count(5)
                expect(page.locator("pre.bash")).to_have_count(9)
                page.locator('nav a[href="#step-3"]').click()
                expect(page.locator("#step-3")).to_contain_text("assignment_history_compared=true")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                capture("rehearsal")
                page.locator('nav a[href="#step-4"]').click()
                expect(page.locator("#step-4 .warn")).to_contain_text("정기 점검")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.locator("header a").click()
                expect(page.locator("#backup")).to_be_visible()
            page.locator('nav a[href="#lab"]').click()
            assert page.url.endswith("#lab")
            field = version if version == "R10.49.46" else "R10.49.44"
            expect(page.locator("#lab")).to_contain_text("Autograde-Ubuntu-Field-" + field)
            expect(page.locator("#lab")).to_contain_text("Mac 시연판 1.13")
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
            page.locator("#course a[href='Python-Class.html']").click()
            expect(page.locator("nav button")).to_have_count(6)
            expect(page.locator("#prev")).to_be_disabled()
            page.wait_for_function("Array.from(document.querySelectorAll('figure img')).every(i => i.naturalWidth > 0)")
            for i, button in enumerate(page.locator("nav button").all(), 1):
                button.click()
                expect(button).to_have_attribute("aria-current", "step")
                slide = page.locator(".tour:visible")
                expect(slide).to_have_count(1)
                expect(slide).to_contain_text(f"{i:02d} / 06")
                slide.evaluate("el=>window.scrollTo(0,0)")
                capture("slide-" + str(i))
                hint = slide.locator("figure button .kicker")
                expect(hint).to_be_visible()
                ratio = zoom_contrast(hint)
                assert ratio >= 4.5, (width, scheme, i, ratio)
                contrast[scheme] = min(contrast.get(scheme, ratio), ratio)
                if i == 6:
                    hint.evaluate("el=>el.scrollIntoView({block:'center'})")
                    capture("zoom-label")
                if i in (3, 5):
                    slide.locator("summary").click()
                    slide.locator("button[data-copy]").click()
                    field = slide.locator("textarea")
                    assert field.evaluate("f=>f.selectionStart===0 && f.selectionEnd===f.value.length")
                    assert field.input_value().startswith("    total" if i == 3 else "    run")
                    page.keyboard.press("Escape")
                    expect(field).to_be_hidden()
                slide.locator("figure button").click()
                expect(page.locator("dialog")).to_be_visible()
                assert page.locator("#full img").get_attribute("alt") == slide.locator("img").get_attribute("alt")
                page.keyboard.press("Escape")
                expect(page.locator("dialog")).to_be_hidden()
            expect(page.locator("#next")).to_be_disabled()
            page.locator("#prev").click()
            page.locator(".tour:visible summary").click()
            page.locator("#next").click()
            page.keyboard.press("ArrowLeft")
            expect(page.locator("#revision")).to_be_hidden()
            page.keyboard.press("ArrowRight")
            expect(page.locator(".tour:visible")).to_contain_text("코드 비교")
            page.locator("header a").click()
            assert page.url == (folder / "START.html").as_uri() + "#course"
            assert not context.cookies() and not errors, errors
    with browser.new_context(offline=True, java_script_enabled=False) as context:
        page = context.new_page()
        page.goto((folder / "START.html").as_uri())
        expect(page.locator("input[value=google]")).to_be_disabled()
        assert "bash prepare.sh google" in page.locator("body").inner_text()
        page.locator("a.primary").click()
        expect(page.locator(".tour:visible")).to_have_count(6)
        expect(page.locator("nav")).to_be_hidden()
    return {"widths": [w for w, _, _ in sizes], "slides": 6, "external_requests": 0, "chrome": browser.version,
            "javascript_disabled": True, "clipboard_denied": True,
            "minimum_zoom_label_contrast": {k: round(v, 2) for k, v in contrast.items()}}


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
            prefix = NAME
            names = ["START.html", "Python-Class.html", "recovery/RECOVER.md"]
            versions = [v for v in (44, 45, 46) if f"Autograde-Python-Setup-R10.49.{v}/START.html" in package.namelist()]
            assert len(versions) == 1, "Expected one offline installation guide"
            if versions[0] != 44:
                prefix = f"Autograde-Python-Setup-R10.49.{versions[0]}"
                names.extend(["BACKUP.html", "BACKUP.md", "CHECK.html"])
            for name in names:
                path = folder / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(package.read(prefix + "/" + name))
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            result = check(folder, browser, args.screens, prefix.rsplit("-", 1)[1])
            print(json.dumps(dict(result, sha256=args.sha256, production_approved=False)))


if __name__ == "__main__":
    main()
