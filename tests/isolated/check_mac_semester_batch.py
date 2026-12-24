"""Check the packaged Mac class, ten private Python drafts and a graded resubmission.

python3.12 -IB tests/isolated/check_mac_semester_batch.py \
    "Autograde Class.app" [--screens NEW_DIRECTORY] [--report NEW_FILE]

Uses the verified app's classroom process, Chrome and the local Docker engine.
The two classrooms share only a temporary personal library. Neither the user's
Mac library nor a real school server is opened.
"""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import sys
import time
import traceback
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "src")]

from autograde import python_semester
from check_mac_instructor_sessions import BATCH_RELEASES, CODE, IMPORT_CODE, LOCAL_RELEASES, SCHEDULE_RELEASES
from check_mac_library_sessions import (
    draft_id, expect_event, finish_in_browser, instructor, lesson, library_hash, require, trial,
)
import check_semester_picker as picker


ALL = tuple(python_semester.STEPS)
TARGET = "10-summary"
TITLES = {key: python_semester.public_lab(key)["title"] for key in ALL}


def screen(screens, label, area):
    """Only capture the local synthetic exercise UI, never a login or whole page."""
    if screens:
        area.screenshot(path=screens / (label + ".png"), animations="disabled")


def private_catalog(page, base):
    entries = page.locator("a.catalog-title")
    expect(entries).to_have_count(len(ALL))
    expect(page.locator(".catalog-result-count")).to_contain_text(f"{len(ALL)}개")
    require(sorted(entries.all_text_contents()) == sorted(TITLES.values()))
    urls = entries.evaluate_all("links => links.map(link => link.href)")
    require(all(url.startswith(base + "/drafts/") for url in urls))
    ids = {urlsplit(url).path.rsplit("/", 1)[1] for url in urls}
    require(len(ids) == len(ALL))
    return ids


def verify_library(shelf, *, check_blank_dates=False):
    library_hash(shelf)
    with ZipFile(shelf) as data:
        manifest = json.loads(data.read("manifest.json"))
        require(len(manifest["items"]) == len(ALL))
        require(set(data.namelist()) == {"manifest.json"} | {
            f"{i}/{file}" for i in range(len(ALL))
            for file in ("problem.json", "starter.zip", "solution.zip", "negative.zip")
        })
        problems = [json.loads(data.read(f"{i}/problem.json")) for i in range(len(ALL))]
        require(sorted(p["title"] for p in problems) == sorted(TITLES.values()))
        require(all(len(p["tests"]) == 5 and p["language"] == "python" for p in problems))
        if check_blank_dates:
            require(manifest["format"] == "autograde.python.authoring.v2")
            require({item["lesson"] for item in manifest["items"]} == set(ALL))
            for item, problem in zip(manifest["items"], problems, strict=True):
                require(TITLES[item["lesson"]] == problem["title"]
                        and problem["opens_at"] is None and problem["due_at"] is None)


