"""Offline Chrome test of R10.49.39 local intake, repeated trials, and optionally the signed-off pair files."""
from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path
import re
import runpy
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_publication_briefing import field_briefing, ubuntu_arm_field, verify_ui

sample = runpy.run_path(str(Path(__file__).resolve().parents[1] / "unit/test_performance_field_briefing.py"))["sample"]


def fixture(arch, edition, workers):
    row = sample(edition, workers, arch=arch)
    row["runs"][0]["web_capacity"]["final_visible_seconds"] = {"p95": 1, "max": 2}
    return row


def verify_trials(page, path, arch):
    old = [sample(key, workers, target=38, arch=arch, longest=31)
           for key in ("google", "standard") for workers in (4, 8)]
    old.append(sample(target=38, arch=arch, longest=29, minute=1))
    records = [sample(arch=arch, longest=35), sample(arch=arch, minute=1, longest=17),
               sample("google", arch=arch, longest=31), sample(workers=8, arch=arch, longest=22)]
    pins = ubuntu_arm_field.BUNDLES if arch == "arm64" else None
    path.write_bytes(field_briefing.render(records, target=39, ubuntu_arm_bundles=pins, baseline=old))
    page.goto(path.as_uri())
    expect(page.locator("#trial")).to_have_value("1")
    expect(page.locator("#trialRows tr")).to_have_count(4)
    expect(page.locator("#trialRows tr").nth(1)).to_contain_text("29.000초")
    expect(page.locator("#trialRows .active")).to_contain_text("17.000초")
    expect(page.locator("#alternatives tr")).to_have_count(2)
    page.locator("#limit").select_option("30")
    expect(page.locator("#range")).to_contain_text("4.000초 길었습니다.")
    expect(page.locator("#range")).to_contain_text("30초 목표 충족 1 / 2회")
    page.locator("#observations input").first.check()
    page.locator("#trial").select_option("0")
    expect(page.locator("#trialRows .active")).to_contain_text("35.000초")
    expect(page.locator("#finalMax")).to_have_text("35.000초")
    expect(page.locator("#observations input:checked")).to_have_count(0)
    expect(page.locator("#advice")).to_have_attribute("data-stage", "delay")
    page.locator("#workers").select_option("8")
    expect(page.locator("#trial")).to_be_hidden()
    expect(page.locator("#range")).to_contain_text("9.000초 짧았습니다.")
    page.locator("#edition").select_option("google")
    expect(page.locator("#trialRows tr")).to_have_count(2)
    expect(page.locator("#range")).to_contain_text("이전 버전과 같습니다.")
    expect(page.locator("#workers")).to_have_value("4")
    expect(page.locator("#workers")).to_be_disabled()
    expect(page.locator("#compare")).to_be_hidden()
    expect(page.locator("#intake")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def verify_measured(page, path, records, old, width, screens):
    page.goto(path.as_uri())
    page.locator("#limit").select_option("30")
    for edition in ("standard", "google"):
        page.locator("#edition").select_option(edition)
        rows = [row for row in records if field_briefing.identity(row, target=39)[0] == edition]
        rows.sort(key=lambda row: row["started_utc"])
        for workers in sorted({row["runs"][0]["web_capacity"]["workers"] for row in rows}):
            trials = [row for row in rows if row["runs"][0]["web_capacity"]["workers"] == workers]
            if page.locator("#workers").is_enabled():
                page.locator("#workers").select_option(str(workers))
            prior = [row for row in old if field_briefing.identity(row, target=38) == (edition, "aarch64", workers)]
            prior.sort(key=lambda row: row["started_utc"])
            assert prior and trials
            expect(page.locator("#trialRows tr")).to_have_count(len(prior) + len(trials))
            for i, row in enumerate(prior + trials):
                cells = page.locator("#trialRows tr").nth(i).locator("td")
                if i >= len(prior) and len(trials) > 1:
                    page.locator("#trial").select_option(str(i - len(prior)))
                for col, wave in enumerate(("first", "final")):
                    times = row["runs"][0]["web_capacity"][wave + "_visible_seconds"]
                    expect(cells.nth(col)).to_have_text(f"{times['max']:.3f}초")
                    if i >= len(prior):
                        expect(page.locator(f"#{wave}95")).to_have_text(f"{times['p95']:.3f}초")
                        expect(page.locator(f"#{wave}Max")).to_have_text(f"{times['max']:.3f}초")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if screens and width in (1366, 375):
                page.screenshot(path=screens / f"comparison-{edition}-{workers}-{width}.png", full_page=True)
    if width == 1366:
        assert re.search(rb"/Type /Page\b", page.pdf(prefer_css_page_size=True))


def check(args):
    if not __debug__:
        raise RuntimeError("Run without Python optimization.")
    if args.folder:
        from scripts import build_performance_room as delivery
        final = args.folder.resolve() / "RESULTS.html"
        records = delivery.load_measurements(args.records)
        old = delivery.baseline_records(args.baseline)
        assert final.read_bytes() == delivery.measurement_page(args.records, baseline=args.baseline)
        with ZipFile(args.folder / (delivery.NAME + ".zip")) as archive:
            assert archive.read(delivery.NAME + "/RESULTS.html") == final.read_bytes()
        if args.screens:
            args.screens.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as tmp, sync_playwright() as p:
        with p.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            for arch in ("amd64", "arm64"):
                pins = ubuntu_arm_field.BUNDLES if arch == "arm64" else None
                html = field_briefing.render(target=39, ubuntu_arm_bundles=pins)
                if args.folder:
                    with ZipFile(args.folder / (delivery.NAME + ".zip")) as archive:
                        path = f"{delivery.NAME}/{arch}/{delivery.NAME}-{arch}.zip"
                        with ZipFile(BytesIO(archive.read(path))) as kit:
                            assert html == kit.read("START.html")
                            with ZipFile(BytesIO(kit.read("prepare.pyz"))) as sub:
                                assert sub.read("START.html") == html
                start = (Path(tmp) / "START.html").resolve()
                start.write_bytes(html)
                for width, theme in ((1366, "light"), (768, "dark"), (375, "light"), (320, "dark")):
                    errors = []
                    with browser.new_context(viewport={"width": width, "height": 870}, color_scheme=theme,
                                             offline=True, locale="ko-KR", service_workers="block") as ctx:
                        ctx.on("request", lambda r: errors.append("network") if not r.url.startswith("file:") else None)
                        ctx.on("weberror", lambda e: errors.append(str(e.error)))
                        page = ctx.new_page()
                        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                        verify_ui(page, start, html, arch, width, fixture=fixture, previous=38)
                        verify_trials(page, start.parent / "EXAMPLE.html", arch)
                        measured = args.folder and arch == "arm64"
                        if measured:
                            verify_measured(page, final, records, old, width, args.screens)
                        assert not errors and not ctx.cookies(), errors
                        print("PASS offline Chrome", browser.version, arch, width, theme,
                              "synthetic + measured report" if measured else "synthetic UI", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, help="Optional finished Ubuntu field delivery folder")
    parser.add_argument("--records", type=Path, action="append", default=[])
    parser.add_argument("--baseline", type=Path, action="append", default=[])
    parser.add_argument("--screens", type=Path, help="New directory for screenshots of measured results")
    options = parser.parse_args()
    if bool(options.records) != bool(options.folder) or (options.screens or options.baseline) and not options.folder:
        parser.error("--folder and --records are required together to check actual measurements.")
    check(options)
