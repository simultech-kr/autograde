"""Exercise the reviewed .62 or .63 offline recovery checklist in Chrome, without a running service."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import unquote

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_receipt_continuity as kit
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _require

WIDTHS = (320, 375, 768, 1024, 1366)
THEMES = ("dark", "light")


def check(page, width, theme, source):
    page.goto(source.as_uri())
    boxes = page.get_by_role("checkbox")
    expect(boxes).to_have_count(12)
    _require(page.evaluate("""() => !navigator.onLine && document.documentElement.scrollWidth <= innerWidth &&
         [...document.querySelectorAll('label,button,nav a')].every(x => x.offsetHeight >= 44) &&
         document.querySelectorAll('[type=text],form').length === 0"""), "확인표 너비와 조작 영역")
    _require(page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches") == (theme == "dark"), "테마")
    for link in ("#origin", "#review", "#after"):
        page.keyboard.press("Tab")
        _require(page.evaluate("document.activeElement.getAttribute('href')") == link, "메뉴 순서")
    page.keyboard.press("Enter")
    expect(page.locator("#after")).to_be_focused()
    boxes.first.focus()
    page.keyboard.press("Space")
    expect(page.locator("#count")).to_have_text("복원 전 확인 1 / 9 · 복원 후 확인 0 / 3")
    for i in range(1, 9):
        boxes.nth(i).check()
    expect(page.locator("#count")).to_have_text("복원 전 확인 9 / 9 · 복원 후 확인 0 / 3")
    expect(page.locator("#notice")).to_contain_text("담당자 검토")
    for i in range(9, 12):
        boxes.nth(i).check()
    expect(page.locator("#count")).to_have_text("복원 전 확인 9 / 9 · 복원 후 확인 3 / 3")
    expect(page.locator("#notice")).to_contain_text("별도로 기록")
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#clear").click()
    expect(page.locator(":checked")).to_have_count(12)
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#clear").click()
    expect(page.locator(":checked")).to_have_count(0)
    expect(page.locator("#clear")).to_be_disabled()
    boxes.first.check()
    page.reload()
    expect(page.locator(":checked")).to_have_count(0)
    page.get_by_role("link", name="단계별 명령과 중단 시 조치 보기").click()
    expect(page.locator("body")).to_contain_text("Autograde-CheckCopy.pyz")
    page.go_back()
    expect(page.locator(":checked")).to_have_count(0)
    page.evaluate("window.scrollTo(0, 0)")
    return page.screenshot(full_page=True) if (width, theme) in ((1366, "light"), (375, "dark")) else None


def trial(source):
    problems, images = [], {}
    allowed = {unquote(p.as_uri()) for p in (source, source.with_name("README.md"))}
    with sync_playwright() as api:
        with api.chromium.launch(channel="chrome", headless=True) as browser:
            for theme in THEMES:
                for width in WIDTHS:
                    with browser.new_context(viewport={"width": width, "height": 840}, color_scheme=theme,
                                             offline=True, locale="ko-KR", service_workers="block") as context:
                        context.on("request", lambda req: problems.append("external")
                                   if unquote(req.url.split("#")[0]) not in allowed else None)
                        page = context.new_page()
                        page.on("pageerror", lambda _: problems.append("page"))
                        page.on("console", lambda msg: problems.append("console") if msg.type == "error" else None)
                        picture = check(page, width, theme, source)
                        if picture:
                            images[f"checklist-{width}-{theme}.png"] = picture
                        if width == 1366 and theme == "light":
                            page.evaluate("window.print = () => window.didPrint = true")
                            page.locator("#paper").click()
                            _require(page.evaluate("window.didPrint"), "인쇄 버튼")
                            page.emulate_media(media="print")
                            expect(page.locator(".record")).to_be_visible()
                            expect(page.locator(".buttons")).to_be_hidden()
                            # Count Chrome's page objects in memory. No printout or PDF is retained.
                            printed = page.pdf(format="A4", prefer_css_page_size=True)
                            pages = len(re.findall(rb"/Type\s*/Page\b", printed))
                            _require(pages == 1, f"인쇄 페이지 수 {pages}")
                        _require(not problems, "브라우저 오류 또는 외부 요청")
            return images, dict(chrome=browser.version, offline=True, external_requests=0, errors=0,
                                before=9, after=3, views=len(THEMES)*len(WIDTHS), widths=WIDTHS,
                                themes=THEMES, a4_pages=pages, keyboard=True, reset_checked=True,
                                back_to_empty=True, no_server_contact=True)


def main():
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--release", type=int, choices=(62, 63), default=62)
    for arg in ("media", "tool", "output"):
        parser.add_argument("--" + arg, type=_cli_path, required=True)
    args = parser.parse_args()
    _require(sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0,
             "Use an unprivileged account and Python -IB")
    _require(not args.output.is_relative_to(args.media), "원본 밖의 새 결과 폴더가 필요합니다.")
    builder = kit
    if args.release == 63:
        from scripts import build_lookup_continuity as builder
    before = builder.build(args.media, args.tool, check=True)
    images, result = trial(args.tool / "CHECKLIST.html")
    _require(builder.build(args.media, args.tool, check=True) == before and len(images) == 2, "도구 변경")
    with receive.destination(args.output, args.tool) as folder:
        for name, data in images.items():
            receive._write(folder / name, data)
        result.update(images={k: sha256(v).hexdigest() for k, v in images.items()},
                      checklist_sha256=before["sha256"]["CHECKLIST.html"],
                      release=before["release"], production_approved=False, passed=True)
        receive._write(folder / "summary.json", (json.dumps(result, sort_keys=True, indent=2)+"\n").encode())


if __name__ == "__main__":
    os.umask(0o077)
    main()
