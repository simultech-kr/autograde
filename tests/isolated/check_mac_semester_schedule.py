"""Verify weekly scheduling across two isolated packaged Mac classroom processes."""
import argparse
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import traceback
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
from autograde.domain import utc_iso
from check_mac_library_sessions import (
    draft_id, expect_event, finish_in_browser, instructor, lesson, library_hash, require, trial,
)
from check_mac_semester_batch import TITLES, plan_from_console, screen
from check_semester_schedule import KST, compare, stamp, submit
import check_semester_picker as picker


LESSONS = ("02-signal", "05-labels", "10-summary")


def check_shelf(shelf, dates):
    """Verify the saved inputs, without extracting or running anything in the library."""
    library_hash(shelf)
    with ZipFile(shelf) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        require(set(manifest) == {"format", "items"})
        require(manifest["format"] == "autograde.python.authoring.v3")
        require(len(manifest["items"]) == len(LESSONS))
        require({item["lesson"] for item in manifest["items"]} == set(LESSONS))
        expected = {"manifest.json"} | {f"{i}/{name}" for i in range(len(LESSONS))
            for name in ("problem.json", "starter.zip", "negative.zip", "solution.zip")}
        require(len(archive.namelist()) == len(expected) and set(archive.namelist()) == expected)
        for index, item in enumerate(manifest["items"]):
            require(set(item) == {"lesson", "document", "uploads"})
            name = item["lesson"]
            start, due = dates[LESSONS.index(name)]
            raw = archive.read(f"{index}/problem.json")
            require(sha256(raw).hexdigest() == item["document"])
            document = json.loads(raw)
            require(document["title"] == TITLES[name] and document["language"] == "python")
            require(document["opens_at"] == utc_iso(start) and document["due_at"] == utc_iso(due))
            require(not any(value in raw for value in (b"990001", b"990002", b"990003")))


def create(console, page, base, child, shelf, screens):
    panel = plan_from_console(console, page, base, restored=False, screens=screens)
    for key in reversed(LESSONS):
        panel.locator(f'input[value="{key}"]').check()
    picker.selection(panel, LESSONS)
    first = datetime(datetime.now(KST).year + 1, 3, 2, 8, 15, tzinfo=KST)
    dates = [(first + timedelta(weeks=i), first + timedelta(weeks=i, days=2, hours=5, minutes=35))
             for i in range(len(LESSONS))]
    for name, when in zip(("term_start", "term_due"), dates[0], strict=True):
        panel.locator(f"input[name={name}]").fill(stamp(when))
    compare(panel, dates[:1])
    submit(page, panel.locator("button[type=submit]"), 200)
    review = page.locator("[data-term-schedule]")
    expect(review.locator("[data-term-row]")).to_have_count(len(LESSONS))
    compare(review, dates)
    review.locator('[data-term-row="05"] [data-weeks="1"]').click()
    dates[1:] = [tuple(v + timedelta(weeks=1) for v in pair) for pair in dates[1:]]
    compare(review, dates)
    dates[1] = (dates[1][0], dates[1][1] + timedelta(minutes=25))
    review.locator("input[name=due_05]").fill(stamp(dates[1][1]))
    compare(review, dates)
    require(not shelf.exists())
    review.evaluate("el => el.scrollIntoView({block:'start',behavior:'instant'})")
    screen(screens, "schedule", review)
    submit(page, review.locator("[data-term-confirm]"), 303)
    links = picker.receipt(page, LESSONS)
    expect_event(child, "library", count=len(LESSONS))
    check_shelf(shelf, dates)
    page.get_by_role("link", name="학기 일정 전체 보기", exact=True).click()
    return dates, {urlsplit(link).path.rsplit("/", 1)[1] for link in links}


