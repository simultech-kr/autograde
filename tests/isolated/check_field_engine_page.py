"""Open the published field-engine instructions from disk in offline Chrome. Never invoke Docker."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
from check_field_guide import _capture
from scripts import build_field_engine as build
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read


WIDTHS = (320, 390, 740, 1024, 1366)
THEMES = ("light", "dark")
STEPS = build.original.STEPS
SHOTS = {(1366, "light", "connect"): "trial-1366.png", (390, "dark", "prepare"): "prepare-390.png"}


def _layout(page, scripted):
    assert page.locator("article:visible").count() == (1 if scripted else len(STEPS))
    assert page.evaluate("""() => {
        const bounds = [...document.querySelectorAll("nav a")].map(a => a.getBoundingClientRect())
        return bounds.every((box, i) => box.width >= 44 && box.height >= 44 &&
            box.top === bounds[0].top && (i === 0 || bounds[i - 1].right <= box.left + 1)) &&
            [...document.querySelectorAll("article:not([hidden]) code")].every(el =>
                el.textContent.length > 16 || el.offsetHeight <= parseFloat(getComputedStyle(el).lineHeight) + 6) &&
            [...document.querySelectorAll("html, body, main, nav, header, article, p, li, h1, h2, h3, pre, code, .pager, footer")]
                .every(el => el.scrollWidth <= el.clientWidth + 1)
    }"""), (page.viewport_size, page.url)


def _navigation(page, uri, scripted):
    page.goto("about:blank")
    page.goto(uri)
    page.keyboard.press("Tab")
    assert page.locator("nav a:focus-visible").get_attribute("href") == "#check"
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    page.wait_for_url(uri + "#service")
    if scripted:
        page.wait_for_selector("#service h2:focus")
        page.locator("#service .pager .next").focus()
        page.keyboard.press("Enter")
        page.wait_for_selector("#prepare h2:focus")
        page.go_back()
        page.wait_for_selector("#service:visible")
    page.goto(uri + "#connect")
    page.reload()
    assert page.locator("#connect").is_visible()
    page.emulate_media(media="print", color_scheme="light")
    assert page.locator("article:visible").count() == len(STEPS)
    assert not page.locator("nav:visible, .pager:visible").count()
    pages = len(re.findall(rb"/Type\s*/Page\b", page.pdf(format="A4", print_background=False)))
    assert len(STEPS) <= pages <= 15
    return pages


def check(path, output):
    events, shots, printed = [], {}, {}
    counts = {"scripted": 0, "plain": 0}
    uri = path.as_uri()
    with sync_playwright() as api, api.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        for scripted, key in ((True, "scripted"), (False, "plain")):
            ctx = browser.new_context(offline=True, java_script_enabled=scripted,
                                      service_workers="block", locale="ko-KR")
            ctx.on("request", lambda r: events.append(r.resource_type) if r.url.split("#")[0] != uri else None)
            page = ctx.new_page()
            page.on("pageerror", lambda _: events.append("pageerror"))
            page.on("console", lambda m: events.append(m.type) if m.type == "error" else None)
            page.set_default_timeout(4000)
            page.goto(uri)
            assert build.app.VERSION in page.locator("header small").inner_text()
            assert page.locator("footer a").get_attribute("href") == "README.md"
            assert page.locator("nav a").count() == len(STEPS)
            assert page.locator("article").evaluate_all("els => els.map(e => e.id)") == list(STEPS)
            commands = page.locator("pre").all_text_contents()
            for action in ("prepare --checker", "probe", "trial --checker", "verify --checker",
                           "run -- bash scripts/deploy/ubuntu.sh start", "systemctl stop autograde-grader.service"):
                assert any(action in block for block in commands), action
            for command in commands:
                subprocess.run(["/bin/bash", "-n"], text=True, input=command, check=True)
            for width in WIDTHS:
                page.set_viewport_size(dict(width=width, height=900))
                for theme in THEMES:
                    page.emulate_media(media="screen", color_scheme=theme)
                    for i, step in enumerate(STEPS):
                        link = page.locator("nav a").nth(i)
                        assert link.get_attribute("href") == "#" + step
                        link.click()
                        page.wait_for_url(uri + "#" + step)
                        page.wait_for_selector("#" + step + ":visible")
                        if scripted:
                            assert page.locator("nav a[aria-current=step]").get_attribute("href") == "#" + step
                        assert page.locator(f"#{step} .next").get_attribute("href") == "#" + STEPS[(i+1) % len(STEPS)]
                        _layout(page, scripted)
                        counts[key] += 1
                        name = SHOTS.get((width, theme, step))
                        if scripted and name:
                            shot = _capture(page, width)
                            _write(output / name, shot)
                            assert _read(output / name, 1 << 20) == shot
                            shots[name] = sha256(shot).hexdigest()
            printed[key] = _navigation(page, uri, scripted)
            ctx.close()
    assert set(shots) == set(SHOTS.values()) and not events, events
    return dict(chrome=version, offline=True, external_requests=0, errors=0, widths=WIDTHS,
                themes=THEMES, navigation=counts, keyboard=True, print_pages=printed,
                command_blocks=len(commands), screenshots=shots)


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O")
    files = build.package()
    with qa_run.attempt(args.output, build.GUIDE.parent) as (work, record):
        names = ("README.md", "START.html")
        for name in names:
            _write(work / name, files[name])
        record.update(check(work / "START.html", args.output))
        current = build.package()
        assert all(_read(work / name, 64 << 10) == files[name] == current[name] for name in names)
        record.update(passed=True, production_approved=False, version=build.app.VERSION,
                      inputs={n: sha256(files[n]).hexdigest() for n in names},
                      temporary_file_bytes=sum(len(files[n]) for n in names))
    print(json.dumps(json.loads(_read(args.output / "summary.json", 8192)), sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
