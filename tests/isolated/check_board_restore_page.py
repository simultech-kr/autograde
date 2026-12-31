"""Replay both synthetic server moves in offline Chrome; no real course files are accepted."""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE.parents[1])]
import check_board_restore as vm
from scripts import ubuntu_board_restore as page, build_board_restore_setup as utility
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run
from scripts.qa_files import _read, _cli_path, _require
from scripts.ubuntu_boot.reboot_check import encode

WIDTHS = [320, 375, 768, 1024, 1366]
THEMES = ["light", "dark"]
PHASES = ("source", "target", "restored")


def fits(tab):
    assert tab.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
      [...document.querySelectorAll("button,section,article,.steps,.counts,pre,summary,nav")].every(
        x => !x.clientWidth || x.scrollWidth <= x.clientWidth+1)""")


def load(tab, phase, raw, *, pin=None, deny=False):
    selector = "#step-" + phase
    entry = tab.locator("#pin-" + phase)
    entry.fill(pin or sha256(raw).hexdigest())
    tab.locator("#file-" + phase).set_input_files(dict(name="for-private-test.json", mimeType="application/json", buffer=raw))
    tab.wait_for_function("""s=>document.querySelector(s).dataset.state==='matched'||document.querySelector('#alert').textContent""", arg=selector)
    assert (tab.locator(selector).get_attribute("data-state") == "matched") != deny
    assert bool(tab.locator("#alert").text_content()) == deny
    assert entry.input_value() == "" and not tab.locator("#file-" + phase).input_value()
    assert not tab.locator("#tasks :checked").count()
    assert "for-private-test" not in tab.locator("body").inner_text()
    if deny:
        assert tab.locator("#print").is_disabled() and not tab.locator("#tasks input:enabled").count()


def negative(tab, entries):
    cases = 0
    for phase in PHASES:
        obj = entries[phase]
        raw = encode(obj)
        for text in (b"not a report", raw + b" "*65536, b'{"version":2,' + raw[1:]):
            load(tab, phase, text, deny=True)
            cases += 1
        load(tab, phase, raw, pin="0"*64, deny=True)
        cases += 1
        fields = [
            ("version", 1), ("transfer.phase", "different"), ("transfer.production_approved", True),
            ("transfer.machine", "c"*64), ("transfer.installation.release", "ac34029ae9c2"),
            ("transfer.installation.rubrics", 1), ("transfer.counts.receipts", 1.5),
            ("publications.unexpected", "sensitive"), ("transfer.installation.private", "sensitive")]
        if phase != "source":
            fields += [
                ("transfer.machine", obj["transfer"]["origin"]), ("transfer.origin", "b"*64),
                ("transfer.archive", "f"*64), ("transfer.source_check", "e"*64),
                ("transfer.content", "d"*64), ("transfer.installation.cpu", "amd64"),
                ("transfer.installation.configuration", "a"*64), ("transfer.counts.results", 4),
                ("transfer.counts.published", 2), ("transfer.counts.receipts", 0)]
            fields += [("publications." + key, "a"*64) for key in obj["publications"]]
        for key, value in fields:
            if phase == "target" and key == "transfer.machine" and value == "c"*64:
                continue  # At this stage any second machine distinct from A is valid.
            modified = deepcopy(obj)
            path = key.split(".")
            cursor = modified
            for part in path[:-1]:
                cursor = cursor[part]
            cursor[path[-1]] = value
            load(tab, phase, encode(modified), deny=True)
            assert "sensitive" not in tab.locator("body").inner_text()
            cases += 1
        load(tab, phase, raw)
    return cases


def inspect(tab, entries, edition, width, theme, pages):
    assert tab.locator("#print").is_disabled()
    assert tab.locator("#pin-source").evaluate("""node => {
        const prompt = getComputedStyle(node, '::placeholder');
        return prompt.opacity === '1' && prompt.color === getComputedStyle(document.querySelector('footer')).color;
    }""")
    assert tab.locator("#pin-target").is_disabled() and tab.locator("#pin-restored").is_disabled()
    tab.locator("#pick-source").click()
    assert tab.locator("#alert").inner_text() and tab.locator("#pin-source").evaluate("x=>x===document.activeElement")
    tab.locator("#clear").click()
    fits(tab)
    cases = 0
    if width == 1366 and theme == "light":
        cases = negative(tab, entries)
        tab.locator("#clear").click()
    for i, phase in enumerate(PHASES):
        load(tab, phase, encode(entries[phase]))
        assert tab.locator("#print").is_enabled() == (i == 2)
        assert tab.locator("#status").text_content().startswith("표준판" if edition == "standard" else "Google")
        for name in ("receipts", "results", "published"):
            assert tab.locator("#"+name).inner_text() == "1건"
        fits(tab)
    tab.locator("#step-source a").click()
    assert tab.locator("#manual").evaluate("e=>e.open")
    text = tab.locator("#inspect").text_content()
    assert all(part in text for part in (utility.NAME, "inspect --archive Autograde-Portal-"+edition+".zip",
                                        "Autograde-Runtime-arm64.zip", "--directory classroom-setup"))
    assert tab.locator("#setup-digest").text_content() == sha256(utility.build()).hexdigest()
    fits(tab)
    tab.locator("#manual summary").first.click()
    count = 7 if edition == "standard" else 8
    boxes = tab.locator("#tasks input")
    assert boxes.count() == count
    boxes.first.focus()
    tab.keyboard.press("Space")
    assert tab.locator("#tasks :checked").count() == 1
    if pages and (width, theme, edition) in [(1366, "light", "standard"), (375, "dark", "google")]:
        _write(pages / f"restore-{width}.png", tab.screenshot(full_page=True))
    for box in boxes.all():
        box.check()
    assert tab.locator("#count").get_attribute("data-done") == "yes"
    tab.locator("#print").click()
    assert tab.evaluate("window.printed") == 1
    tab.emulate_media(media="print")
    assert tab.locator("#pin-source").is_hidden() and tab.locator("#manual").is_hidden()
    assert tab.locator("footer").is_visible()
    tab.emulate_media(media="screen")
    # A new earlier input invalidates all subsequent confirmations immediately.
    tab.locator("#pin-target").fill("a"*64)
    assert tab.locator("#step-source").get_attribute("data-state") == "matched"
    assert tab.locator("#pin-restored").is_disabled() and not tab.locator("#tasks :checked").count()
    tab.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
    assert not tab.locator("#pin-target").input_value() and tab.locator("#pin-target").is_disabled()
    assert tab.locator("#receipts").inner_text() == "—" and tab.locator("#print").is_disabled()
    assert tab.evaluate("!localStorage.length && !sessionStorage.length")
    return cases


def browser_checks(file, records, pages=None):
    failures = []
    rejected = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            for edition, entries in records.items():
                for theme in THEMES:
                    for width in WIDTHS:
                        context = browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                            viewport=dict(width=width, height=820), color_scheme=theme)
                        try:
                            tab = context.new_page()
                            tab.set_default_timeout(4000)
                            tab.on("pageerror", lambda e: failures.append("page"))
                            tab.on("request", lambda req: None if req.url.split("#")[0] == file.as_uri() else failures.append("request"))
                            tab.on("console", lambda msg: failures.append("console") if msg.type == "error" else None)
                            tab.add_init_script("window.printed=0;window.print=()=>{window.printed++}")
                            tab.goto(file.as_uri())
                            rejected += inspect(tab, entries, edition, width, theme, pages)
                            assert not failures
                        finally:
                            context.close()
        finally:
            browser.close()
    return rejected


def run(media, file, servers, output, pages):
    html = page.render(media)
    _require(__debug__ and _read(file, 1 << 17) == html and pages.parent == output.parent, page.ERROR)
    vm.run(media, servers, check=True)
    reports = {}
    for ed in vm.EDITIONS:
        reports[ed] = vm.reports(json.loads(_read(servers / ed / "evidence.json", 65536)), ed)
    _require(pages.resolve() == pages and not pages.is_relative_to(media.resolve()), page.ERROR)
    pages.mkdir(mode=0o700)
    with stable_run.attempt(output, media) as (_, record):
        rejects = browser_checks(file, reports, pages)
        _require(_read(file, 1 << 17) == html, page.ERROR)
        record.update(passed=True, production_approved=False, release=vm.BOARD, synthetic=True, external_requests=0,
                      page_sha256=sha256(html).hexdigest(), widths=WIDTHS, themes=THEMES, print_mocked=True,
                      rejected=rejects, editions=list(vm.EDITIONS), views=len(WIDTHS)*len(THEMES)*len(vm.EDITIONS),
                      report_pins={ed: vm.move.hashes({phase: encode(v) for phase, v in records.items()})
                                   for ed, records in reports.items()})
    _require(json.loads(_read(output / "summary.json", 8192))["scratch_removed"] is True, page.ERROR)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "file", "servers", "output", "pages"):
        cli.add_argument("--" + key, required=True, type=_cli_path)
    os.umask(0o077)
    run(**vars(cli.parse_args()))