def overview(page, base, dates, screens, label):
    area = page.locator("[data-term-overview]")
    expect(area.locator("h3")).to_have_text(f"실습 {len(LESSONS)}개 · 비공개 초안 {len(LESSONS)}개")
    expect(area.locator("[data-term-lesson]")).to_have_count(len(LESSONS))
    expect(area.locator("li strong")).to_have_text([TITLES[name] for name in LESSONS])
    ids = set()
    for key, pair in zip(LESSONS, dates, strict=True):
        row = area.locator(f'li[data-term-lesson="{key[:2]}"]')
        expect(row.locator(".term-state")).to_contain_text("초안 · 검증 전")
        for when in pair:
            expect(row.locator(".term-limits")).to_contain_text(stamp(when).replace("T", " "))
        url = row.locator("a").evaluate("a => a.href")
        require(url.startswith(base + "/drafts/"))
        ids.add(urlsplit(url).path.rsplit("/", 1)[1])
    require(len(ids) == len(LESSONS))
    for width in (390, 1366):
        page.set_viewport_size(dict(width=width, height=844))
        require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        area.evaluate("el => el.scrollIntoView({block:'start',behavior:'instant'})")
        screen(screens, f"{label}-{width}", area)
    area.locator('li[data-term-lesson="05"] a').click()
    require(draft_id(page, base) in ids)
    problem = page.locator("#draft-problem")
    expect(problem.locator("input[name=opens_at]")).to_have_value(stamp(dates[1][0]))
    expect(problem.locator("input[name=due_at]")).to_have_value(stamp(dates[1][1]))
    expect(problem.locator("input[name=no_deadline]")).not_to_be_checked()
    expect(page.locator('form[action$="/publish"]')).to_have_count(0)
    return ids


def check_console(console):
    console.locator("#reloadLessons").click()
    expect(console.locator("#libraryStatus")).to_have_text(f"내 과제 이어 쓰기 · {len(LESSONS)}개 보관 중")
    # The single default demonstration is separate from the private drafts.
    expect(console.locator("#lesson option")).to_have_count(1)
    expect(console.locator("#lesson option")).to_contain_text("기본 예제")
    require(finish_in_browser(console) == 200)


def run(app, screens):
    from check_mac_instructor_sessions import SCHEDULE_RELEASES

    with trial(app) as (browser, resources, env, shelf, code):
        require(code in SCHEDULE_RELEASES and not shelf.exists())
        with lesson(browser, resources, env, "signal", first=True, browser_only=True) as (child, console):
            with instructor(console) as (page, base):
                dates, original = create(console, page, base, child, shelf, screens)
                require(overview(page, base, dates, screens, "created") == original)
            check_console(console)
        check_shelf(shelf, dates)
        with lesson(browser, resources, env, "studio", browser_only=True, restored_count=len(LESSONS)) as (_, console):
            with instructor(console) as (page, base):
                url = console.locator("#privateDrafts").get_attribute("href")
                require(url == base + "/assignments?visibility=draft" and page.goto(url).ok)
                expect(page.locator("a.catalog-title")).to_have_count(len(LESSONS))
                page.get_by_role("link", name="Python 학기 일정", exact=True).click()
                restored = overview(page, base, dates, screens, "restored")
                require(restored.isdisjoint(original))
            check_console(console)
        check_shelf(shelf, dates)
        require(not any((Path(env["HOME"]) / "Library/Caches").rglob("*.app")))
        chrome = browser.version
    require(not shelf.parent.exists())
    return dict(schema="autograde.class.schedule.v1", release=SCHEDULE_RELEASES[code], synthetic=True,
                approved_for_production=False, cdhash=code, chrome=chrome,
                lessons=LESSONS, private_created=len(LESSONS), private_restored=len(LESSONS),
                moved_from="05", adjusted_due_minutes=25, utc_pairs=len(dates),
                overview_widths=[390, 1366], sample_separate=True, new_draft_ids=True,
                ide_installed=False, temporary_home_removed=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("app", type=Path)
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not __debug__ or (args.report and os.path.lexists(args.report)):
        parser.error("Enable assertions and choose a new report file")
    os.umask(0o077)
    if args.screens:
        args.screens.mkdir(mode=0o700, exist_ok=False)
    try:
        result = run(args.app, args.screens)
        if args.report:
            with args.report.open("x") as stream:
                json.dump(result, stream, sort_keys=True, indent=2)
                stream.write("\n")
        print(json.dumps(result, sort_keys=True))
    except Exception as error:
        # Never log rendered forms, temporary addresses or credential-bearing errors.
        for frame in traceback.extract_tb(error.__traceback__):
            if Path(frame.filename).parent == Path(__file__).parent:
                print(Path(frame.filename).name, frame.name, frame.lineno, file=sys.stderr)
        sys.exit(type(error).__name__)
