"""Local Mac presenter controls in an isolated, offline Chrome context."""
from pathlib import Path
from secrets import token_urlsafe

import pytest


DESK = Path(__file__).resolve().parents[2] / "scripts/bicycle_mac/quiz-desk.html"
URL = "https://classroom.invalid/__quiz_desk"


def lesson(key="streak", title="02 · 70점 이상 최장 연속 통과", **options):
    return dict(key=key, title=title, web=True, practice=True, a="미제출", b="미제출") | options


@pytest.fixture()
def desk(request):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright")
    from playwright.sync_api import sync_playwright

    nonce = token_urlsafe(24)
    policy = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
              "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    data = dict(ok=True, remaining=1200, drafts=0, lessons=[])
    errors, commands = [], []

    def respond(action):
        if action == "progress":
            return data
        commands.append(action)
        return {"ok": True}

    def intercept(route):
        if route.request.url != URL:
            errors.append("Unexpected request")
            return route.abort()
        route.fulfill(content_type="text/html; charset=utf-8", headers={"Content-Security-Policy": policy},
                      body=DESK.read_text(encoding="utf-8").replace("DESK_NONCE", nonce))

    with sync_playwright() as engine, engine.chromium.launch(channel=channel, chromium_sandbox=True) as browser:
        page = browser.new_page(locale="ko-KR", service_workers="block")
        page.set_default_timeout(3_000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.expose_function("facultyAction", respond)
        page.route("**/*", intercept)
        page.goto(URL)
        page.get_by_text("연결됨", exact=True).wait_for()

        def update(**values):
            data.update(values)
            page.evaluate("window.dispatchEvent(new Event('focus'))")

        yield page, update, commands
        assert not errors


def test_switch_preserves_choice_and_does_not_retarget_on_removal(desk):
    from playwright.sync_api import expect

    page, update, commands = desk
    ui = page.locator
    expect(ui("#a")).to_be_disabled()
    expect(ui("#b")).to_be_disabled()
    expect(ui("#lesson")).to_be_disabled()
    ui("#teacher").press("Enter")
    expect(ui("#status")).to_contain_text("교수자 화면을 열었습니다")
    another = lesson("count", "01 · 85점 이상 받은 횟수", web=False)
    update(drafts=2, lessons=[another, lesson()])
    expect(ui("#drafts")).to_have_text("2")
    expect(ui("#published")).to_have_text("2")
    expect(ui("#hint")).to_contain_text("웹 제출")
    expect(ui("#a")).to_be_disabled()
    ui("#lesson").select_option("streak")
    ui("#a").click()
    expect(ui("#status")).to_contain_text("학생 A 화면을 열었습니다")
    update(lessons=[lesson("best"), lesson(a="2차 100점 · 이전 최고 60점"), another])
    expect(ui("#a-score")).to_have_text("2차 100점 · 이전 최고 60점")
    expect(ui("#lesson")).to_have_value("streak")
    ui("#b").click()
    expect(ui("#status")).to_contain_text("학생 B 화면을 열었습니다")
    update(lessons=[lesson("best", practice=False)])
    expect(ui("#lesson")).to_have_value("")
    expect(ui("#a")).to_be_disabled()
    expect(ui("#hint")).to_contain_text("다른 공개 과제")
    ui("#lesson").select_option("best")
    expect(ui("#hint")).to_contain_text("공식 제출만")
    expect(ui("#a")).to_be_enabled()
    ui("#results").click()
    expect(ui("#status")).to_contain_text("학기 정산 화면을 열었습니다")
    assert commands == ["teacher", "a:streak", "b:streak", "results"]


def test_status_loss_recovery_timer_and_confirmation(desk):
    from playwright.sync_api import expect

    page, update, commands = desk
    ui = page.locator
    update(lessons=[lesson()])
    expect(ui("#a")).to_be_enabled()
    update(ok=False)
    expect(ui("#connection")).to_have_text("재연결 중")
    expect(ui("#b")).to_be_disabled()
    update(ok=True)
    expect(ui("#a")).to_be_enabled()
    expect(ui("#lesson")).to_have_value("streak")
    ui("#end").click()
    expect(ui("#cancel-end")).to_be_focused()
    ui("#cancel-end").click()
    expect(ui("#ending")).not_to_be_visible()
    ui("#end").click()
    page.keyboard.press("Escape")
    expect(ui("#ending")).not_to_be_visible()
    assert not commands
    update(remaining=0)
    expect(ui("#clock")).to_have_text("00:00")
    for selector in ("#a", "#b", "#teacher", "#results", "#lesson"):
        expect(ui(selector)).to_be_disabled()
    ui("#end").click()
    ui("#confirm-end").click()
    assert commands == ["end"]


def test_responsive_and_literal_text_only(desk):
    from playwright.sync_api import expect

    page, update, _ = desk
    text = "<strong>평가</strong> · " + "A" * 100
    update(lessons=[lesson(title=text, a=text)])
    expect(page.locator("#lesson option")).to_have_text(text)
    expect(page.locator("#a-score")).to_have_text(text)
    expect(page.locator("#a-score strong")).to_have_count(0)
    for width, theme in ((320, "light"), (375, "dark"), (760, "light"), (1024, "dark"), (1280, "light")):
        page.set_viewport_size(dict(width=width, height=690))
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.evaluate("""Array.from(document.querySelectorAll('main button,select')).every(
            el => el.getBoundingClientRect().height >= 44 && el.getBoundingClientRect().right <= innerWidth)""")
