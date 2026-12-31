"""Check the offline Python instructor demo using real local files and a fresh, isolated Chrome profile.

Usage: python -IB tests/isolated/check_teaching_demo.py FOLDER SCREENSHOTS
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from io import BytesIO
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from check_bicycle_workshop import ORIGINAL, CORRECTED, _grade
    from scripts import build_publication_room, build_teaching_demo, field_briefing
finally:
    del sys.path[:2]


PINS = {
    "practice.html": "b335474ff0a6b6428af1dcf730c75934bf8e3091786ca946ea612048b4022cc9",
    "scores.html": "40a8bc6b3052b3abb880d2adff279552dcf3c0d44e9933cfb542588493234622",
    "score-input.xlsx": "8312a64246af5be4e39832a86d14825cd79354b2527b045562e74337ab7a1c29",
}
STEPS = ("practice", "scores", "results")
WORKSHOP_PINS = {
    "workshop.html": "36243aa7b482ee47c3784e85c40f2a3ad2f97a75befd360923408161e207f22b",
    "classroom.html": "294d6b7735398a1b88e72f5e42358e67bd4442297d44e0ec3624a1d2dccebe01",
}
SCREENS = ((1366, 880, "light"), (768, 1024, "dark"), (375, 812, "light"), (320, 720, "dark"))


def measurements(root, records=(), baseline=(), *, target=None):
    """Recompute the claimed maximum using only standard-edition records from the results page."""
    target = build_teaching_demo.resolve_target(target, records, baseline)
    pins = {**PINS, **WORKSHOP_PINS} if target == 41 else PINS
    files = (*pins, "results.html", "START.html")
    if target == 41:
        assert sorted(p.name for p in root.iterdir()) == sorted((*files, "SHA256SUMS"))
    for name in files:
        item = root / name
        assert item.is_file() and not item.is_symlink(), name
        if name in pins:
            assert sha256(item.read_bytes()).hexdigest() == pins[name], name
    expected = "".join(f"{sha256((root / name).read_bytes()).hexdigest()}  {name}\n"
                       for name in sorted(files))
    assert (root / "SHA256SUMS").read_text(encoding="ascii") == expected
    report = (root / "results.html").read_bytes()
    if target in (39, 40, 41):
        if target == 41:
            from scripts import build_draft_room as perf
        elif target == 40:
            from scripts import build_transfer_room as perf
        else:
            from scripts import build_performance_room as perf
        expected_report = perf.measurement_page(records, baseline)
        if target >= 40:
            expected_report = build_teaching_demo.faculty_results(expected_report)
            assert b'README.md' not in report
        assert report == expected_report
        values = [r["runs"][0]["web_capacity"] for r in perf.load_measurements(records)
                  if field_briefing.identity(r, target=target) == ("standard", "aarch64", 4)]
        assert values
        start = (root / "START.html").read_text(encoding="utf-8")
        assert f"R10.49.{target} 표준판" in start
        if target >= 40:
            assert f"표준판 {len(values)}회 측정" in start and f"R10.49.{target - 1}" not in start
            assert ("버전별 측정 결과 비교" in start) == bool(baseline)
        return {w: {stage: max(v[w + "_" + stage + "_seconds"]["max"] for v in values)
                    for stage in ("visible", "receipt")} for w in ("first", "final")}
    assert not baseline
    payload, = re.findall(rb'<script type="application/json" id="examples">(.*?)</script>', report, re.S)
    records = json.loads(payload)
    assert records == build_publication_room.load_records(), "Demo measurements differ from the released captures"
    worst = {}
    for record in records:
        edition, arch, workers = field_briefing.identity(record, target=38)
        assert arch == "aarch64"
        if edition == "standard":
            assert str(workers) not in worst
            run = record["runs"][0]["web_capacity"]
            worst[str(workers)] = max(run[w + "_visible_seconds"]["max"] for w in ("first", "final"))
    assert set(worst) == {"4", "8"}
    return worst


def fit(page):
    assert page.evaluate("""() => {
        const html = document.documentElement;
        return Math.max(html.scrollWidth, document.body.scrollWidth) <= html.clientWidth;
    }"""), f"horizontal overflow at {page.viewport_size['width']}px"


def shot(page, dest, name):
    page.mouse.move(0, 0)
    page.evaluate("window.scrollTo(0,0)")
    page.screenshot(path=dest / f"{name}.png", full_page=True, animations="disabled")


def activate(page, name):
    page.locator("#step-" + name).click()
    for other in page.locator("nav button").evaluate_all("items => items.map(el => el.id.slice(5))"):
        panel = expect(page.locator("#panel-" + other))
        expect(page.locator("#step-" + other)).to_have_attribute("aria-pressed", str(other == name).lower())
        if other == name:
            panel.to_be_visible()
        else:
            panel.to_be_hidden()
    link = page.locator("a#" + name)
    expect(link).to_be_visible()
    expect(link).to_have_attribute("href", name + ".html")
    fit(page)


def follow(page, name, root):
    with page.expect_popup() as popup:
        page.locator("a#" + name).click()
    tab = popup.value
    tab.wait_for_load_state()
    expect(tab).to_have_url((root / (name + ".html")).as_uri())
    assert tab.evaluate("window.opener === null"), f"{name} tab shares the launcher window"
    return tab


def workshop(page, root, dest, width):
    expect(page.locator("#panel-workshop")).to_be_visible()
    expect(page.locator("header")).to_contain_text("교수자 전용 · 정답 포함")
    activate(page, "workshop")
    expect(page.locator("#count")).to_have_text("1회 통과")
    expect(page.locator(".tiles [data-hit=true]")).to_have_count(1)
    if width in (1366, 320):
        shot(page, dest, f"workshop-{width}")
    page.locator("#inclusive").press("Enter")
    expect(page.locator("#count")).to_have_text("2회 통과")
    expect(page.locator(".tiles [data-hit=true]")).to_have_count(2)
    expect(page.locator("#inclusive")).to_have_attribute("aria-pressed", "true")
    fit(page)
    page.locator("#strict").click()
    expect(page.locator("#count")).to_have_text("1회 통과")
    if width != 1366:
        return
    tab = follow(page, "workshop", root)
    source = tab.locator("#code")
    expect(source).to_be_editable()
    initial = source.input_value()
    assert initial.count("score > THRESHOLD") == 1
    for score in (60, 100):
        if score == 100:
            source.fill(initial.replace("score > THRESHOLD", "score >= THRESHOLD"))
        expect(tab.locator("#score")).to_have_text("미실행")
        tab.locator("#run").click()
        expect(tab.locator("#score")).to_have_text(f"{score}점", timeout=75000)
        expect(tab.locator("#actual")).to_contain_text("1" if score == 60 else "2")
        fit(tab)
    expect(tab.locator("#best")).to_have_text("이전 최고 60점")
    shot(tab, dest, "threshold-100")
    tab.locator("#export").click()
    expect(tab.locator("#body")).to_contain_text("학생에게 이 ZIP이나 교수자 화면 파일을 보내지 마세요")
    for key in ("instructor", "starter"):
        with tab.expect_download() as event:
            tab.locator("#" + key).click()
        item = event.value
        try:
            assert item.suggested_filename == f"Autograde-Python-count-70-{key}.zip"
            raw = item.path().read_bytes()
            if key == "instructor":
                with ZipFile(BytesIO(raw)) as archive:
                    student = archive.read("starter.zip")
                    document = json.loads(archive.read("document.json"))
                    assert len(document["tests"]) == 5 and document["negative_score"] == 60
            else:
                assert raw == student
                with ZipFile(BytesIO(raw)) as archive:
                    assert sorted(archive.namelist()) == ["README.md", "main.py"]
                    assert b"return -1" in archive.read("main.py")
        finally:
            item.delete()
    tab.keyboard.press("Escape")
    tab.close()


def classroom(tab, dest):
    expect(tab.locator("article")).to_have_count(6)
    for i, label in enumerate(("수강 확인", "코드 저장", "첫 피드백", "재제출", "코드 비교", "수업 규모")):
        item = tab.locator("article:visible")
        expect(item).to_have_attribute("data-title", label)
        if i < 5:
            expect(item.locator("img")).to_have_js_property("complete", True)
            assert item.locator("img").evaluate("el => el.naturalWidth > 0")
        if i == 1:
            expect(item).to_contain_text("자동 저장 켜기")
            shot(tab, dest, "classroom")
            item.locator(".screen").click()
            expect(tab.locator("dialog")).to_be_visible()
            tab.keyboard.press("Escape")
        fit(tab)
        tab.locator("#next").click()
    expect(tab.locator("article:visible")).to_have_attribute("data-title", "수강 확인")


def practice(tab, dest):
    source = tab.locator("#source")
    expect(source).to_be_editable()
    expect(tab.locator("#historyCount")).to_have_text("0")
    initial = source.input_value()
    assert initial.count(ORIGINAL) == 1
    tab.locator('[data-choice="700"]').click()
    _grade(tab, 1, 60)
    fit(tab)
    shot(tab, dest, "run-60")
    tab.locator("#locate").click()
    assert source.evaluate("el => el.value.slice(el.selectionStart, el.selectionEnd)") == ORIGINAL
    tab.locator("#repair").click()
    tab.locator("#applyRepair").click()
    expect(source).to_have_value(initial.replace(ORIGINAL, CORRECTED))
    expect(tab.locator("#dirty")).to_be_visible()
    expect(tab.locator("#score")).to_have_text("60")
    _grade(tab, 2, 100)
    expect(tab.locator("#best")).to_contain_text("60")
    tab.locator("#compareNow").click()
    expect(tab.locator("#delta")).to_contain_text("+40")
    expect(tab.locator("#before .minus")).to_contain_text(ORIGINAL)
    expect(tab.locator("#after .plus")).to_contain_text(CORRECTED)
    fit(tab)
    shot(tab, dest, "run-100")


def excel(page, selector):
    with page.expect_download() as event:
        page.locator(selector).click()
    download = event.value
    try:
        assert download.failure() is None
        assert download.suggested_filename.endswith(".xlsx")
        assert sha256(download.path().read_bytes()).hexdigest() == PINS["score-input.xlsx"]
    finally:
        download.delete()


def exercise(page, root, dest, width, worst, *, target=39, baseline=()):
    page.goto((root / "START.html").as_uri())
    if target == 41:
        workshop(page, root, dest, width)
    else:
        expect(page.locator("#panel-practice")).to_be_visible()
    activate(page, "practice")
    if target == 41:
        page.go_back()
        expect(page.locator("#panel-workshop")).to_be_visible()
        page.go_forward()
        expect(page.locator("#panel-practice")).to_be_visible()
        if width == 1366:
            tab = follow(page, "classroom", root)
            classroom(tab, dest)
            tab.close()
    if width in (1366, 320):
        shot(page, dest, f"practice-{width}")
    if width == 1366:
        tab = follow(page, "practice", root)
        practice(tab, dest)
        tab.close()
    activate(page, "scores")
    if target >= 40:
        expect(page.locator("#panel-scores")).to_contain_text("분반 수업 시작")
    score = page.locator("#student-score")
    absent = page.locator("#absent")
    marker = page.locator("#publish")
    expect(score).to_have_text("미공개")
    expect(absent).to_have_text("미공개")
    expect(marker).to_have_attribute("aria-pressed", "false")
    expect(page.locator("a#excel")).to_have_attribute("href", "score-input.xlsx")
    if width == 1366:
        excel(page, "a#excel")
    marker.click()
    expect(score).to_have_text("100점")
    expect(absent).to_have_text("미입력")
    expect(marker).to_have_attribute("aria-pressed", "true")
    fit(page)
    if width in (1366, 320):
        shot(page, dest, f"scores-{width}")
    marker.press("Enter")
    expect(score).to_have_text("미공개")
    expect(absent).to_have_text("미공개")
    expect(marker).to_have_attribute("aria-pressed", "false")
    if width == 1366:
        tab = follow(page, "scores", root)
        expect(tab.locator("body")).to_contain_text("학생 B")
        expect(tab.locator("body")).to_contain_text("출석 8점")
        assert tab.evaluate("Array.from(document.images).every(i => i.complete && i.naturalWidth > 0)")
        excel(tab, "a[download]")
        fit(tab)
        tab.close()
    activate(page, "results")
    if "first" in worst:
        precision = 3 if target >= 40 else 2
        for wave in ("first", "final", "first"):
            page.locator("#wave").select_option(wave)
            expect(page.locator("h1")).to_have_text("20명이 동시에 제출한 결과")
            sample = worst[wave]
            for stage, t in sample.items():
                assert page.locator("#" + stage + "-time").evaluate(
                    "el => el.offsetHeight <= Math.ceil(parseFloat(getComputedStyle(el).lineHeight))")
                assert page.locator("#" + stage).evaluate("node => node.value") == t
                expect(page.locator("#" + stage + "-time")).to_have_text(f"{t:.{precision}f}초")
            expect(page.locator("#worst")).to_have_text(f"{sample['visible']:.{precision}f}초")
            expect(page.locator("#worst")).to_have_attribute("data-over", str(sample["visible"] > 30).lower())
            expect(page.locator("#target")).to_contain_text("30초 안에" if sample['visible'] <= 30 else "30초를 넘긴")
            if target >= 40:
                expect(page.locator("#target")).to_contain_text("첫 제출 ·" if wave == "first" else "재제출 ·")
                if sample["visible"] <= 30 < max(row["visible"] for row in worst.values()):
                    expect(page.locator("#target")).to_contain_text("목표를 넘겼습니다.")
            if width in (1366, 320) and wave == "final":
                shot(page, dest, f"results-{width}")
            fit(page)
        if width == 1366:
            tab = follow(page, "results", root)
            expect(tab.locator("#results")).to_be_visible()
            if tab.locator("#edition").input_value() != "standard":
                tab.locator("#edition").select_option("standard")
            if tab.locator("#workers").input_value() != "4":
                tab.locator("#workers").select_option("4")
            rows = tab.locator("#trialRows")
            expect(rows.locator(".active")).to_contain_text(f"R10.49.{target}")
            if target == 39 or baseline:
                expect(tab.locator("#series")).to_be_visible()
                expect(rows).to_contain_text(f"R10.49.{target - 1}")
            else:
                expect(rows).not_to_contain_text(f"R10.49.{target - 1}")
            if target >= 40:
                expect(rows).not_to_contain_text(f"R10.49.{target - 2}")
            current = rows.locator("tr").filter(has_text=f"R10.49.{target}")
            for column, wave in enumerate(("first", "final"), 1):
                assert f"{worst[wave]['visible']:.3f}초" in current.locator(f"td:nth-of-type({column})").all_text_contents()
            fit(tab)
            if target >= 40:
                tab.locator("#back-demo").click()
                expect(tab.locator("#step-results")).to_have_attribute("aria-pressed", "true")
                expect(tab.locator("#panel-results")).to_be_visible()
                fit(tab)
            tab.close()
    else:
        for count in ("4", "8", "4"):
            page.locator("#staff").select_option(count)
            expect(page.locator("#worst")).to_have_text(f"{worst[count]:.1f}초")
            expect(page.locator("#target")).to_contain_text("30초 안에" if worst[count] <= 30 else "30초를 넘긴")
            assert max(page.locator("#" + wave).evaluate("node => node.value")
                       for wave in ("first", "final")) == worst[count]
            fit(page)
        if width in (1366, 320):
            shot(page, dest, f"results-{width}")
        if width == 1366:
            tab = follow(page, "results", root)
            expect(tab.locator("#results")).to_be_visible()
            if tab.locator("#edition").input_value() != "standard":
                tab.locator("#edition").select_option("standard")
            for count in ("4", "8"):
                tab.locator("#workers").select_option(count)
                expect(tab.locator("#meta")).to_contain_text("표준판")
                expect(tab.locator("#meta")).to_contain_text("작업자 " + count + "개")
                expect(tab.locator("#verdict")).to_contain_text(f"{worst[count]:.3f}초")
            fit(tab)
            tab.close()
    activate(page, "practice")
    assert len(page.context.pages) == 1


def check(root, dest, records=(), baseline=(), *, target=None):
    assert __debug__, "Run verification without Python optimization"
    root = root.resolve(strict=True)
    target = build_teaching_demo.resolve_target(target, records, baseline)
    worst = measurements(root, records, baseline, target=target)
    assert not dest.resolve().is_relative_to(root), "Keep screenshots outside the distribution"
    dest.mkdir(mode=0o700, exist_ok=False)
    errors = []
    with sync_playwright() as pw:
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            for width, height, scheme in SCREENS:
                context = browser.new_context(viewport={"width": width, "height": height}, offline=True,
                                              locale="ko-KR", color_scheme=scheme, accept_downloads=True,
                                              service_workers="block")
                try:
                    context.on("request", lambda req: errors.append("external request")
                               if not req.url.startswith(("file:", "blob:", "data:", "about:")) else None)
                    context.on("weberror", lambda event: errors.append(str(event.error)[:120]))
                    context.on("console", lambda msg: errors.append(msg.text[:120]) if msg.type == "error" else None)
                    context.on("page", lambda tab: tab.on("websocket", lambda _: errors.append("WebSocket")))
                    exercise(context.new_page(), root, dest, width, worst, target=target, baseline=baseline)
                    assert not errors and not context.cookies(), errors
                finally:
                    context.close()
            steps = ("workshop", *STEPS) if target == 41 else STEPS
            links = (*steps, "classroom") if target == 41 else steps
            extra = dict(workshop=[60, 100], classroom_scenes=6, zip_matches=True) if target == 41 else {}
            print(json.dumps(dict(chrome=browser.version, offline=True, external_requests=0, **extra,
                                  viewports=SCREENS, panel_layouts=len(SCREENS) * len(steps),
                                  links_checked=links, practice=[60, 100], previous_best=60, delta=40,
                                  excel_matches=2, standard_max_seconds=worst,
                                  screenshots=sorted(p.name for p in dest.glob("*.png")))))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path)
    parser.add_argument("screenshots", type=Path)
    parser.add_argument("--target", type=int, choices=(38, 39, 40, 41), help="Default: 39 with --records, otherwise 38")
    parser.add_argument("--records", type=Path, action="append", default=[])
    parser.add_argument("--baseline", type=Path, action="append", default=[])
    if not __debug__:
        parser.error("Run without Python optimization.")
    args = parser.parse_args()
    check(args.folder, args.screenshots, args.records, args.baseline, target=args.target)
