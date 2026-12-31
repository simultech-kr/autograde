"""신규 시작 화면을 오프라인 Chrome에서 검증한다. 화면에 표시된 명령은 실행하지 않는다."""
from hashlib import sha256
from itertools import product
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


EDITIONS = ("standard", "google")
PLATFORMS = ("mac", "ubuntu")
WIDTHS = (320, 390, 768, 1280)
THEMES = ("light", "dark")


def _document(url):
    return urlsplit(url)._replace(query="", fragment="").geturl()


def _private(page):
    assert len(page.context.pages) == 1 and not page.context.cookies()
    assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
        !(await indexedDB.databases()).length && !(await caches.keys()).length""")


def _layouts(page, state):
    for width in WIDTHS:
        page.set_viewport_size(dict(width=width, height=920))
        colors = set()
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            assert page.evaluate("""() => {
              if (document.documentElement.scrollWidth > innerWidth) return false;
              for (const el of document.querySelectorAll("button,a[href],label,summary,h1,h2,p,pre")) {
                const r = el.getBoundingClientRect();
                if (!r.width) continue;
                if (r.left < -1 || r.right > innerWidth + 1) return false;
                if (el.clientWidth && el.scrollWidth > el.clientWidth + 1) return false;
                if (el.matches("button") && r.height < 44) return false;
              }
              return true;
            }"""), (state, width, theme)
            colors.add(page.evaluate("getComputedStyle(document.body).color"))
        assert len(colors) == len(THEMES), (state, width)
    return len(WIDTHS) * len(THEMES)


def _capture(page):
    page.set_viewport_size(dict(width=1280, height=920))
    page.emulate_media(color_scheme="light")
    page.evaluate("() => { document.activeElement.blur(); window.scrollTo(0, 0); }")
    return page.screenshot(full_page=True, animations="disabled")


def _step(page, name):
    expect(page.locator("#home")).to_be_hidden()
    expect(page.locator("#work > section:visible")).to_have_id(name)
    expect(page.locator("#heading")).not_to_be_empty()
    expect(page.locator("#heading")).to_be_focused()
    if name != "regular":
        expect(page.locator("#progress [aria-current=step]")).to_have_count(1)
    if name != "intake":
        expect(page.locator("#command")).to_be_empty()
    if name != "classroom":
        expect(page.locator("#openSite")).to_be_hidden()
        assert page.locator("#openSite").get_attribute("href") is None


def _start_mode(page, mode, edition, platform):
    page.locator(f"button[data-start={mode}]").press("Enter")
    _step(page, "choices")
    expect(page.locator("#previous")).to_be_hidden()
    expect(page.locator("input:checked")).to_have_count(0)
    advance = page.locator("#next")
    expect(advance).to_be_disabled()
    page.locator(f"input[name=edition][value={edition}]").check()
    expect(advance).to_be_disabled()
    page.locator(f"input[name=platform][value={platform}]").check()
    expect(advance).to_be_enabled()
    expect(page.locator("#ubuntuHint")).to_be_visible(visible=platform == "ubuntu")
    layouts = _layouts(page, mode + "-choices")
    advance.press("Enter")
    return layouts


def _offline(page, edition, platform):
    layouts = _start_mode(page, "offline", edition, platform)
    _step(page, "intake")
    digest = "shasum -a 256" if platform == "mac" else "sha256sum"
    command = page.locator("#command").text_content().splitlines()
    assert f"  {digest} -c SHA256SUMS || exit 1" in command
    assert command[-2].strip() == f"python3.12 -ISB Receive.py {edition} {platform}"
    expect(page.locator("#expected")).to_contain_text("503개" if edition == "standard" else "504개")
    layouts += _layouts(page, "intake")
    page.locator("#next").click()
    _step(page, "install")
    expect(page.locator("#install")).to_contain_text("--for-restore")
    example = "macos" if platform == "mac" else "ubuntu"
    expect(page.locator("#example")).to_have_text(f"config/deployment/institution-{example}.example.json")
    layouts += _layouts(page, "install")
    page.locator("#next").click()
    _step(page, "setup")
    expect(page.locator("#next")).to_be_disabled()
    page.locator("input[value=restore]").check()
    expect(page.locator("#restoreGuide")).to_be_visible()
    expect(page.locator("#normalGuide")).to_be_hidden()
    expect(page.locator("#activeGuide")).to_be_hidden()
    expect(page.locator("#next")).to_be_hidden()
    expect(page.locator("#work a:visible")).to_have_count(0)
    layouts += _layouts(page, "restore")
    page.locator("input[value=normal]").check()
    expect(page.locator("#restoreGuide")).to_be_hidden()
    expect(page.locator("#normalGuide")).to_be_visible()
    expect(page.locator("#normalGuide")).to_contain_text("init-admin")
    expect(page.locator("#googleHint")).to_be_visible(visible=edition == "google")
    layouts += _layouts(page, "normal")
    page.locator("#next").press("Enter")
    _step(page, "classroom")
    expect(page.locator("#openSite")).to_have_attribute("href", f"prepare.html#site-{edition}-{platform}")
    layouts += _layouts(page, "classroom")
    page.locator("#previous").click()
    _step(page, "setup")
    page.locator("#backHome").click()
    expect(page.locator("#home")).to_be_visible()
    _private(page)
    return layouts


def _installed(page, prepare, site, edition, platform):
    layouts = _start_mode(page, "installed", edition, platform)
    _step(page, "setup")
    expect(page.locator("#next")).to_be_disabled()
    page.locator("input[value=active]").check()
    expect(page.locator("#activeGuide")).to_be_visible()
    expect(page.locator("#normalGuide")).to_be_hidden()
    expect(page.locator("#restoreGuide")).to_be_hidden()
    layouts += _layouts(page, "active")
    page.locator("#next").click()
    _step(page, "classroom")
    layouts += _layouts(page, "installed-classroom")
    _private(page)
    page.locator("#openSite").press("Enter")
    page.wait_for_url(prepare + f"#site-{edition}-{platform}")
    expect(page.locator("input[name=edition]:checked")).to_have_value(edition)
    expect(page.locator("input[name=platform]:checked")).to_have_value(platform)
    expect(page.locator("[data-mode=site]")).to_have_attribute("aria-pressed", "true")
    _private(page)
    page.locator("#openSite").press("Enter")
    page.wait_for_url(site + f"?platform={platform}#{edition}")
    expect(page.locator("input[name=edition]:checked")).to_have_value(edition)
    expect(page.locator("input[name=scope]:checked")).to_have_value("local")
    expect(page.locator("#command")).to_contain_text(f"Inspect.pyz --expect {edition}")
    _private(page)
    return layouts


def _regular(page, prepare):
    page.locator("button[data-start=regular]").click()
    _step(page, "regular")
    layouts = _layouts(page, "regular")
    _private(page)
    page.locator("#prepare").press("Enter")
    page.wait_for_url(prepare)
    expect(page.locator("[data-mode=new]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#command")).to_be_empty()
    for mode in ("upgrade", "help", "new"):
        page.locator(f"[data-mode={mode}]").click()
        expect(page.locator(f"[data-mode={mode}]")).to_have_attribute("aria-pressed", "true")
    _private(page)
    return layouts


def check(folder: Path, screenshot: Path | None = None) -> dict:
    """실제 파일 세 개만 열고, 선택값과 경로를 제외한 집계 및 선택적인 첫 화면만 반환한다."""
    root = folder.resolve(strict=True)
    documents = tuple((root / name).as_uri() for name in ("START.html", "prepare.html", "site/START.html"))
    start, prepare, site = documents
    events, image = [], None
    profiles = layouts = 0
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        for edition, platform in product(EDITIONS, PLATFORMS):
            context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                          reduced_motion="reduce", locale="ko-KR")
            context.set_default_timeout(4000)
            context.on("request", lambda r: events.append("resource") if _document(r.url) not in documents else None)
            context.on("weberror", lambda _: events.append("error"))
            context.on("console", lambda m: events.append("console") if m.type == "error" else None)
            page = context.new_page()
            page.on("websocket", lambda _: events.append("socket"))
            page.on("download", lambda _: events.append("download"))
            page.goto(start)
            expect(page.locator("html")).to_have_attribute("lang", "ko")
            expect(page.locator("#home")).to_be_visible()
            expect(page.locator("#home button[data-start]")).to_have_count(3)
            expect(page.locator("#work")).to_be_hidden()
            if not profiles:
                layouts += _layouts(page, "home")
                if screenshot:
                    image = _capture(page)
                layouts += _regular(page, prepare)
                page.goto(start)
            layouts += _offline(page, edition, platform)
            layouts += _installed(page, prepare, site, edition, platform)
            context.close()
            profiles += 1
    assert not events, events
    if screenshot:
        assert image
        with screenshot.open("xb") as stream:
            stream.write(image)
    return dict(passed=True, chrome=version, profiles=profiles, widths=WIDTHS, themes=THEMES, layouts=layouts,
                modes=3, restore_blocks=profiles, normal_setups=profiles, active_setups=profiles,
                prepare_visits=profiles + 1, site_visits=profiles, external_requests=0, browser_errors=0,
                offline=True, client_storage_empty=True, production_approved=False,
                summary="설치판과 운영체제별로 복원 대기 시 진행 차단과 현장 점검 화면 연결을 확인했습니다.",
                screenshot_sha256=sha256(image).hexdigest() if image else None)
