"""Run the standalone Python faculty lesson in offline Chrome with a simulated clipboard."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


VIEWPORTS = ((1366, 850, "light"), (320, 800, "dark"))
SCORES = (71, 72, 69, 70, 70, 75)


def track(scores):
    """Compute current and longest consecutive passes independently of the displayed counts."""
    now = best = 0
    result = []
    for score in scores:
        now = now + 1 if score >= 70 else 0
        best = max(now, best)
        result.append((now, best))
    return result


def exercise(page, capture):
    explore = page.locator("#explore")
    expect(explore).to_be_visible()
    step = page.locator("#trace-next")
    toggle = page.locator("#score-toggle")
    reset = page.locator("#trace-reset")

    def summaries(values):
        expect(page.locator("#scores li")).to_have_text(list(map(str, values)))
        expected = "통과" if values[2] == 70 else "미통과"
        expect(page.locator("#scores li").nth(2)).to_have_attribute("aria-label", f"3번째 {values[2]}점 · {expected}")
        expect(page.locator("#score-count")).to_have_text(str(sum(score >= 70 for score in values)))
        expect(page.locator("#score-best")).to_have_text(str(track(values)[-1][1]))

    def trace(now, best):
        expect(page.locator("#trace-now")).to_have_text(str(now))
        expect(page.locator("#trace-best")).to_have_text(str(best))

    current = page.locator('#scores li[aria-current="step"]')

    def run(values):
        expect(current).to_have_count(0)
        trace(0, 0)
        for i, (now, best) in enumerate(track(values), 1):
            expect(step).to_be_enabled()
            step.click()
            trace(now, best)
            expect(current).to_have_count(1)
            expect(current).to_have_text(str(values[i-1]))
            expect(page.locator("#trace-state")).to_contain_text(f"{i} / 6")
            if i == 3:
                capture("trace-third-" + str(values[2]), explore)
        expect(step).to_be_disabled()
        capture("trace-complete-" + str(values[2]), explore)

    summaries(SCORES)
    capture("explore", explore)
    run(SCORES)
    toggle.click()
    changed = (*SCORES[:2], 70, *SCORES[3:])
    summaries(changed)
    run(changed)
    toggle.click()
    summaries(SCORES)
    trace(0, 0)
    toggle.click()
    step.click()
    trace(1, 1)
    reset.click()
    summaries(SCORES)
    trace(0, 0)
    expect(step).to_be_enabled()
    expect(current).to_have_count(0)


def check_snippet(page, slide, field_id, expected):
    field = slide.locator("#" + field_id)
    expect(field).to_be_hidden()
    slide.locator("summary").click()
    expect(field).to_be_visible()
    assert field.input_value().startswith(expected) and field.evaluate("field => field.readOnly")
    button = slide.locator(f'button[data-copy="{field_id}"]')
    # Both the denied and the successful branches run without touching the system clipboard.
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {configurable:true, value:undefined})")
    button.click()
    expect(field).to_be_focused()
    assert field.evaluate("f => f.selectionStart === 0 && f.selectionEnd === f.value.length")
    page.evaluate("""Object.defineProperty(navigator, 'clipboard', {
      configurable:true, value: {writeText:async value => {window.testCopy = value}}
    })""")
    button.click()
    assert page.evaluate("window.testCopy") == field.input_value()
    page.keyboard.press("Escape")
    expect(field).to_be_hidden()


def lesson(page, url, capture):
    page.set_default_timeout(5000)
    page.add_init_script("Object.defineProperty(navigator, 'clipboard', {configurable:true, value:undefined})")
    page.goto(url)
    expect(page.locator("nav button")).to_have_count(6)
    expect(page.locator(".tour figure img")).to_have_count(6)
    page.wait_for_function("""[...document.querySelectorAll('.tour figure img')].every(
      img => img.src.startsWith('data:image/png;base64,') && img.complete && img.naturalWidth > 0)""")
    expect(page.locator("#prev")).to_be_disabled()
    expect(page.locator("#revision")).to_be_hidden()
    capture("start")

    def follow(link):
        href = link.get_attribute("href")
        link.click()
        assert page.url == url + href
        expect(page.locator(href)).to_be_visible()

    for link in page.locator("a[href]").all():
        href = link.get_attribute("href")
        assert re.fullmatch(r"#[a-zA-Z][\w-]*", href), href
        expect(page.locator(href)).to_have_count(1)
    expect(page.locator("header a")).to_have_count(3)
    follow(page.locator('header a[href="#explore"]'))
    exercise(page, capture)
    follow(page.locator('header a[href="#class-tour"]'))
    for index, button in enumerate(page.locator("nav button").all(), 1):
        button.click()
        expect(button).to_have_attribute("aria-current", "step")
        slide = page.locator(".tour:visible")
        expect(slide).to_have_count(1)
        expect(slide).to_contain_text(f"{index:02d} / 06")
        capture(f"slide-{index}", slide)
        if index == 3:
            check_snippet(page, slide, "attempt", "    total")
        if index == 5:
            check_snippet(page, slide, "revision", "    run")
        slide.locator("figure button").click()
        modal = page.locator("dialog")
        expect(modal).to_be_visible()
        page.wait_for_function("document.querySelector('#full img').naturalWidth > 0")
        assert page.evaluate("""document.querySelector('#full img').src ===
          document.querySelector('.tour:not([hidden]) figure img').src""")
        if index == 4:
            capture("hint-zoom")
            modal.locator("#close").click()
        else:
            page.keyboard.press("Escape")
        expect(modal).to_be_hidden()
    expect(page.locator("#next")).to_be_disabled()
    follow(page.locator(".tour:visible a"))
    page.locator("#prev").click()
    page.locator(".tour:visible summary").click()
    expect(page.locator("#revision")).to_be_visible()
    page.locator("#next").click()
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".tour:visible #revision")).to_have_count(1)
    expect(page.locator("#revision")).to_be_hidden()
    page.keyboard.press("ArrowRight")
    expect(page.locator(".tour:visible")).to_contain_text("코드 비교")
    page.locator("#prev").click()
    page.locator(".tour:visible summary").click()
    follow(page.locator('header a[href="#measurement"]'))
    expect(page.locator("#revision")).to_be_hidden()
    rows = page.locator('#measurement tbody tr')
    expect(rows).to_have_count(4)
    inputs = Path(__file__).resolve().parents[2] / "scripts/distribution_inputs/classroom-4944"
    for index, (edition, label) in enumerate((("standard", "표준판"), ("google", "Google 연동판"))):
        for offset, count in enumerate((4, 8)):
            record = json.loads((inputs / f"workers{count}" / edition / "report.json").read_bytes())
            data = record["runs"][0]["web_capacity"]
            row = rows.nth(2 * index + offset)
            expect(row.locator("th")).to_have_text(label)
            expect(row.locator("td")).to_have_text([f"{count}개"] + [
                f"{data[w + '_visible_seconds']['max']:.3f}초" for w in ("first", "final")])
    capture("measured", page.locator("#measurement"))
    follow(page.locator('#measurement a[href="#explore"]'))


def check(browser, url, screens):
    captures = []
    for width, height, theme in VIEWPORTS:
        with browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1,
                                 offline=True, service_workers="block", locale="ko-KR",
                                 color_scheme=theme, accept_downloads=False) as context:
            errors = []
            context.on("weberror", lambda error: errors.append(str(error.error)))

            def local_only(route):
                if route.request.url.split("#", 1)[0] == url:
                    route.continue_()
                else:
                    errors.append("unexpected resource " + route.request.url[:100])
                    route.abort()

            context.route("**/*", local_only)
            page = context.new_page()
            page.on("console", lambda msg: errors.append(msg.text[:100]) if msg.type == "error" else None)

            def capture(label, part=None):
                if part:
                    part.evaluate("el => el.scrollIntoView({block:'start', behavior:'instant'})")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, label)
                if screens:
                    name = f"{label}-{width}-{theme}.png"
                    page.screenshot(path=screens / name, animations="disabled")
                    captures.append(name)

            lesson(page, url, capture)
            assert len(context.pages) == 1 and not context.cookies() and not errors, errors
    return dict(ok=True, production_approved=False, chrome=browser.version, viewports=VIEWPORTS,
                slides=6, trace_69=track(SCORES), trace_70=track((*SCORES[:2], 70, *SCORES[3:])),
                external_requests=0, clipboard="simulated and denied", screenshots=captures)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("html", type=Path)
    parser.add_argument("--sha256", help="Require this exact SHA-256 before opening the document")
    parser.add_argument("--screens", type=Path, help="New directory for verified captures")
    args = parser.parse_args()
    if (not __debug__ or not sys.flags.isolated or args.html.is_symlink() or not args.html.is_file()
            or args.html.stat().st_size > 12 << 20 or args.html.suffix != ".html"):
        parser.error("Use isolated Python (-IB) with one local faculty HTML document")
    data = args.html.read_bytes()
    digest = sha256(data).hexdigest()
    if args.sha256 is not None and args.sha256 != digest:
        parser.error("The document differs from the reviewed file")
    if args.screens and (args.screens.exists() or args.screens.is_symlink()):
        parser.error("Give a new directory for screenshots")
    with TemporaryDirectory(prefix="Python 교수자 ", dir=args.screens.parent if args.screens else None) as tmp:
        root = Path(tmp).resolve()
        local = root / "강의 시연.html"
        local.write_bytes(data)
        screens = root / "screens" if args.screens else None
        if screens:
            screens.mkdir(mode=0o700)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            result = check(browser, local.as_uri(), screens)
        if screens:
            screens.rename(args.screens)
        print(json.dumps(dict(result, sha256=digest), ensure_ascii=False))


if __name__ == "__main__":
    main()
