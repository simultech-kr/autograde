"""Open only a locally prepared dispatch page. Never execute a command or open a supplied payload."""
from hashlib import sha256
from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright


WIDTHS = (320, 390, 768, 1280)
THEMES = ("light", "dark")
LINKS = {
    "components.html", "grader-notices.txt", "school/START.html", "ready/portal-offline.html",
    "ready/Autograde-Institution-Python/START-HERE.md", "receipt.json",
}


def _content(page, source):
    expect(page.locator("html")).to_have_attribute("lang", "ko")
    expect(page.locator("main h1")).to_have_text("설치 자료 준비가 끝났습니다")
    expect(page.locator(".state")).to_have_text("서명 3개 확인 완료")
    expect(page.locator("header")).to_contain_text("운영 미승인")
    expect(page.locator("script,iframe,object,form,link,base,[src]")).to_have_count(0)
    links = page.locator("a")
    expect(links).to_have_count(len(LINKS))
    assert set(links.evaluate_all("items => items.map(el => el.getAttribute('href'))")) == LINKS
    for name in LINKS:
        path = source.parent / name
        assert path.is_file() and path.resolve(strict=True) == path and path.stat().st_size > 0
    assert "{{" not in page.locator("body").text_content()
    assert page.locator("#edition").inner_text() in ("표준판", "Google 연동판")
    assert re.fullmatch("[0-9a-f]{64}", page.locator("#proof").inner_text())
    target = page.locator("#target").inner_text()
    assert target in ("Mac · Apple Silicon", "Ubuntu 24.04 · ARM64", "Ubuntu 24.04 · AMD64")
    arch = "amd64" if target.endswith("AMD64") else "arm64"
    expect(page.locator("section").first).to_contain_text("Linux " + arch)
    name = f"Autograde-Python-Grader-linux-{arch}.pyz"
    assert (source.parent / name).is_file()
    for key, arg in (("verify", "verify-only"), ("check", "check"), ("install", "install")):
        assert page.locator("#" + key).text_content() == f"python3.12 -ISB ./{name} --{arg}"
    digest = page.locator("#image").text_content()
    match = re.fullmatch(r"docker\.io/library/autograde-kit-python-312-([a-f0-9]{16})@sha256:([a-f0-9]{64})", digest)
    assert match and match[2].startswith(match[1])
    expect(page.locator("details")).to_contain_text("missing")
    expect(page.locator("#install")).to_be_hidden()


def _responsive(page):
    for width in WIDTHS:
        page.set_viewport_size(dict(width=width, height=900))
        colors = set()
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            colors.add(page.evaluate("getComputedStyle(document.body).color"))
            assert page.evaluate("""() => {
              if (document.documentElement.scrollWidth > innerWidth) return false;
              for (const el of document.querySelectorAll("a,summary,h1,h2,dt,dd,pre,p,.state")) {
                const rect = el.getBoundingClientRect();
                if (!rect.width) continue;
                if (rect.left < -1 || rect.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 1)
                  return false;
                if (el.matches("a,summary") && rect.height < 44) return false;
              }
              return true;
            }"""), (width, theme)
        assert len(colors) == len(THEMES)
    return len(WIDTHS) * len(THEMES)


def check(path: Path, screenshot: Path | None = None) -> dict:
    if not __debug__:
        raise RuntimeError("검사를 위해 Python 최적화 설정을 해제하세요.")
    source = (path / "START.html" if path.is_dir() else path).resolve(strict=True)
    url = source.as_uri()
    events, image = [], None
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                      reduced_motion="reduce", locale="ko-KR")
        context.set_default_timeout(4000)
        context.on("request", lambda req: events.append("resource") if req.url != url else None)
        context.on("weberror", lambda _: events.append("error"))
        context.on("console", lambda m: events.append("console") if m.type == "error" else None)
        page = context.new_page()
        page.on("websocket", lambda _: events.append("socket"))
        page.on("download", lambda _: events.append("download"))
        page.goto(url)
        _content(page, source)
        layouts = _responsive(page)
        if screenshot:
            page.emulate_media(color_scheme="light")
            image = page.screenshot(full_page=True, animations="disabled")
        toggle = page.locator("summary")
        toggle.press("Enter")
        expect(page.locator("#install")).to_be_visible()
        layouts += _responsive(page)
        toggle.press("Space")
        expect(page.locator("#install")).to_be_hidden()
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
                local_links=len(LINKS), commands_executed=0, external_requests=0, browser_errors=0,
                offline=True, client_storage_empty=True, production_approved=False,
                screenshot_sha256=sha256(image).hexdigest() if image else None)
