"""Exercise the actual offline Ubuntu handoff with a local Chrome installation."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
from scripts import build_ubuntu_room as delivery
from check_ubuntu_field_briefing import _scores


def _instructions(page, *, digest=None, name=None):
    for edition in ("standard", "google"):
        page.locator("#edition").select_option(edition)
        for workers in (4, 8):
            page.locator("#workers").select_option(str(workers))
            for install in (False, True):
                page.locator("#install").set_checked(install)
                base = f"python3.12 -ISB check-lab.py --edition {edition}"
                if digest:
                    base = (f"echo '{digest} *{name}.zip' | sha256sum -c - && "
                            f"python3.12 -ISB {name}.zip --edition {edition}")
                commands = {
                    "verify": base if digest else "sha256sum -c SHA256SUMS && " + base,
                    "command": base + f" --rehearse --workers {workers}" + (" --install-grader" if install else ""),
                }
                for key, command in commands.items():
                    element = page.locator("#" + key)
                    assert element.inner_text().strip() == command
                    page.locator("#" + ("copy" if key == "command" else "copy-verify")).click()
                    assert page.evaluate("window.copiedCommand") == command
    page.locator("#edition").select_option("standard")
    expect(page.locator("#install")).not_to_be_checked()
    page.evaluate("() => { navigator.clipboard.writeText = () => Promise.reject(new Error('no clipboard')); }")
    page.locator("#copy").click()
    expect(page.locator("#copied")).to_contain_text("Ctrl+C")
    assert page.evaluate("String(window.getSelection())") == page.locator("#command").text_content()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _measurements(page, target=31, *, empty=False):
    rows = json.loads(page.locator("#examples").text_content())
    if empty:
        assert rows == []
        expect(page.locator("#intake")).to_be_visible()
        expect(page.locator("#results")).to_be_hidden()
        expect(page.locator("#print")).to_be_hidden()
        expect(page.locator("#mode")).to_contain_text("결과 미선택")
        expect(page.locator("#load")).to_be_enabled()
        return
    assert rows
    expect(page.locator("#intake")).to_be_hidden()
    comparison = target in (39, 40, 41)
    if comparison:
        baseline = json.loads(page.locator("#config").text_content())["baseline"]
    keys = [delivery.field_briefing.identity(row, target=target) for row in rows]
    for index, row in enumerate(rows):
        edition, cpu, workers = keys[index]
        assert cpu == "aarch64"
        page.locator("#edition").select_option(edition)
        counts = {key[2] for key in keys if key[0] == edition}
        if comparison and len(counts) == 1:
            expect(page.locator("#workers")).to_be_disabled()
            expect(page.locator("#workers")).to_have_value(str(workers))
            expect(page.locator("#compare")).to_be_hidden()
        else:
            page.locator("#workers").select_option(str(workers))
            expect(page.locator("#compare")).to_be_visible()
            expect(page.locator("#alternatives tr")).to_have_count(2)
        if comparison:
            trials = keys.count(keys[index])
            if trials > 1:
                page.locator("#trial").select_option(str(keys[:index].count(keys[index])))
            prior = len(baseline.get(f"{edition}-{workers}", ()))
            expect(page.locator("#trialRows tr")).to_have_count(prior + trials)
            if prior or trials > 1:
                expect(page.locator("#series")).to_be_visible()
            else:
                expect(page.locator("#series")).to_be_hidden()
            if prior:
                expect(page.locator("#trialRows tr").first).to_contain_text(f"R10.49.{target - 1}")
            expect(page.locator("#trialRows .active")).to_contain_text(f"R10.49.{target}")
            if target == 41:
                if prior:
                    reference = baseline[f"{edition}-{workers}"]
                    for order, pair in enumerate(reference):
                        actual = page.locator("#trialRows tr").nth(order).locator("td").all_inner_texts()
                        assert [float(item.rstrip("초")) for item in actual] == pair
                current = [row["runs"][0]["web_capacity"][wave + "_visible_seconds"]["max"]
                           for wave in ("first", "final")]
                actual = page.locator("#trialRows .active td").all_inner_texts()
                assert [float(item.rstrip("초")) for item in actual] == current
        _scores(page, row)
        m = row["runs"][0]["web_capacity"]
        worst = max(m[wave + "_visible_seconds"]["max"] for wave in ("first", "final"))
        for limit in (15, 30, 60):
            page.locator("#limit").select_option(str(limit))
            expect(page.locator("#verdict")).to_contain_text(
                "목표를 넘긴" if worst > limit else "목표 시간 안에")
            if target in (38, 39, 40, 41):
                expect(page.locator("#advice")).to_have_attribute(
                    "data-stage", "delay" if worst > limit else "room")
        page.locator("#observations input").first.check()
    page.locator("#edition").select_option("standard")
    expect(page.locator("#observations input:checked")).to_have_count(0)
    page.emulate_media(media="print")
    expect(page.locator("button#print")).to_be_hidden()
    assert page.pdf(prefer_css_page_size=True).startswith(b"%PDF")


def check_publication(folder, screenshots, *, performance=False, transfer=False, draft=False, records=(), baseline=()):
    from scripts import build_publication_room as pub

    if performance or transfer or draft:
        if draft:
            from scripts import build_draft_room as current
        elif transfer:
            from scripts import build_transfer_room as current
        else:
            from scripts import build_performance_room as current
        release = current.RELEASE
        results = current.measurement_page(records, baseline)
    else:
        release = pub.PUBLISHED
        results = pub.measurement_page(pub.load_records())
    target = 38 if performance and not records else release.target
    empty = (transfer or draft) and not records
    result_label = "empty" if empty else f".{target}"
    archive = folder / (release.name + ".zip")
    with archive.open("rb") as source:
        digest = file_digest(source, "sha256").hexdigest()
    assert (folder / "START.html").read_bytes() == pub.operator_page(direct_hash=digest, release=release)
    assert (folder / "RESULTS.html").read_bytes() == results
    screenshots.mkdir()
    with TemporaryDirectory() as tmp, ZipFile(archive) as z, sync_playwright() as p, p.chromium.launch(
            channel="chrome", chromium_sandbox=True) as browser:
        extracted = Path(tmp).resolve()
        for name in ("START.html", "RESULTS.html", "README.md"):
            (extracted / name).write_bytes(z.read(release.name + "/" + name))
        assert (extracted / "START.html").read_bytes() == pub.operator_page(release=release)
        assert (extracted / "RESULTS.html").read_bytes() == (folder / "RESULTS.html").read_bytes()
        for width, theme in ((1366, "light"), (768, "dark"), (375, "dark"), (320, "light")):
            with browser.new_context(offline=True, locale="ko-KR", service_workers="block", color_scheme=theme,
                                     viewport={"width": width, "height": 960}) as context:
                errors = []
                context.on("request", lambda r: errors.append("network") if not r.url.startswith("file:") else None)
                context.on("weberror", lambda error: errors.append(str(error.error)))
                page = context.new_page()
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.add_init_script("""Object.defineProperty(navigator,'clipboard',
                    {value:{writeText:async text => {window.copiedCommand = text;}}});""")
                for path, pin in ((extracted, None), (folder, digest)):
                    page.goto((path / "START.html").as_uri())
                    assert release.version in page.locator("header").inner_text()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    expect(page.locator("#install")).not_to_be_checked()
                    if pin and width in (1366, 375):
                        page.screenshot(path=screenshots / f"start-{width}.png", full_page=True)
                    _instructions(page, digest=pin, name=release.name)
                    page.locator('a[href="RESULTS.html"]').click()
                    expect(page).to_have_url((path / "RESULTS.html").as_uri())
                    expect(page.locator("header")).to_contain_text(f"R10.49.{target}")
                    if pin:
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        if width in (1366, 375):
                            page.locator("#limit").select_option("30")
                            page.screenshot(path=screenshots / f"results-{width}.png", full_page=True)
                        if performance and not records:
                            expect(page.locator("main")).to_contain_text("이전 버전 R10.49.38의 참고 기록")
                        _measurements(page, target, empty=empty)
                assert not context.cookies() and not errors, errors
                print(f"Ubuntu {release.version} · both delivery paths · results {result_label} "
                      f"· {width}px · {theme} · OK")


def check(folder):
    if not __debug__:
        raise ValueError("Run without -O")
    files = {"START.html": delivery.operator_page(), "RESULTS.html": delivery.measurement_page()}
    with TemporaryDirectory() as tmp, sync_playwright() as p, p.chromium.launch(
        channel="chrome", chromium_sandbox=True
    ) as browser:
        base = Path(tmp).resolve()
        for name, expected in files.items():
            if folder:
                assert (folder / name).read_bytes() == expected
            (base / name).write_bytes(expected)
        for width, theme in ((1280, "light"), (768, "dark"), (375, "light"), (320, "dark")):
            errors = []
            with browser.new_context(offline=True, locale="ko-KR", service_workers="block", color_scheme=theme,
                                     viewport={"width": width, "height": 860}) as context:
                context.on("request", lambda r: errors.append("network")
                           if r.url.startswith(("http:", "https:")) else None)
                context.on("weberror", lambda error: errors.append(str(error.error)))
                page = context.new_page()
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                # Keep the operator's actual clipboard untouched.
                page.add_init_script("""Object.defineProperty(navigator,'clipboard',
                    {value:{writeText:async text => {window.copiedCommand = text;}}});""")
                page.goto((base / "START.html").as_uri())
                expect(page.locator("#install")).not_to_be_checked()
                _instructions(page)
                link = page.locator('a[href="RESULTS.html"]').first
                expect(link).to_be_visible()
                link.click()
                expect(page).to_have_url((base / "RESULTS.html").as_uri())
                _measurements(page)
                assert not context.cookies() and not errors, errors
                print(f"Ubuntu quick start and measured results · {width}px · {theme} · OK")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path)
    screens = parser.add_mutually_exclusive_group()
    screens.add_argument("--publication-screens", type=Path, help="Check the .38 transfer and save new screenshots")
    screens.add_argument("--performance-screens", type=Path, help="Check the .39 transfer and save new screenshots")
    screens.add_argument("--transfer-screens", type=Path, help="Check the .40 transfer and save new screenshots")
    screens.add_argument("--draft-screens", type=Path, help="Check the .41 transfer and save new screenshots")
    parser.add_argument("--records", type=Path, action="append", default=[], help="Approved current VM run folder")
    parser.add_argument("--baseline", type=Path, action="append", default=[], help="Preceding release VM run folder")
    args = parser.parse_args()
    if (args.records or args.baseline) and not (args.performance_screens or args.transfer_screens or args.draft_screens):
        parser.error("Use --performance-screens (.39), --transfer-screens (.40) or --draft-screens (.41) for trial comparisons")
    screenshots = args.publication_screens or args.performance_screens or args.transfer_screens or args.draft_screens
    if screenshots:
        if not args.folder or not __debug__:
            parser.error("Supply --folder and run with assertions enabled")
        check_publication(args.folder.resolve(), screenshots, performance=bool(args.performance_screens),
                          transfer=bool(args.transfer_screens), draft=bool(args.draft_screens),
                          records=args.records, baseline=args.baseline)
    else:
        check(args.folder)
