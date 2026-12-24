"""Exercise weekly KST dates, corrections and private draft creation in a fresh classroom per browser mode."""
import argparse
from base64 import b64encode
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import runpy
import sys
import tempfile
from threading import Event
import traceback
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_semester_picker as picker
from autograde.domain import utc_iso


KST = timezone(timedelta(hours=9))
PROFILES = (("desktop", 1366, 900, "light"), ("small", 320, 800, "light"),
            ("mobile", 390, 844, "light"), ("dark", 390, 844, "dark"))


def capture(page, area, label, folder):
    expect(area).to_be_visible()
    for profile, width, height, scheme in PROFILES:
        page.set_viewport_size(dict(width=width, height=height))
        page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
        page.evaluate("document.fonts.ready")
        # A full section is taller than the viewport. Anchor its top before capturing
        # so a fixed skip link above the viewport isn't projected over a middle row.
        area.evaluate("node => node.scrollIntoView({block:'start', behavior:'instant'})")
        assert page.locator(".skip-link").evaluate("a => a.getBoundingClientRect().bottom <= 0")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, profile)
        overflow = area.evaluate("""node => [node, ...node.querySelectorAll(
            'fieldset, .term-dates, .term-move, .term-option, .term-grid, .term-grid a, button, input[type=datetime-local], [data-term-time], [data-term-original]'
            )].filter(x => x.clientWidth && x.scrollWidth > x.clientWidth + 1).map(x => x.tagName)""")
        assert not overflow, (label, profile, overflow)
        area.screenshot(path=folder / f"{label}-{profile}.png", animations="disabled")


def submit(page, button, expected):
    with page.expect_response(lambda r: r.request.method == "POST" and
                              urlsplit(r.url).path.endswith("/assignments/semester")) as response:
        button.click()
    assert response.value.status == expected


def stamp(value):
    return value.strftime("%Y-%m-%dT%H:%M")


def compare(panel, dates, *, js=True, preview=False):
    expected = [stamp(value) for pair in dates for value in pair]
    actual = panel.locator("input[type=datetime-local]").evaluate_all("xs => xs.map(x => x.value)")
    assert actual == expected
    if js:
        labels = [f"{v:%Y-%m-%d} ({'월화수목금토일'[v.weekday()]}) {v:%H:%M} KST" for pair in dates for v in pair]
        expect(panel.locator("input + span[data-term-time]:visible")).to_have_text(labels)
    elif preview:
        labels = [f"입력한 일정 · {start:%Y-%m-%d %H:%M} ~ {due:%Y-%m-%d %H:%M} KST" for start, due in dates]
        expect(panel.locator("p[data-term-original]:visible")).to_have_text(labels)


