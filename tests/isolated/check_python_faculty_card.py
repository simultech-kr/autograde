"""Run both presenter paths offline with Chrome. No faculty acceptance is inferred."""
from pathlib import Path
import re
from playwright.sync_api import sync_playwright

CARD = Path(__file__).resolve().parents[2] / "docs/operations/python-faculty-1049-7.html"


def check(browser, width, theme):
    page = browser.new_page(viewport={"width": width, "height": 890}, color_scheme=theme)
    page.context.set_offline(True)
    errors = []
    url = CARD.as_uri()
    page.on("request", lambda request: errors.append(request.url) if request.url != url else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(url)
    active = page.locator("section:visible")
    progress = page.get_by_role("progressbar")

    def verify():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert active.count() == 1 and active.locator("article").count() == 4

    for kind in ("show", "observe"):
        page.locator(f'[value="{kind}"]').check()
        verify()
        assert active.get_attribute("id") == kind and progress.get_attribute("value") == "0"
        for i in range(4):
            active.locator("summary").nth(i).click()
            active.get_by_role("checkbox").nth(i).check()
            verify()
        assert progress.get_attribute("value") == "4"
        if kind == "observe":
            page.locator("#clear").click()
            assert progress.get_attribute("value") == "0"
        for panel in active.locator("summary").all():
            panel.click()
        if theme == "light" and width == 1366:
            data = page.pdf(format="A4", print_background=True)
            assert len(re.findall(rb"/Type\s*/Page\b", data)) == 1
            assert not page.locator("details[open]").count()
    page.locator('[value="show"]').focus()
    page.keyboard.press("Space")
    assert active.get_attribute("id") == "show" and progress.get_attribute("value") == "4"
    assert not errors, errors
    page.close()
    print(width, theme, "passed")


if __name__ == "__main__":
    with sync_playwright() as engine, engine.chromium.launch(channel="chrome") as browser:
        for size in (320, 390, 768, 1366):
            for scheme in ("dark", "light"):
                check(browser, size, scheme)