def plan_from_console(console, page, base, *, restored, screens):
    link = console.locator('#panel0 [data-link="plan"]')
    expect(link).to_be_visible()
    expect(link).to_have_attribute("target", "_blank")
    expect(console.locator("#lesson option")).to_contain_text("기본 예제")
    url = link.get_attribute("href")
    # The console and teacher portal use separate origins. Follow the real
    # href only in the authenticated and origin-allowlisted teacher context.
    require(url == base + "/assignments/new#semester-lessons")
    panel = page.locator(picker.PICKER)
    for width in ((1366,) if restored else (390, 1366)):
        viewport = {"width": width, "height": 844}
        console.set_viewport_size(viewport)
        page.set_viewport_size(viewport)
        link.scroll_into_view_if_needed()
        expect(link).to_be_in_viewport()
        require(console.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        if not restored:
            screen(screens, f"link-{width}", console.locator('#panel0 .unit:has([data-link="plan"])'))
        if page.url == url:
            require(page.goto("about:blank") is None)
        require(page.goto(url).ok)
        expect(panel).to_have_js_property("open", True)
        expect(panel.locator("summary")).to_be_in_viewport()
        expect(panel).to_contain_text("기본 예제의 학생과 점수는 복사하지 않습니다.")
        expect(panel.locator("input[type=checkbox]")).to_have_count(len(ALL))
        expect(panel.locator("input[type=checkbox]:disabled")).to_have_count(len(ALL) if restored else 0)
        require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        if width == 390:
            screen(screens, "mobile", panel)
    return panel


def create_all(console, page, base, child, screens, *, check_blank_dates=False):
    # The Mac's automatically published example is separate from the ten
    # editable private drafts, even when its starter matches 02-signal.
    panel = plan_from_console(console, page, base, restored=False, screens=screens)
    panel.locator("[data-term-all]").click()
    picker.selection(panel, ALL)
    if check_blank_dates:
        for name in ("term_start", "term_due"):
            expect(panel.locator(f'[name="{name}"]')).to_have_value("")
    screen(screens, "selection", panel)
    picker.submit(page, panel, 303)
    links = picker.receipt(page, ALL)
    if check_blank_dates:
        expect(page.locator(picker.RESULT + " a small")).to_have_count(0)
    screen(screens, "created", page.locator(picker.RESULT))
    expect_event(child, "library", count=len(ALL))
    page.get_by_role("link", name="비공개 초안 목록", exact=True).click()
    ids = private_catalog(page, base)
    require(ids == {urlsplit(link).path.rsplit("/", 1)[1] for link in links})
    return ids


def validate_restored(page, base, screens):
    """All ten checks must finish privately even after restoring into a new course."""
    page.get_by_role("link", name="Python 학기 일정", exact=True).first.click()
    overview = page.locator('[data-term-overview]')
    expect(overview.locator(".term-state")).to_have_text(["초안 · 검증 전 →"] * len(ALL))
    overview.get_by_role("link", name="기본 실습 일괄 검증").click()
    review = page.locator('[data-term-checks]')
    expect(review.locator(".term-check")).to_have_count(len(ALL))
    for lesson, row in zip(ALL, review.locator(".term-check").all(), strict=True):
        original = python_semester.lesson(lesson)
        require(row.locator("pre").all_text_contents() == [
            original[f"{role}.py"] for role in ("starter", "solution", "negative")])
    review.locator("[data-check-all]").click()
    expect(review.locator("input[name^=check_]:checked")).to_have_count(len(ALL))
    review.locator("input[name=trusted_code]").check()
    review.locator("button[type=submit]").click()
    expect(overview.locator("[data-term-progress]")).to_contain_text("자동으로 확인")
    expect(overview.locator("[data-term-progress]")).to_contain_text("검증이 끝났습니다", timeout=230_000)
    expect(overview.locator(".term-state")).to_have_text(["초안 · 검증 통과 →"] * len(ALL))
    screen(screens, "validated", overview)
    require(page.goto(base + "/assignments?visibility=draft").ok)


def publish_restored(page, base, child, material, restored_ids, *, checked=False):
    entry = page.locator("a.catalog-title").filter(has_text=TITLES[TARGET])
    entry.click()
    require(draft_id(page, base) in restored_ids)
    expect(page.locator("#draft-problem [name=description]")).to_have_value(material["README.md"].strip())
    draft = page.url
    publish = page.locator('form[action$="/publish"]')
    if checked:
        expect(publish).to_be_visible()
    else:
        expect(publish).to_be_hidden()
        page.locator("[name=trusted_code]").check()
        page.locator('form[action$="/checks"] button[type=submit]').click()
    deadline = time.monotonic() + 150
    while not publish.is_visible() and time.monotonic() < deadline:
        page.wait_for_timeout(1200)
        require(page.goto(draft).ok)
    publish.locator("[name=confirm]").check()
    publish.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    expect_event(child, "library", count=len(ALL))


def verify_import(console, source, *, wrong):
    ui = console.locator
    with console.expect_file_chooser() as chooser:
        ui("#importCode").click()
    chooser.value.set_files({"name": "main.py", "mimeType": "text/x-python", "buffer": source.encode()})
    expect(ui("#importPreview")).to_be_visible()
    expect(ui("#importTarget")).to_contain_text(TITLES[TARGET])
    require(ui("#importSource").text_content() == source)
    if wrong:
        expect(ui("#importWarning")).to_contain_text("다른 과제의 답안인지 확인하세요.")
        expect(ui("#importWarning")).to_contain_text("summary")
        expect(ui("#importWarning")).to_contain_text("missing_numbers")
        ui("#cancelImport").click()
    else:
        expect(ui("#importWarning")).not_to_contain_text("다른 과제의 답안")
        ui("#applyImport").click()
        expect(ui("#code")).to_have_value(source)
    expect(ui("#importPreview")).to_be_hidden()


def exercise(console, material, screens, *, verify_files=False):
    console.bring_to_front()
    ui = console.locator
    ui("#reloadLessons").click()
    expect(ui("#lesson option")).to_have_count(2)
    selected = ui("#lesson option").filter(has_text=TITLES[TARGET])
    expect(selected).to_have_count(1)
    ui("#lesson").select_option(value=selected.get_attribute("value"))
    expect(ui("#title")).to_have_text(TITLES[TARGET])
    expect(ui("#submitted")).to_have_text("0")
    ui('[data-next="1"]').click()
    expect(ui("#launch")).to_be_hidden()
    ui("#openWork").click()
    expect(ui("#code")).to_have_value(material["starter.py"])
    if verify_files:
        verify_import(console, python_semester.lesson("06-attendance")["solution.py"], wrong=True)
        expect(ui("#code")).to_have_value(material["starter.py"])
        expect(ui("#submitted")).to_have_text("0")
    for role, message, points in (
        ("negative", "이번 제출 80점", "0/20점"),
        ("solution", "이번 제출 100점 · 이전 최고 80점", "20/20점"),
    ):
        if verify_files:
            verify_import(console, material[role + ".py"], wrong=False)
        else:
            ui("#code").fill(material[role + ".py"])
        ui("#submitCode").click()
        expect(ui("#score")).to_have_text(message, timeout=120000)
        expect(ui("#checks")).to_contain_text(points)
        screen(screens, role, ui("#checks"))
    ui('[data-step="2"]').click()
    expect(ui("#submitted")).to_have_text("1")
    expect(ui("#roster tr").last.locator("td")).to_have_text(
        ["990003", "만점", "100점", "80점"])
    expect(ui('[data-link="semester"]')).to_be_visible()
    return ui('[data-link="semester"]').get_attribute("href")


def download(page, text):
    with page.expect_download() as event:
        page.get_by_role("link", name=text, exact=True).click()
    file = event.value
    try:
        return file.path().read_bytes()
    finally:
        file.delete()


def verify_results(page, base, link, material):
    page.bring_to_front()
    require(link == base + "/semester-results" and page.goto(link).ok)
    raw = download(page, "전체 학생 점수 CSV")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    require(len(rows) == 3 and {r["학번"] for r in rows} == {"990001", "990002", "990003"})
    with ZipFile(io.BytesIO(download(page, "전체 학생 제출물 ZIP"))) as archive:
        require(archive.read("grades.csv") == raw)
        report = json.loads(archive.read("manifest.json"))
        require(report["policy"] == "latest" and len(report["students"]) == 3)
        # The other nine exercises remained private throughout.
        require(len(report["assignments"]) == 2)
        student, = [s for s in report["students"] if s["student_key"] == "990003"]
        cell, = [c for c in student["cells"] if c["title"] == TITLES[TARGET]]
        require(cell["score"] == 100 and cell["version"] == 2)
        require(archive.read(cell["directory"] + "/main.py") == material["solution.py"].encode())
        row, = [r for r in rows if r["학번"] == "990003"]
        label = f"{cell['title']} [{cell['assignment_key']}] "
        require(float(row[label + "점수"]) == 100 and row[label + "제출 ID"] == cell["submission_id"])


def run(app, screens):
    material = python_semester.lesson(TARGET)
    require(len(ALL) == 10 and material["tests.json"]["negative_score"] == 80)
    with trial(app) as (browser, resources, env, shelf, code):
        require(code in (CODE, IMPORT_CODE, *LOCAL_RELEASES) and not shelf.exists())
        with lesson(browser, resources, env, "signal", first=True, browser_only=True) as (child, console):
            with instructor(console) as (page, base):
                originals = create_all(console, page, base, child, screens, check_blank_dates=code in SCHEDULE_RELEASES)
            verify_library(shelf, check_blank_dates=code in SCHEDULE_RELEASES)
            console.locator("#reloadLessons").click()
            expect(console.locator("#libraryStatus")).to_have_text("내 과제 이어 쓰기 · 10개 보관 중")
            expect(console.locator("#lesson option")).to_have_count(1)
            require(finish_in_browser(console) == 200)
        verify_library(shelf, check_blank_dates=code in SCHEDULE_RELEASES)
        with lesson(browser, resources, env, "studio", browser_only=True,
                    restored_count=len(ALL)) as (child, console):
            with instructor(console) as (page, base):
                panel = plan_from_console(console, page, base, restored=True, screens=screens)
                expect(panel.locator("button[type=submit]")).to_have_count(0)
                link = console.locator("#privateDrafts").get_attribute("href")
                require(link == base + "/assignments?visibility=draft" and page.goto(link).ok)
                restored = private_catalog(page, base)
                require(restored.isdisjoint(originals))
                if code in BATCH_RELEASES:
                    validate_restored(page, base, screens)
                publish_restored(page, base, child, material, restored, checked=code in BATCH_RELEASES)
                link = exercise(console, material, screens, verify_files=code != CODE)
                verify_results(page, base, link, material)
            require(finish_in_browser(console) == 200)
        verify_library(shelf, check_blank_dates=code in SCHEDULE_RELEASES)
        require(not any((Path(env["HOME"]) / "Library/Caches").rglob("*.app")))
        chrome = browser.version
    require(not shelf.parent.exists())
    return dict(schema="autograde.class.semester.v1", synthetic=True, approved_for_production=False,
                cdhash=code, chrome=chrome, plan_widths=[390, 1366], private_created=10,
                private_restored=10, sample_separate=True,
                **({"private_validated_together": 10} if code in BATCH_RELEASES else {}),
                duplicate_selection_blocked=True, new_draft_ids=True, exercise=TARGET,
                first=80, revised=100, previous_best=80, class_csv_matches_zip=True,
                roster=3, selected_source_version=2, ide_installed=False, temporary_home_removed=True,
                **({"wrong_file_cancelled": True, "matching_imports": 2} if code != CODE else {}),
                **({"release": LOCAL_RELEASES[code]} if code in LOCAL_RELEASES else {}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("app", type=Path)
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Do not disable assertions")
    if args.report and os.path.lexists(args.report):
        parser.error("Choose a new report file")
    os.umask(0o077)
    if args.screens:
        args.screens.mkdir(mode=0o700, exist_ok=False)
    try:
        result = run(args.app, args.screens)
        if args.report:
            with args.report.open("x") as stream:
                json.dump(result, stream, indent=2, sort_keys=True)
                stream.write("\n")
        print(json.dumps(result, sort_keys=True))
    except Exception as error:
        # Browser errors can contain one-use classroom URLs or passwords.
        for frame in traceback.extract_tb(error.__traceback__):
            if Path(frame.filename).parent == Path(__file__).parent:
                print(Path(frame.filename).name, frame.name, frame.lineno, file=sys.stderr)
        sys.exit(type(error).__name__)
