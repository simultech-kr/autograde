"""Exercise the offline review page in Chrome with synthetic screenshots only."""
from argparse import ArgumentParser
from base64 import b64encode
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

PAGE = Path(__file__).resolve().parents[2] / "docs/testing/portal-lab-release.html"
TIMING = {"queued", "running", "published"}
WIDTHS = (1366, 900, 375, 320)


def check(standalone=None):
    errors, external = [], []
    views = 0
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="chrome")
        for width in WIDTHS:
            page = browser.new_page(viewport={"width": width, "height": 850}, offline=True)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: external.append(req.url) if not req.url.startswith("file:") else None)
            page.goto((standalone or PAGE).resolve().as_uri() + "#assignments")
            choices = page.locator("#choice")
            buttons = page.locator("#pages button")
            assert buttons.count() == choices.locator("option").count() == 13
            assert choices.is_visible() == (width <= 900)
            for size in (320, 375, 1366):
                page.locator(f'#widths button[value="{size}"]').click()
                for i in range(buttons.count()):
                    button = buttons.nth(i)
                    key = button.get_attribute("value")
                    if width <= 900:
                        choices.select_option(key)
                    else:
                        button.click()
                    expect(button).to_have_attribute("aria-pressed", "true")
                    expect(choices).to_have_value(key)
                    suffix = "" if key in TIMING else f"-{size}"
                    source = f"assets/portal49/{key}{suffix}.png"
                    if standalone:
                        encoded = b64encode((PAGE.parent / source).read_bytes()).decode("ascii")
                        assert page.locator("#screen").get_attribute("src") == "data:image/png;base64," + encoded
                        assert page.locator("#original").get_attribute("href") == "data:image/png;base64," + encoded
                        expect(page.locator("#original")).to_have_attribute("download", Path(source).name)
                    else:
                        expect(page.locator("#screen")).to_have_attribute("src", source)
                        expect(page.locator("#original")).to_have_attribute("href", source)
                    page.locator("#screen").evaluate("image => image.decode()")
                    assert page.locator("#screen").evaluate("image => image.naturalWidth") == (
                        1366 if key in TIMING else size)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert page.locator("#widths button:disabled").count() == (2 if key in TIMING else 0)
                    views += 1
            page.go_back()
            expect(choices).to_have_value("published")
            page.go_forward()
            expect(choices).to_have_value("operator")
            page.close()
        browser.close()
    assert not (errors or external), (errors, external)
    return dict(viewports=WIDTHS, combinations=views, offline=True, history=True, standalone=bool(standalone),
                image_failures=0, horizontal_overflow=False, external_requests=len(external))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--standalone", type=Path)
    print(json.dumps(check(parser.parse_args().standalone), indent=2))
