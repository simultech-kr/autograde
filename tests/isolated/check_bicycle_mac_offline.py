"""Exercise the teaching guides and offline practice in a local Mac demonstration app."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


def guide(page):
    pictures = page.locator("article figure img")
    expect(pictures).to_have_count(10)
    assert pictures.evaluate_all("""all => all.every(img => img.complete && img.alt &&
        img.src.startsWith('data:image/png;base64,') && img.naturalWidth && img.naturalHeight)""")
    links = page.locator("nav a")
    assert links.evaluate_all("links => links.map(a => a.hash)") == [f"#step{i}" for i in range(1, 11)]
    for width, theme in ((1280, "light"), (320, "dark")):
        page.set_viewport_size({"width": width, "height": 720})
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        links.nth(4).click()
        expect(page.locator("#step5 h2")).to_be_in_viewport()
        page.locator("#step5 input").check()
        # The full-size image can scroll in the figure, never across the page.
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#step5 input").uncheck()
        page.locator('#step5 a[href="#step6"]').click()
        expect(page.locator("#step6 h2")).to_be_in_viewport()
        page.locator('#step6 a[href="#top"]').click()
        expect(page.locator("#top")).to_be_in_viewport()


def practice(page, samples):
    editor = page.locator("#source")
    starter = editor.input_value()
    assert "return -1" in starter
    for name, count, fee in (("1-60.py", 2, "0"), ("2-100.py", 3, "500")):
        editor.fill((samples / name).read_text(encoding="utf-8"))
        expect(page.locator("#count")).to_be_empty()
        page.locator("#run").click()
        expect(page.locator("#count")).to_have_text(f"{count} / 3 통과", timeout=45000)
        if count == 3:
            # When every case passes, the student page selects the first case again.
            page.locator("#cases button").nth(2).click()
        expect(page.locator("#given")).to_have_text("31")
        expect(page.locator("#expected")).to_have_text("500")
        expect(page.locator("#actual")).to_have_text(fee)
    expect(page.locator("#status")).to_contain_text("이전 최고 2 / 3")
    page.locator("#custom").click()
    for minutes, value in ((40, "500"), (41, "1000")):
        page.locator("#body textarea").fill(f"{minutes}\n")
        page.get_by_role("button", name="입력 실행").click()
        expect(page.locator("#body .output")).to_have_text(value, timeout=20000)
    page.keyboard.press("Escape")
    page.locator("#clear").click()
    page.get_by_role("button", name="전체 초기화").click()
    expect(editor).to_have_value(starter)
    expect(page.locator("#count")).to_be_empty()
    expect(page.locator("#history")).to_be_disabled()
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def classroom(page):
    nav = page.locator("nav button")
    articles = page.locator("article")
    expect(nav).to_have_count(6)
    expect(articles).to_have_count(6)
    for width, theme in [(1280, "light"), (375, "dark"), (320, "light")]:
        page.set_viewport_size({"width": width, "height": 720})
        page.emulate_media(color_scheme=theme)
        for i in range(6):
            current = nav.nth(i)
            expect(current).to_have_attribute("aria-current", "step")
            expect(articles.nth(i)).to_be_visible()
            expect(page.locator("article:visible")).to_have_count(1)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if i < 5:
                slide = articles.nth(i).locator(".screen")
                slide.click()
                expect(page.locator("dialog")).to_be_visible()
                page.wait_for_function("document.querySelector('dialog img').naturalWidth > 0")
                page.keyboard.press("ArrowRight")
                expect(current).to_have_attribute("aria-current", "step")
                page.keyboard.press("Escape")
                expect(page.locator("dialog")).not_to_be_visible()
                page.keyboard.press("ArrowRight")
            else:
                expect(articles.nth(i).locator("table")).to_be_visible()
                page.get_by_role("button", name="처음으로", exact=True).click()
                expect(nav.first).to_have_attribute("aria-current", "step")
                expect(page.locator("#prev")).to_be_disabled()


def workbook(page, resources, extra):
    # macOS drops a fragment on open. Start with the same plain file path the app dispatches.
    expect(page).to_have_url((resources / "Faculty/workshop.html").as_uri() + "#class-example")
    expect(page.locator("#pack-count")).to_have_text("3문제 선택 · 공개 예제 9개")
    for name, n in (("count", 75), ("streak", 80), ("best", 4)):
        expect(page.locator("#value-" + name)).to_have_value(str(n))
    files = {
        "html": ("student.html", "e228f36ba92db199534712c37877ec4d80ebf75400dc21fa9c0e46b3e491e216"),
        "starter": ("starter.zip", "c46d16e50da79bbbb6ea2355f657df8a5cf8c35ff35db9a21f74011c3ab634c7"),
        "instructor": ("instructor.zip", "da9eae00e3848ac32766549f33124277dc299f841d5b18ac5c714badc006352a"),
    }
    for key, (suffix, pin) in files.items():
        with page.expect_download() as received:
            page.locator("#pack-" + key).click()
        download = received.value
        assert download.suggested_filename == "Autograde-Python-count-75_streak-80_best-4-" + suffix
        data = download.path().read_bytes()
        assert sha256(data).hexdigest() == pin
        if key == "instructor":
            assert data == (resources / "Faculty/Workbook-instructor.zip").read_bytes()
        download.delete()
    extra["workbook_downloads"] = {name: pin for name, (_, pin) in files.items()}
    assert not page.context.cookies()


def verify(resources):
    samples = resources / "Room/Samples"
    archive = samples / "student/Autograde-Student-Bicycle.zip"
    meta = json.loads((resources / "Build.json").read_text(encoding="utf-8"))
    assert sha256(archive.read_bytes()).hexdigest() == meta["student_sha256"]
    tour, code = resources / "Guide.html", resources / "Practice.html"
    with ZipFile(archive) as files:
        assert files.read("Autograde-Python-Lab.html") == code.read_bytes()
    checks = [(tour.as_uri(), guide), (code.as_uri(), lambda page: practice(page, samples))]
    extra = {}
    if meta["server"] == "R10.49.41" or "classroom_tour_sha256" in meta:
        lesson = resources / "Python-Class.html"
        assert sha256(lesson.read_bytes()).hexdigest() == meta["classroom_tour_sha256"]
        checks.append((lesson.as_uri(), classroom))
        extra = dict(classroom_scenes=6, classroom_widths=[1280, 375, 320], zoom_checked=True,
                     classroom_tour_sha256=meta["classroom_tour_sha256"])
    pages = {url for url, _ in checks}
    if meta["server"] == "R10.49.43" or "workbook_sha256" in meta:
        shortcut = resources / "Open-workbook.html"
        checks.append((shortcut.as_uri(), lambda page: workbook(page, resources, extra)))
        pages.update((shortcut.as_uri(), (resources / "Faculty/workshop.html").as_uri()))
    errors = []

    def check_request(request):
        if request.url not in pages and not request.url.startswith("blob:null/"):
            errors.append("Unexpected request scheme " + urlsplit(request.url).scheme)

    with sync_playwright() as pw, pw.chromium.launch(
        channel="chrome", headless=True, chromium_sandbox=True
    ) as chrome, chrome.new_context(offline=True, service_workers="block", locale="ko-KR") as ctx:
        ctx.on("request", check_request)
        ctx.on("weberror", lambda e: errors.append(str(e.error)[:120]))
        ctx.on("console", lambda m: errors.append(m.text[:120]) if m.type == "error" else None)
        for uri, check in checks:
            page = ctx.new_page()
            page.goto(uri)
            check(page)
            page.close()
        assert not errors, errors
        return dict(offline_chrome=chrome.version, guide_images=10, guide_widths=[1280, 320],
                    guide_sha256=sha256(tour.read_bytes()).hexdigest(),
                    student_sha256=meta["student_sha256"], practice_matches_student_html=True,
                    public_passes=[2, 3], fee_31=[0, 500], custom={"40": 500, "41": 1000},
                    reset_checked=True, external_requests=0, errors=errors, **extra)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("resources", type=Path, help="Application Contents/Resources directory")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O")
    print(json.dumps(verify(args.resources.resolve(strict=True)), sort_keys=True))
