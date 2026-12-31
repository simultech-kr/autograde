"""Run the offline review page with two real field receipts from the isolated VM."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE.parents[1])]
import check_reboot_field as field
from scripts import build_reboot_check
from scripts.maintenance import qa_run
from scripts.qa_files import _read, _cli_path
from scripts.ubuntu_boot.reboot_check import encode


def exercise(browser, file, directory, pair):
    page = browser.new_page(viewport={"width": 1366, "height": 900}, offline=True, locale="ko-KR")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda request: errors.append("unexpected request") if request.url != file.as_uri() else None)
    page.goto(file.as_uri())
    page.set_default_timeout(3000)
    images = {}
    def load(phase, data, name=None, state=None):
        raw = encode(data) if isinstance(data, dict) else data
        descriptor = dict(name=name or (phase + ".json"), mimeType="application/json", buffer=raw)
        page.locator("#"+phase).set_input_files(descriptor)
        page.locator(f'#status[data-state="{state}"]').wait_for()
        assert page.locator("#summary").is_visible() == (state == "matched")

    assert page.locator("#status").get_attribute("data-state") == "waiting"
    first, second = pair
    assert page.locator("#print").is_disabled()
    load("before", first, state="waiting")
    load("after", second, state="matched")
    for width in (1366, 768, 390, 320):
        page.set_viewport_size({"width":width,"height":900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.get_by_text("16/16", exact=False).is_visible()
        if width in (1366,390):
            page.evaluate("scrollTo(0,0)")
            target = directory / f"review-{width}.png"
            images[target.name] = sha256(page.screenshot(path=target, full_page=True)).hexdigest()
    assert page.locator("#print").is_enabled()
    page.locator("aside input").first.check()
    assert page.locator("#progress").inner_text() == "직접 확인 1 / 4"
    page.evaluate("window.print = () => { window.invoked = true }")
    page.locator("#print").click()
    assert page.evaluate("window.invoked")
    page.emulate_media(media="print")
    assert not page.locator("#guide").is_visible()
    assert page.evaluate("""() => [...document.querySelectorAll('aside label span')]
                           .map(el => getComputedStyle(el, '::before').content)""") == ['"확인"'] + ['"미확인"']*3
    pdf = page.pdf(prefer_css_page_size=True)
    assert pdf.startswith(b"%PDF") and pdf.count(b"/Type /Page\n") == 1
    page.emulate_media(media="screen")
    load("after", second, "private.json", "error")
    assert not page.locator("aside input:checked").count()
    assert page.locator("#print").is_disabled() and page.locator("#progress").inner_text()=="직접 확인 0 / 4"
    faults = [first, b"{", b"x"*8193, b"\xff",
              encode(second).replace(b'{"architecture"',b'{"ok":false,"architecture"'),
              dict(second, ok=False), dict(second, boot="REDACTED"), dict(second, enabled=False),
              dict(second, release="08ca712571a0"), dict(second, architecture="amd64"),
              dict(second, production_approved=True), dict(second, reboot_observed=False),
              dict(second, checked_at=first["checked_at"]), dict(second, checked_at="2026-02-31T12:10:45Z"),
              dict(second, internal={}), dict(second, https=dict(second["https"], next=False)),
              dict(second, trial_id=("1" if first["trial_id"][0] != "1" else "2")*32)]
    for value in faults:
        load("after", value, state="error")
        assert "REDACTED" not in page.locator("body").inner_text()
        load("after", second, state="matched")
    page.locator("#reset").click()
    assert page.locator("#status").get_attribute("data-state") == "waiting"
    assert not page.locator("#summary").is_visible()
    load("after", second, state="waiting")
    load("before", first, state="matched")
    page.reload()
    assert page.locator("#status").get_attribute("data-state") == "waiting"
    assert not page.locator("#summary").is_visible()
    assert not errors
    page.close()
    return dict(images=images, widths=[1366,768,390,320], refused=len(faults)+1, external_requests=0,
                print_pages=1, corrected_in_place=True, clear=True, reload=True)


def replay(home, kit, pair):
    summary = json.loads(_read(home / "summary.json", 16384))
    images = {}
    for width in (390, 1366):
        name = f"review-{width}.png"
        raw = _read(home / name, 3 << 20)
        assert raw[:8] == b"\x89PNG\r\n\x1a\n" and int.from_bytes(raw[16:20], "big") == width
        images[name] = sha256(raw).hexdigest()
    assert re.fullmatch(r"[0-9]+(?:[.][0-9]+){3}",summary["chrome"])
    values = dict(chrome=summary["chrome"], images=images, clear=True, corrected_in_place=True,
                  external_requests=0, kit=kit["sha256"], passed=True, production_approved=False,
                  synthetic=True, scratch_removed=True, print_pages=1, refused=18, reload=True,
                  temporary_file_bytes=len(_read(build_reboot_check.server.SOURCES/"reboot_start.html",65536)),
                  widths=[1366,768,390,320], reports=[sha256(encode(item)).hexdigest() for item in pair])
    assert encode(summary) == encode(values)
    print("Offline preview, receipts, sizes and checksums verified.")


def main():
    args = ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = args.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", type=_cli_path)
    mode.add_argument("--output", type=_cli_path)
    for flag in ("media","kit","receipt"):
        args.add_argument("--"+flag, required=True, type=_cli_path)
    values = args.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        args.error("Use Python 3.12 -IB")
    os.umask(0o077)
    field.replay(values.receipt, values.media)
    pair = field.reports(json.loads(_read(values.receipt / "console.json", 8192))["serial"])
    kit = build_reboot_check.publish(values.media, values.kit, verify=True)
    if values.verify:
        return replay(values.verify, kit, pair)
    from playwright.sync_api import sync_playwright
    with qa_run.attempt(values.output, values.media, preserve_busy=True) as (scratch, report):
        with ZipFile(values.kit) as archive:
            file = scratch/"START.html"
            file.write_bytes(archive.read("START.html"))
            assert file.read_bytes() == _read(build_reboot_check.server.SOURCES/"reboot_start.html", 65536)
        with sync_playwright() as client:
            with client.chromium.launch(channel="chrome", chromium_sandbox=True,
                                        args=["--host-resolver-rules=MAP * ~NOTFOUND"]) as browser:
                report.update(exercise(browser, file, values.output, pair), chrome=browser.version)
        report.update(passed=True, production_approved=False, kit=kit["sha256"], synthetic=True,
                      temporary_file_bytes=file.stat().st_size,
                      reports=[sha256(encode(item)).hexdigest() for item in pair])
    replay(values.output, kit, pair)


if __name__ == "__main__":
    main()
