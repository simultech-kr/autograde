"""Check the same standalone instructions at classroom, tablet and small phone sizes."""
import json
import os
import sys
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.ide.build_macos_seat import DEFAULT, EXTENSIONS, Extension, VERSION
from scripts.ide.finish_macos_seat import guide
from scripts.qa_files import _cli_path, _read


def run(path, output, *, extension=DEFAULT):
    html = guide(extension=extension)
    assert path.resolve(strict=True) == path and _read(path, 1 << 16) == html
    output.mkdir(mode=0o700)
    url = path.as_uri()
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        ctx = chrome.new_context(offline=True, accept_downloads=False, service_workers="block",
                                 reduced_motion="reduce", locale="ko-KR")
        ctx.route("**/*", lambda r: r.continue_() if r.request.url == url else r.abort())
        ctx.on("request", lambda r: errors.append("unexpected request") if r.url != url else None)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        page.on("console", lambda m: errors.append(m.type) if m.type == "error" else None)
        page.set_default_timeout(4500)
        page.goto(url)
        assert not page.locator("input,textarea,form,iframe,script,[contenteditable]").count()
        assert page.locator("nav a").all_inner_texts() == ["관리자 준비", "학생 실습", "종료·복원"]
        assert "마지막 창을 닫으면" in page.locator("#recover").inner_text()
        student = page.locator("#student").inner_text()
        assert "기존 접수 확인" in student
        if extension is Extension.RECOVERY:
            assert all(label in student for label in ("채점 중단 · 접수 유지", "이번 제출 결과 확인", "내 점수",
                                                       "웹에서 제출한 답안", "현재 답안 새로 제출", "같은 답안 새로 제출"))
        assert "서버 저장 확인됨" in page.locator("#recover").inner_text()
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            for width in (320, 390, 768, 1366):
                page.set_viewport_size({"width": width, "height": 800})
                for target in ("setup", "student", "recover", "top"):
                    page.locator(f'a[href="#{target}"]').press("Enter")
                    page.wait_for_url(url + "#" + target)
                    assert page.evaluate("""target => {
                      const nav = document.querySelector('nav').getBoundingClientRect();
                      const block = document.querySelector('#' + target).getBoundingClientRect();
                      return document.documentElement.scrollWidth <= innerWidth &&
                        (target === 'top' ? scrollY === 0 : block.top >= nav.bottom - 2 && block.top < innerHeight);
                    }""", target)
                    if target == "recover" and (scheme, width) in (("light", 1366), ("dark", 390)):
                        page.screenshot(path=output / f"{scheme}-{width}.png")
        page.emulate_media(media="print")
        assert not page.locator("nav").is_visible() and page.locator("section:visible").count() == 3
        assert not errors
        ctx.close()
    info = {"passed": True, "views": 8, "keyboard_links": 32, "errors": errors, "print_sections": 3,
                "guide_sha256": sha256(html).hexdigest(), "production_approved": False}
    (output / "summary.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--guide", required=True, type=_cli_path)
    parser.add_argument("--output", required=True, type=_cli_path)
    parser.add_argument("--extension", choices=EXTENSIONS, default=VERSION)
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or not sys.flags.dont_write_bytecode:
        parser.error("Python -IB로 실행하세요.")
    os.umask(0o077)
    run(args.guide, args.output, extension=EXTENSIONS[args.extension])
