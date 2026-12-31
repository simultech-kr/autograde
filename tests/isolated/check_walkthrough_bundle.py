"""Verify the six-page reviewer package in offline Chrome, with no portal or web server."""

import argparse
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright


PAGES = ("START.html", "portal-navigation.html", "portal-section-menu.html",
         "portal-menu-fit.html", "portal-task-return.html", "first-class-55.html")
BAR = "div.reviewer-bar[role=navigation]"
WIDTHS = (320, 375, 640, 641, 720, 721, 768, 900, 1000, 1001, 1100, 1101, 1366, 1920)
THEMES = ("light", "dark")


def local_file(root, url):
    target = urlsplit(url)
    if target.scheme != "file" or target.netloc:
        return False
    path = Path(unquote(target.path)).resolve()
    return path.is_relative_to(root) and path.is_file()


def inspect(page, root, current):
    """Check each linked file and wait for the actual decoded images, including dynamically selected ones."""
    data = page.evaluate("""async bar => {
        const nav = document.querySelector(bar);
        const links = Array.from(nav.querySelectorAll('a'));
        const images = Array.from(document.images);
        await Promise.all(images.map(img => img.decode()));
        const rect = el => {
            const {x,y,width,height} = el.getBoundingClientRect();
            return [x+scrollX,y+scrollY,width,height].map(v => Math.round(v*100)/100);
        };
        return {
            links: links.map(a=>[a.href, a.innerText.trim(), a.getAttribute('aria-current')]),
            geometry: [nav,...links].map(rect),
            clipped: links.some(a=>a.clientWidth+1<a.scrollWidth || a.clientHeight+1<a.scrollHeight),
            overflow: document.documentElement.scrollWidth-innerWidth,
            files: [...document.querySelectorAll('a[href],link[rel=stylesheet]')].map(el=>el.href),
            images: images.map(img=>[img.currentSrc, img.naturalWidth > 0 && !!img.alt.trim()]),
        };
    }""", BAR)
    where = (current, page.viewport_size["width"])
    assert [x[0] for x in data["links"]] == [(root / name).as_uri() for name in PAGES], where
    assert [x[2] for x in data["links"]] == ["page" if name == current else None for name in PAGES], where
    assert all(x[1] for x in data["links"]), where
    assert not data["clipped"] and not data["overflow"], (where, data["clipped"], data["overflow"])
    assert all(x >= 0 and x+w <= where[1] + 0.01 and w >= 44 and h >= 44
               for x, y, w, h in data["geometry"]), (where, data["geometry"])
    for url in set(data["files"]):
        assert local_file(root, url), (current, url)
    assert all(ok and local_file(root, src) for src, ok in data["images"]), where
    if current != PAGES[-1]:
        assert data["images"], where
    return data


def layouts(page, root, out):
    references = {}
    labels = None
    files = set()
    count = 0
    for name in PAGES:
        page.goto((root / name).as_uri())
        expect(page.locator(BAR)).to_have_count(1)
        for width, theme in product(WIDTHS, THEMES):
            page.set_viewport_size({"width": width, "height": 844 if width < 900 else 900})
            page.emulate_media(color_scheme=theme)
            data = inspect(page, root, name)
            files.update(data["files"])
            current = [x[1] for x in data["links"]]
            if labels is None:
                labels = current
            assert labels == current, (name, current)
            expected = references.setdefault(width, data["geometry"])
            assert expected == data["geometry"], (name, width, theme, expected, data["geometry"])
            count += 1
    for width, height, theme, label in ((1366, 900, "light", "desktop"), (375, 844, "dark", "mobile")):
        page.set_viewport_size({"width": width, "height": height})
        page.emulate_media(color_scheme=theme)
        page.goto((root / PAGES[0]).as_uri())
        inspect(page, root, PAGES[0])
        page.screenshot(path=out / f"overview-{label}.png", full_page=True)
    return count, len(files)


def keyboard(page, root):
    """Tab through each menu, follow a different page and come back to its active item."""
    count = 0
    for width in (375, 1366):
        page.set_viewport_size({"width": width, "height": 844})
        for i, source in enumerate(PAGES):
            page.goto((root / source).as_uri())
            links = page.locator(BAR + " a")
            for position in range(len(PAGES)):
                page.keyboard.press("Tab")
                item = links.nth(position)
                expect(item).to_be_focused()
                assert item.evaluate("a=>a.matches(':focus-visible') && getComputedStyle(a).outlineStyle !== 'none'")
            target = (i + 1) % len(PAGES)
            links.nth(target).press("Enter")
            expect(page).to_have_url((root / PAGES[target]).as_uri())
            expect(links.nth(target)).to_have_attribute("aria-current", "page")
            page.go_back()
            expect(page).to_have_url((root / source).as_uri())
            expect(links.nth(i)).to_have_attribute("aria-current", "page")
            count += 1
    return count


