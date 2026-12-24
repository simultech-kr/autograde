"""Rehearse Python semester selection in a disposable loopback-only classroom."""
import argparse
from base64 import b64encode
import json
from pathlib import Path
import re
import runpy
import traceback
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from autograde import python_semester


ROOT = Path(__file__).resolve().parents[2]
PICKER = "[data-term-picker]"
RESULT = "[data-term-result]"
ALL = tuple(python_semester.STEPS)
PROFILES = (
    ("desktop", 1400, 980, "light"),
    ("mobile", 390, 844, "light"),
    ("dark", 820, 1050, "dark"),
)


def snapshots(page, target, screens, label):
    area = page.locator(target)
    expect(area).to_be_visible()
    for profile, width, height, scheme in PROFILES:
        page.set_viewport_size({"width": width, "height": height})
        page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
        page.evaluate("document.fonts.ready")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, profile)
        assert area.evaluate("""node => [node, ...node.querySelectorAll(
          '.term-option, .term-grid, .term-grid > a, .term-actions, button:not([hidden])'
        )].every(el => el.scrollWidth <= el.clientWidth + 1)"""), (label, profile)
        area.screenshot(path=screens / f"{label}-{profile}.png", animations="disabled")


def selection(panel, names):
    selected = panel.locator("input[type=checkbox]:checked").evaluate_all("xs => xs.map(x => x.value)")
    assert selected == list(names)
    n = len(names)
    expect(panel.locator("[data-term-count]")).to_have_text(f"{n}개 선택 · 총 {100*n:,}점")
    assert panel.locator("button[type=submit]").is_enabled() == bool(names)


def open_picker(page, root, used=()):
    assert page.goto(root + "/assignments/new").ok
    picker = page.locator(PICKER)
    picker.locator("summary").click()
    expect(picker.locator("input[type=checkbox]")).to_have_count(10)
    disabled = picker.locator("input:disabled").evaluate_all("xs => xs.map(x => x.value)")
    assert disabled == list(used)
    return picker


def submit(page, panel, status):
    with page.expect_response(lambda r: r.request.method == "POST" and
                              urlsplit(r.url).path.endswith("/assignments/semester")) as response:
        panel.locator("button[type=submit]").click()
    assert response.value.status == status
    expect(page.locator(RESULT if status == 303 else "[role=alert]").first).to_be_visible()


def check_private(admin, course, names):
    drafts = admin.list_drafts(course)
    assert len(drafts) == len(names)
    assert {d["title"] for d in drafts} == {python_semester.public_lab(name)["title"] for name in names}
    for draft in drafts:
        assert draft["visibility"] == "draft" and not draft["published_assignment_id"]
        assert draft["opens_at"] is None and draft["due_at"] is None and draft["latest_check"] is None
        assert {f["role"] for f in draft["uploads"]} == {"starter", "solution", "negative"}
        assert len(draft["tests"]) == 5 and sum(t["weight"] for t in draft["tests"]) == 100
    with admin.state._connection() as db:
        assert not db.execute("SELECT 1 FROM bundle_assignment_releases WHERE course_key=?", (course,)).fetchone()


def receipt(page, names):
    area = page.locator(RESULT)
    expect(area.locator("h3")).to_have_text(f"선택한 실습 {len(names)}개")
    expect(area.locator("a span")).to_have_text([
        name[:2] + " · " + python_semester.public_lab(name)["title"] for name in names])
    expect(area.locator("a strong")).to_have_text(["초안 열기 →"] * len(names))
    return area.locator("a").evaluate_all("xs => xs.map(x => x.href)")


def exercise(browser, session, screens):
    web, _, course, teacher, _, admin, _ = session
    origin = web.public_base_url
    assert re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", origin)
    root = origin + f"/courses/{course}/instructor"
    auth = "Basic " + b64encode(("instructor:" + teacher).encode()).decode()
    errors, blocked = [], []

    def local(route):
        if route.request.url.startswith(origin + "/"):
            route.continue_(headers={**route.request.headers, "Authorization": auth})
        else:
            blocked.append(True)
            route.abort()

    context = browser.new_context(locale="ko-KR", service_workers="block")
    context.set_default_timeout(6000)
    context.route("**/*", local)
    context.on("page", lambda p: p.on("pageerror", lambda _: errors.append(True)))
    page, other = context.new_page(), context.new_page()
    some = (ALL[1], ALL[4], ALL[8])
    remaining = tuple(x for x in ALL if x not in some)
    picker = open_picker(page, root)
    selection(picker, ())
    toggle = picker.locator("[data-term-all]")
    toggle.click()
    selection(picker, ALL)
    expect(toggle).to_have_text("선택 해제")
    toggle.click()
    selection(picker, ())
    expect(toggle).to_have_text("전체 선택")
    for name in reversed(some):
        picker.locator(f'[value="{name}"]').check()
    selection(picker, some)
    snapshots(page, PICKER, screens, "selection")

    # A second tab has a different request key but one overlapping lesson.
    stale = open_picker(other, root)
    for name in (some[1], ALL[6]):
        stale.locator(f'[value="{name}"]').check()
    submit(page, picker, 303)
    check_private(admin, course, some)
    hrefs = receipt(page, some)
    assert page.reload().ok and hrefs == receipt(page, some)
    page.locator(RESULT + " a").first.click()
    assert page.url == hrefs[0]
    draft = admin.get_draft(course, urlsplit(page.url).path.rsplit("/", 1)[1])
    assert draft["title"] == python_semester.public_lab(some[0])["title"]
    assert page.go_back().ok and receipt(page, some) == hrefs

    submit(other, stale, 409)
    expect(other.locator("[role=alert]")).to_contain_text("이미 등록한 실습")
    expect(stale.locator(f'[value="{some[1]}"]')).to_be_disabled()
    selection(stale, (ALL[6],))
    check_private(admin, course, some)
    stale.locator("[data-term-all]").click()
    selection(stale, remaining)
    submit(other, stale, 303)
    check_private(admin, course, ALL)
    rest = receipt(other, remaining)
    assert len(set(hrefs + rest)) == 10
    snapshots(other, RESULT, screens, "receipt")
    assert page.reload().ok and receipt(page, some) == hrefs

    final = open_picker(other, root, ALL)
    expect(final).to_contain_text("실습 10개가 이미 등록되어 있습니다")
    expect(final.get_by_role("link", name="과제 관리 열기")).to_have_attribute("href", urlsplit(root).path + "/assignments")
    expect(final.locator("button")).to_have_count(0)
    check_private(admin, course, ALL)
    context.close()
    assert not errors and not blocked
    return dict(synthetic=True, approved_for_production=False, chrome=browser.version,
                profiles=[p[0] for p in PROFILES], selected=[len(some), len(remaining)],
                conflict_recovered=True, receipt_reopened=True, private=10, releases=0)


def check(image, screens):
    screens.mkdir(mode=0o700, parents=True, exist_ok=False)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](image) as session, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            return exercise(browser, session, screens)
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--screens", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Do not disable assertions")
    try:
        print(json.dumps(check(args.image, args.screens)))
    except Exception as exc:
        # Browser diagnostic strings may contain form fields, cookies or full URLs.
        lines = [frame.lineno for frame in traceback.extract_tb(exc.__traceback__) if frame.filename == __file__]
        raise SystemExit(f"Picker check failed: {type(exc).__name__} at lines {lines}") from None
