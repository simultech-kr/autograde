"""Check the Ubuntu faculty comparison against four independently pinned reports."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_fast_classroom_room, build_quiz_room, build_recovery_room, field_briefing
from scripts import build_portal_room


def check(folder, captures):
    target, room, total = {
        build_quiz_room.NAME: (44, build_quiz_room, 9),
        build_recovery_room.NAME: (45, build_recovery_room, 10),
        build_fast_classroom_room.NAME: (46, build_fast_classroom_room, 10),
        **{entry[0].name: (target, build_portal_room, 10)
           for target, entry in build_portal_room.TARGETS.items()},
    }[folder.name]
    if not __debug__:
        raise RuntimeError("Enable assertions")
    raw = Path(room.__file__).parent / f"distribution_inputs/classroom-49{target}"
    sources = [raw / "workers4", raw / "workers8"]
    selection = {"target": target} if room is build_portal_room else {}
    records = room.load_measurements(sources, **selection)
    measured = {(field_briefing.identity(row, target=target)[0], row["runs"][0]["web_capacity"]["workers"]):
                row["runs"][0]["web_capacity"] for row in records}
    assert len(measured) == 4
    data = room.measurement_page(sources, **selection)
    with ZipFile(folder / (folder.name + ".zip")) as archive:
        assert archive.read(folder.name + "/RESULTS.html") == data == (folder / "RESULTS.html").read_bytes()
    captures.mkdir(mode=0o700)
    issues = []
    landing = (folder / "START.html").as_uri()
    results = (folder / "RESULTS.html").as_uri()
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        for width, color in ((320, "dark"), (1280, "light")):
            with browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                     viewport={"width": width, "height": 980}, color_scheme=color) as ctx:
                ctx.on("request", lambda r: None if r.url.split("#")[0] in (landing, results) else issues.append("request"))
                ctx.on("weberror", lambda e: issues.append(str(e.error)))
                ctx.on("console", lambda m: issues.append(m.text[:180]) if m.type == "error" else None)
                page = ctx.new_page()
                page.goto(landing)
                page.locator('a[href="RESULTS.html"]').click()
                expect(page).to_have_url(results)
                expect(page.locator("#limit")).to_have_value("30")
                expect(page.locator("#edition")).to_have_value("standard")
                expect(page.locator("#workers")).to_have_value("4")
                expect(page.locator("#observations")).to_have_count(0)
                for edition in ("standard", "google"):
                    page.locator("#edition").select_option(edition)
                    for workers in (4, 8):
                        page.locator("#workers").select_option(str(workers))
                        metrics = measured[(edition, workers)]
                        for wave in ("first", "final"):
                            wait = metrics[wave + "_visible_seconds"]
                            expect(page.locator("#" + wave + "Max")).to_have_text(f"{wait['max']:.3f}초")
                            expect(page.locator("#" + wave + "95")).to_have_text(f"{wait['p95']:.3f}초")
                        for i, count in enumerate((4, 8)):
                            record = measured[(edition, count)]
                            line = page.locator("#alternatives tr").nth(i)
                            expect(line.locator("th")).to_have_text(f"{count}개")
                            expect(line.locator("td")).to_have_text(
                                [f"{record[w + '_visible_seconds']['max']:.3f}초" for w in ("first", "final")])
                        expect(page.locator("#alternatives tr.active th")).to_have_text(f"{workers}개")
                        for limit in (0, 15, 60, 30):
                            page.locator("#limit").select_option(str(limit))
                            worst = max(metrics[wave + "_visible_seconds"]["max"] for wave in ("first", "final"))
                            mode = "goal" if not limit else ("delay" if worst > limit else "room")
                            expect(page.locator("#advice")).to_have_attribute("data-stage", mode)
                            if target >= 45 and mode == "delay":
                                other = measured[(edition, 12 - workers)]
                                alt = max(other[w + "_visible_seconds"]["max"] for w in ("first", "final"))
                                tip = page.locator("#advice")
                                expect(tip).to_contain_text(f"작업자 {12 - workers}개")
                                expect(tip).to_contain_text(f"{alt:.3f}초")
                                expect(tip).to_contain_text("두 설정 모두" if alt > limit else "이 조건으로")
                            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        if target >= 45 and edition == "google" and workers == 8:
                            page.screenshot(path=captures / f"google-{width}.png", full_page=True)
                        if edition == "standard" and workers == 4:
                            page.screenshot(path=captures / f"results-{width}.png", full_page=True)
                            pdf = page.pdf(prefer_css_page_size=True)
                            assert len(re.findall(rb"/Type /Page\b", pdf)) == 1
                page.locator(".field-return").click()
                expect(page).to_have_url(landing + "#field")
                expect(page.locator("#field")).to_be_in_viewport()
                expect(page.locator("#field-summary")).to_contain_text(f"0 / {total}")
                assert not ctx.cookies() and not issues, issues
        summary = dict(browser=browser.version, widths=[320, 1280], first_and_final=True,
                       workers=[4, 8], editions=["standard", "google"], limits=[0, 15, 60, 30],
                       print_pages=1, external_requests=0, production_approved=False)
        (captures / "check.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps(summary))


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("screens", type=Path)
    args = parser.parse_args()
    check(args.folder.resolve(strict=True), args.screens)