def exercise(page, session, folder, js):
    web, _, course, _, _, admin, _ = session
    base = web.public_base_url + f"/courses/{course}/instructor"
    panel = picker.open_picker(page, base)
    if js:
        panel.locator("[data-term-all]").click()
        picker.selection(panel, picker.ALL)
    else:
        expect(panel.locator("[data-term-all]")).to_be_hidden()
        for key in picker.ALL:
            panel.locator(f'input[value="{key}"]').check()
    # Browser timezone deliberately crosses US daylight saving time during these classes.
    first = datetime(datetime.now(KST).year + 1, 3, 2, 8, 15, tzinfo=KST)
    dates = [(first + timedelta(weeks=i), first + timedelta(weeks=i, days=2, hours=5, minutes=35))
             for i in range(10)]
    for name, value in zip(("term_start", "term_due"), dates[0], strict=True):
        panel.locator(f"input[name={name}]").fill(stamp(value))
    submit_button = panel.locator("button[type=submit]")
    if js:
        expect(submit_button).to_have_text("주간 일정 미리보기")
    compare(panel, dates[:1], js=js)
    capture(page, panel, "selection", folder)
    submit(page, submit_button, 200)
    review = page.locator("[data-term-schedule]")
    expect(review.locator("[data-term-row]")).to_have_count(10)
    compare(review, dates, js=js, preview=True)
    assert not admin.list_drafts(course)
    submit(page, review.locator("button[name=term_return]"), 200)
    expect(panel).to_be_visible()
    expect(panel.locator("input[type=checkbox]:checked")).to_have_count(10)
    compare(panel, dates[:1], js=js)
    assert not admin.list_drafts(course)
    submit(page, submit_button, 200)
    expect(review.locator("[data-term-row]")).to_have_count(10)
    compare(review, dates, js=js, preview=True)
    advance = review.locator('[data-term-row="05"] [data-weeks="-1"]')
    delay = review.locator('[data-term-row="05"] [data-weeks="1"]')
    if js:
        shifted = dates[:4] + [tuple(v + timedelta(weeks=1) for v in pair) for pair in dates[4:]]
        delay.click()
        compare(review, shifted)
        expect(review.locator("[data-term-notice]")).to_contain_text("05회부터 6개")
        advance.click()
        compare(review, dates)
        advance.click()
        expect(review.locator("[data-term-notice]")).to_contain_text("시작 순서")
        compare(review, dates)
        last = review.locator("input[name=due_10]")
        last.fill("")
        expect(review.locator("#term-due_10-time")).to_have_text("")
        delay.click()
        expect(review.locator("[data-term-notice]")).to_contain_text("일정은 바뀌지 않았습니다")
        expect(last).to_have_value("")
        last.fill(stamp(dates[-1][1]))
        compare(review, dates)
        delay.click()
        dates = shifted
    else:
        expect(advance).to_be_hidden()
        expect(delay).to_be_hidden()
    # Keep a valid custom correction while the server rejects a separate invalid deadline.
    dates[2] = (dates[2][0], dates[2][1] + timedelta(minutes=25))
    review.locator("input[name=due_03]").fill(stamp(dates[2][1]))
    compare(review, dates, js=js)
    capture(page, review, "review", folder)
    erroneous = dates.copy()
    erroneous[7] = (dates[7][0], dates[7][0])
    review.locator("input[name=due_08]").fill(stamp(erroneous[7][1]))
    submit(page, review.locator("[data-term-confirm]"), 400)
    expect(page.locator("[role=alert]").first).to_contain_text("08회")
    compare(review, erroneous, js=js, preview=True)
    assert not admin.list_drafts(course)
    review.locator("input[name=due_08]").fill(stamp(dates[7][1]))
    compare(review, dates, js=js)
    submit(page, review.locator("[data-term-confirm]"), 303)
    links = picker.receipt(page, picker.ALL)
    assert len(set(links)) == len(admin.list_drafts(course)) == 10
    receipt = page.locator(picker.RESULT)
    capture(page, receipt, "saved", folder)
    for i, (link, (start, due)) in enumerate(zip(links, dates, strict=True)):
        assert link.startswith(base + "/drafts/")
        draft = admin.get_draft(course, urlsplit(link).path.rsplit("/", 1)[1])
        assert draft["title"] == picker.python_semester.public_lab(picker.ALL[i])["title"]
        assert draft["opens_at"] == utc_iso(start) and draft["due_at"] == utc_iso(due)
        assert draft["visibility"] == "draft" and draft["latest_check"] is None
        assert not draft["can_publish"] and not draft["published_assignment_id"]
        for value in (start, due):
            expect(receipt.locator("a small").nth(i)).to_contain_text(stamp(value).replace("T", " "))
    assert page.reload().ok and picker.receipt(page, picker.ALL) == links
    page.get_by_role('link', name='학기 일정 전체 보기').click()
    overview = page.locator('[data-term-overview]')
    expect(overview.locator('[data-term-lesson]')).to_have_count(10)
    expect(overview.locator('.term-state')).to_have_text(['초안 · 검증 전 →'] * 10)
    capture(page, overview, "overview", folder)
    page.get_by_role('link', name='과제 관리로 돌아가기').click()
    page.get_by_role('link', name='Python 학기 일정', exact=True).first.click()
    expect(overview.locator('[data-term-lesson]')).to_have_count(10)
    for i, (start, due) in enumerate(dates):
        expect(overview.locator('.term-limits').nth(i)).to_contain_text(stamp(start).replace("T", " "))
        expect(overview.locator('.term-limits').nth(i)).to_contain_text(stamp(due).replace("T", " "))
    with admin.state._connection() as db:
        assert not db.execute("SELECT 1 FROM bundle_assignment_releases WHERE course_key=?", (course,)).fetchone()
    overview.get_by_role("link", name="기본 실습 일괄 검증").click()
    checks = page.locator("[data-term-checks]")
    expect(checks.locator(".term-check")).to_have_count(10)
    checks.locator("summary").first.click()
    capture(page, checks, "checks", folder)
    checks.locator("summary").first.click()
    approval = checks.locator('[name="trusted_code"]')
    if js:
        checks.locator("[data-check-all]").click()
        expect(checks.locator("input[name^=check_]:checked")).to_have_count(10)
        approval.check()
        checks.locator("input[name=check_01]").uncheck()
        expect(approval).not_to_be_checked()
        checks.locator("[data-check-all]").click()
    else:
        for checkbox in checks.locator("input[name^=check_]").all():
            checkbox.check()
    approval.check()
    submit(page, checks.locator('button[type="submit"]'), 303)
    expect(overview).to_be_visible()
    expect(overview.locator('[data-term-lesson]')).to_have_count(10)
    assert all(any(word in s for word in ("검증 대기", "검증 중", "검증 통과"))
               for s in overview.locator(".term-state").all_text_contents())
    # Check each job against its real Python runner. A successful queue request
    # on its own proves neither the syllabus nor the expected negative scores.
    page.set_viewport_size({"width": 1366, "height": 900})
    if js:
        expect(overview.locator('[data-term-progress]')).to_contain_text("자동으로 확인")
    for _ in range(180):
        if overview.locator(".term-state").filter(has_text="검증 통과").count() == 10:
            break
        if overview.locator(".term-state").filter(has_text="검증 실패").count():
            raise AssertionError("semester checks failed")
        page.wait_for_timeout(1000)
        if not js:
            overview.get_by_role("link", name="검증 상태 새로고침").click()
    if js:
        expect(overview.locator('[data-term-progress]')).to_contain_text("검증이 끝났습니다")
    expect(overview.locator('.term-state')).to_have_text(['초안 · 검증 통과 →'] * 10)
    drafts = [admin.get_draft(course, urlsplit(url).path.rsplit("/", 1)[1]) for url in links]
    assert len({d["draft_id"] for d in drafts}) == 10
    for draft in drafts:
        assert not draft["published_assignment_id"] and draft["can_publish"]
        assert [c["score"] for c in draft["latest_check"]["details"]["cases"]] == [100, draft["negative_score"]]
    with admin.state._connection() as db:
        assert not db.execute("SELECT 1 FROM bundle_assignment_releases WHERE course_key=? AND ready=1", (course,)).fetchone()
    capture(page, overview, "verified", folder)
    return dict(javascript=js, shifted_from=5 if js else None, recovered=True, private=10,
                published=0, utc_pairs=10, validated=10)


