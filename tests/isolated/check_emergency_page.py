"""Exercise the local-only faculty checklist against compact reports from both isolated installations."""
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
import check_emergency as trial
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run
from scripts.portal_installer.emergency import FILES
from scripts.qa_files import _read, _require, _cli_path
from scripts.ubuntu_boot.reboot_check import encode

WIDTHS = [320, 375, 768, 1024, 1366]
THEMES = ["light", "dark"]


def fits(page):
    assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
        [...document.querySelectorAll("button, input, section, article, aside, .row, nav, summary")].every(
            el=>!el.clientWidth || el.scrollWidth<=el.clientWidth+1)""")


def choose(page, phase, raw, *, pin=None, name=None, reject=False):
    entry = page.locator("#pin-"+phase)
    entry.fill(pin or sha256(raw).hexdigest())
    page.locator("#file-"+phase).set_input_files(dict(name=name or FILES[phase],
                                                     mimeType="application/json", buffer=raw))
    if reject:
        page.locator("#alert").wait_for(state="visible")
        assert page.locator("#alert").inner_text() and "PRIVATE" not in page.locator("body").inner_text()
        assert page.locator("#step-"+phase).get_attribute("data-state") != "matched"
    else:
        page.locator(f'#step-{phase}[data-state="matched"]').wait_for()
        assert not page.locator("#alert").inner_text()
    assert entry.input_value() == "" and page.locator("#file-"+phase).input_value() == ""


def rejects(page, phase, doc):
    bad = [("origin", "d"*64), ("previous_sha256", "1"*64), ("phase", "verify"),
           ("created_at", "2026-02-31T00:00:00Z"), ("schema", "autograde.transfer"),
           ("snapshot_id", "broken"), ("edition", "other"), ("cpu", "other"), ("release", "old"),
           ("access_review_confirmed", phase != "restore"), ("secret", "PRIVATE"), ("production_approved", 0),
           ("source_sha256", None), ("closure_sha256", 1), ("archive_sha256", "000"),
           ("counts.receipts", 1.5), ("counts.published", False), ("counts.results", -1)]
    if phase != "reserve":
        bad += [("machine", doc["origin"]), ("edition", "google" if doc["edition"] == "standard" else "standard"),
                ("cpu", "amd64"), ("counts.receipts", 123), ("archive_sha256", "b"*64),
                ("source_sha256", "e"*64), ("closure_sha256", "5"*64)]
    if phase == "restore":
        bad.append(("machine", "9"*64))
    for path, value in bad:
        changed = deepcopy(doc)
        keys = path.split(".")
        parent = changed if len(keys) == 1 else changed[keys[0]]
        parent[keys[-1]] = value
        assert changed != doc or encode(changed) != encode(doc)
        choose(page, phase, encode(changed), reject=True)
    raw = encode(doc)
    choose(page, phase, raw, name="closure.json", reject=True)
    choose(page, phase, raw, pin="f"*64, reject=True)
    choose(page, phase, b"x"*4097, reject=True)
    choose(page, phase, b'{"phase":"PRIVATE",' + raw[1:], reject=True)
    choose(page, phase, raw.replace(b"\n", b"\r\n"), reject=True)
    return len(bad)+5


def exercise(page, docs, edition, width, theme, screens):
    assert page.locator("#print").is_disabled() and page.locator("#pin-rehearse").is_disabled()
    page.locator("#pick-reserve").click()
    assert page.locator("#alert").inner_text() and page.locator("#pin-reserve").evaluate("x=>x===document.activeElement")
    page.locator("#clear").click()
    fits(page)
    rejected = 0
    checks = page.locator("#prior-list input")
    later = page.locator("#later-list input")
    for phase in FILES:
        if width == 1366 and theme == "light":
            rejected += rejects(page, phase, docs[phase])
        choose(page, phase, encode(docs[phase]))
        assert page.locator("#snapshot").inner_text() == docs[phase]["snapshot_id"]
        assert page.locator("#created").inner_text() == docs[phase]["created_at"]
        assert page.locator("#status").inner_text().startswith("표준판" if edition == "standard" else "Google")
        for key in ("receipts", "results", "published"):
            assert page.locator("#"+key).inner_text() == "1건"
        assert page.locator("#print").is_enabled()
        if phase == "reserve":
            assert checks.first.is_disabled() and page.locator("#pin-restore").is_disabled()
        if phase == "rehearse":
            assert checks.count() == 5 and later.first.is_disabled()
            for i in range(5):
                assert page.locator("#pin-restore").is_disabled()
                checks.nth(i).focus()
                page.keyboard.press("Space")
            assert page.locator("#pin-restore").is_enabled()
        fits(page)
    assert later.count() == (5 if edition == "google" else 4)
    for i in range(later.count()):
        assert page.locator("#count").get_attribute("data-done") == "no"
        later.nth(i).check()
    assert page.locator("#count").get_attribute("data-done") == "yes"
    assert "기관 승인 대기" in page.locator("#status").inner_text()
    fits(page)
    if screens and (edition, width, theme) in (("standard", 1366, "light"), ("google", 375, "dark")):
        page.evaluate("window.scrollTo(0,0)")
        _write(screens / f"recovery-{width}.png", page.screenshot(full_page=True))
    page.locator("#print").click()
    assert page.evaluate("window.printed===1")
    page.emulate_media(media="print")
    assert not page.locator("#pin-reserve").is_visible() and page.locator("#next").is_visible()
    page.emulate_media(media="screen")
    checks.first.uncheck()
    assert page.locator("#pin-restore").is_disabled() and page.locator("#count").get_attribute("data-done") == "no"
    assert page.locator("#step-restore").get_attribute("data-state") == "locked"
    assert not page.locator("#later-list :checked").count()
    page.locator("#pin-rehearse").fill("e"*64)
    assert not page.locator("#prior-list :checked").count() and checks.first.is_disabled()
    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
    assert not page.locator("#pin-rehearse").input_value() and page.locator("#print").is_disabled()
    assert page.locator("#snapshot").inner_text() == "—"
    assert page.evaluate("!localStorage.length&&!sessionStorage.length")
    return rejected


def chrome(file, receipts, screens, widths=WIDTHS, themes=THEMES):
    errors = []
    rejected = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            for edition, docs in receipts.items():
                for theme in themes:
                    for width in widths:
                        ctx = browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                                  viewport=dict(width=width, height=830), color_scheme=theme)
                        try:
                            page = ctx.new_page()
                            page.set_default_timeout(4000)
                            page.on("pageerror", lambda _: errors.append("error"))
                            page.on("request", lambda r: None if r.url.split("#")[0] == file.as_uri() else errors.append("request"))
                            page.on("console", lambda m: errors.append("console") if m.type == "error" else None)
                            page.add_init_script("window.printed=0;window.print=()=>{window.printed++}")
                            page.goto(file.as_uri())
                            rejected += exercise(page, docs, edition, width, theme, screens)
                            assert not errors
                        finally:
                            ctx.close()
        finally:
            browser.close()
    return rejected


def run(media, file, servers, output, screens):
    doc = trial.kit.render()
    _require(__debug__ and _read(file, 65536) == doc and screens.resolve() == screens
             and screens.parent == output.parent and not screens.is_relative_to(media.resolve()), trial.ERROR)
    trial.vm.run(media, servers, check=True)
    receipts = {ed: trial.reports(json.loads(_read(servers / ed / "evidence.json", 65536)), ed)
                for ed in trial.vm.EDITIONS}
    screens.mkdir(mode=0o700)
    with stable_run.attempt(output, media) as (_, proof):
        rejected = chrome(file, receipts, screens)
        _require(_read(file, 65536) == doc, trial.ERROR)
        proof.update(passed=True, production_approved=False, synthetic=True, release=trial.BOARD, widths=WIDTHS,
                     themes=THEMES, external_requests=0, print_mocked=True, views=2*len(THEMES)*len(WIDTHS),
                     rejected=rejected, page_sha256=sha256(doc).hexdigest(),
                     report_pins={ed: trial.move.hashes({k: encode(v) for k, v in items.items()})
                                  for ed, items in receipts.items()})
    _require(json.loads(_read(output / "summary.json", 8192))["scratch_removed"] is True, trial.ERROR)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "file", "servers", "output", "screens"):
        cli.add_argument("--"+name, type=_cli_path, required=True)
    os.umask(0o077)
    run(**vars(cli.parse_args()))
