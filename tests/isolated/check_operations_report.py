"""Rehearse the current grading diagnostic in offline Chrome using only synthetic aggregates."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_grading_report as previous
from scripts.grading_check import report
from scripts.operations_check import profile
from scripts.operations_check.guidance import PHASES
from scripts.qa_files import _cli_path

RELEASE = "e27cbae6b282"
# Exercise both sides of the 32, 50 and 58 rem breakpoints.
WIDTHS = tuple(sorted((*previous.WIDTHS, 513, 801, 928, 929)))
KEYBOARD_WIDTHS = (320, 1366)


def _examples():
    profile.activate()
    assert len(PHASES) == 14 and len(report._EVENTS) == 24
    assert all(report._EVENTS[key] == value for key, value in PHASES.items())
    examples = previous._examples()
    for row, _, _ in examples.values():
        row.update(release=RELEASE, events={**dict.fromkeys(PHASES, 0), **row["events"]})
        assert row["events"].keys() == report._EVENTS.keys()
    course = examples["course"][0]
    course["events"].update(sandbox_create_failed=0, fixed_stdio_execution_timeout=1,
                            runner_image_digest_mismatch=1)
    site = examples["site"][0]
    site.update(edition="google", status="interrupted", events=dict.fromkeys(report._EVENTS, 1))
    site["counts"].update(sandbox_execution_failed=24, latest=23)
    examples["site"] = site, "채점 중단 24건", "bundle_runner_image_inspect_output_limit"
    receipt = previous._one(sandbox_execution_failed=1, latest=1)
    receipt.update(release=RELEASE, status="interrupted", log="complete", events=dict.fromkeys(report._EVENTS, 0))
    receipt["events"]["fixed_stdio_execution_output_limit"] = 1
    examples["receipt"] = receipt, "채점 중단 1건", "bundle_fixed_stdio_execution_output_limit"
    return examples


def _verify_hints(page, row):
    """Check the ordering, label, count, exact code and advice against the terminal handoff."""
    plain = report.describe(row)
    assert RELEASE in plain
    expected = []
    for phase, (label, advice) in report._EVENTS.items():
        count = row["events"][phase]
        if not count:
            continue
        code = "" if phase in ("unknown", "ambiguous") else "bundle_" + phase
        title = f"{label} {count:,}건"
        assert title + (f" [{code}]" if code else "") + "  " + advice in plain
        expected.append([title, code, advice])
    observed = page.locator("#events li").evaluate_all("""items => items.map(item => [
        item.querySelector('strong').textContent, item.querySelector('code')?.textContent ?? '',
        item.querySelector('span').textContent])""")
    assert observed == expected
    assert page.locator("a").evaluate_all("a => a.map(el=>el.getAttribute('href'))") == ["#events", "#actions"]
    expect(page.locator("script,iframe,form,object,link,img,[src],[srcset]")).to_have_count(0)
    expect(page.locator(".byline")).to_contain_text(RELEASE)


def _fits(page, *, printing=False):
    # Include inline advice and wrapped codes. The original layout probe checks block widths.
    fits = page.evaluate("""printing => [...document.querySelectorAll('li')].every(row => {
        if (printing && getComputedStyle(row).breakInside !== 'avoid') return false;
        const box = row.getBoundingClientRect();
        return [...row.querySelectorAll('strong,code,span')].every(el => {
            const range = document.createRange();
            range.selectNodeContents(el);
            return [...range.getClientRects()].every(rect =>
                rect.left >= box.left-1 && rect.right <= box.right+1 &&
                rect.top >= box.top-2 && rect.bottom <= box.bottom+2);
        });
    })""", printing)
    assert fits, (page.url, page.viewport_size, printing)


def _exercise(page, url, example, *, capture=False):
    row, title, marker = example
    page.goto(url)
    expect(page.locator("h1")).to_have_text(title)
    expect(page.locator("main")).to_contain_text(marker)
    _verify_hints(page, row)
    ratios, images = [], {}
    for width, theme in product(WIDTHS, previous.THEMES):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(media="screen", color_scheme=theme)
        layout = page.evaluate(previous._LAYOUT)
        assert layout["fits"] and layout["dark"] == (theme == "dark"), (url, width, theme)
        assert layout["contrast"] >= 4.5, (url, width, theme, layout)
        ratios.append(layout["contrast"])
        _fits(page)
        assert page.locator("nav a").evaluate_all("links=>links.every(el=>el.clientHeight >= 44)")
        if width >= 1024:
            assert page.locator("code").evaluate_all(
                "els=>els.every(el=>el.clientHeight <= parseFloat(getComputedStyle(el).lineHeight)+1)"), (url, width)
        if capture and (width, theme) in ((1366, "light"), (390, "dark")):
            images[theme] = page.screenshot(full_page=True)
    for width in KEYBOARD_WIDTHS:
        page.set_viewport_size({"width": width, "height": 740})
        page.emulate_media(media="screen", color_scheme="dark" if width == 320 else "light")
        page.goto("about:blank")
        page.goto(url)
        previous._keyboard(page)
    pages = previous._print(page)
    _fits(page, printing=True)
    _verify_hints(page, row)
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    return pages, ratios, images


def check(screens=None):
    if screens:
        assert screens.parent.resolve(strict=True) == screens.parent and not os.path.lexists(screens)
    examples = _examples()
    hashes, printed, images, ratios, errors = {}, {}, {}, [], []
    with TemporaryDirectory(prefix="operations-report-") as tmp:
        work = Path(tmp).resolve(strict=True)
        urls = {}
        for key, (row, _, _) in examples.items():
            dest = work / (key + ".html")
            raw = report.render(row).encode()
            dest.write_bytes(raw)
            hashes[key] = sha256(raw).hexdigest()
            urls[key] = dest.as_uri()

        def allow(request):
            return request.url.partition("#")[0] in urls.values()

        with patch.dict(os.environ, TMPDIR=str(work)), sync_playwright() as pw:
            with pw.chromium.launch(channel="chrome", chromium_sandbox=True, downloads_path=work) as browser:
                chrome = browser.version
                context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                              locale="ko-KR")
                context.set_default_timeout(5000)
                context.route("**/*", lambda r: r.continue_() if allow(r.request) else r.abort())
                context.on("request", lambda r: None if allow(r) else errors.append("request"))
                context.on("weberror", lambda _: errors.append("script"))
                context.on("console", lambda m: errors.append("console") if m.type == "error" else None)
                for name, example in examples.items():
                    page = context.new_page()
                    pages, contrast, captures = _exercise(page, urls[name], example,
                                                         capture=bool(screens and name == "course"))
                    assert pages <= (3 if name == "site" else 1), (name, pages)
                    printed[name] = pages
                    ratios.extend(contrast)
                    images.update(captures)
                    page.close()
                assert not context.cookies() and not errors, errors
                context.close()
    assert not os.path.lexists(tmp)
    result = dict(release=RELEASE, passed=True, synthetic=True, production_approved=False,
                  offline=True, chrome=chrome, external_requests=0, installations=0, temporary_removed=True,
                  worker_hints=len(report._EVENTS), additional_hints=len(PHASES), terminal_matches=True,
                  keyboard_navigation=True, keyboard_widths=KEYBOARD_WIDTHS, print_layout=True,
                  a4_pages=printed, report_sha256=hashes, widths=WIDTHS, themes=previous.THEMES,
                  layouts=len(ratios), horizontal_overflow=False, minimum_contrast=round(min(ratios), 2))
    if screens:
        assert set(images) == set(previous.THEMES)
        screens.mkdir(mode=0o700)
        for theme, image in images.items():
            with (screens / f"{theme}.png").open("xb") as stream:
                stream.write(image)
        result["screens_sha256"] = {name: sha256(image).hexdigest() for name, image in images.items()}
    return result


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--screens", type=_cli_path, metavar="PATH", help="Create a new folder with light and dark PNGs.")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        cli.error("Use Python 3.12 -IB with Playwright and pytest.")
    os.umask(0o077)
    print(json.dumps(check(args.screens), sort_keys=True, indent=2))
