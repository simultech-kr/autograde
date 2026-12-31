"""Exercise the delivered .62 START.html offline. Never run commands or change the system clipboard."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_station62 as build
from scripts.maintenance.qa_run import attempt
from scripts.qa_files import _cli_path, _read

STEPS = ("files", "check", "restore", "load", "result")
PROFILES = [(c, e) for c in ("amd64", "arm64") for e in ("standard", "google")]
SIZES = (320, 375, 768, 1280)
THEMES = ("light", "dark")


def pick(page, name, value):
    page.locator(f'input[name="{name}"][value="{value}"]').check()


def state(page, index):
    assert page.locator('[role=tab][aria-selected=true]').get_attribute('aria-controls') == STEPS[index]
    assert page.locator('[role=tabpanel]:visible').get_attribute('id') == STEPS[index]
    assert page.evaluate("""() => {
      const rects = [...document.querySelectorAll('[role=tab]')].map(t => t.getBoundingClientRect());
      return rects.length === 5 && rects.every(r => r.height >= 44 && r.width >= 44 && r.top === rects[0].top)
        && [document.documentElement, ...document.querySelectorAll('pre,code,button,fieldset')].every(
          n => !n.clientWidth || n.scrollWidth <= n.clientWidth + 1);
    }"""), (page.viewport_size, STEPS[index])


def commands(page, seen):
    for button in page.locator('[data-copy]:visible').all():
        field = button.get_attribute('data-copy')
        value = page.locator('#' + field).text_content()
        button.click()
        assert page.evaluate('window.copied') == value and value and "sudo" not in value
        if value not in seen:
            subprocess.run(["/bin/sh", "-n"], input=value.encode(), check=True, timeout=3, env={"PATH": "/usr/bin:/bin"})
            seen.add(value)


def controls(page, row, cpu, edition, seen, work):
    tool = row['file']
    installer = build.approved(edition, cpu)
    for key, value in dict(tool=tool, toolSum=row["sha256"], server=installer["name"],
                           serverSum=installer["sha256"]).items():
        assert page.locator('#' + key).text_content() == value
    for link, item in dict(download=tool, readme='README.md', components='components.json',
                           checksums='SHA256SUMS').items():
        assert page.locator('#' + link).get_attribute('href') == cpu + '/' + item
    if edition == 'standard':
        with page.expect_download(timeout=5000) as action:
            page.locator('#download').click()
        download = action.value
        assert download.suggested_filename == tool
        download.save_as(work / tool)
        with (work / tool).open("rb") as src:
            assert file_digest(src, "sha256").hexdigest() == row['sha256']
    for index in range(5):
        state(page, index)
        commands(page, seen)
        if index == 2:
            page.locator('#allowRestore').check()
            commands(page, seen)
            assert '--install-grader' in page.locator('#rehearse').text_content()
            page.locator('#reviewNow').click()
            state(page, 4)
            assert not page.locator('#allowRestore').is_checked()
            assert "ag_restore_" in page.locator('#recheck').text_content()
            commands(page, seen)
            page.locator('#tab-result').press("Home")
            page.keyboard.press("ArrowRight")
            page.keyboard.press("ArrowRight")
            state(page, 2)
        elif index == 3:
            page.locator('#allowLoad').check()
            commands(page, seen)
            pick(page, 'students', '40')
            assert not page.locator('#allowLoad').is_checked()
            assert '--students 40' in page.locator('#capacity').text_content()
            commands(page, seen)
            page.locator('#allowLoad').check()
            commands(page, seen)
        elif index == 4:
            assert not page.locator('#allowLoad').is_checked()
            assert f"ag_class40_{cpu}_{edition}" in page.locator('#recheck').text_content()
            pick(page, 'record', '20')
            commands(page, seen)
            page.locator('#back').click()
            state(page, 3)
            page.keyboard.press("End")
            state(page, 4)
        page.locator('#next').click()
    state(page, 0)


def inspect(source, output, report, work):
    errors, requests, seen = [], [], set()
    captures = {}
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(offline=True, accept_downloads=True)
        page = context.new_page()
        page.set_default_timeout(3500)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda r: requests.append(r.url) if not r.url.startswith('file:') else None)
        page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{
          writeText:async t => window.copied=t}})""")
        page.goto((source / 'START.html').as_uri())
        assert not page.locator('#workflow').is_visible()
        for cpu, edition in PROFILES:
            pick(page, 'cpu', cpu)
            pick(page, 'edition', edition)
            controls(page, report["kits"][cpu], cpu, edition, seen, work)
        count = 0
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            for width in SIZES:
                page.set_viewport_size(dict(width=width, height=900))
                for cpu, edition in PROFILES:
                    pick(page, 'cpu', cpu)
                    pick(page, 'edition', edition)
                    for i, step in enumerate(STEPS):
                        page.locator('#tab-' + step).click()
                        state(page, i)
                        count += 1
                        if (theme, width, step, cpu, edition) in (
                            ('light', 1280, 'files', 'amd64', 'standard'),
                            ('dark', 375, 'load', 'arm64', 'google'),
                        ):
                            image = page.screenshot(full_page=True)
                            name = step + '.png'
                            with (output / name).open('xb') as fp:
                                fp.write(image)
                            assert _read(output / name, 1 << 20) == image
                            captures[name] = sha256(image).hexdigest()
        browser.close()
    assert count == 160 and not requests and not errors, (count, len(requests), len(errors))
    assert len(seen) == 1 + 12 * len(PROFILES) and "dpkg --print-architecture" in seen, len(seen)
    return dict(layouts=count, widths=SIZES, themes=THEMES, profiles=PROFILES, steps=STEPS, screenshots=captures,
                commands_checked=len(seen), actual_downloads=2, external_requests=0, browser_errors=0,
                clipboard_simulated=True, release=build.VERSION, start_sha256=report["start_sha256"])


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("media", "source", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    opts = parser.parse_args()
    if not __debug__ or opts.output.is_relative_to(opts.source):
        parser.error("Use a separate output directory and run without -O.")
    proof = build.build(opts.media, opts.source, "both", check=True)
    with attempt(opts.output, opts.media) as (work, result):
        result.update(inspect(opts.source, opts.output, proof, work))
        assert proof == build.build(opts.media, opts.source, "both", check=True)
        result.update(passed=True, production_approved=False,
                      temporary_file_bytes=sum(p.stat().st_size for p in work.iterdir()))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
