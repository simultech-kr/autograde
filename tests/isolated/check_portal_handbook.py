"""Check the role selector and its self-contained, script-free handouts in offline Chrome."""
import argparse
import json
import re
import tempfile
from itertools import product
from hashlib import sha256
from pathlib import Path

from playwright.sync_api import sync_playwright

ROLES = {"teacher": "/instructor", "student": "/app/student", "operator": "/instructor"}
METHODS = ("portal", "google")
WIDTHS = (320, 375, 640, 760, 761, 768, 1101, 1366)
PINS = {54: "595b7f0a4b8d538dd56a9b2a1a7667c7688aee642eec9bea7f18d237e7cbaaf5",
        55: "32a2ff5f5c49fbcf3c6a1cf6f72bad5cc7fe97e9359214025154363c121e25ae"}
ORIGIN = "https://portal.example.edu:20010"
BAD = [
    "http://portal.example.edu", "https://school.invalid:443", "https://host/path",
    "https://a:b@school", "https://portal?access=not-a-token", "https://portal#student",
    "https://01.1.2.3", "https://0.0.0.0", "https://224.0.0.1", "https://bad-.school",
    "https://site:0", "https://site:18080", "https://site:18081", "https://site:18082",
    'https://example.edu/"><script>', "javascript:alert(1)",
]


def fits(page):
    assert page.evaluate("""() => [document.documentElement,...document.querySelectorAll('nav,li,h2,.banner')]
        .every(el => !el.clientWidth || el.scrollWidth <= el.clientWidth + 1)""")


