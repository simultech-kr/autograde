"""Exercise the Ubuntu handoff screen offline. Never run a command supplied by the browser."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect


def verify(root, output, fixture):
    html = root / "START.html"
    original = html.read_text(encoding="utf-8")
    assert "@@" not in original and (root / "GUIDE.md").is_file()
    assert sha256((root / "operations/Ubuntu-Lab.pyz").read_bytes()).hexdigest() in original
    assert fixture["ok"] is True and not fixture["failures"] and fixture["edition"] == "google"
    current = "R10.49.20" in original
    release = "R10.49.20" if current else "R10.49.19"
    assert release in original and fixture["release"] == release
    modes = [("test", ""), ("prepare", " --prepare"), ("run", " --run")]
    if current:
        modes.append(("feedback-only", " --feedback-only"))
        assert "Autograde-Python-Setup-R10.49.20.zip" in original
        assert 'href="GUIDE.md"' in original
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        for width, height in [(1366, 768), (1024, 768), (768, 1024), (375, 812), (320, 640)]:
            tab = browser.new_page(offline=True, locale="ko-KR", service_workers="block",
                                   viewport={"width": width, "height": height})
            tab.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{
                writeText:async text=>{ if(window.refuse)throw Error();window.copied=text }
            }})""")
            tab.on("request", lambda req: errors.append("external") if req.url != html.as_uri() else None)
            tab.on("websocket", lambda _: errors.append("socket"))
            tab.on("pageerror", lambda exc: errors.append(str(exc)[:80]))
            tab.on("console", lambda msg: errors.append(msg.text[:80]) if msg.type == "error" else None)
            tab.set_default_timeout(3500)
            tab.goto(html.as_uri())
            assert not errors, errors

            rejected = 0

            def report(data, expected):
                nonlocal rejected
                tab.set_input_files("#file", dict(name="trial.json", mimeType="application/json", buffer=data))
                expect(tab.locator("#status")).to_contain_text(expected)
                if "통과" not in expected:
                    rejected += 1
                    expect(tab.locator("#status")).to_have_attribute("aria-invalid", "true")
                assert "secrets-go-here" not in tab.locator("body").inner_text()
                assert not tab.locator('script[src]').count()
                tab.click("#clear")
                expect(tab.locator("#actions")).to_be_empty()
                expect(tab.locator("#status")).to_be_empty()

            def layout():
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert tab.evaluate("Array.from(document.querySelectorAll('pre')).every(p=>p.scrollWidth<=p.clientWidth)")

            layout()
            tab.screenshot(path=output / f"start-{width}.png", full_page=True)
            tab.locator("summary").nth(0).click()
            tab.locator("summary").nth(1).click()
            if current:
                tab.get_by_text("첫 동시 제출이 실패하면", exact=True).click()
            for edition in ("standard", "google"):
                tab.check(f'input[value="{edition}"]')
                prefix = f"python3.12 -ISB Ubuntu-Lab.pyz --edition {edition}"
                if current:
                    expect(tab.locator("#install")).not_to_be_checked()
                    expect(tab.locator("#probe")).to_have_text(prefix + " --probe-workers 2")
                    expect(tab.locator("#scope")).to_contain_text(
                        "Classroom" if edition == "google" else "교내망")
                expect(tab.locator("#jsoncmd")).to_contain_text(prefix + " --json")
                expect(tab.locator("#bundle")).to_contain_text(f"offline/{edition}/ubuntu-amd64.zip")
                for mode, extra in modes:
                    tab.check(f'input[value="{mode}"]')
                    command = prefix + extra
                    expect(tab.locator("#command")).to_have_text(command)
                    tab.click("#copy")
                    assert tab.evaluate("window.copied") == command
                    layout()
                    if mode != "run":
                        expect(tab.locator("#install")).to_be_hidden()
                        if current:
                            expect(tab.locator("#install")).to_be_disabled()
                            expect(tab.locator("#install")).not_to_be_checked()
                        if current and mode == "prepare":
                            expect(tab.locator("#next")).to_contain_text("verified-offline.env")
                            expect(tab.locator("#next")).to_contain_text("server/INSTALL.md")
                            expect(tab.locator("#next")).not_to_contain_text("README.md")
                        if mode == "feedback-only":
                            expect(tab.locator("#help")).to_contain_text("등록된 채점기")
                            expect(tab.locator("#help")).to_contain_text("새 수령 폴더")
                            expect(tab.locator("#next")).to_contain_text("feedback.json")
                            expect(tab.locator("#next")).to_contain_text("별도로")
                            if edition == "google" and width in (1366, 375):
                                tab.evaluate("window.scrollTo(0, 0)")
                                tab.screenshot(path=output / f"retry-{width}.png", full_page=True)
                    else:
                        if current:
                            expect(tab.locator("#help")).to_contain_text("900초")
                            expect(tab.locator("#help")).to_contain_text("120초")
                            expect(tab.locator("#next")).to_contain_text("classroom-20.json")
                        tab.check("#install")
                        expect(tab.locator("#command")).to_have_text(command + " --install-grader")
                        tab.click("#copy")
                        assert tab.evaluate("window.copied") == command + " --install-grader"
                        layout()
                        tab.check('input[value="prepare"]')
                        tab.check('input[value="run"]')
                        expect(tab.locator("#install")).not_to_be_checked()
                        if current:
                            tab.check("#install")  # directly switch from registration to retry
                if edition == "standard":
                    tab.check('input[value="run"]')
                    tab.check("#install")
                    report(json.dumps(fixture).encode(),"다릅니다")
            tab.check('input[value="test"]')
            tab.evaluate("window.refuse=true")
            tab.click("#copy")
            expect(tab.locator("#alert")).to_contain_text("Ctrl+C")
            assert tab.evaluate("getSelection().toString()") == prefix
            report(json.dumps(fixture).encode(), "18개 통과")
            if current:
                report(json.dumps(dict(fixture, edition="standard")).encode(), "다릅니다")
                report(json.dumps(dict(fixture, edition="unrecognized")).encode(), "읽을 수 없")
                report(json.dumps(dict(fixture, offline=False)).encode(), "읽을 수 없")
                report(json.dumps(dict(fixture, schema="autograde.batch-feedback-check.v2")).encode(),
                       "읽을 수 없")
                report(json.dumps(dict(fixture, failed_stage="install_timeout")).encode(), "읽을 수 없")
                report(json.dumps(dict(fixture, next_step=[])).encode(), "읽을 수 없")
                report(json.dumps(dict(fixture, next_step="secrets-go-here")).encode(), "18개 통과")
                report(json.dumps(fixture).encode().replace(b"google", b"google\xff"), "읽을 수 없")
            other_release = "R10.49.19" if current else "R10.49.20"
            report(json.dumps(dict(fixture, release=other_release)).encode(), "읽을 수 없")
            cases = [dict(c) for c in fixture["checks"]]
            cases[-1].update(ok=False, action="<img src=x>secrets-go-here")
            problem = dict(fixture, checks=cases, ok=False, failures=1)
            tab.set_input_files("#file", dict(name="trial.json", mimeType="application/json",
                                              buffer=json.dumps(problem).encode()))
            expect(tab.locator("#actions")).to_contain_text("18082")
            assert "secrets-go-here" not in tab.locator("body").inner_text()
            tab.locator("#actions").scroll_into_view_if_needed()
            layout()
            tab.screenshot(path=output / f"field-{width}.png", full_page=True)
            tab.click("#clear")
            for bad in (dict(problem, ok=True), dict(problem, failures=2), dict(problem, checks=cases[:-1]),
                        dict(problem,checks=cases[1:]+[cases[-1]]), dict(fixture,release="R10.49.18"),
                        dict(fixture,production_approved=True), dict(fixture,grading_verified=True)):
                report(json.dumps(bad).encode(), "읽을 수 없")
            for content in (b"", b"{", b"x"*32769):
                report(content, "읽을 수 없")
            if current:
                tab.set_input_files("#file", dict(name="trial.json", mimeType="application/json",
                                                  buffer=json.dumps(fixture).encode()))
                expect(tab.locator("#status")).to_contain_text("18개 통과")
                tab.check('input[value="standard"]')
                expect(tab.locator("#status")).to_be_empty()
                expect(tab.locator("#file")).to_have_value("")
                assert tab.evaluate("!localStorage.length && !sessionStorage.length && !navigator.onLine")
            tab.click("#reset")
            expect(tab.locator("#command")).to_have_text("python3.12 -ISB Ubuntu-Lab.pyz --edition standard")
            assert not errors, errors
            tab.close()
        print(json.dumps({"chrome":browser.version,"page_sha256":sha256(html.read_bytes()).hexdigest(),
                          "widths":[1366,1024,768,375,320],"actions_per_edition":len(modes)+1,"editions":2,
                          "release":release,"rejected_reports_per_width":rejected,"clipboard":"simulated + fallback",
                          "network_requests":0,"passed":True,"installation":False},sort_keys=True))
        browser.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--record", type=Path, required=True)
    parser.add_argument("--screens", type=Path, required=True)
    if not __debug__:
        parser.error("Checks require assertions")
    options = parser.parse_args()
    sample = json.loads(options.record.read_bytes())
    if options.source.is_dir():
        verify(options.source.resolve(), options.screens, sample)
    else:
        with TemporaryDirectory() as temp, ZipFile(options.source) as archive:
            root = Path(temp).resolve()
            (root / "operations").mkdir()
            for entry in ("START.html", "GUIDE.md", "operations/Ubuntu-Lab.pyz"):
                # R20 embeds the separately verified offline feedback checker.
                limit = 1024 * 1024 if entry.endswith(".pyz") else 256 * 1024
                if archive.getinfo(entry).file_size > limit:
                    parser.error("expected a small local handoff page")
                (root / entry).write_bytes(archive.read(entry))
            verify(root, options.screens, sample)
