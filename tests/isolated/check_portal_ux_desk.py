"""Visit workflow for the R10.49.50 field release. No network or real accounts."""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import file_digest, sha256
import json
from pathlib import Path
from runpy import run_path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_portal_room as room
from scripts import build_ubuntu_field_4927 as field
from scripts.portal_update import ux_release


def load(page, item, input_id="trial-file"):
    body = json.dumps(item, ensure_ascii=False, indent=2).encode()
    page.locator("#" + input_id).set_input_files({
        "name": "report.json" if input_id == "trial-file" else "checklist.json",
        "mimeType": "application/json", "buffer": body,
    })


def exercise(page, source, examples, output):
    page.set_default_timeout(4500)
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(source.as_uri())
    width = page.viewport_size["width"]
    steps = page.locator("#visit-nav a")
    panel = page.locator("#readiness")
    timing = page.locator("#visit-measurement")
    manual = page.locator("#visit-checklist")
    imported = page.locator("#room-imported")
    local = page.locator("#room-local")
    choices = page.locator("#field-list select")
    next_button = page.locator("#room-next")
    expect(page.locator("#visit-version")).to_have_text(ux_release.VERSION)

    def status(value):
        expect(panel).to_have_attribute("data-verdict", value)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        assert steps.evaluate_all("links => links.map(link => link.hash)") == [
            "#check-title", "#run-title", "#results-title", "#field"]
        assert steps.evaluate_all("""links => {
            const boxes = links.map(link => link.getBoundingClientRect());
            return boxes.every(box => box.height >= 44 &&
              Math.abs(box.height - boxes[0].height) < 1 && Math.abs(box.width - boxes[0].width) < 1)
              && boxes[0].top === boxes[1].top && boxes[2].top === boxes[3].top;
        }""")

    status("missing")
    assert choices.count() == 12
    expect(page.locator("#check-courseMenu-detail")).to_contain_text("이전 과제와 학생 검색어")
    expect(page.locator("#check-studentReturn-detail")).to_contain_text("뒤로 가기")
    if output and width in (1280, 375):
        page.screenshot(path=output / f"entry-{width}.png")
    for link in steps.all():
        link.press("Enter")
        expect(link).to_have_attribute("aria-current", "location")
        assert link.evaluate("""link => {
            const target = document.querySelector(link.hash);
            return document.activeElement === target &&
              target.getBoundingClientRect().top >= link.parentElement.getBoundingClientRect().bottom;
        }"""), (width, link.get_attribute("href"))
    assert page.locator("#visit-nav").bounding_box()["y"] <= 1
    next_button.click()
    expect(page.locator("#edition")).to_be_focused()

    for example in examples:
        selected = next(key for key, value in ux_release.ARCHIVES.items() if value == example["kit_sha256"])
        count = str(example["runs"][0]["web_capacity"]["workers"])
        page.locator("#edition").select_option(selected)
        page.locator("#workers").select_option(count)
        load(page, example)
        status("sample")
        expect(local).to_be_disabled()
        expect(timing).to_contain_text("예시")
        expect(manual).to_have_text("새 점검표")
        if output and selected == "standard" and count == "4":
            panel.screenshot(path=output / f"sample-{width}.png")
    if examples:
        page.locator("#edition").select_option("standard")
        page.locator("#workers").select_option("4")
    # Use synthetic data for status transitions even when the real measurements
    # exceed the 30 second limit. Never edit an actual machine report.
    synthetic = run_path(str(Path(__file__).resolve().parents[1] /
                             "unit/test_publication_field_briefing.py"))["fresh"]("arm64", "standard", 4)
    synthetic.update(kit_sha256=ux_release.ARCHIVES["standard"], runner_sha256=field.runner_hash(50),
                     started_utc="2026-01-01T16:02:03.000000+00:00")
    later = deepcopy(synthetic)
    later["runs"][0]["web_capacity"]["final_visible_seconds"]["max"] = 30.001
    load(page, later)
    status("slow")
    next_button.click()
    expect(page.locator("#trial-instructions")).to_be_focused()
    load(page, synthetic)
    status("confirm")
    expect(timing).to_contain_text("한국 시간")
    expect(timing).to_contain_text("1:02:03")
    expect(timing).not_to_contain_text("예시")
    load(page, dict(synthetic, kit_sha256=room.lab.ARCHIVES["standard"], runner_sha256=field.runner_hash(49)))
    status("missing")
    expect(page.locator("#trial-message")).to_have_class("error")
    load(page, synthetic)
    status("confirm")
    local.check()
    status("pending")
    for choice in choices.all():
        choice.select_option("pass")
    status("review")
    expect(manual).to_contain_text("저장 전")
    with page.expect_download() as download:
        page.locator("#field-save").click()
    checklist = json.loads(download.value.path().read_bytes())
    assert checklist["production_approved"] is False and checklist["version"] == ux_release.VERSION
    assert set(checklist) == {"schema", "version", "saved_utc", "edition", "workers",
                              "production_approved", "status", "checks"}
    assert checklist["edition"] == "standard" and checklist["workers"] == 4
    assert checklist["checks"]["courseMenu"] == checklist["checks"]["studentReturn"] == "pass"
    expect(manual).to_contain_text("저장 요청")
    for invalid, message in (
        (dict(checklist, version="R10.49.49"), "R10.49.50"),
        (dict(checklist, edition="google"), "일치하지 않습니다"),
        (dict(checklist, workers=8), "일치하지 않습니다"),
        (dict(checklist, checks={k: v for k, v in checklist["checks"].items() if k != "courseMenu"}), "R10.49.50"),
        (synthetic, "R10.49.50"),
    ):
        page.locator("#field-message").evaluate("el => { el.textContent = '' }")
        load(page, invalid, "field-file")
        expect(page.locator("#field-message")).to_contain_text(message)
        expect(manual).to_contain_text("저장 요청")
        status("review")
    load(page, checklist, "field-file")
    status("recheck")
    expect(manual).to_contain_text("불러옴")
    expect(manual).to_contain_text("한국 시간")
    imported.check()
    status("review")
    # Replacing the measured file must invalidate both confirmations.
    load(page, synthetic)
    status("confirm")
    expect(imported).not_to_be_checked()
    expect(local).not_to_be_checked()
    local.check()
    status("recheck")
    imported.check()
    status("review")
    for key in ("courseMenu", "studentReturn"):
        choice = page.locator("#check-" + key)
        choice.select_option("fail")
        status("blocked")
        expect(manual).to_contain_text("수정 중")
        expect(imported).not_to_be_checked()
        next_button.click()
        expect(choice).to_be_focused()
        expect(page.locator("#check-" + key + "-fix")).to_be_visible()
        if output and key == "courseMenu" and width in (1280, 320):
            page.screenshot(path=output / f"check-{width}.png")
        choice.select_option("pass")
        status("recheck")
        imported.check()
    status("review")
    load(page, checklist)
    status("missing")
    expect(local).not_to_be_checked()
    expect(timing).to_contain_text("열어 주세요")
    expect(choices.last).to_have_value("pass")
    page.locator("#workers").select_option("8")
    expect(manual).to_have_text("새 점검표")
    page.locator("#edition").select_option("google")
    status("missing")
    assert choices.count() == 13
    expect(page.locator("#room-settings")).to_contain_text("Google 연동판 · 작업자 8개")
    expect(page.locator("#room-review")).to_contain_text("0 / 13")
    expect(choices.first).to_have_value("pending")
    expect(imported).to_be_hidden()
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def run(direct, embedded, output, examples):
    output.mkdir()
    widths = (1280, 768, 740, 375, 320)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        for source in (direct, embedded):
            for width in widths:
                with browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                         viewport={"width": width, "height": 930},
                                         timezone_id="America/Los_Angeles",
                                         color_scheme="dark" if width in (768, 320) else "light") as context:
                    context.on("request", lambda req: errors.append(req.url)
                               if not req.url.startswith(("file:", "blob:")) else None)
                    context.on("weberror", lambda err: errors.append(str(err.error)))
                    page = context.new_page()
                    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                    exercise(page, source, examples, output if source == direct else None)
                    assert not errors and not context.cookies(), errors
        report = dict(chrome=browser.version, widths=widths, offline=True, synthetic=True,
                      direct=sha256(direct.read_bytes()).hexdigest(), embedded=sha256(embedded.read_bytes()).hexdigest(),
                      version=ux_release.VERSION, official_approval=False, external_requests=0,
                      previous_checklist_rejected=True, previous_measurement_rejected=True,
                      samples_excluded=bool(examples), example_count=len(examples), reset_after_new_measurement=True,
                      sticky_menu=True, keyboard=True, korean_time=True, slow_blocked=True,
                      checks={"standard": 12, "google": 13})
        browser.close()
        (output / "desk.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report


def check(folder, records, output):
    if not __debug__:
        raise ValueError("Keep assertions enabled.")
    release, policy = room.TARGETS[50]
    assert policy == ux_release
    direct = folder / "START.html"
    archive = folder / (release.name + ".zip")
    with archive.open("rb") as src:
        digest = file_digest(src, "sha256").hexdigest()
    assert direct.read_bytes() == room.issued.operator_page(release=release, direct_hash=digest)
    examples = []
    if records:
        examples = room.load_measurements(records, target=50)
        assert [item["runs"][0]["web_capacity"]["workers"] for item in examples] == [4, 4, 8, 8]
    else:
        assert not room.UX_SAMPLE_TIMES, "Use --workers4 when verifying the published ZIP."
    with TemporaryDirectory(dir=output.parent) as tmp:
        embedded = Path(tmp) / "START.html"
        with ZipFile(archive) as z:
            embedded.write_bytes(z.read(release.name + "/START.html"))
        assert embedded.read_bytes() == room.issued.operator_page(release=release)
        return run(direct, embedded, output, examples)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--workers4", type=Path)
    mode.add_argument("--bootstrap", action="store_true", help="Only the preview without reference measurements")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    folders = [args.workers4, args.workers4.with_name("workers8")] if args.workers4 else []
    print(json.dumps(check(args.folder.resolve(), folders, args.output.resolve())))
