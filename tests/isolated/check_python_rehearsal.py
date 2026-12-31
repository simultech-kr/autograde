"""Check both versions of the teacher's start page in a disposable, offline Chrome profile."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


def check_notices(root):
    with ZipFile(root / "Browser-Notices.zip") as notices:
        report = json.loads(notices.read("inventory.json"))
        assert len(report["notices"]) == 14 and len(report["components"]) == 5
        assert len(notices.namelist()) == len(set(notices.namelist())) == 15
        assert {row["location"] for row in report["pages"]} == {"practice.html", "MAKE-LESSON.html"}
        for row in report["pages"]:
            assert sha256((root / row["location"]).read_bytes()).hexdigest() == row["page_sha256"]
        for row in report["notices"]:
            assert sha256(notices.read(row["path"])).hexdigest() == row["sha256"]


def blocked_browser(browser, root, evidence, *, scripts):
    with browser.new_context(offline=True, java_script_enabled=scripts, viewport={"width": 360, "height": 760}) as context:
        if scripts:
            context.add_init_script("Object.defineProperty(window, 'Worker', {value:undefined})")
        page = context.new_page()
        page.goto((root / "practice.html").as_uri() + "#check")
        if scripts:
            expect(page.locator("#check-result")).to_have_attribute("data-state", "failed")
            page.locator("#run").click()
            expect(page.locator("#status")).to_contain_text("수업 사진 보기")
            expect(page.locator("#source")).to_be_editable()
            expect(page.locator("#retry-photos")).to_be_in_viewport()
        else:
            expect(page.locator("noscript")).to_be_visible()
            expect(page.locator("#photos")).to_be_in_viewport()
            expect(page.locator("main")).to_be_hidden()
        home = page.locator('#demo-nav a[href="START.html"]')
        expect(home).to_be_visible()
        page.screenshot(path=evidence / ("no-worker.png" if scripts else "no-script.png"))
        with page.expect_popup() as opened:
            page.locator("#retry-photos" if scripts else "#photos").click()
        expect(opened.value.locator("#p4")).to_be_visible()
        opened.value.close()
        home.click()
        expect(page.locator("h1")).to_be_visible()


def validate(root, evidence, mac):
    evidence.mkdir(mode=0o700)
    check_notices(root)
    if not mac:
        pins = {file: pin for pin, file in (line.split("  ", 1) for line in (root / "SHA256SUMS").read_text().splitlines())}
        assert set(pins) == {"START.html", "walkthrough.html", "practice.html", "opening.html",
                             "00-START-HERE.txt", "Browser-Notices.zip", "MAKE-LESSON.html"}
        assert "압축 풀기" in (root / "00-START-HERE.txt").read_text(encoding="utf-8-sig")
        for name, pin in pins.items():
            assert sha256((root / name).read_bytes()).hexdigest() == pin
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        for scripts in (False, True):
            blocked_browser(browser, root, evidence, scripts=scripts)
        context = browser.new_context(offline=True, viewport={"width": 1280, "height": 840})
        context.on("weberror", lambda error: errors.append(str(error.error)))
        context.on("request", lambda req: errors.append(req.url) if urlsplit(req.url).scheme in {"http", "https"} else None)
        context.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.goto((root / "START.html").as_uri())
        expect(page.locator("html")).to_have_attribute("data-mode", "mac" if mac else "portable")
        assert page.locator("#mac").is_visible() == mac
        if not mac:
            expect(page.locator("body")).not_to_contain_text(".command")
            expect(page.locator(".preflight")).to_contain_text("ZIP을 모두 풀고")
        with page.expect_download() as transfer:
            page.locator('a[download][href="Browser-Notices.zip"]').click()
        assert transfer.value.path().read_bytes() == (root / "Browser-Notices.zip").read_bytes()
        with ZipFile(root / "Browser-Notices.zip") as notices:
            inventory = json.loads(notices.read("inventory.json"))
        readiness = inventory["release"] in {"R10.49.22", "R10.49.22-r2"}
        if readiness:
            name = f'Autograde-Python-Portable-{inventory["release"]}.zip'
            assert inventory["distribution"] == name
            if mac:
                expect(page.locator("#save-tour")).to_be_hidden()
                page.locator("#transfer summary").click()
                expect(page.locator("#transfer")).to_contain_text("교수자용 정답과 비공개")
                with page.expect_download() as saved:
                    page.locator("#save-tour").click()
                assert saved.value.suggested_filename == name
                data = saved.value.path().read_bytes()
                assert data == (root / name).read_bytes()
                expect(page.locator("#transfer code")).to_have_text(sha256(data).hexdigest())
                page.locator("#transfer summary").click()
            else:
                assert not (root / name).exists()
                expect(page.locator("#transfer")).to_have_count(0)
                expect(page.locator("body")).to_contain_text("점수가 저장되지는 않습니다")
            page.locator('a[href="#setup"]').click()
            expect(page.locator("#setup")).to_be_in_viewport()
            page.locator('a[href="#top"]').click()
        for dest in page.locator("a").evaluate_all("(items)=>items.map(a=>a.href)"):
            url = urlsplit(dest)
            path = Path(unquote(url.path))
            assert url.scheme == "file" and path.parent == root and path.is_file()
            if url.fragment:
                assert 'id="' + url.fragment + '"' in path.read_text()
        for width in [320, 390, 700, 900, 1280]:
            page.set_viewport_size({"width": width, "height": 850})
            page.emulate_media(color_scheme="dark" if width in (390, 900) else "light")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
            if width in (390, 1280):
                page.set_viewport_size({"width": width, "height": page.evaluate("document.body.scrollHeight")})
                page.screenshot(path=evidence / f"start-{width}.png")
        links = [("walkthrough", "p1"), ("walkthrough", "p10"), ("opening", "hint")]
        readiness = readiness or mac and (root / "교수자 시연 17장면.html").is_file()
        if readiness:
            links.extend([("walkthrough", "p11"), ("walkthrough", "p12"),
                          ("opening", "grant"), ("opening", "connections")])
        for key, anchor in links:
            page.locator(f'a[href="{key}.html#{anchor}"]').first.click()
            expect(page.locator("#" + anchor)).to_be_visible()
            assert page.url.endswith("#" + anchor)
            if readiness:
                expect(page.locator("section")).to_have_count(17 if key == "walkthrough" else 13)
                if anchor == "p12":
                    expect(page.locator("#p12 h2")).to_contain_text("두 번째 과제")
            assert page.evaluate("Array.from(document.images).every(img=>img.naturalWidth>0)")
            if key == "walkthrough" and not mac:
                expect(page.locator("body")).not_to_contain_text(".command")
            page.locator(".tour a").click()
            expect(page.locator("h1")).to_be_visible()
        with page.expect_popup() as checked:
            page.locator('a[href="practice.html#check"]').click()
        probe = checked.value
        status = probe.locator("#check-result")
        expect(status).to_have_attribute("data-state", "ready", timeout=17000)
        expect(status).to_contain_text("6 × 7 = 42")
        expect(probe.locator("#history")).to_be_disabled()
        # A PC check must never execute or replace code in the editor.
        probe.locator("#source").fill('raise AssertionError("not a test program")')
        probe.locator("#probe-run").click()
        expect(status).to_have_attribute("data-state", "ready", timeout=17000)
        expect(probe.locator("#source")).to_have_value('raise AssertionError("not a test program")')
        expect(probe.locator("#history")).to_be_disabled()
        probe.locator("#clear").click()
        probe.get_by_role("button", name="전체 초기화").click()
        expect(probe.locator("#status")).to_contain_text("시연 시작으로")
        probe.locator('#demo-nav a[href="START.html"]').click()
        expect(probe.locator("h1")).to_be_visible()
        probe.close()
        with page.expect_popup() as opened:
            page.locator('a[href="practice.html"]').press("Enter")
        lesson = opened.value
        expect(lesson.locator("#source")).to_be_visible()

        def compare(stage, expected):
            lesson.locator("#compare-fees").click()
            table = lesson.locator("#fee-comparison tbody")
            expect(table.locator("tr").first).to_have_text("40분500500일치", timeout=30000)
            expect(table.locator("tr").last).to_have_text("41분1000" + expected, timeout=30000)
            lesson.screenshot(path=evidence / f"{stage}.png")
            lesson.get_by_role("button", name="코드로 돌아가기", exact=True).click()

        lesson.locator("#run").click()
        expect(lesson.locator("#count")).to_have_text("2 / 3 통과", timeout=45000)
        for key, value in [("given", "31"), ("expected", "500"), ("actual", "0")]:
            expect(lesson.locator("#" + key)).to_have_text(value)
        compare("first", "500다름")
        expect(lesson.locator("#count")).to_have_text("2 / 3 통과")
        lesson.locator("#inline-hint").press("Enter")
        lesson.get_by_role("button", name="수정 예시로 다시 실행").click()
        expect(lesson.locator("#count")).to_have_text("3 / 3 통과", timeout=45000)
        expect(lesson.locator("#actual")).to_have_text("500")
        expect(lesson.locator("#given")).to_have_text("31")
        expect(lesson.locator("#step")).to_contain_text("제출되지 않습니다")
        compare("second", "1000일치")
        expect(lesson.locator("#count")).to_have_text("3 / 3 통과")
        lesson.locator("#probe-run").click()
        expect(lesson.locator("#check-result")).to_have_attribute("data-state", "ready", timeout=17000)
        expect(lesson.locator("#count")).to_have_text("3 / 3 통과")
        expect(lesson.locator("#history")).to_be_enabled()
        lesson.screenshot(path=evidence / "practice.png")
        assert not errors, errors
        browser.close()
    print("PASS · offline, notices, no JS, no worker, independent PC test, mobile, navigation, Python 2/3 → 3/3")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--mac", action="store_true")
    opts = parser.parse_args()
    validate(opts.home.resolve(strict=True), opts.evidence, opts.mac)
