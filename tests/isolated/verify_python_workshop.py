"""Test the reviewed, private ZIP and a physically separated student copy offline."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import runpy
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
PACK = runpy.run_path(str(ROOT / "examples/python-workshop/build_faculty_workshop.py"))


def practice(page, directory):
    for index, (answer, values, streaks) in enumerate((
        (2, "75, 80, 20, 99", "1 → 2 → 0 → 1"),
        (3, "75, 70, 99, 62, 35", "1 → 2 → 3 → 0 → 0"),
        (0, "0, 69, 15", "0 → 0 → 0"),
    )):
        expect(page.locator(".switch button[aria-pressed=true]")).to_have_text(
            ["준비 문제", "예제 1", "예제 2"][index])
        expect(page.get_by_role("img", name=re.compile(re.escape(values)))).to_be_visible()
        page.get_by_role("button", name=f"{answer + 1}초", exact=True).press("Enter")
        expect(page.get_by_role("status")).to_contain_text("한 번 더")
        expect(page.locator("#trace")).not_to_contain_text("최고")
        page.get_by_role("button", name=f"{answer}초", exact=True).press("Space")
        expect(page.get_by_role("status")).to_contain_text("맞습니다")
        expect(page.locator("#trace")).to_contain_text(streaks)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#again").click()
        expect(page.locator(".options [aria-pressed=true]")).to_have_count(0)
        expect(page.locator("#trace")).not_to_contain_text("최고")
        page.locator("#next").click()
    expect(page.locator(".switch button[aria-pressed=true]")).to_have_text("준비 문제")
    with page.expect_download() as got:
        page.get_by_role("link", name=re.compile("시작 코드 받기")).click()
    assert got.value.suggested_filename == "main.py"
    target = directory / "received.py"
    got.value.save_as(target)
    assert sha256(target.read_bytes()).hexdigest() == PACK["PUBLIC"]["starter.py"]


def run(archive, expected, presenter, evaluation, *, live_mac=None, performance_report=None):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    data = PACK["verified"](archive, expected, 64 << 20)
    files = PACK["workshop_files"](presenter, evaluation, live_mac=live_mac, performance_report=performance_report)
    folder = PACK["LIVE_NAME"] if live_mac else PACK["NAME"]
    with TemporaryDirectory() as scratch, ZipFile(io.BytesIO(data)) as source, sync_playwright() as pw:
        base = Path(scratch)
        delivery = base / "private delivery"
        delivered = {folder + "/" + name for name in files}
        assert len(source.namelist()) == len(files) and set(source.namelist()) == delivered
        for name, reference in files.items():
            assert source.read(folder + "/" + name) == reference
        source.extractall(delivery)
        root = delivery / folder
        for parent in (root, root / "private"):
            manifest = parent / "SHA256SUMS"
            paths = [file for file in parent.rglob("*") if file.is_file() and file != manifest]
            actual = sorted(f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(parent).as_posix()}" for p in paths)
            assert sorted(manifest.read_text("utf-8").splitlines()) == actual
        if live_mac:
            assert [f.name for f in root.rglob("*Offline*.zip")] == [PACK["MAC_ZIP"]]
            assert sha256((root / "private" / PACK["MAC_ZIP"]).read_bytes()).hexdigest() == PACK["LIVE_MAC_SHA"]
        assert list((root / "public").iterdir()) == [root / "public" / PACK["STUDENT"]]
        lone = base / "학생용 연습"
        lone.mkdir()
        single = lone / PACK["STUDENT"]
        single.write_bytes((root / "public" / PACK["STUDENT"]).read_bytes())
        checks = [(320, "dark"), (390, "light"), (820, "dark"), (1220, "dark"), (1360, "light")]
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for width, scheme in checks:
            with browser.new_context(offline=True, locale="ko-KR", viewport={"width": width, "height": 820},
                                     color_scheme=scheme, service_workers="block") as context:
                errors = []
                context.on("request", lambda req: errors.append("request") if
                           not req.url.startswith(("file:", "data:")) else None)
                context.on("weberror", lambda err: errors.append("page error"))
                context.set_default_timeout(5000)
                home = context.new_page()
                home.goto((root / "START.html").as_uri())
                if live_mac:
                    for step in ("Start.command", "학생 실습 → 첫 답안 제출", "60점", "직접 수정해 채점하기",
                                 "main.py", "수정 답안 재제출", "시연 끝내기"):
                        expect(home.locator("section[aria-labelledby=live]")).to_contain_text(step)
                    expect(home.get_by_role("link")).to_have_count(4)
                home.locator("summary").press("Enter")
                expect(home.get_by_role("link")).to_have_count(7 if live_mac else 6)
                assert home.evaluate("document.documentElement.scrollWidth <= innerWidth")
                for anchor in home.get_by_role("link").all():
                    href = anchor.get_attribute("href")
                    assert href in files
                    with home.expect_popup() as popup:
                        anchor.click()
                    tab = popup.value
                    tab.wait_for_load_state()
                    assert tab.url == (root / href).as_uri() and tab.evaluate("window.opener === null")
                    assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    if href.startswith("public/"):
                        expect(tab.get_by_role("heading", level=1)).to_contain_text("이어진 신호")
                    elif "Feedback-" in href:
                        for points in ("0", "60", "100"):
                            expect(tab.locator("#stage .grade b")).to_have_text(f"{points} / 100")
                            tab.locator(".next").click()
                    elif href == "reports/" + PACK["PERFORMANCE"]:
                        expect(tab.locator("table")).to_have_count(2)
                        expect(tab.locator("body")).to_contain_text("합성 학생 60명")
                    elif href.startswith("reports/"):
                        expect(tab.locator("nav.reports a")).to_have_count(2)
                    else:
                        expect(tab.locator("body")).to_contain_text("Start.command")
                        if live_mac:
                            expect(tab.locator("body")).to_contain_text("교수자 실습판 R9.7")
                            tab.locator("summary").filter(has_text="학생으로 제출").click()
                            expect(tab.get_by_text("직접 수정해 채점하기", exact=True)).to_be_visible()
                            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    tab.close()
                home.close()
                # Open the student copy with no adjacent handoff files.
                page = context.new_page()
                page.goto(single.as_uri())
                practice(page, base)
                assert not errors, errors
        browser.close()
    return dict(ok=True, sha256=expected, public_sha256=sha256(files["public/" + PACK["STUDENT"]]).hexdigest(),
                files=len(files), offline=True, widths=[w for w, _ in checks])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--presenter", required=True, type=Path)
    parser.add_argument("--evaluation", required=True, type=Path)
    parser.add_argument("--live-mac", type=Path)
    parser.add_argument("--performance-report", type=Path)
    options = parser.parse_args()
    print(json.dumps(run(options.archive, options.sha256, options.presenter, options.evaluation,
                         live_mac=options.live_mac, performance_report=options.performance_report)))
