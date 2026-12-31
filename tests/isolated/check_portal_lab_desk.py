"""Offline UX checks for the R10.49.49 field desk. All simulated states stay in memory."""
from argparse import ArgumentParser
from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_portal_room as room


def upload(page, row, name="trial-file"):
    body = json.dumps(row, ensure_ascii=False, indent=2).encode()
    page.locator("#" + name).set_input_files({"name": "report.json", "mimeType": "application/json", "buffer": body})


def exercise(page, source, sample, output):
    page.goto(source.as_uri())
    width = page.viewport_size["width"]
    page.on("dialog", lambda dialog: dialog.accept())
    panel = page.locator("#readiness")
    choices = page.locator("#field-list select")
    current = page.locator("#room-local")
    imported = page.locator("#room-imported")
    jump = page.locator("#room-next")

    def state(value):
        expect(panel).to_have_attribute("data-verdict", value)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator("nav a").count() == 4
        assert len(set(page.locator("nav a").evaluate_all(
            "links => links.map(link => [link.offsetWidth,link.offsetHeight].join(','))"))) <= 2

    state("missing")
    assert choices.count() == 10
    for link in page.locator("nav a").all():
        link.click()
        expect(link).to_have_attribute("aria-current", "location")
    jump.click()
    expect(page.locator("#edition")).to_be_focused()
    for _ in range(2):
        upload(page, sample)
        state("sample")
        expect(current).to_be_hidden()
        expect(current).to_be_disabled()
        expect(page.locator("#room-example")).to_have_text(
            "개발팀 예시입니다. 현장 장비에서 만든 report.json을 선택하세요.")
        if output:
            page.locator("#readiness").screenshot(path=output / f"sample-{width}.png")
        page.locator("#trial-clear").click()
        state("missing")

    # Use a clearly separate synthetic timestamp to activate the operator flow.
    local = deepcopy(sample)
    local["started_utc"] = (datetime.fromisoformat(sample["started_utc"]) - timedelta(days=1)).isoformat()
    slow = deepcopy(local)
    slow["runs"][0]["web_capacity"]["final_visible_seconds"]["max"] = 30.001
    upload(page, slow)
    state("slow")
    jump.click()
    expect(page.locator("#trial-instructions")).to_be_focused()
    choices.nth(3).select_option("fail")
    state("blocked")
    jump.click()
    expect(choices.nth(3)).to_be_focused()
    choices.nth(3).select_option("pending")
    state("slow")
    upload(page, local)
    state("confirm")
    jump.click()
    expect(current).to_be_focused()
    current.check()
    state("pending")
    jump.click()
    expect(choices.first).to_be_focused()
    for choice in choices.all():
        choice.select_option("pass")
    state("review")
    jump.click()
    expect(page.locator("#field-save")).to_be_focused()
    with page.expect_download() as saved:
        page.locator("#field-save").click()
    raw = saved.value.path().read_bytes()
    checklist = json.loads(raw)
    assert checklist["production_approved"] is False
    assert "report" not in checklist and "started_utc" not in checklist
    page.locator("#field-file").set_input_files(
        {"name": "checklist.json", "mimeType": "application/json", "buffer": raw})
    state("recheck")
    jump.click()
    expect(imported).to_be_focused()
    imported.check()
    state("review")
    choices.first.select_option("fail")
    state("blocked")
    expect(imported).not_to_be_checked()
    expect(current).to_be_checked()
    choices.first.select_option("pass")
    state("recheck")
    imported.check()
    state("review")
    upload(page, dict(local, production_approved=True))
    state("missing")
    expect(current).not_to_be_checked()
    expect(choices.last).to_have_value("pass")
    upload(page, local)
    state("confirm")
    current.check()
    state("review")
    page.locator("#workers").select_option("8")
    state("missing")
    expect(current).not_to_be_checked()
    expect(imported).to_be_hidden()
    expect(choices.first).to_have_value("pending")
    page.locator("#edition").select_option("google")
    state("missing")
    expect(page.locator("#room-settings")).to_contain_text("Google 연동판 · 작업자 8개")
    expect(page.locator("#room-review")).to_contain_text("0 / 11")
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def check(directory, output):
    records = room.load_measurements([room.issued.HERE / "distribution_inputs/classroom-4949/workers4"], target=49)
    sample = next(row for row in records if row["kit_sha256"] == room.lab.ARCHIVES["standard"])
    output.mkdir()
    errors = []
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        embedded = Path(tmp) / "START.html"
        if directory:
            direct = directory / "START.html"
            archive = directory / (room.LAB.name + ".zip")
            with ZipFile(archive) as z:
                embedded.write_bytes(z.read(room.LAB.name + "/START.html"))
            assert embedded.read_bytes() == room.issued.operator_page(release=room.LAB)
        else:
            direct = Path(tmp) / "direct.html"
            direct.write_bytes(room.issued.operator_page(release=room.LAB, direct_hash="1" * 64))
            embedded.write_bytes(room.issued.operator_page(release=room.LAB))
        widths = (1280, 768, 375, 320)
        browser = pw.chromium.launch(channel="chrome")
        for source in (direct, embedded):
            for width in widths:
                with browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                         viewport={"width": width, "height": 930},
                                         color_scheme="dark" if width in (768, 320) else "light") as ctx:
                    ctx.on("request", lambda req: errors.append(req.url)
                           if not req.url.startswith(("file:", "blob:")) else None)
                    ctx.on("weberror", lambda err: errors.append(str(err.error)))
                    page = ctx.new_page()
                    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                    exercise(page, source, sample, output if source == direct else None)
                    assert not errors and not ctx.cookies(), errors
        report = dict(chrome=browser.version, widths=widths, operator_zip=bool(directory), offline=True,
                      direct=sha256(direct.read_bytes()).hexdigest(), embedded=sha256(embedded.read_bytes()).hexdigest(),
                      synthetic=True, samples_excluded=True, revoked_after_change=True, late_blocked=True,
                      official_approval=False, external_requests=0)
        browser.close()
        (output / "desk.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    print(json.dumps(check(options.folder, options.output)))
