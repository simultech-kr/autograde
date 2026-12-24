"""Check the offline Mac guide, lesson redirects and four approved student handouts.

Run with python -IB tests/isolated/check_mac_instructor_materials.py "/path/to/Autograde Class.app/Contents/Resources".
Needs Playwright and local Google Chrome. No teacher server, Docker or signed-in profile.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
BUILD = runpy.run_path(str(ROOT / "scripts/build_instructor_mac.py"))
GUIDES = {
    "09ca2dcc021796a386290843c42bc1d5b0e388d3d13ec15c77f87a4af19e9ccf": "R10.16",
    "86fa090bb85ae93b409f66f21ede1e6a310c525ed5db9c7b7c0d043d2e61bc65": "R10.17",
    "8d52f1abc3de86999b0b4b72b6655f0aa35b47742f8dce3d277d1a5e019ecbaa": "R10.18",
    "f050e300f6f87952c47d47ebb0af0ea4a6ac4050106ad1b62bf3953c5d7cbfe9": "R10.19",
    "0a972f7f6c7f1ec4f332ea977c2f9efd61ee2cf7121775081df2b770559488ab": "R10.20",
}
TITLES = {
    "01-studio": "녹음실 예약 판정",
    "02-signal": "가장 긴 연속 수신 기록",
    "03-route": "셔틀 정류장 기록 정리",
    "04-votes": "사진전 관객 투표 집계",
}


def verified(path, digest, limit):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError(f"Invalid resource: {path.name}")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() not in ((digest,) if isinstance(digest, str) else digest):
        raise ValueError(f"Unapproved resource: {path.name}")
    return raw


def lessons(html):
    # Inspect the lesson array only, not the large bundled interpreter.
    data = html.split(b'<script type="application/json" id="data">{"lessons":', 1)[1]
    return json.loads(data.split(b',"worker":', 1)[0])


def stage(resources, work):
    """Authenticate every byte before launching Chrome. Open private copies only."""
    sys.path.insert(0, str(ROOT / "src"))
    try:
        from autograde.python_lab_browser import PAGE, PAGE_SHA256
    finally:
        sys.path.pop(0)
    assert TITLES.keys() == BUILD["STUDENT"].keys()
    start = verified(resources / "START.html", GUIDES, 256 << 10)
    release = GUIDES[sha256(start).hexdigest()]
    handouts = resources if release in ("R10.16", "R10.17") else resources / "Semester/student"
    (work / "START.html").write_bytes(start)
    lab = verified(resources / "Lab.html", PAGE_SHA256, 24 << 20)
    (work / "Lab.html").write_bytes(lab)
    examples = {item["id"]: item for item in lessons(lab)}
    assert examples.keys() == TITLES.keys()
    for slug, title in TITLES.items():
        expected = ('<!doctype html><html lang="ko"><meta charset="utf-8">'
                    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\';base-uri \'none\';form-action \'none\'">'
                    f'<meta http-equiv="refresh" content="0;url=Lab.html#{slug}">'
                    f'<title>Python 실습</title><a href="Lab.html#{slug}">연습 화면 열기</a></html>').encode()
        redirect = verified(resources / f"{slug}.html", sha256(expected).hexdigest(), len(expected))
        (work / f"{slug}.html").write_bytes(redirect)
        # Verify the entire ZIP against the build's independent approval list before parsing it.
        archive = verified(handouts / f"Autograde-Python-{slug}.zip", BUILD["STUDENT"][slug], 8 << 20)
        content = BUILD["read_lab"](io.BytesIO(archive))
        student, = lessons(content)
        assert set(student) == {"id", "topic", "title", "task", "starter", "cases"}, slug
        demo = examples[slug]
        assert student["title"] == title == demo["title"] and student["id"] == "assigned", slug
        assert student["starter"] == demo["starter"] != demo["example"], slug
        # Case 1 is the instructor's counterexample. Only 2 and 3 are public.
        assert student["cases"] == [{k: case[k] for k in ("name", "input", "output")}
                                    for case in demo["cases"][1:]], slug
        (work / slug).mkdir()
        (work / slug / PAGE).write_bytes(content)
    return examples, PAGE


@contextmanager
def offline(browser, path, destination=None):
    allowed = {path.as_uri(), (destination or path).as_uri()}
    errors = []
    with browser.new_context(offline=True, service_workers="block", accept_downloads=False, locale="ko-KR") as context:
        context.on("request", lambda req: errors.append("unexpected request")
                   if req.url.split("#", 1)[0] not in allowed and not req.url.startswith(("blob:", "data:")) else None)
        context.on("weberror", lambda _: errors.append("uncaught browser error"))
        page = context.new_page()
        page.on("websocket", lambda _: errors.append("unexpected WebSocket"))
        page.set_default_timeout(8_000)
        page.goto(path.as_uri(), wait_until="commit")
        yield page
        assert not page.evaluate("navigator.onLine") and len(context.pages) == 1, path.name
        assert not errors, (path.name, errors)


def check_guide(page):
    expect(page.locator(".start")).to_contain_text("Autograde Class.app")
    footer = page.locator("footer").inner_text()
    if "R10.20" in footer:
        for text in ("macOS 13.0 이상", "macOS 13.5 이상", "브라우저로 전환", "학생 IDE 0.5.38",
                     "127.0.0.1", "주변 서버 자동 검색이 꺼져 있습니다"):
            expect(page.locator("body")).to_contain_text(text)
    if any(version in footer for version in ("R10.17", "R10.18", "R10.19", "R10.20")):
        expect(page.locator("#steps")).to_contain_text("브라우저에서 수령하기")
    else:
        expect(page.locator("footer")).to_contain_text("R10.16")
    for width in (1280, 390):
        page.set_viewport_size({"width": width, "height": 850})
        page.locator('nav a[href="#demo"]').click()
        for key in "abcd":
            page.locator(f'label[for="{key}"]').click()
            expect(page.locator("figure:visible")).to_have_count(1)
            img = page.locator(f"#f{key} img")
            expect(img).to_be_visible()
            assert img.evaluate("async img => {await img.decode();return img.naturalWidth > 0}")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator('nav a[href="#steps"]').click()
        expect(page.locator("#steps li")).to_have_count(6)
        expect(page.locator("#steps")).to_contain_text("학생용 ZIP 저장")
        for summary in page.locator("summary").all():
            summary.click()
            assert summary.evaluate("node=>node.parentElement.open")
            summary.click()


def execute(page, count):
    expect(page.locator("#count")).to_have_text("")
    page.locator("#run").click()
    expect(page.locator("#count")).to_have_text(count, timeout=20_000)
    expect(page.locator("#history")).to_be_enabled()


def check_student(page, demo):
    get = page.locator
    expect(get("#title")).to_have_text(demo["title"])
    expect(get("#source")).to_have_value(demo["starter"])
    expect(get("#lessons")).to_be_hidden()
    expect(get("#lessons button")).to_have_count(0)
    expect(get("#tips")).to_be_hidden()
    expect(get("#cases button")).to_have_count(2)
    for index, case in enumerate(demo["cases"][1:]):
        get("#cases button").nth(index).click()
        expect(get("#case-title")).to_have_text(case["name"])
        assert get("#given").text_content() == case["input"]
        assert get("#expected").text_content() == case["output"]
    # Exercise the two public cases in memory with the already verified instructor example.
    get("#source").fill(demo["example"])
    execute(page, "2 / 2 통과")
    get("#clear").click()
    get("#modal .solid").click()
    expect(get("#source")).to_have_value(demo["starter"])
    expect(get("#history")).to_be_disabled()


def run(resources):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    with TemporaryDirectory(prefix="ag-mac-materials-") as temp:
        work = Path(temp).resolve() / "교수자 자료"
        work.mkdir(mode=0o700)
        demos, filename = stage(resources, work)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            report = dict(chrome=browser.version, offline=True, lessons={})
            with offline(browser, work / "START.html") as page:
                check_guide(page)
            lab = work / "Lab.html"
            for slug, title in TITLES.items():
                demo = demos[slug]
                with offline(browser, work / f"{slug}.html", lab) as page:
                    page.wait_for_url(lab.as_uri() + "#" + slug)
                    expect(page.locator("#title")).to_have_text(title)
                    expect(page.locator("#source")).to_have_value(demo["example"])
                    expect(page.locator("#cases button")).to_have_count(3)
                    execute(page, "2 / 3 통과")
                    expect(page.locator("#cases button").first).to_have_attribute("aria-label", "예제 1 · 확인 필요")
                with offline(browser, work / slug / filename) as page:
                    check_student(page, demo)
                report["lessons"][slug] = dict(title=title, demo="2/3", student_public_with_demo="2/2",
                                               starter_restored=True)
            browser.close()
    return dict(ok=True, guide=True, **report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("resources", type=Path)
    print(json.dumps(run(parser.parse_args().resources), ensure_ascii=False))
