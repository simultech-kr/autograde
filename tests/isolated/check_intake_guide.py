"""Inspect the offline school guide in Chrome without running the packaged receiver."""
from hashlib import sha256
from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright


WIDTHS = (320, 390, 768, 1280)
THEMES = ("light", "dark")
TOOL = "School-Intake.pyz"
RUN = "python3.12 -ISB tool/" + TOOL
COMMANDS = {
    "mac": "shasum -a 256 tool/" + TOOL,
    "ubuntu": "sha256sum tool/" + TOOL,
    "request": RUN,
    "resume": RUN,
    "renew": RUN + " --new",
}


def _content(page, digest):
    expect(page.locator("html")).to_have_attribute("lang", "ko")
    expect(page.locator("main h1")).to_have_text("설치 전 발급 확인")
    expect(page.locator("header")).to_contain_text("운영 미승인")
    expect(page.locator("script,iframe,img,object,form,link,base,[src],[href]")).to_have_count(0)
    expect(page.locator(".steps section")).to_have_count(3)
    expect(page.locator("details")).to_have_count(4)
    expect(page.locator("pre")).to_have_count(len(COMMANDS))
    for key, expected in COMMANDS.items():
        assert page.locator(f"pre code#{key}").text_content() == expected
    expect(page.locator("#renew")).to_be_hidden()
    assert re.fullmatch("[0-9a-f]{64}", digest)
    expect(page.locator("#digest")).to_have_text(digest)
    text = page.locator("main").inner_text()
    assert "{{" not in text and "}}" not in text
    for part in ("Python 3.12", "OpenSSH", "일반 계정", "Apple Silicon", "Ubuntu 24.04", "ARM64·AMD64",
                 "압축을 풀기 전에", "별도 연락 경로", "도구 지문도 별도로", "같은 번호의 폴더", "응답",
                 "요청 후 24시간", "기관 코드", "발급 번호", "공급사 공개키 지문", "standard", "google",
                 "request.json 복사본만", "Enter", "yes", "이후 취소가 자동으로 반영되지 않으므로",
                 "설치하거나 서버를 시작하지 않습니다"):
        assert part in text, part
    assert page.locator(".local dt").all_text_contents() == ["tool/", "shipment/", "checks/"]
    assert page.locator(".exchange code").all_text_contents() == [
        "checks/request-000001/", "request.json", "response.json", "response.json.sig"]
    expect(page.locator(".outcome")).to_have_text("checks/request-000001/verified/classroom/START.html")


def _responsive(page):
    for width in WIDTHS:
        page.set_viewport_size(dict(width=width, height=900))
        colors = set()
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            colors.add(page.evaluate("getComputedStyle(document.body).color"))
            issues = page.evaluate("""() => {
              const issues = [];
              if (document.documentElement.scrollWidth > innerWidth) issues.push("page width");
              for (const el of document.querySelectorAll("main,aside,summary,h1,h2,h3,dt,dd,pre,p,footer,.clock,#digest,.outcome")) {
                const rect = el.getBoundingClientRect();
                if (!rect.width) continue;
                if (rect.left < -1 || rect.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 1)
                  issues.push(el.tagName + " " + el.innerText.slice(0, 40));
                if (el.matches("summary") && rect.height < 44) issues.push("touch target");
              }
              return issues;
            }""")
            assert not issues, (width, theme, issues)
        assert len(colors) == len(THEMES)
    return len(WIDTHS) * len(THEMES)


def check(path: Path, screenshot: Path | None = None) -> dict:
    """Read a built tool folder (or its START.html). All screenshots must use a new path."""
    if not __debug__:
        raise RuntimeError("검사를 위해 Python 최적화 설정을 해제하세요.")
    source = (path / "START.html" if path.is_dir() else path).absolute()
    tool = source.with_name(TOOL)
    for item, limit in ((source, 64 << 10), (tool, 1 << 20)):
        assert item.is_file() and item.resolve(strict=True) == item and 0 < item.stat().st_size <= limit
    digest = sha256(tool.read_bytes()).hexdigest()
    url = source.as_uri()
    events, image = [], None
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                      reduced_motion="reduce", locale="ko-KR")
        context.set_default_timeout(4000)
        context.on("request", lambda req: events.append("resource") if req.url != url else None)
        context.on("weberror", lambda _: events.append("error"))
        context.on("console", lambda msg: events.append("console") if msg.type == "error" else None)
        page = context.new_page()
        page.on("websocket", lambda _: events.append("socket"))
        page.on("download", lambda _: events.append("download"))
        page.goto(url)
        _content(page, digest)
        layouts = _responsive(page)
        if screenshot:
            page.emulate_media(color_scheme="light")
            image = page.screenshot(full_page=True, animations="disabled")
        summaries = page.locator("summary")
        for item in summaries.all():
            page.keyboard.press("Tab")
            expect(item).to_be_focused()
            page.keyboard.press("Enter")
            expect(item.locator("..")).to_have_attribute("open", "")
        expect(page.locator("#renew")).to_be_visible()
        expect(page.locator("details").last).to_contain_text("새 작업 폴더")
        expect(page.locator("details").nth(2)).to_contain_text("신청 정보를 다시 입력")
        layouts += _responsive(page)
        for item in summaries.all():
            item.press("Space")
        expect(page.locator("details[open]")).to_have_count(0)
        assert page.url == url and len(context.pages) == 1 and not context.cookies()
        assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
            !(await indexedDB.databases()).length && !(await caches.keys()).length""")
        context.close()
    assert not events, events
    if screenshot:
        assert image
        with screenshot.open("xb") as out:
            out.write(image)
    return dict(passed=True, chrome=version, widths=WIDTHS, themes=THEMES, layouts=layouts,
                commands_checked=len(COMMANDS), tool_sha256=digest, keyboard_toggles=4,
                commands_executed=0, external_requests=0, browser_errors=0,
                offline=True, client_storage_empty=True, production_approved=False,
                screenshot_sha256=sha256(image).hexdigest() if image else None)
