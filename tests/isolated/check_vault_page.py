"""Local status and copy comparison with synthetic CLI JSON, offline in Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from scripts import build_ubuntu_vault as kit
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run
from scripts.portal_installer import vault, vault_journal
from scripts.qa_files import _read, _require, _cli_path

WIDTHS = [320, 375, 768, 1024, 1366]
THEMES = ["light", "dark"]


def encode(doc):
    return (json.dumps(doc, ensure_ascii=False, sort_keys=True) + "\n").encode()


def records(edition):
    snapshot = dict(snapshot_id="20261228T180001Z-123456789abc", created_at="2026-12-28T18:00:04.511992Z",
                    edition=edition, cpu="arm64" if edition == "standard" else "amd64",
                    archive_sha256="a"*64, source_sha256="b"*64, closure_sha256="c"*64)
    row = vault_journal.receipt(snapshot, "d"*64, "1"*32)
    check = dict(row, ok=True, copy_verified=True, restore_authorized=False)
    current = dict(check, age_seconds=1325, coverage="current", changes_detected=False, last_attempt_ok=True,
                   delta=dict(receipts=0, results=0, published=0))
    changed = dict(current, ok=False, error="stale", message=vault.HELP["stale"], changes_detected=True,
                   delta=dict(receipts=8, results=6, published=4))
    return current, changed, check


def file(page, kind, raw, name=None):
    page.locator("#"+kind).set_input_files(dict(name=name or kind+".json", mimeType="application/json", buffer=raw))


def outcome(page, doc, what, kind):
    file(page, "status", encode(doc))
    page.locator('#outcome[data-kind="'+kind+'"] h3').filter(has_text=what).wait_for()
    assert page.locator("#status").input_value() == "" and not page.locator("#comparison").inner_text()
    assert not page.locator("#alert").inner_text()


def compare(page, raw, ok, name=None):
    file(page, "verify", raw, name)
    page.locator('#comparison[data-kind="'+("success" if ok else "check")+'"] h3').wait_for()
    assert not page.locator("#verify").input_value()


def fits(page):
    assert page.evaluate("""() => document.documentElement.scrollWidth<=innerWidth &&
        [...document.querySelectorAll('button,input,section,div,nav,dl')].every(
            el=>!el.clientWidth || el.scrollWidth<=el.clientWidth+1)""")


def reject(page, current, verify):
    invalid = [(encode(dict(current, **{key: value})), None) for key, value in [
        ("cpu", "other"), ("edition", "none"), ("store_id", "bad"), ("source_sha256", True),
        ("snapshot_id", "20261131T180001Z-123456789abc"), ("created_at", "2026-12-28T18:00:00Z"),
        ("delta", dict(current["delta"], results=1)), ("message", "PRIVATE"), ("age_seconds", 36*3600),
        ("restore_authorized", True), ("production_approved", 0), ("copy_verified", False),
        ("last_attempt_ok", False), ("changes_detected", True), ("age_seconds", -1), ("ok", 1)]]
    invalid += [(b'{"ok":false, '+encode(current)[1:], None), (encode(current), "closure.json"),
                (b"x"*8193, None), (b"PRIVATE", None), (encode(verify), None)]
    for body, name in invalid:
        file(page, "status", body, name=name)
        page.locator("#alert").wait_for(state="visible")
        assert page.locator("#snapshot").inner_text() == "—"
        assert page.locator("#select-verify").is_disabled() and page.locator("#print").is_disabled()
        assert "PRIVATE" not in page.locator("body").inner_text()
    outcome(page, current, "외부 사본 확인", "success")
    others = [(encode(dict(verify, **{key: "9"*len(verify[key])})), None)
              for key in ("store_id", *vault_journal.KEYS)]
    others += [(encode(current), None), (encode(verify), "reserve.json")]
    for raw, name in others:
        compare(page, raw, False, name)
    return len(invalid)+len(others)


def exercise(page, edition, width, theme, screens):
    current, changed, verify = records(edition)
    assert page.locator("#print").is_disabled() and page.locator("#select-verify").is_disabled()
    assert page.locator("nav a").evaluate_all("els=>els.map(e=>e.getAttribute('href'))") == [
        "GUIDE.html", "#results", "RECOVERY.html"]
    assert page.locator("#converted").inner_text() == "UTC 18:00"
    assert "전날" in page.locator("#day").inner_text()
    page.locator("#kst").fill("09:30")
    assert page.locator("#converted").inner_text() == "UTC 00:30" and "같은 날" in page.locator("#day").inner_text()
    page.locator("#kst").fill("03:00")
    fits(page)
    count = reject(page, current, verify) if (width, theme) == (1366, "light") else 0
    for error, expected in (("storage", "장치 연결"), ("missing", "완료된 기록 없음"),
                            ("schedule", "꺼져"), ("unavailable", "확인 불가")):
        doc = dict(vault.failure(vault.e.base.Stop(error)), restore_authorized=False, production_approved=False)
        outcome(page, doc, expected, "check")
        assert page.locator("#select-verify").is_disabled()
    aged = dict(changed, delta=current["delta"], age_seconds=129600, coverage="expired")
    outcome(page, aged, "36시간", "check")
    unknown = dict(changed, delta={key: None for key in current["delta"]}, coverage="closure_changed")
    outcome(page, unknown, "파기 이력", "check")
    assert page.locator("#receipts").inner_text() == "—"
    outcome(page, current, "외부 사본 확인", "success")
    assert page.locator("#created").inner_text() == "2026-12-29 03:00:04"
    assert page.locator("#age").inner_text() == "22분"
    compare(page, encode(verify), True)
    assert page.locator("#receipts").inner_text() == "0건"
    fits(page)
    outcome(page, changed, "늘었습니다", "check")
    assert page.locator("#snapshot").inner_text() == current["snapshot_id"]
    for metric, value in (("receipts", 8), ("results-count", 6), ("published", 4)):
        assert page.locator("#"+metric).inner_text() == f"{value}건"
    compare(page, encode(verify), True)
    assert "늘었습니다" in page.locator("#headline").inner_text()
    fits(page)
    if (edition, width, theme) in (("standard", 1366, "light"), ("google", 375, "dark")):
        page.evaluate("document.activeElement.blur();window.scrollTo(0,0)")
        _write(screens / f"vault-{width}.png", page.screenshot(full_page=True))
    page.locator("#print").focus()
    page.keyboard.press("Enter")
    assert page.evaluate("window.printed===1")
    page.emulate_media(media="print")
    assert not page.locator("#open").is_visible() and page.locator("#snapshot").is_visible()
    page.emulate_media(media="screen")
    page.locator("#clear").focus()
    page.keyboard.press("Space")
    assert page.locator("#select-status").evaluate("e=>e===document.activeElement")
    assert page.locator("#snapshot").inner_text() == "—"
    outcome(page, current, "외부 사본 확인", "success")
    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
    assert page.locator("#print").is_disabled() and page.locator("#snapshot").inner_text() == "—"
    assert page.evaluate("!localStorage.length&&!sessionStorage.length")
    return count


def chrome(file, screens, widths=WIDTHS, themes=THEMES):
    errors, rejected = [], 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            for edition in ("standard", "google"):
                for theme in themes:
                    for width in widths:
                        context = browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                                      viewport=dict(width=width, height=830), color_scheme=theme)
                        try:
                            page = context.new_page()
                            page.set_default_timeout(3000)
                            page.on("pageerror", lambda _: errors.append("error"))
                            page.on("request", lambda r: None if r.url.split("#")[0] == file.as_uri() else errors.append("request"))
                            page.on("console", lambda m: errors.append("console") if m.type == "error" else None)
                            page.add_init_script("window.printed=0;window.print=()=>{window.printed++}")
                            page.goto(file.as_uri())
                            rejected += exercise(page, edition, width, theme, screens)
                            assert not errors
                        finally:
                            context.close()
        finally:
            browser.close()
    return rejected


def run(media, file, output, screens):
    doc = kit.render()
    _require(__debug__ and _read(file, 65536) == doc and screens.resolve() == screens
             and screens.parent == output.parent and not screens.is_relative_to(media.resolve()), kit.ERROR)
    screens.mkdir(mode=0o700)
    with stable_run.attempt(output, media) as (_, proof):
        rejected = chrome(file, screens)
        _require(_read(file, 65536) == doc and rejected == 56, kit.ERROR)
        proof.update(passed=True, production_approved=False, synthetic=True, release=kit.BOARD, widths=WIDTHS,
                     themes=THEMES, external_requests=0, print_mocked=True, views=2*len(THEMES)*len(WIDTHS),
                     rejected=rejected, page_sha256=sha256(doc).hexdigest())
    _require(json.loads(_read(output / "summary.json", 8192))["scratch_removed"] is True, kit.ERROR)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "file", "output", "screens"):
        cli.add_argument("--"+name, type=_cli_path, required=True)
    os.umask(0o077)
    run(**vars(cli.parse_args()))