def run(source, out, *, number=54):
    if not __debug__ or type(number) is not int or number not in PINS or sha256(source.read_bytes()).hexdigest() != PINS[number]:
        raise ValueError("Use the matching reviewed guide and enable assertions.")
    release = f"R10.49.{number}"
    out.mkdir(parents=False, exist_ok=False)
    errors, external, files = [], [], {}
    uri = source.as_uri()
    with sync_playwright() as engine, tempfile.TemporaryDirectory() as tmp:
        browser = engine.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(locale="ko-KR", offline=True, accept_downloads=True)
        context.on("request", lambda r: external.append(r.url) if not r.url.startswith(("file:", "blob:")) else None)
        context.on("page", lambda tab: tab.on("pageerror", lambda error: errors.append(str(error))))
        page = context.new_page()
        page.goto(uri + "#student")
        assert page.evaluate("scrollY === 0")
        assert page.locator("nav a").count() == 3
        assert page.locator("#release").inner_text() == release
        assert f"R10.49.{number - 1}에서 갱신" in page.locator("#operator").text_content()
        for role, steps in {
            "teacher": ("담당 수업", "수업 메뉴", "수업 운영 시작하기", "새 과제 등록", "덧셈 초안 만들기",
                        "공개 단계로 돌아가기 → 브라우저 + IDE", "과제와 브라우저 실습 함께 공개"),
            "student": ("학습 자료", "내 점수", "과제로 돌아가기", "서버 제출본으로 이어서 실습"),
            "operator": ("교과목·분반 관리", "교수자 계정 관리", "담당 분반 추가"),
        }.items():
            assert all(step in page.locator("#" + role).text_content() for step in steps)
        for color in ("light", "dark"):
            page.emulate_media(color_scheme=color)
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 940})
                coords = None
                for method, role in product(METHODS, ROLES):
                    page.select_option("#method", method)
                    page.click(f'nav a[href="#{role}"]')
                    assert page.locator("article:visible").get_attribute("id") == role
                    assert page.locator("nav [aria-current]").get_attribute("href") == "#" + role
                    fits(page)
                    current = page.evaluate("""() => [...document.querySelectorAll('nav a, article:not([hidden]) h2, article:not([hidden]) button, article:not([hidden]) li:first-child')]
                         .map(node => {const {x,y}=node.getBoundingClientRect();return [x,y]})""")
                    if coords is not None:
                        assert len(current) == 7 and coords == current, (width, role, current, coords)
                    coords = current
                    if (width, role, color) in [(1366, "teacher", "light"), (375, "student", "dark")]:
                        page.screenshot(full_page=True, path=out / f"{role}-{method}.png", animations="disabled")
        page.go_back()
        assert page.locator("article:visible").get_attribute("id") == "student"
        page.set_viewport_size({"width": 1366, "height": 940})
        page.emulate_media(color_scheme="light")
        for value in BAD:
            page.fill("#portal", ORIGIN)
            page.press("#portal", "Enter")
            assert page.locator(".route a:visible").get_attribute("href") == ORIGIN + ROLES["student"]
            page.fill("#portal", value)
            assert page.locator(".route a").count() == 0
            page.click("#apply")
            assert page.locator("#portal").get_attribute("aria-invalid") == "true"
            page.select_option("#method", "portal")
            assert page.locator("#portal").get_attribute("aria-invalid") == "true"
            assert page.locator(".route a").count() == 0
        for origin in ("", "https://10.22.18.15", ORIGIN):
            page.fill("#portal", origin)
            page.click("#apply")
            for method, (role, path) in product(METHODS, ROLES.items()):
                page.select_option("#method", method)
                page.click(f'nav a[href="#{role}"]')
                with page.expect_download() as received:
                    page.click("button.primary")
                download = received.value
                assert download.suggested_filename == f"Autograde-{role}-{method}-{release}.html"
                target = Path(tmp) / download.suggested_filename
                download.save_as(target)
                raw = target.read_bytes()
                assert b"script-src 'none'" in raw and b"<script" not in raw
                assert b"<template" not in raw and b"<select" not in raw
                if number == 55:
                    for label in ("인증 앱 등록 시작", "관리 이력", "담당 분반 추가", "R10.49.54에서 갱신"):
                        assert (label.encode() in raw) == (role == "operator")
                    assert ("앱 코드 또는 복구 코드".encode() in raw) == (role == "teacher")
                    assert b"R10.49.53" not in raw
                for label in {"student": ["Google 계정으로 계속", "수업 연결"],
                              "teacher": ["Google 수강 명단 관리", "학번,이메일"],
                              "operator": ["Google 연동판", "Classroom"]}[role]:
                    assert (label.encode() in raw) == (method == "google")
                if role == "student":
                    assert ("회원가입".encode() in raw) == (method == "portal")
                    for forbidden in ("/instructor", "student_key", "학번,이메일", "정답 100", "classroom.json", "검증용 오답"):
                        assert forbidden.encode() not in raw
                tab = context.new_page()
                tab.goto(target.as_uri())
                assert tab.locator("article").count() == 1
                assert tab.locator("article").get_attribute("id") == role
                assert tab.locator("script,input,form,button,nav,iframe,img,link").count() == 0
                assert tab.locator("li").count() == 6 and tab.locator("li:visible").count() == 6
                assert tab.locator("a").count() == int(bool(origin))
                if origin:
                    assert tab.locator("a").get_attribute("href") == origin + path
                    assert tab.locator("a").get_attribute("rel") == "noopener noreferrer"
                if origin == ORIGIN:
                    preview = page.pdf(prefer_css_page_size=True, format="A4")
                    assert len(re.findall(rb"/Type\s*/Page\b", preview)) == 1, role
                    tab.set_viewport_size({"width": 320, "height": 860})
                    fits(tab)
                    pdf = tab.pdf(prefer_css_page_size=True, format="A4")
                    sheets = len(re.findall(rb"/Type\s*/Page\b", pdf))
                    assert sheets == 1, (role, sheets)
                    files[f"{role}-{method}"] = {"example_sha256": sha256(raw).hexdigest(), "pages": sheets, "path": path}
                tab.close()
        page.reload()
        assert page.input_value("#method") == "portal"
        assert page.input_value("#portal") == "" and not page.locator(".route a").count()
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        assert not context.cookies()
        disabled = browser.new_page(java_script_enabled=False, offline=True)
        disabled.goto(uri)
        assert disabled.locator("article:visible").count() == 3
        assert disabled.locator("button:visible").count() == 0
        version = browser.version
        browser.close()
    assert not external and not errors, (external, errors)
    info = {"chrome": version, "sha256": sha256(source.read_bytes()).hexdigest(), "widths": WIDTHS,
            "views": len(ROLES) * len(METHODS) * 2 * len(WIDTHS), "dark_and_light": True, "handouts": files,
            "bad_origins_rejected": len(BAD), "external_requests": len(external), "saved_addresses": 0,
            "no_script_fallback": True, "stable_role_title_controls_first_task": True, "ok": True}
    (out / "report.json").write_text(json.dumps(info, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Verified {info['views']} views and {len(files)} role-specific handouts.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", type=Path)
    parser.add_argument("--release", type=int, choices=tuple(PINS), default=54)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("checks require assertions")
    root = Path(__file__).resolve().parents[2]
    source = args.page or (root / "docs/guide/first-class.html" if args.release == 54 else
                           root.parent / "output/Autograde-Guide-R10.49.55/START.html")
    run(source.resolve(strict=True), args.output.absolute(), number=args.release)
