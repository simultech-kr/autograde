"""Offline Chrome check. Run with Python + Playwright and locally installed Chrome."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs/testing/portal-accounts.html"
ASSETS = PAGE.parent / "assets/faculty-accounts"
WIDTHS = (320, 390, 391, 640, 720, 721, 768, 1000, 1001, 1101, 1366, 1920)
THEMES = ("light", "dark")
TOP = ("로그인", "계정·분반", "관리 이력", "수업 메뉴", "학생 화면")
SCENES = {
    "login": {"login": "login-1366", "mobile": "login-390", "retry": "confirm-retry-390",
              "password": "password-retry-1366"},
    "accounts": {"accounts": "accounts"},
    "history": {"history": "grants-1366", "cards": "grants-390", "all": "history-1366"},
}


def validate_media():
    pins = {name: digest for digest, name in
            (row.split() for row in (ASSETS / "SHA256SUMS").read_text().splitlines())}
    files = {name + ".png" for group in SCENES.values() for name in group.values()}
    for name in files:
        assert sha256((ASSETS / name).read_bytes()).hexdigest() == pins[name], name
    return len(files)


def select(page, selector):
    link = page.locator(selector)
    link.focus()
    page.keyboard.press("Enter")
    expect(link).to_have_attribute("aria-current", "page")
    expect(link).to_be_focused()
    assert link.evaluate("a => a.matches(':focus-visible') && getComputedStyle(a).outlineWidth !== '0px'")


def state(page, step, scene):
    expect(page.locator('section:visible')).to_have_attribute("data-step", step)
    expect(page.locator('.steps [aria-current]')).to_have_attribute("href", "#" + step)
    expect(page.locator('.shots:visible')).to_have_attribute("data-section", step)
    expect(page.locator('.shots [aria-current]')).to_have_attribute("data-view", scene)
    expect(page.locator('.shots:visible a')).to_have_count(len(SCENES[step]))
    for retry in ("retry", "password"):
        assert page.locator("#" + retry + "-tip").is_visible() == (scene == retry)
    image = (ASSETS / (SCENES[step][scene] + ".png")).as_uri()
    assert page.locator("#original").evaluate("a => a.href") == image
    assert page.locator("#capture").evaluate("""async img => {
        await img.decode();
        return img.alt && img.naturalWidth && img.currentSrc;
    }""") == image
    geometry = page.evaluate("""() => {
        const links = Array.from(document.querySelectorAll('a')).filter(a=>a.getClientRects().length);
        const rect = a=>a.getBoundingClientRect();
        const good = links.every(a=>rect(a).height >= 44 && rect(a).width >= 44 &&
            rect(a).x >= 0 && rect(a).right <= innerWidth && a.scrollWidth <= a.clientWidth + 1);
        const menu = Array.from(document.querySelectorAll('nav a'), a=>{
            const {x,y,width,height}=rect(a);
            return [x+scrollX,y+scrollY,width,height];
        });
        return {menu,good,overflow:document.documentElement.scrollWidth - innerWidth};
    }""")
    assert geometry["overflow"] == 0 and geometry["good"], (step, scene, geometry)
    return geometry["menu"]


def layouts(page, out):
    count = 0
    for theme in THEMES:
        page.emulate_media(color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 844 if width < 1000 else 768})
            page.goto(PAGE.as_uri())
            assert page.locator("nav a").count() == len(TOP)
            for name in TOP:
                expect(page.get_by_role("link", name=name, exact=True)).to_be_visible()
            menu = None
            for step, shots in SCENES.items():
                select(page, f'.steps a[href="#{step}"]')
                for scene in shots:
                    select(page, f'.shots a[data-view="{scene}"]')
                    current = state(page, step, scene)
                    if menu is None:
                        menu = current
                    assert current == menu, (theme, width, scene, current, menu)
                    if (theme, width, scene) in {
                        ("light", 1366, "login"), ("light", 1366, "history"),
                        ("dark", 390, "retry"), ("dark", 320, "accounts"), ("dark", 390, "cards")
                    }:
                        page.screenshot(path=out / f"{scene}.png", full_page=True)
                    count += 1
    return count


def navigation(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(PAGE.as_uri())
    for name in TOP:
        page.keyboard.press("Tab")
        expect(page.get_by_role("link", name=name, exact=True)).to_be_focused()
    for step in ("accounts", "history", "login"):
        page.locator("section:visible .next").press("Enter")
        expect(page.locator(f'.steps a[href="#{step}"]')).to_be_focused()
        state(page, step, step)
    select(page, '[data-view="retry"]')
    expect(page.locator("#retry-tip")).to_contain_text("6자리")
    select(page, '[data-view="password"]')
    expect(page.locator("#password-tip")).to_contain_text("입력칸")
    page.go_back()
    state(page, "login", "retry")
    page.go_forward()
    state(page, "login", "password")
    page.goto(PAGE.as_uri() + "#cards")
    page.reload()
    state(page, "history", "cards")
    page.goto(PAGE.as_uri() + "#unknown")
    state(page, "login", "login")
    with page.expect_popup() as opened:
        page.locator("#original").press("Enter")
    original = opened.value
    expect(original).to_have_url((ASSETS / "login-1366.png").as_uri())
    assert original.evaluate("window.opener === null")
    original.close()
    for label, target, selector in (
        ("수업 메뉴", "portal-section-menu.html#access", "#shell img"),
        ("학생 화면", "portal-menu-fit.html#practice", "#shot"),
    ):
        page.get_by_role("link", name=label, exact=True).press("Enter")
        expect(page).to_have_url(PAGE.parent.as_uri() + "/" + target)
        if label == "학생 화면":
            expect(page.locator("nav [aria-current]")).to_have_text("실습 과제")
        else:
            expect(page.locator("#access")).to_contain_text("교수자 권한")
        page.locator(selector).evaluate("img => img.decode()")
        page.go_back()
        state(page, "login", "login")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build/account55/walkthrough")
    out = parser.parse_args().output
    out.mkdir(parents=True, exist_ok=True)
    images = validate_media()
    errors = []
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(offline=True, service_workers="block")
        context.on("request", lambda req: None if req.url.startswith(PAGE.parent.as_uri() + "/")
                   else errors.append(req.url))
        page = context.new_page()
        page.set_default_timeout(4000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        count = layouts(page, out)
        navigation(page)
        assert not errors, errors
        summary = dict(chrome=browser.version, page=PAGE.name, sha256=sha256(PAGE.read_bytes()).hexdigest(),
                       widths=WIDTHS, themes=THEMES, layouts=count, screenshots=images,
                       offline=True, external_requests=0, overflow=0, moved_navigation=0,
                       keyboard=True, deep_link=True, back_forward=True, linked_examples=2)
        browser.close()
    report = json.dumps(summary, indent=2, ensure_ascii=False)
    (out / "report.json").write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
