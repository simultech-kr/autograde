"""Compare the offline Ubuntu selection page to its independent catalog. Never print or write to the clipboard."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.delivery_signature.verify import _select
from scripts.qa_files import _read


RELEASE = "ac34029ae9c2"
WIDTHS = (320, 375, 768, 1024, 1280)
THEMES = ("light", "dark")
# Change only one input at a time. Test the previous result cannot survive either change.
CASES = (("amd64", "standard"), ("arm64", "standard"), ("arm64", "google"), ("amd64", "google"))
STUBS = """
window.probe = {copied: [], denied: false, prints: 0};
Object.defineProperty(navigator, 'clipboard', {value: {
    async writeText(text) {
        if (probe.denied) throw new DOMException('Denied for QA', 'NotAllowedError');
        probe.copied.push(text);
    }
}});
Object.defineProperty(document, 'execCommand', {value: () => false});
Object.defineProperty(window, 'print', {value: () => { probe.prints++; }});
"""


def fits(page):
    assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
        document.body.scrollWidth <= innerWidth && ['#order', '#request'].every(id => {
            const el = document.querySelector(id);
            return !el || !el.clientWidth || el.scrollWidth <= el.clientWidth + 1;
        })""")


def select(page, group, value):
    field = page.locator(f'input[type="radio"][name="{group}"][value="{value}"]')
    if not field.is_checked():
        label = page.locator("label").filter(has=field)
        if label.count() == 1:
            label.click()
        elif field.get_attribute("id") and not field.is_visible():
            page.locator(f'label[for="{field.get_attribute("id")}"]').click()
        else:
            field.check()
    assert field.is_checked()


def inspect(page, rows, output, theme, width):
    order, request = page.locator("#order"), page.locator("textarea#request")
    assert page.locator('input[type="radio"]:checked').count() == 0 and order.is_hidden()
    fits(page)
    if theme == "light":
        select(page, "arch", "amd64")
    else:
        select(page, "edition", "standard")
    assert order.is_hidden()
    fits(page)
    for index, (arch, edition) in enumerate(CASES):
        select(page, "arch", arch)
        select(page, "edition", edition)
        assert page.locator('input[type="radio"]:checked').count() == 2
        assert order.is_visible() and request.is_visible() and request.evaluate("el => el.readOnly")
        assert request.evaluate("el => el.scrollHeight <= el.clientHeight + 1 && el.scrollWidth <= el.clientWidth + 1")
        body, text = order.inner_text(), request.input_value()
        assert rows[index]["name"] in text and rows[index]["sha256"] in body
        assert all((row["name"] in body) == (i == index) for i, row in enumerate(rows))
        assert all(row["name"] not in text and row["sha256"] not in body + text
                   for i, row in enumerate(rows) if i != index)
        fits(page)
        if index == 2 and (width, theme) in ((375, "dark"), (1280, "light")):
            page.screenshot(path=output / f"choice-{width}.png", full_page=True)
        page.locator("#copy").click()
        assert page.evaluate("probe.copied.length") == index + 1
        assert page.evaluate("probe.copied.at(-1)") == text
        fits(page)
    page.evaluate("probe.denied = true")
    page.locator("#copy").click()
    assert page.evaluate("probe.copied.length") == len(rows)
    assert request.evaluate("""el => el === document.activeElement &&
        el.selectionStart === 0 && el.selectionEnd === el.value.length""")
    page.locator("#print").click()
    assert page.evaluate("probe.prints") == 1
    page.locator("#reset").click()
    assert page.locator('input[type="radio"]:checked').count() == 0
    assert order.is_hidden() and not request.input_value()
    fits(page)


def check(source, catalog, output):
    raw = _read(catalog / "delivery.json", 65536)
    html = _read(source, 1 << 20)
    assert len(json.loads(raw)["artifacts"]) == len(CASES)
    rows = [_select(raw, f"Autograde-Classroom-{RELEASE}-{ed}-{arch}.zip", "institution")
            for arch, ed in CASES]
    assert all(r["release"] == RELEASE for r in rows)
    assert not output.is_relative_to(catalog)
    output.mkdir(mode=0o700)
    errors = []
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            context = browser.new_context(offline=True, reduced_motion="reduce", service_workers="block")
            context.add_init_script(STUBS)
            uri = source.as_uri()
            context.on("request", lambda req: errors.append(req.resource_type) if req.url != uri else None)
            for theme in THEMES:
                for width in WIDTHS:
                    page = context.new_page()
                    page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
                    page.set_default_timeout(5000)
                    page.set_viewport_size(dict(width=width, height=900))
                    page.emulate_media(color_scheme=theme)
                    page.goto(uri)
                    assert page.evaluate("typeof probe === 'object' && navigator.clipboard.writeText instanceof Function")
                    inspect(page, rows, output, theme, width)
                    page.close()
            context.close()
            assert not errors, errors
        finally:
            browser.close()
    assert html == _read(source, 1 << 20) and raw == _read(catalog / "delivery.json", 65536)
    receipt = dict(passed=True, production_approved=False, synthetic=True, release=RELEASE, external_requests=0,
                   widths=WIDTHS, themes=THEMES, selections=len(CASES) * len(WIDTHS) * len(THEMES),
                   copy_mocked=True, print_mocked=True, selection_fallback=True, reset=True,
                   page_sha256=sha256(html).hexdigest(), catalog_sha256=sha256(raw).hexdigest())
    (output / "summary.json").write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("--page", "--catalog", "--output"):
        cli.add_argument(option, type=Path, required=True)
    args = cli.parse_args()
    if not __debug__ or not all(p.is_absolute() and p.resolve() == p for p in vars(args).values()):
        cli.error("Use absolute, direct paths with assertions enabled")
    os.umask(0o077)
    check(args.page, args.catalog, args.output)
