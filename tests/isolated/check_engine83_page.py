"""Exercise the actual offline manual with Chrome and retire the temporary distribution."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_engine83 as build
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _read, _cli_path


def check_comparison(page, file, output):
    page.emulate_media(media="screen")
    page.goto(file.as_uri())
    limit = page.locator("#goal")
    assert page.locator("tbody tr").count() == 8
    statuses = page.locator("tbody tr").evaluate_all(
        "rows => rows.map(r => [Number(r.dataset.p95), Number(r.dataset.max)])")
    for threshold in (1, 60, 30, 45):
        limit.fill(str(threshold))
        expected = sum(int(p95 <= threshold and elapsed <= 60) for p95, elapsed in statuses)
        assert page.locator(".ok").count() == expected
        assert page.locator("output").inner_text() == f"{threshold}초 · {expected} / 8회 이내"
    for theme in ("dark", "light"):
        for width in (320, 390, 760, 1024, 1366):
            page.emulate_media(color_scheme=theme)
            page.set_viewport_size(dict(width=width, height=910))
            assert page.evaluate("""() => Array.from(document.querySelectorAll('html,body,section,table,td,th,.bar'))
                                    .every(el=>el.scrollWidth<=el.clientWidth+1)"""), (width, theme)
    shot = page.screenshot(full_page=True)
    receive._write(output / "comparison.png", shot)
    assert _read(output / "comparison.png", 1<<20) == shot
    printed = page.pdf(format="A4", print_background=True)
    assert len(re.findall(rb"/Type\s*/Page\b", printed)) == 1
    return dict(layouts=10, thresholds=[1, 60, 30, 45], screenshot=sha256(shot).hexdigest(),
                page=sha256(_read(file, 64 << 10)).hexdigest(), printed_pages=1)


def exercise(path, output, comparison):
    errors, unexpected, shots = [], [], {}
    checks = 0
    steps = build.STEPS
    with sync_playwright() as api:
        browser = api.chromium.launch(channel="chrome", chromium_sandbox=True)
        session = browser.new_context(offline=True)
        page = session.new_page()
        page.set_default_timeout(4000)
        page.on("pageerror", lambda _: errors.append(1))
        page.on("request", lambda req: unexpected.append(1) if not req.url.startswith("file:") else None)
        page.on("console", lambda msg: errors.append(1) if msg.type == "error" else None)
        page.goto(path.as_uri())
        assert page.locator("article:visible").count() == 1 and page.locator('nav a').count() == len(steps)
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            for width in (320, 390, 740, 1024, 1366):
                page.set_viewport_size(dict(width=width, height=820))
                for i, step in enumerate(steps):
                    page.locator("nav a").nth(i).click()
                    page.wait_for_selector(f"#{step}:visible")
                    assert page.locator("article:visible").count() == 1
                    assert page.locator("nav a[aria-current=step]").get_attribute("href") == "#" + step
                    assert page.locator(f"#{step} .pager a.next").get_attribute("href") == "#" + steps[(i+1) % len(steps)]
                    assert page.evaluate("""() => {
                      const links = Array.from(document.querySelectorAll('nav a'), el=>el.getBoundingClientRect())
                      return links.every(r => r.height >= 44 && r.width >=44 && r.top === links[0].top) &&
                        Array.from(document.querySelectorAll('html,body,main,nav,header,article,p,li,h1,h2,h3,pre,.pager,footer'))
                            .every(el=>el.scrollWidth<=el.clientWidth+1)
                    }"""), (step, width, theme)
                    checks += 1
                    if (step, width, theme) in [("prepare", 1366, "light"), ("prepare", 390, "dark")]:
                        name = theme + ".png"
                        shot = page.screenshot()
                        receive._write(output / name, shot)
                        assert _read(output / name, 1<<20) == shot
                        shots[name] = sha256(shot).hexdigest()
        page.locator("#stop .pager a.next").click()
        page.wait_for_selector("#check:visible")
        page.locator("#check .pager a.next").focus()
        page.keyboard.press("Enter")
        page.wait_for_selector("#service:visible")
        assert page.evaluate("document.activeElement.tagName") == "H2"
        page.go_back()
        page.wait_for_selector("#check:visible")
        page.goto(path.as_uri() + "#prepare")
        page.wait_for_selector("#prepare:visible")
        page.reload()
        page.wait_for_selector("#prepare:visible")
        page.emulate_media(media="print", color_scheme="light")
        assert page.locator("article:visible").count() == len(steps)
        printed = page.pdf(format="A4", print_background=False)
        pages = len(re.findall(rb"/Type\s*/Page\b", printed))
        assert len(steps) <= pages <= 15
        plain = browser.new_page(java_script_enabled=False, offline=True)
        plain.goto(path.as_uri())
        assert plain.locator("article:visible").count() == len(steps)
        chart = check_comparison(page, comparison, output) if comparison else None
        version = browser.version
        browser.close()
    assert not errors and not unexpected and checks == 50
    return dict(version=version, layouts=checks, errors=0, external_requests=0, pages=pages, images=shots,
                navigation=True, offline=True, print_all=True, no_script_all=True, comparison=chart)


def main():
    cli = ArgumentParser(allow_abbrev=False)
    for name in ("media", "output"):
        cli.add_argument("--" + name, required=True, type=_cli_path)
    cli.add_argument("--compare", action="store_true", help="Also exercise the archived four-run comparison")
    args = cli.parse_args()
    if not __debug__:
        cli.error("Run without -O")
    with qa_run.attempt(args.output, args.media) as (work, result):
        kit = build.publish(work, check=False)
        comparison = None
        if args.compare:
            sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
            from practice import engine_report83 as viewer
            assets = ROOT / "docs/testing/assets"
            comparison = work / "comparison.html"
            receive._write(comparison, viewer.render(viewer.engine83.summarize(assets / "engine83-arm"),
                                                    viewer.engine_unit83.replay(assets / "engine-unit83-arm")))
        result.update(exercise(work / build.NAME / "START.html", args.output, comparison))
        assert kit == build.publish(work, check=True)
        result.update(package=kit, passed=True, production_approved=False,
                      temporary_file_bytes=sum(p.lstat().st_size for p in work.rglob("*") if p.is_file()))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
