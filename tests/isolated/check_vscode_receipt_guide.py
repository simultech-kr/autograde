"""Check the offline student handout in Chrome without installing VS Code."""
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs/guide/vscode-receipt.html"
WIDTHS = (320, 375, 480, 672, 673, 768, 1024, 1440)
LABELS = {
    "learningHome": (
        "답안 전송 중", "접수 확인 필요", "접수 여부 확인", "다시 제출 검토", "서버 연결 확인",
        "과제·자료·제출 도구", "제출 이력 · 코드 복원", "이번 제출 결과 확인", "이번 제출 점수", "이전 제출 중 최고점",
    ),
    "extension": (
        "기존 접수 확인", "이 기록의 결과 보기", "같은 요청으로 다시 보내기",
        "같은 답안 새로 제출", "변경한 답안 새로 제출",
    ),
    "resultSummary": ("결과 다시 확인",),
    "learningJourney": ("채점 중단 · 접수 유지",),
}


def check() -> None:
    source = GUIDE.read_bytes()
    unexpected, errors = [], []
    with TemporaryDirectory(prefix="receipt-guide-") as scratch, sync_playwright() as pw:
        local = Path(scratch) / GUIDE.name
        local.write_bytes(source)
        url = local.as_uri()
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            context = browser.new_context(
                offline=True, java_script_enabled=False, accept_downloads=False,
                locale="ko-KR", service_workers="block",
            )
            context.route("**/*", lambda r: r.continue_() if r.request.url == url else r.abort())
            context.on("request", lambda r: unexpected.append(r.url) if r.url != url else None)
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.goto(url)
            expect(page.locator("html")).to_have_attribute("lang", "ko")
            expect(page.locator("script,form,input,button,iframe,[contenteditable],[src]")).to_have_count(0)
            content = page.locator("main").inner_text()
            for stem, labels in LABELS.items():
                code = (ROOT / f"extensions/vscode/src/{stem}.ts").read_text(encoding="utf-8")
                for label in labels:
                    assert label in code and label in content, (stem, label)

            backgrounds = set()
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                backgrounds.add(page.locator("body").evaluate("el => getComputedStyle(el).backgroundColor"))
                for width in WIDTHS:
                    page.set_viewport_size({"width": width, "height": 720})
                    assert page.evaluate("""() => [...document.querySelectorAll(
                        'html, body, header, main, section, h1, h2, p, nav, a, dt, dd'
                    )].every(el => {
                        const box = el.getBoundingClientRect();
                        return box.left >= -1 && box.right <= innerWidth + 1 &&
                            el.scrollWidth <= el.clientWidth + 1 &&
                            box.height >= (el.matches('a') ? 44 : 1);
                    })"""), (theme, width)
            assert len(backgrounds) == 2, backgrounds

            anchors = page.get_by_role("link")
            expect(anchors).to_have_count(4)
            for index, anchor in enumerate(anchors.all()):
                target = anchor.get_attribute("href")
                assert target and target.startswith("#")
                page.goto(url)
                page.keyboard.press("Control+Home")
                for _ in range(index + 1):
                    page.keyboard.press("Tab")
                expect(anchor).to_be_focused()
                page.keyboard.press("Enter")
                expect(page).to_have_url(url + target)
                expect(page.locator(target + " h2")).to_be_in_viewport()

            page.emulate_media(media="print")
            expect(page.locator("nav")).to_be_hidden()
            expect(page.locator("section:visible")).to_have_count(4)
            pdf = page.pdf(format="A4", prefer_css_page_size=True, print_background=False)
            assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1
            assert not unexpected and not errors, (unexpected, errors)
            chrome = browser.version
    assert not Path(scratch).exists() and source == GUIDE.read_bytes()
    print(json.dumps({
        "passed": True, "chrome": chrome, "guide_sha256": sha256(source).hexdigest(),
        "offline": True, "external_requests": 0, "layouts": len(WIDTHS) * 2,
        "keyboard_links": 4, "ui_labels": sum(map(len, LABELS.values())),
        "a4_pages": 1, "scratch_removed": True,
    }))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions are required. Run with python -IB.")
    check()