def gallery(page, root):
    """Exercise each selector and require the image link to follow the chosen screenshot."""
    visited = set()
    targets = set()
    cases = 0
    geometry = None

    def verify(index, expected):
        nonlocal cases, geometry
        state = inspect(page, root, PAGES[index])
        if geometry is None:
            geometry = state["geometry"]
        assert state["geometry"] == geometry, (index, expected)
        pics = {Path(urlsplit(url).path).name for url, _ in state["images"]}
        assert set(expected) <= pics, (index, expected, pics)
        visited.update(url for url, _ in state["images"])
        targets.update(state["files"])
        cases += 1

    def open_page(index):
        page.goto((root / PAGES[index]).as_uri())

    open_page(1)
    for role in ("관리자", "교수자", "학생"):
        button = page.locator(f'#roles button[value="{role}"]')
        button.press("Enter")
        expect(button).to_have_attribute("aria-pressed", "true")
        screens = page.locator("#screens button").evaluate_all("els=>els.map(e=>e.value)")
        assert screens
        for screen, size in product(screens, ("1366", "375")):
            selected = page.locator(f'#screens button[value="{screen}"]')
            selected.press("Enter")
            expect(selected).to_have_attribute("aria-pressed", "true")
            page.locator(f'#sizes button[value="{size}"]').press("Enter")
            verify(1, [f"{screen}-{size}.png"])
            assert page.evaluate("document.querySelector('#original').href === document.querySelector('#capture').src")

    open_page(0)
    for step in ("login", "accounts", "history"):
        page.locator(f'.steps a[href="#{step}"]').press("Enter")
        links = page.locator(f'.shots[data-section="{step}"] a')
        expect(links.first).to_be_visible()
        for link in links.all():
            link.press("Enter")
            expect(link).to_have_attribute("aria-current", "page")
            verify(0, [Path(link.get_attribute("data-image")).name])
            assert page.evaluate("document.querySelector('#original').href === document.querySelector('#capture').src")

    open_page(2)
    for mode in ("course", "next"):
        page.locator(f'[name=mode][value="{mode}"]').check()
        verify(2, [f"{mode}-{suffix}.png" for suffix in ("before", "active-1366", "archived-1366")])
    for device, phase in product(("1366", "375"), ("ready", "checking")):
        page.locator(f'[name=device][value="{device}"]').check()
        page.locator(f'[name=phase][value="{phase}"]').check()
        verify(2, [f"{phase}-{device}.png"])
        assert page.evaluate("document.querySelector('#shell').href === document.querySelector('#shell img').src")

    open_page(3)
    for name, state in product(("faculty", "practice", "materials", "long-course"), ("before", "after")):
        link = page.locator(f'nav a[href="#{name}"]')
        link.press("Enter")
        expect(link).to_have_attribute("aria-current", "page")
        page.locator(f'button[data-state="{state}"]').press("Enter")
        expect(page.locator("#shot")).to_have_attribute("src", f"assets/menu-fit/{state}/{name}.png")
        verify(3, [name + ".png"])
        assert page.evaluate("document.querySelector('#full').href === document.querySelector('#shot').src")

    open_page(4)
    for anchor in ("menu", "align", "back", "room", "student"):
        page.locator(f'header a[href="#{anchor}"]').press("Enter")
        expect(page.locator("#" + anchor)).to_be_in_viewport()
    verify(4, ["receipt-1366.png", "returned-1366.png", "assignment-375.png"])

    open_page(5)
    for role, method in product(("teacher", "student", "operator"), ("portal", "google")):
        page.locator(f'nav a[href="#{role}"]').press("Enter")
        page.locator("#method").select_option(method)
        expect(page.locator("article:visible")).to_have_attribute("id", role)
        expect(page.locator("article:visible .method-name")).to_have_text(
            "학번·비밀번호" if method == "portal" else "Google 계정")
        verify(5, [])
    # Alternate originals (including 320px and dark mode) are links, not inline images.
    originals = {url for url in targets if url.endswith(".png")} - visited
    for url in sorted(originals):
        page.goto(url)
        page.locator("img").evaluate("img => img.decode()")
    assert visited | originals == {p.as_uri() for p in (root / "assets").rglob("*.png")}
    return cases, len(visited), len(originals), targets


def run(root, out):
    errors = []
    requests = set()
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(offline=True, service_workers="block")
        context.on("request", lambda req: requests.add(req.url) if local_file(root, req.url)
                   else errors.append("Outside preview: " + req.url))
        page = context.new_page()
        page.set_default_timeout(4000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        checks, links = layouts(page, root, out)
        rounds = keyboard(page, root)
        cases, images, originals, targets = gallery(page, root)
        assert not errors, errors
        summary = dict(chrome=browser.version, pages=len(PAGES), widths=WIDTHS, themes=THEMES,
                       layouts=checks, keyboard_round_trips=rounds, gallery_states=cases,
                       inline_images=images, linked_originals=originals, images_decoded=images+originals,
                       initial_link_targets=links, gallery_link_targets=len(targets), local_urls=len(requests),
                       offline=True, external_requests=0, page_errors=0, horizontal_overflow=0,
                       navigation_shifts=0, overview_captures=2)
        browser.close()
    return json.dumps(summary, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if args.output.exists() or args.output.is_symlink() or args.output.resolve().is_relative_to(root):
        parser.error("--output must be a new directory outside the preview")
    if not all(local_file(root, (root / name).as_uri()) for name in PAGES):
        parser.error("missing or invalid preview pages")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as scratch:
        work = Path(scratch) / "output"
        work.mkdir()
        result = run(root, work)
        (work / "report.json").write_text(result + "\n", encoding="utf-8")
        work.rename(args.output)
    print(result)


if __name__ == "__main__":
    main()
