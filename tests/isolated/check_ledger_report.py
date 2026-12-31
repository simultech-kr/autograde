"""Check an exported synthetic supplier ledger with a replacement pair and all four states."""
from hashlib import sha256
from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright


WIDTHS = (320, 390, 768, 1280)
THEMES = ("light", "dark")


def _responsive(page):
    for width in WIDTHS:
        page.set_viewport_size(dict(width=width, height=900))
        colors = set()
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            colors.add(page.evaluate("getComputedStyle(document.body).color"))
            assert page.evaluate("""() => {
              if (document.documentElement.scrollWidth > innerWidth) return false;
              for (const el of document.querySelectorAll("button,input,h1,h2,dialog,dt,dd,p,footer,small")) {
                const rect = el.getBoundingClientRect();
                if (!rect.width) continue;
                if (rect.left < -1 || rect.right > innerWidth + 1) return false;
                // Native search fields scroll long user input inside the control.
                if (!el.matches("input") && el.scrollWidth > el.clientWidth + 1) return false;
                if (el.matches("button,input") && rect.height < 44) return false;
              }
              return true;
            }"""), (width, theme)
        assert len(colors) == len(THEMES)
    return len(WIDTHS) * len(THEMES)


def _exercise(page):
    filters = page.locator("#filters button")
    counts = {item.get_attribute("data-key"): int(item.locator("strong").inner_text().replace(",", ""))
              for item in filters.all()}
    assert set(counts) == {"all", "active", "draft", "cancelled", "replaced"}
    assert min(counts.values()) > 0 and sum(counts.values()) == counts["all"] * 2
    rows = page.locator("#results button")
    expect(rows).to_have_count(min(20, counts["all"]))
    if counts["all"] > 20:
        page.locator("#next").press("Enter")
        expect(rows.first).to_be_focused()
        page.locator("#prev").press("Enter")
    query = page.locator("#query")
    query.fill("일치 없음")
    expect(page.locator("#empty")).to_be_visible()
    expect(rows).to_have_count(0)
    page.locator("#reset").press("Enter")
    expect(query).to_be_focused()
    expect(query).to_have_value("")
    for key in ("active", "draft", "cancelled", "replaced"):
        item = page.locator(f"#filters button[data-key={key}]")
        item.press("Space")
        expect(item).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#count")).to_contain_text(f"{counts[key]:,}건")
        expect(rows).to_have_count(min(20, counts[key]))
        expect(page.locator(f"#results [data-state={key}]")).to_have_count(min(20, counts[key]))
    ident = rows.first.locator("span:nth-child(2)")
    order, institution = ident.locator("small").inner_text(), ident.locator("b").inner_text()
    assert re.fullmatch("ORD-[0-9A-Z]{12,24}", order)
    assert re.fullmatch("ORG-[0-9A-Z]{12,24}", institution)
    page.locator("#reset").press("Enter")
    query.fill(institution.lower())
    assert rows.count() >= 2
    assert set(rows.locator("span:nth-child(2) b").all_inner_texts()) == {institution}
    query.fill(order.lower())
    expect(rows).to_have_count(1)
    rows.first.press("Enter")
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#close")).to_be_focused()
    expect(page.locator("#identity b")).to_have_text(order)
    expect(page.locator("#history li").first).to_contain_text("OP-")
    expect(page.locator("#facts")).to_contain_text(institution)
    layouts = _responsive(page)
    jump = page.locator("#chain button").filter(has_text="새 번호")
    successor = jump.locator("b").inner_text()
    assert successor != order
    jump.press("Enter")
    expect(page.locator("#identity b")).to_have_text(successor)
    expect(page.locator("#chain")).to_contain_text(order)
    page.keyboard.press("Escape")
    expect(page.locator("#detail")).to_be_hidden()
    expect(rows.first).to_be_focused()
    expect(query).to_have_value(order.lower())
    return layouts


def check(path: Path, screenshot: Path | None = None) -> dict:
    if not __debug__:
        raise RuntimeError("검사를 위해 Python 최적화 설정을 해제하세요.")
    url = path.resolve(strict=True).as_uri()
    events, image = [], None
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                      reduced_motion="reduce", locale="ko-KR")
        context.set_default_timeout(4000)
        context.on("request", lambda req: events.append("resource") if req.url != url else None)
        context.on("weberror", lambda _: events.append("error"))
        context.on("console", lambda msg: events.append("console") if msg.type == "error" else None)
        page = context.new_page()
        page.on("websocket", lambda _: events.append("socket"))
        page.on("download", lambda _: events.append("download"))
        page.goto(url)
        expect(page.locator("html")).to_have_attribute("lang", "ko")
        expect(page.locator("h1")).to_have_text("기관별 발급 대장")
        expect(page.locator("#registry")).to_be_visible()
        expect(page.locator("footer")).to_contain_text("판매·운영 승인")
        expect(page.locator("iframe,object,form,link,base,[src],[href]")).to_have_count(0)
        assert not re.search("[a-f0-9]{64}", page.locator("main").inner_text())
        layouts = _responsive(page)
        if screenshot:
            page.emulate_media(color_scheme="light")
            image = page.screenshot(full_page=True, animations="disabled")
        layouts += _exercise(page)
        assert page.url == url and len(context.pages) == 1 and not context.cookies()
        assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
            !(await indexedDB.databases()).length && !(await caches.keys()).length""")
        context.close()
    assert not events, events
    if screenshot:
        assert image
        with screenshot.open("xb") as out:
            out.write(image)
    return dict(passed=True, chrome=version, widths=WIDTHS, themes=THEMES, layouts=layouts,
                external_requests=0, browser_errors=0, offline=True, client_storage_empty=True,
                production_approved=False, screenshot_sha256=sha256(image).hexdigest() if image else None)
