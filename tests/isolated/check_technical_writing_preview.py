"""Offline browser check of the technical writing mock-up. Uses synthetic data only."""
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


PREVIEW = Path(__file__).resolve().parents[2] / "design/prototypes/technical-writing.html"


def submit(page):
    page.click("#compare")
    page.click("#confirm")
    expect(page.locator("#branch")).to_have_value("main")
    page.click("#advance")
    page.click("#confirm")
    expect(page.locator("#compare")).to_be_disabled()
    expect(page.locator("#blocks button")).to_have_count(0)


def snapshot(page):
    fields = {key: page.inner_text("#" + key) for key in ("status", "blocks", "next")}
    for tab in ("history", "people", "time"):
        page.click(f'[data-view="{tab}"]')
        fields[tab] = page.inner_text("#panel")
        if tab != "time":
            page.locator("#panel [data-log='0']").click()
            fields[tab + "_detail"] = page.inner_text("#modal")
            page.click("#close")
    page.click("#print")
    fields["preview"] = page.inner_text("#detail")
    page.click("#confirm")
    page.emulate_media(media="print")
    expect(page.locator("main")).to_be_hidden()
    fields["print"] = page.inner_text("#forPrint")
    assert fields["print"] in fields["preview"]
    assert page.pdf(format="A4").startswith(b"%PDF")
    page.emulate_media(media="screen")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return fields


def check(browser, width, theme):
    context = browser.new_context(offline=True, viewport={"width": width, "height": 830}, color_scheme=theme)
    page = context.new_page()
    page.set_default_timeout(3500)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda req: errors.append(req.url) if req.url.startswith(("https:", "http:")) else None)
    page.goto(PREVIEW.as_uri())
    page.evaluate("window.print = () => {}")
    expect(page.locator('[data-id="2"] [data-op="edit"]')).to_have_count(0)
    page.click("#finish")
    submit(page)
    first = snapshot(page)
    assert "1회차" in first["print"] and "1회차" in first["history_detail"]
    assert "자료 없음" in first["print"]
    page.click("#advance")
    page.click('[data-id="1"] [data-op="edit"]')
    page.fill("#source", "## 두 번째 목적\n재제출용 예시")
    page.click("#confirm")
    submit(page)
    second = snapshot(page)
    assert "2회차" in second["print"] and "2회차" in second["history_detail"]
    assert "두 번째 목적" in second["people"] and "재제출용 예시" in second["print"]
    assert first["time"] != second["time"]
    page.select_option("#branch", "receipt")
    assert snapshot(page) == first
    page.select_option("#branch", "receipt-2")
    assert snapshot(page) == second
    assert not errors, errors
    context.close()


if __name__ == "__main__":
    with sync_playwright() as p, p.chromium.launch(channel="chrome", headless=True) as browser:
        for width, theme in ((1320, "light"), (375, "dark"), (320, "light")):
            check(browser, width, theme)
            print(f"OK {width}px {theme} — two receipts, activities, contributions, times and PDF")
