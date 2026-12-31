"""Use the bundled offline HTML and real portal archives; store synthetic views only."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_publication_operations as kit
from scripts.qa_files import _cli_path, _read

WIDTHS = (320, 375, 530, 531, 768, 800, 801, 1024, 1280)
THEMES = ("light", "dark")


def fit(page, width):
    assert page.evaluate("document.documentElement.scrollWidth") == width
    assert not page.evaluate("""() => [...document.querySelectorAll(
        'main > :not([hidden]) :is(h1,h2,pre,table),header a,footer')].some(el=>{
        const r=el.getBoundingClientRect();
        return r.width && (r.left<0||r.right>innerWidth+0.5||el.scrollWidth>el.clientWidth+1);
    })""")


def check(page, url, media, dest):
    problems, requests = [], []
    page.on("request", lambda req: requests.append(req.url) if not req.url.startswith("file:") else None)
    page.on("console", lambda x: print(x.type, x.text[:100],flush=True) if x.type in ("warning", "error") else None)
    page.on("pageerror", lambda exc: problems.append(str(exc)))
    page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value: {
        writeText: async text => { if(window.deny) throw Error(); window.copied = text; }
    }})""")
    page.goto(url)
    top = page.locator(".bar nav a")
    picker = page.locator("#file")
    status = page.get_by_role("status")
    assert top.all_text_contents() == ["시작", "자동 시작", "백업 상태", "서버 이전"]
    for invalid in ("grades.zip", "Autograde-Portal-standard.zip"):
        picker.set_input_files({"name": invalid, "mimeType": "application/zip", "buffer": b"not an installer"})
        expect(status).to_have_attribute("data-state", "error")
        assert invalid != "grades.zip" or invalid not in status.inner_text()
        assert picker.input_value() == ""
    folder = media / ("Autograde-Portal-Review-" + kit.RELEASE) / "candidate/portal"
    for k, label in (("google", "Google 연동판"), ("standard", "표준판")):
        picker.set_input_files(folder / f"Autograde-Portal-{k}.zip")
        expect(status).to_contain_text(label + " 설치 파일과 일치합니다.")
        assert picker.input_value() == ""
    for theme in THEMES:
        page.emulate_media(color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 900})
            page.goto(url + "#home")
            expect(page.locator("#home")).to_be_visible()
            fit(page, width)
            if (theme, width) in (("light", 1280), ("dark", 375)):
                page.screenshot(path=dest / f"operations-{width}.png", full_page=True)
            menu = top.evaluate_all("links=>links.map(el=>el.getBoundingClientRect().left)")
            for i, target in enumerate(("boot", "backup", "transfer"), 1):
                top.nth(i).press("Enter")
                panel = page.locator("#" + target)
                expect(panel.locator("h1")).to_be_focused()
                expect(top.nth(i)).to_have_attribute("aria-current", "page")
                assert menu == top.evaluate_all("links=>links.map(el=>el.getBoundingClientRect().left)")
                fit(page, width)
                if width in (320, 1280):
                    jump = panel.locator(".steps a")
                    for j in range(jump.count()):
                        link = jump.nth(j)
                        heading = page.locator(link.get_attribute("href"))
                        link.press("Enter")
                        try:
                            expect(heading).to_be_focused(timeout=1200)
                        except AssertionError:
                            print(theme,width,j,link.get_attribute("href"),
                                  page.evaluate("[location.hash,document.activeElement.outerHTML.slice(0,180)]"),flush=True)
                            raise
                        assert heading.bounding_box()["y"] >= page.locator("header").bounding_box()["height"] - 1
                        assert heading.bounding_box()["y"] < 880
                    panel.locator(".back").press("Enter")
                    expect(panel.locator("h1")).to_be_focused()
    page.evaluate("window.deny = false")
    command = page.locator("#transfer .command").first
    expected = command.locator("code").text_content()
    command.locator("button").click()
    expect(command.locator("button")).to_have_text("복사 완료")
    assert page.evaluate("window.copied") == expected
    page.evaluate("window.deny = true")
    command.locator("button").click()
    expect(command.locator("button")).to_have_text("선택됨 · 직접 복사")
    assert page.evaluate("window.getSelection().toString()") == expected
    top.first.click()
    page.locator('.actions a[href="#backup"]').click()
    expect(page.locator("#backup h1")).to_be_focused()
    page.go_back()
    expect(page.locator("#home")).to_be_visible()
    expect(status).to_have_attribute("data-state", "success")
    assert not problems and not requests


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--kit", type=_cli_path, required=True)
    args = parser.parse_args()
    assert __debug__ and sys.flags.isolated
    os.umask(0o077)
    digest = kit.publish(args.media, args.kit, True)
    raw = _read(args.kit, 1 << 20)
    assert sha256(raw).hexdigest() == digest
    with ZipFile(BytesIO(raw)) as archive:
        document = archive.read(kit.KIT + "/START.html")
    dest = args.output
    dest.mkdir(mode=0o700)
    with TemporaryDirectory(dir=dest) as temp, sync_playwright() as driver:
        path = Path(temp) / "START.html"
        path.write_bytes(document)
        browser = driver.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            page = browser.new_page(offline=True, locale="ko-KR", service_workers="block")
            check(page, path.as_uri(), args.media, dest)
            plain = browser.new_page(java_script_enabled=False, offline=True)
            plain.goto(path.as_uri())
            for section in ("boot","backup","transfer"):
                expect(plain.locator("#" + section + " h1")).to_be_visible()
        finally:
            browser.close()
    result = dict(kit=digest, home=sha256(document).hexdigest(), widths=WIDTHS, themes=THEMES,
                  accepted_editions=list(kit.ARCHIVES), rejected_bad_name=True, rejected_bad_content=True,
                  offline=True, external_requests=0, clipboard_mock=True, keyboard=True, no_script=True,
                  production_approved=False, passed=True)
    (dest / "summary.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
