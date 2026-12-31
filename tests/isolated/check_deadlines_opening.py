"""Exercise the offline handover ZIP, including current and stale administrator reports."""
from argparse import ArgumentParser
from io import BytesIO
from itertools import product
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from scripts import build_deadlines_opening as kit
from scripts.qa_files import _cli_path, _read
from tests.isolated import check_inspection_browser as reports, check_opening_start as ui, check_opening_field


def _offline(page, edition, platform):
    layouts = ui._start_mode(page, "offline", edition, platform)
    ui._step(page, "intake")
    expect(page.locator("#expected")).to_contain_text(str(kit.previous.supplier.intake.COUNTS[edition] + 2) + "개")
    assert page.locator("#command").text_content() == kit.entry.offline_command(edition, platform)
    layouts += ui._layouts(page, "intake")
    page.locator("#next").click()
    ui._step(page, "install")
    expect(page.locator("#install")).to_contain_text("--for-restore")
    layouts += ui._layouts(page, "install")
    page.locator("#next").click()
    ui._step(page, "setup")
    expect(page.locator("#next")).to_be_disabled()
    page.locator("input[value=restore]").check()
    expect(page.locator("#restoreGuide")).to_be_visible()
    expect(page.locator("#next")).to_be_hidden()
    expect(page.locator("#work a:visible")).to_have_count(0)
    layouts += ui._layouts(page, "restore")
    page.locator("input[value=normal]").check()
    expect(page.locator("#restoreGuide")).to_be_hidden()
    expect(page.locator("#normalGuide")).to_contain_text("init-admin")
    expect(page.locator("#googleHint")).to_be_visible(visible=edition == "google")
    layouts += ui._layouts(page, "normal")
    page.locator("#next").press("Enter")
    ui._step(page, "classroom")
    expect(page.locator("#classroom")).to_contain_text("첫 학생만 45분")
    expect(page.locator("#openSite")).to_have_attribute("href", f"prepare.html#site-{edition}-{platform}")
    layouts += ui._layouts(page, "classroom")
    page.locator("#backHome").click()
    expect(page.locator("#home")).to_be_visible()
    ui._private(page)
    return layouts


def _field(page, edition, platform):
    field = kit._private(check_opening_field, "a0d5c0626f5c71269436da10d7ded1a82fd15baf4e89d1aa37f5a358a2510ad1")
    field.MANIFESTS = kit.previous.site.MANIFESTS
    page.clock.install()
    page.locator("input[value=live]").check()
    record = reports._report(reports._ticket(page, edition, "live"), edition, platform)
    assert record["release"] == kit.previous.PREVIOUS
    reports._paste(page, record, rejected=True)
    record["release"] = kit.RELEASE
    reports._paste(page, record)
    boxes = page.locator("#tasks input[type=checkbox]")
    total = 16 if edition == "standard" else 17
    expect(boxes).to_have_count(total)
    for title, _ in kit.previous.site.TASKS:
        expect(page.locator("#tasks")).to_contain_text(title)
    for i in range(total - 2):
        boxes.nth(i).check()
    field._blocked(page)
    page.locator("#beginWindow").click()
    for reason in ("before", "pending", "expired", "wrong", "basic", "warning"):
        field._diagnostic(page, edition, reason)
        field._blocked(page)
    expect(page.locator("#verifications li[data-tone=issue]")).to_have_count(2)
    for width, theme in product(ui.WIDTHS, ui.THEMES):
        page.set_viewport_size(dict(width=width, height=960))
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
             [...document.querySelectorAll("#verifications li, #adminProof .picker")].every(el => {
                 const rect = el.getBoundingClientRect();
                 return rect.width && rect.left >= 0 && rect.right <= innerWidth && el.scrollWidth <= el.clientWidth + 1;
             })""")
    checked = field._diagnostic(page, edition, "ready")
    expect(page.locator("#verifications li[data-tone=good]")).to_have_count(7)
    expect(boxes.last).to_be_disabled()
    boxes.nth(total - 2).check()
    boxes.last.check()
    expect(page.locator("#verdict")).to_have_attribute("data-tone", "good")
    prior = field._review(page, record, checked, total)
    assert json.loads(prior)["version"] == kit.RELEASE
    page.clock.fast_forward(301_000)
    expect(page.locator("#tasks input:checked")).to_have_count(total - 2)
    field._blocked(page)
    page.clock.fast_forward(601_000)
    expect(page.locator("#reportReference")).to_contain_text("만료")
    expect(page.locator("#saveReview")).to_be_disabled()
    page.locator("#fileReview").set_input_files(dict(name="prior.json", mimeType="application/json", buffer=prior))
    expect(page.locator("#priorItems li")).to_have_count(total)
    expect(page.locator("#tasks input:checked, #tasks input:enabled")).to_have_count(0)
    ui._private(page)
    return len(ui.WIDTHS) * len(ui.THEMES)


def check(media):
    report = kit.build(media, media / kit.FOLDER, check=True)
    raw = _read(media / (kit.FOLDER + ".zip"), 512 << 10)
    assert kit.digest(raw) == report["zip_sha256"] == kit.ARCHIVE
    events, count, layouts = [], 0, 0
    with TemporaryDirectory(prefix="ag-deadline-opening-") as tmp:
        root = Path(tmp).resolve() / kit.FOLDER
        with ZipFile(BytesIO(raw)) as archive:
            archive.extractall(root.parent)
        docs = [(root / key).as_uri() for key in ("START.html", "prepare.html", "site/START.html")]
        start, prepare, site = docs
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            for edition, platform in product(ui.EDITIONS, ui.PLATFORMS):
                context = browser.new_context(offline=True, service_workers="block", accept_downloads=True,
                                              reduced_motion="reduce", locale="ko-KR")
                context.set_default_timeout(5000)
                context.on("request", lambda r: events.append("external")
                           if ui._document(r.url) not in docs and not r.url.startswith("blob:") else None)
                context.on("weberror", lambda _: events.append("error"))
                context.on("console", lambda m: events.append("console") if m.type == "error" else None)
                page = context.new_page()
                page.on("websocket", lambda _: events.append("socket"))
                page.goto(start)
                if not count:
                    layouts += ui._layouts(page, "home")
                    layouts += ui._regular(page, prepare)
                    page.locator("a[href='START.html']").first.click()
                    page.wait_for_url(start)
                layouts += _offline(page, edition, platform)
                layouts += ui._installed(page, prepare, site, edition, platform)
                layouts += _field(page, edition, platform)
                context.close()
                count += 1
    assert not os.path.lexists(tmp) and not events, events
    return dict(passed=True, chrome=version, layouts=layouts, profiles=count, release=kit.RELEASE, synthetic=True,
                zip_sha256=report["zip_sha256"], offline=True, external_requests=0, browser_errors=0,
                current_reviews=count, reference_only=count, expired_links=count, expired_diagnostics=count,
                rejected_old_release=count, rejected_admin_diagnostics=count * 6, restore_blocks=count,
                tasks=dict(standard=16, google=17), installed=False, production_approved=False, temporary_removed=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    print(json.dumps(check(cli.parse_args().media), indent=2, sort_keys=True))
