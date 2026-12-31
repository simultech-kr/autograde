"""Use the reviewed offline recipient pages. No server, publisher credentials or network."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shlex
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_guided_delivery as kit
from scripts.qa_files import _cli_path
from scripts.institution_receiving.receive import _write

WIDTHS = (320, 375, 560, 768, 820, 1024, 1366)
THEMES = ("light", "dark")


def layouts(page, shots, name):
    for theme in THEMES:
        page.emulate_media(color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 930})
            problems = page.evaluate("""() => {
              const nodes = [...document.querySelectorAll('html,main,pre,header a,summary,h2,section,.box,fieldset,.name')];
              return nodes.filter(n => {
                if(!n.clientWidth)return false;
                const box = n.getBoundingClientRect();
                return box.left < -1 || box.right > innerWidth+1 || n.scrollWidth > n.clientWidth+1;
              }).map(n=> n.id || n.tagName);
            }""")
            assert not problems, (name, theme, width, problems)
            if name in ("receive", "standard-amd64") and (theme, width) in (("light", 1366), ("dark", 375)):
                page.evaluate("scrollTo(0,0)")
                page.screenshot(path=shots / f"{name}-{width}.png")
    assert page.evaluate("""() => [...document.querySelectorAll('a')].every(a =>
          a.hash && document.getElementById(a.hash.slice(1)))""")


def instructions(page, release):
    for target in ("prepare", "installed", "choose"):
        page.locator(f'nav a[href="#{target}"]').press("Enter")
        expect(page.locator("nav [aria-current]")).to_have_attribute("href", "#" + target)
        expect(page.locator("#" + target)).to_be_in_viewport()
    page.locator("#prepare summary").click()
    for choice, (edition, cpu) in kit.client.PROFILES.items():
        page.locator(f'input[value="{cpu}"]').check()
        page.locator(f'input[value="{edition}"]').check()
        expect(page.locator("#filename")).to_have_text(kit.classroom.filename(edition, cpu, release=release))
        assert not any(page.locator('[role="status"]').all_text_contents())
        for mode in ("check", "installed", "prepare"):
            code = page.locator("#" + mode + "-code")
            text = code.inner_text()
            cmd = shlex.split(text.splitlines()[-1])
            assert cmd == ["python3.12", "-ISB", "Receive.pyz", mode, "--delivery", "delivery", "--expect",
                           choice, "--fingerprint", "$fingerprint"] + (
                          ["--directory", "$root"] if mode == "installed" else
                          ["--output", "autograde-new"] if mode == "prepare" else [])
            button = page.locator(f'button[data-copy="{mode}-code"]')
            page.evaluate("window.deny = false")
            button.click()
            assert page.evaluate("window.copied") == text
            page.evaluate("window.deny = true")
            button.click()
            expect(code.locator("xpath=following-sibling::div[1]")).to_contain_text("직접 복사")
            assert page.evaluate("window.getSelection().toString()") == text
    page.locator('input[value=standard]').check()
    page.locator('input[value=amd64]').check()
    assert not any(page.locator('[role="status"]').all_text_contents())


def exercise(media, catalog, shots, release=kit.COURSE):
    assert kit.catalog(media, catalog, check=True, release=release)
    tools, _ = kit._tools(media, release=release)
    shots.mkdir(mode=0o700)
    with TemporaryDirectory() as temp, sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", chromium_sandbox=True) as browser:
        page = browser.new_page(offline=True, service_workers="block", locale="ko-KR")
        errors = []
        page.set_default_timeout(4000)
        page.on("pageerror", lambda ex: errors.append(str(ex)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("request", lambda req: None if req.url.startswith("file:") else errors.append("unexpected request"))
        page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value: {
             writeText: async value => {if(window.deny) throw Error('Denied');window.copied=value;}
        }})""")
        page.goto((catalog / "RECEIVE.html").as_uri())
        layouts(page, shots, "receive")
        instructions(page, release)
        layouts(page, shots, "expanded")
        starts = {}
        with ZipFile(BytesIO(tools)) as bundle:
            for choice in kit.client.PROFILES:
                path = Path(temp) / ("START-" + choice + ".html")
                data = bundle.read(path.name)
                _write(path, data)
                starts[choice] = sha256(data).hexdigest()
                page.goto(path.as_uri())
                for summary in page.locator("details").all():
                    summary.evaluate("d => d.open = true")
                if release in (kit.BOARD, kit.SEAT):
                    assert "수업 현황판 열기" in page.locator("#lesson").inner_text()
                    assert "새 시험 서버 전용" in page.locator("main").inner_text()
                    assert kit.COURSE not in data.decode()
                if release == kit.SEAT:
                    lesson = page.locator("#lesson").inner_text()
                    assert all(label in lesson for label in ("공용 좌석 교대", "다음 학생", "이전 최고점"))
                    assert kit.BOARD not in data.decode()
                layouts(page, shots, choice)
                page.locator('a[href="#resume"]').first.click()
                expect(page.locator("#resume")).to_be_in_viewport()
                page.locator('a[href="#record"]').first.click()
                expect(page.locator("#record")).to_be_in_viewport()
                assert "Receive.pyz installed" in page.locator("main").inner_text()
        assert not errors, errors
        result = dict(chrome=browser.version, offline=True, copy_and_denial=True, widths=WIDTHS, themes=THEMES,
                      production_approved=False, passed=True, starts=starts, views=6*len(WIDTHS)*len(THEMES),
                      unexpected_requests=0)
        _write(shots / "summary.json", (json.dumps(result, indent=2) + "\n").encode())
        print(result["views"], "offline views")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    p = ArgumentParser(allow_abbrev=False)
    for k in ("media", "catalog", "output"):
        p.add_argument("--" + k, type=_cli_path, required=True)
    p.add_argument("--release", choices=kit.assistant.RELEASES, default=kit.COURSE)
    args = p.parse_args()
    exercise(args.media, args.catalog, args.output, args.release)