def exercise_retry(page, session, folder, js):
    """A temporary runner error must never force opening or resubmitting a passed lesson."""
    web, _, course, _, _, admin, _ = session
    base = web.public_base_url + f"/courses/{course}/instructor"
    panel = picker.open_picker(page, base)
    lessons = ("02-signal", "10-summary")
    for key in lessons:
        panel.locator(f'input[value="{key}"]').check()
    picker.submit(page, panel, 303)
    ids = [urlsplit(link).path.rsplit("/", 1)[1] for link in picker.receipt(page, lessons)]
    page.get_by_role("link", name="학기 일정 전체 보기").click()
    overview = page.locator("[data-term-overview]")
    link = overview.get_by_role("link", name="기본 실습 일괄 검증")
    link.click()
    checks = page.locator("[data-term-checks]")
    confirm = checks.locator("input[name=trusted_code]")
    for key in lessons:
        checks.locator(f'input[name=check_{key[:2]}]').check()
    confirm.check()
    original = admin._validate
    release_failure, release_check = Event(), Event()

    def simulate(job):
        if job["draft_id"] == ids[0]:
            if not release_failure.wait(30):
                raise RuntimeError("timed out waiting for redirect")
            raise OSError("synthetic worker failure")
        if not release_check.wait(30):
            raise RuntimeError("timed out waiting for first status change")
        return original(job)

    def wait_for_pending(count):
        if not js:
            for _ in range(120):
                overview.get_by_role("link", name="검증 상태 새로고침").click()
                if overview.get_attribute("data-checking") == str(count):
                    break
                page.wait_for_timeout(500)
        expect(overview).to_have_attribute("data-checking", str(count), timeout=60_000 if js else 500)

    with patch.object(admin, "_validate", simulate):
        try:
            submit(page, checks.locator('button[type="submit"]'), 303)
            expect(overview).to_have_attribute("data-checking", "2")
            expect(link).to_have_count(0)
            review_url = overview.locator("[data-term-review-link]").get_attribute("href")
            assert review_url.endswith("/assignments/semester?checks=review")
            release_failure.set()
            wait_for_pending(1)
            expect(overview.locator("[data-term-progress]")).to_contain_text("검증 실패 1개")
            expect(link).to_be_visible()
            expect(link).to_have_attribute("href", review_url)
            expect(overview.locator("[data-term-progress]")).to_contain_text("다시 검증할 회차")
            release_check.set()
            wait_for_pending(0)
            expect(overview.locator(".term-state")).to_have_text(["초안 · 검증 실패 →", "초안 · 검증 통과 →"])
            expect(overview.locator("[data-term-progress]")).not_to_contain_text("공개하세요")
        finally:
            release_failure.set()
            release_check.set()
    capture(page, overview, "retry", folder)
    before = [admin.get_draft(course, draft_id)["latest_check"] for draft_id in ids]
    link.click()
    expect(checks.locator(".term-check")).to_have_count(1)
    expect(confirm).not_to_be_checked()
    retry = checks.locator("input[name=check_02]")
    expect(retry).not_to_be_checked()
    retry.check()
    confirm.check()
    submit(page, checks.locator('button[type="submit"]'), 303)
    expect(overview).to_be_visible()
    wait_for_pending(0)
    expect(overview.locator(".term-state")).to_have_text(["초안 · 검증 통과 →"] * 2)
    expect(link).to_have_count(0)
    after = [admin.get_draft(course, draft_id) for draft_id in ids]
    assert all(item["can_publish"] and not item["published_assignment_id"] for item in after)
    assert after[0]["latest_check"]["job_id"] != before[0]["job_id"]
    assert after[1]["latest_check"]["job_id"] == before[1]["job_id"]
    return dict(javascript=js, retried=1, unchanged=1, published=0, validated=2)


