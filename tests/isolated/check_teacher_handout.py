"""Check the standalone Korean teacher-request handout and the labels it references."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs/guide/teacher-submit.html"
WIDTHS = (320, 375, 480, 710, 711, 768, 1024, 1440)
LABELS = {
    "extensions/vscode/src/extension.ts": ["기존 접수 확인", "같은 답안 새로 제출", "본인 작업물 확인 후 제출",
                                        "수락", "거절", "제출 기록이 바뀌어 추가 접수하지 않았습니다"],
    "extensions/vscode/src/learningHome.ts": ["접수 확인 필요", "접수 여부 확인", "이번 제출 점수",
                                           "이전 제출 중 최고점", "제출 이력 · 코드 복원"],
    "web/src/features/classroom/presentation.ts": ["이번 요청으로 새로 접수된 답안이 확인되지 않았습니다"],
    "src/autograde/instructor_classroom.py": ["이번 요청으로 새로 접수된 답안이 확인되지 않았습니다"],
}


def check():
    raw = GUIDE.read_bytes()
    errors = []
    with TemporaryDirectory(prefix="teacher-handout-") as work, sync_playwright() as pw:
        target = Path(work) / GUIDE.name
        target.write_bytes(raw)
        url = target.as_uri()
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            context = browser.new_context(offline=True, java_script_enabled=False, accept_downloads=False,
                                          locale="ko-KR", service_workers="block")
            context.route("**/*", lambda route: route.continue_() if route.request.url == url else route.abort())
            context.on("request", lambda request: errors.append("remote") if request.url != url else None)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append("page"))
            page.goto(url)
            expect(page.locator("html")).to_have_attribute("lang", "ko")
            expect(page.locator("script,form,input,button,iframe,[contenteditable],[src]")).to_have_count(0)
            text = page.locator("main").inner_text()
            for name, labels in LABELS.items():
                source = (ROOT / name).read_text()
                for label in labels:
                    assert label in text and label in source, (name, label)
            colors = set()
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                colors.add(page.locator("body").evaluate("b => getComputedStyle(b).backgroundColor"))
                for width in WIDTHS:
                    page.set_viewport_size({"width": width, "height": 740})
                    assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
                        [...document.querySelectorAll("main, nav, li, dt, dd, h1, h2, h3, p, a")].every(el =>
                            el.scrollWidth <= el.clientWidth+1 && (el.tagName !== "A" || el.clientHeight >= 44))"""), (theme, width)
            assert len(colors) == 2
            links = page.get_by_role("link")
            expect(links).to_have_count(4)
            for i, link in enumerate(links.all()):
                page.goto(url)
                for _ in range(i+1):
                    page.keyboard.press("Tab")
                expect(link).to_be_focused()
                fragment = link.get_attribute("href")
                assert fragment.startswith("#")
                page.keyboard.press("Enter")
                expect(page).to_have_url(url + fragment)
                expect(page.locator(fragment + " h2")).to_be_in_viewport()
            page.emulate_media(media="print")
            expect(page.locator("nav")).to_be_hidden()
            pdf = page.pdf(format="A4", prefer_css_page_size=True)
            assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1
            assert not errors
            version = browser.version
    assert raw == GUIDE.read_bytes() and not Path(work).exists()
    print(json.dumps(dict(passed=True, guide_sha256=sha256(raw).hexdigest(), chrome=version, layouts=2*len(WIDTHS),
                          ui_labels=sum(map(len, LABELS.values())), keyboard_links=4, external_requests=0,
                          a4_pages=1, scratch_removed=True)))


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated:
        raise SystemExit("Run Python 3.12 -IB")
    check()
