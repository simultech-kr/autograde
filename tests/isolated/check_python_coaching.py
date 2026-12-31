"""Check the public demonstration against its pinned local images without network or accounts."""
from argparse import ArgumentParser
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_python_coaching as coaching


def check(path, screenshots=None):
    if not __debug__:
        raise ValueError("Run with assertions enabled.")
    coaching.build(path, check=True)
    with TemporaryDirectory() as tmp, sync_playwright() as p, p.chromium.launch(
            channel="chrome", chromium_sandbox=True) as browser:
        standalone = Path(tmp) / "lesson.html"
        standalone.write_bytes(coaching.render())
        for width, theme in ((1366, "light"), (768, "dark"), (375, "light"), (320, "dark")):
            errors = []
            with browser.new_context(offline=True, service_workers="block", locale="ko-KR", color_scheme=theme,
                                     viewport={"width":width, "height":860}) as context:
                context.on("weberror", lambda e: errors.append(str(e.error)))
                context.on("request", lambda r: errors.append("network") if r.url.startswith(("http:","https:")) else None)
                page = context.new_page()
                page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                page.goto(standalone.as_uri())
                for name in ("mismatch", "runtime", "overflow", "resolved", "timeout"):
                    button = page.locator('button[aria-controls="' + name + '"]')
                    button.press("Enter")
                    expect(button).to_have_attribute("aria-pressed", "true")
                    expect(page.locator("section:visible")).to_have_count(1)
                    selected = page.locator("#" + name)
                    expect(selected).to_be_visible()
                    assert selected.locator("img").evaluate("(img) => img.naturalWidth") > 250
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    if name == "overflow":
                        assert selected.locator("img").evaluate("el=>el.classList.contains('phone')") == (width <= 760)
                    if screenshots and (name, width) in (("mismatch",1366),("overflow",320),("resolved",768)):
                        page.screenshot(path=str(screenshots / f"{name}-{width}.png"), full_page=True)
                page.locator("summary").click()
                expect(page.locator("details")).to_contain_text("professor/Autograde-Instructor-Python.zip")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not page.evaluate("localStorage.length || sessionStorage.length")
                assert not context.cookies() and not errors, errors
                if width == 1366:
                    page.emulate_media(media="print")
                    expect(page.locator("section:visible")).to_have_count(5)
                    assert page.pdf(prefer_css_page_size=True).startswith(b"%PDF")
                print(width, theme, "all five instructor views passed")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("path", type=Path)
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    check(args.path.absolute(),args.screenshots)