def check(image, screens, *, retry_only=False):
    demo = runpy.run_path(str(picker.ROOT / "scripts/demo_python_class.py"))
    screens.parent.mkdir(parents=True, exist_ok=True)
    assert not screens.exists() and not screens.is_symlink()
    results = []
    with tempfile.TemporaryDirectory(dir=screens.parent) as tmp, sync_playwright() as pw:
        staging = Path(tmp) / "planner"
        with pw.chromium.launch(channel="chrome", headless=True) as browser:
            for js in (True, False):
                with demo["classroom"](image) as session, browser.new_context(
                        java_script_enabled=js, locale="ko-KR", timezone_id="America/New_York",
                        service_workers="block") as context:
                    origin = session[0].public_base_url
                    assert re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", origin)
                    auth = "Basic " + b64encode(("instructor:" + session[3]).encode()).decode()
                    errors = []

                    def local(route):
                        if route.request.url.startswith(origin + "/"):
                            return route.continue_(headers={**route.request.headers, "Authorization": auth})
                        errors.append("nonlocal")
                        route.abort()

                    context.route("**/*", local)
                    context.set_default_timeout(8000)
                    context.on("weberror", lambda _: errors.append("browser"))
                    page = context.new_page()
                    folder = staging / ("js" if js else "no-js")
                    folder.mkdir(parents=True, mode=0o700)
                    results.append((exercise_retry if retry_only else exercise)(page, session, folder, js))
                    assert not errors
        staging.rename(screens)
        return dict(synthetic=True, approved_for_production=False, chrome=browser.version, profiles=PROFILES,
                    results=results, unexpected_requests=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--screens", required=True, type=Path)
    parser.add_argument("--retry-only", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Do not disable assertions")
    try:
        print(json.dumps(check(args.image, args.screens, retry_only=args.retry_only)))
    except Exception as exc:
        lines = [frame.lineno for frame in traceback.extract_tb(exc.__traceback__) if frame.filename == __file__]
        # Never print browser errors, credentials, form fields or session identifiers.
        info = exc.args if type(exc) is AssertionError and exc.args and isinstance(exc.args[0], tuple) else ()
        raise SystemExit(f"Schedule check failed: {type(exc).__name__} at {lines} {info}") from None
