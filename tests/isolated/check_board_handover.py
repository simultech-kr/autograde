"""Exercise the offline checklist with a real trial CLI receipt and simulated variants."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_board_receipt_sample import sample
from scripts import ubuntu_handover as guide
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run
from scripts.qa_files import _read, _require, _cli_path


WIDTHS = [320, 375, 768, 1024, 1366]
THEMES = ["light", "dark"]


def load(tab, value, *, reject=False):
    data = value if isinstance(value, bytes) else json.dumps(value).encode()
    tab.locator("#file").set_input_files(dict(name="private-name.json", mimeType="application/json", buffer=data))
    tab.wait_for_function("""() => document.querySelector('#alert').textContent || !document.querySelector('#print').disabled""")
    assert tab.locator("#print").is_disabled() == reject
    assert tab.locator("#file").input_value() == ""
    assert not tab.locator("#tasks input:checked").count()
    assert tab.locator("#count").get_attribute("data-done") == "no"
    assert bool(tab.locator("#alert").text_content()) == reject
    assert bool(tab.locator("#identity").text_content()) != reject
    assert "private-name" not in tab.locator("body").inner_text()
    if reject:
        assert tab.locator("#tasks input:enabled").count() == 0


def invalid(doc):
    if doc["release"] == guide.SEAT:
        yield dict(doc, release=guide.BOARD)
    for key, value in (
        ("arch", "amd64"), ("edition", "google"), ("release", "ac34029ae9c2"),
        ("action", "prepare"), ("action", "check"), ("ok", False), ("receipt_signed", True),
        ("production_approved", True), ("signature_verified", False), ("manifest_sha256", "0" * 64),
        ("publisher_fingerprint", "private-name"), ("installed", dict(doc["installed"], source_files=0)),
        ("installed", dict(doc["installed"], extra=True)), ("artifacts", {}),
        ("verified_at_utc", "2025-02-29T00:00:00+00:00"), ("unknown", "private-name"),
    ):
        yield dict(doc, **{key: value})
    for name in doc["artifacts"]:
        yield dict(doc, artifacts={**doc["artifacts"], name: "0" * 64})
    raw = json.dumps(doc).encode()
    yield b'{"ok":true,' + raw[1:]
    yield raw + b' ' * 16384
    yield b"private-name"
    yield b"[]"


def fits(tab):
    assert tab.evaluate("""() => document.documentElement.scrollWidth<=innerWidth &&
      [...document.querySelectorAll('input,select,section,button,pre,.row,nav')].every(el=>
        !el.clientWidth || el.scrollWidth<=el.clientWidth+1)""")


def inspect(tab, raw, bindings, width, theme, pages):
    doc = json.loads(raw)
    seat = bindings["release"] == guide.SEAT
    standard_count = 8 if seat else 6
    tab.locator("#arch").select_option("arm64")
    assert tab.locator("#print").is_disabled()
    assert tab.locator("#tasks input:disabled").count() == standard_count
    if seat:
        assert "좌석 사용을 중단" in tab.locator("#seat-warning").text_content()
        steps = tab.locator("#tasks label").all_inner_texts()
        assert "최신 점수와 이전 최고점" in steps[2]
        assert all(term in steps[3] for term in ("첫 학생", "개인 자료", "비공개"))
        assert all(term in steps[4] for term in ("로그아웃 취소와 완료", "뒤로 가기", "새로고침"))
        assert all(term in steps[5] for term in ("공용 좌석 교대", "다음 학생", "로그인 정보", "코드", "제출 이력"))
    tab.locator("summary").click()
    assert "--expect standard-arm64" in tab.locator("#command").text_content()
    fits(tab)
    tab.locator("summary").click()
    if width == 1366 and theme == "light":
        for value in invalid(doc):
            load(tab, value, reject=True)
        for key, row in bindings["editions"].items():
            if key == "standard-arm64":
                continue
            edition, arch = key.split("-")
            tab.locator("#edition").select_option(edition)
            tab.locator("#arch").select_option(arch)
            assert tab.locator("#print").is_disabled()
            load(tab, dict(doc, **row, edition=edition, arch=arch))
            assert tab.locator("#tasks input:enabled").count() == standard_count + (edition == "google")
            tab.locator("#tasks input").first.check()
        tab.locator("#edition").select_option("standard")
        tab.locator("#arch").select_option("arm64")
    load(tab, raw)
    assert doc["publisher_fingerprint"] not in tab.locator("body").inner_text()
    assert doc["installed"]["manifest_sha256"][:16] in tab.locator("#identity").inner_text()
    tab.locator("#tasks input").first.focus()
    tab.keyboard.press("Space")
    assert tab.locator("#tasks input:checked").count() == 1
    fits(tab)
    if pages and (width, theme) in [(1366, "light"), (375, "dark")]:
        _write(pages / f"field-{width}.png", tab.screenshot(full_page=True))
    for box in tab.locator("#tasks input").all():
        box.check()
    assert tab.locator("#count").get_attribute("data-done") == "yes"
    if seat:
        switch = tab.locator("#tasks input").nth(5)
        switch.uncheck()
        assert tab.locator("#count").get_attribute("data-done") == "no"
        switch.check()
        assert tab.locator("#count").get_attribute("data-done") == "yes"
    tab.locator("#print").click()
    assert tab.evaluate("window.printed") == 1
    tab.emulate_media(media="print")
    assert tab.locator("footer").is_visible() and tab.locator("#print").is_hidden()
    if seat:
        assert tab.locator("#seat-warning").is_visible() and tab.locator("#tasks label").nth(5).is_visible()
    tab.emulate_media(media="screen")
    tab.locator("#clear").click()
    assert tab.locator("#open").evaluate("(el) => el===document.activeElement")
    assert tab.locator("#print").is_disabled()
    load(tab, raw)
    tab.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
    assert tab.locator("#identity").text_content() == "" and tab.locator("#print").is_disabled()
    assert tab.evaluate("!localStorage.length && !sessionStorage.length")


def browser_checks(page, raw, bindings, pages=None):
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            for theme in THEMES:
                for width in WIDTHS:
                    ctx = browser.new_context(locale="ko-KR", offline=True, service_workers="block",
                                              color_scheme=theme, viewport=dict(width=width, height=880))
                    try:
                        tab = ctx.new_page()
                        tab.set_default_timeout(3500)
                        tab.on("pageerror", lambda _: errors.append("page"))
                        tab.on("request", lambda req: None if req.url == page.as_uri() else errors.append("request"))
                        tab.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
                        tab.add_init_script("window.printed=0;window.print=()=>{window.printed++}")
                        tab.goto(page.as_uri())
                        inspect(tab, raw, bindings, width, theme, pages)
                    finally:
                        ctx.close()
                    assert not errors
        finally:
            browser.close()


def run(media, catalog, page, output, pages=None, *, release=guide.BOARD):
    data = guide.render(media, catalog, release)
    _require(_read(page, 65536) == data and __debug__, guide.ERROR)
    bindings = guide.binding(media, catalog, release)
    if pages:
        _require(pages.parent == output.parent and not pages.is_relative_to(media.resolve()), guide.ERROR)
        pages.mkdir(mode=0o700)
    with stable_run.attempt(output, media) as (work, record):
        with sample(media, catalog, work, release=release) as raw:
            browser_checks(page, raw, bindings, pages)
            _require(_read(page, 65536) == data, guide.ERROR)
            record.update(passed=True, production_approved=False, synthetic=True, release=release,
                          page_sha256=sha256(data).hexdigest(), manifest_sha256=bindings["manifest"],
                          cli_sample="standard-arm64", file_changes_rejected=2, simulated_variants=3,
                          widths=WIDTHS, themes=THEMES, print_mocked=True, external_requests=0,
                          invalid_inputs=len(list(invalid(json.loads(raw)))))
            if release == guide.SEAT:
                record.update(seat_checklist=True, standard_tasks=8, google_tasks=9)
    _require(json.loads(_read(output / "summary.json", 8192))["scratch_removed"], guide.ERROR)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "catalog", "page", "output", "pages"):
        cli.add_argument("--" + key, type=_cli_path, required=key != "pages")
    cli.add_argument("--release", choices=guide.RELEASES, default=guide.BOARD)
    os.umask(0o077)
    run(**vars(cli.parse_args()))
