"""Check the local before/after galleries and their common navigation in offline Chrome."""
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright


DOCS = Path(__file__).resolve().parents[2] / "docs" / "testing"
PAGES = ("portal-navigation", "portal-section-menu", "portal-task-return")


def check_page(tab):
    assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth"), tab.url
    tab.wait_for_function("Array.from(document.images).every(i=>i.complete && i.naturalWidth>0)", timeout=3500)
    for u in tab.locator("a[href]").evaluate_all("a=>a.map(i=>i.href)"):
        target = urlsplit(u)
        assert target.scheme == "file" and Path(unquote(target.path)).is_file(), u


def compare_tabs(tab):
    count = 0
    for size in (320, 375, 640, 700, 701, 1100, 1366, 1920):
        tab.set_viewport_size({"width": size, "height": 900})
        previous = None
        for theme in ("light", "dark"):
            tab.emulate_media(color_scheme=theme)
            tab.goto((DOCS / (PAGES[-1] + ".html")).as_uri())
            for name in PAGES:
                tabs = tab.locator(".review-tabs")
                with tab.expect_navigation():
                    tabs.locator(f'a[href="{name}.html"]').click()
                expect(tabs.locator("[aria-current=page]")).to_have_attribute("href", name + ".html")
                check_page(tab)
                assert tabs.locator("a").evaluate_all("a=>a.map(i=>i.getAttribute('href'))") == [
                    page + ".html" for page in PAGES]
                boxes = tabs.locator("a").evaluate_all(
                    "a=>a.map(i=>{const {x,y,width,height}=i.getBoundingClientRect();return [x,y,width,height]})")
                assert len({b[1] for b in boxes}) == 1 and min(b[3] for b in boxes) >= 44
                assert previous is None or boxes == previous, (name, size, previous, boxes)
                previous = boxes
                assert tabs.bounding_box()["x"] == tab.locator("main").bounding_box()["x"]
                count += 1
    return count


def compare_images(tab, size):
    tab.set_viewport_size({"width": size, "height": 930})
    tab.goto((DOCS / "portal-section-menu.html").as_uri())
    for mode in ("next", "course"):
        tab.locator(f'[value="{mode}"]').check()
        check_page(tab)
        assert all("/" + mode + "-" in u for u in tab.locator("figure img").evaluate_all("a=>a.map(i=>i.src)"))
    for device in ("375", "1366"):
        tab.locator(f'[name=device][value="{device}"]').check()
        for phase in ("checking", "ready"):
            tab.locator(f'[name=phase][value="{phase}"]').check()
            src = f"assets/portal-menu-loading/{phase}-{device}.png"
            check_page(tab)
            assert tab.locator("#shell img").evaluate(
                "(el, path) => el.src === el.parentElement.href && el.src.endsWith(path)", src)
            assert tab.locator("#shell img").evaluate("el => el.naturalWidth") == int(device)
    tab.goto((DOCS / "portal-navigation.html").as_uri())
    for link in ("catalog", "selected"):
        tab.locator(f'a[href="#{link}"]').click()
        suffix = "-375.png" if size == 320 else "-1366.png"
        expect(tab.locator("#capture")).to_have_attribute("src", "assets/portal-classroom/" + link + suffix)
        check_page(tab)
    for role, first in (("학생", "student-practice"), ("관리자", "admin"), ("교수자", "home")):
        tab.locator(f'#roles button[value="{role}"]').click()
        ready = "x=>document.getElementById('capture').src.includes('/'+x+'-')"
        tab.wait_for_function(ready, arg=first, timeout=2000)
        for value in tab.locator("#screens button").evaluate_all("a=>a.map(i=>i.value)"):
            tab.locator(f'#screens button[value="{value}"]').click()
            tab.wait_for_function(ready, arg=value, timeout=2000)
            expect(tab.locator("#review")).to_be_visible()
            check_page(tab)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        with browser.new_context(offline=True, locale="ko-KR") as context:
            tab = context.new_page()
            tab.set_default_timeout(5000)
            tab.on("pageerror", lambda e: errors.append(str(e)))
            tab.on("request", lambda r: errors.append(r.url) if not r.url.startswith("file:") else None)
            count = compare_tabs(tab)
            for size in (320, 1366):
                compare_images(tab, size)
        browser.close()
        assert count == 48 and not errors, errors[:2]
        print(f"Chrome {browser.version}: {count} tab layouts and both gallery sizes passed offline.")


if __name__ == "__main__":
    main()
