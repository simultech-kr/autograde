"""Teach with the R10.17+ Mac browser mode, with and without personal storage."""
import argparse
import json
from pathlib import Path
import runpy
import sys
import time

from playwright.sync_api import expect

from check_mac_library_sessions import (
    draft_id, expect_event, finish_in_browser, instructor, lesson, library_hash, require, trial,
)


def run(app, archive, screens):
    source = Path(__file__).resolve().parents[2] / "examples/python-workshop/semester/build_semester.py"
    kit = runpy.run_path(str(source))
    name = "10-summary"
    lesson_data = kit["reviewed"](name)
    data = kit["teacher_archive"](name)
    require(not archive.is_symlink() and archive.name == name + "-all.zip"
            and archive.stat().st_size == len(data) and archive.read_bytes() == data)
    title = lesson_data["README.md"].splitlines()[0][2:]
    from check_mac_instructor_sessions import CODE, IMPORT_CODE, LOCAL_CODE, PREVIOUS
    with trial(app) as (browser, resources, env, shelf, code):
        require(code in (CODE, IMPORT_CODE, LOCAL_CODE, PREVIOUS))
        with lesson(browser, resources, env, "signal", browser_only=True, library=False) as (_, console):
            prompt = kit["reviewed"]("02-signal")
            ui = console.locator
            ui('[data-next="1"]').click()
            expect(ui("#launch")).to_be_hidden()
            ui("#openWork").click()
            expect(ui("#code")).to_have_value(prompt["starter.py"])
            for role, message in [("negative", "이번 제출 60점"), ("solution", "이번 제출 100점 · 이전 최고 60점")]:
                ui("#code").fill(prompt[role + ".py"])
                ui("#submitCode").click()
                expect(ui("#score")).to_have_text(message, timeout=120000)
                if role == "negative":
                    expect(ui("#checks")).to_contain_text("현재 구간 길이를 0으로")
                if screens:
                    ui("#checks").screenshot(path=screens / (role + ".png"))
            require(finish_in_browser(console) == 200)
        require(not shelf.exists())
        with lesson(browser, resources, env, "signal", first=True, browser_only=True) as (child, console):
            with instructor(console) as (page, base):
                require(page.goto(base + "/assignments/import").ok)
                form = page.locator('form[action$="/assignments/import"]')
                form.locator('input[type="file"]').set_input_files(
                    dict(name=archive.name, mimeType="application/zip", buffer=data))
                form.locator("[name=no_deadline]").check()
                form.locator("button[type=submit]").click()
                page.wait_for_url(base + "/drafts/**")
                old_id = draft_id(page, base)
                expect_event(child, "library", count=1)
                library_hash(shelf)
            require(finish_in_browser(console) == 200)
        with lesson(browser, resources, env, "studio", browser_only=True) as (child, console):
            with instructor(console) as (page, base):
                require(page.goto(base + "/assignments?visibility=draft").ok)
                entry = page.locator("a.catalog-title")
                expect(entry).to_have_text(title)
                entry.click()
                expect(page.locator("#draft-problem [name=description]")).to_have_value(
                    lesson_data["README.md"].strip())
                require(draft_id(page, base) != old_id)
                draft = page.url
                page.locator("[name=trusted_code]").check()
                page.locator('form[action$="/checks"] button[type=submit]').click()
                publish = page.locator('form[action$="/publish"]')
                deadline = time.monotonic() + 120
                while not publish.is_visible() and time.monotonic() < deadline:
                    page.wait_for_timeout(1200)
                    require(page.goto(draft).ok)
                publish.locator("[name=confirm]").check()
                publish.locator("button[type=submit]").click()
                expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
                expect_event(child, "library", count=1)
            ui = console.locator
            ui("#reloadLessons").click()
            expect(ui("#lesson option")).to_have_count(2)
            ui("#lesson").select_option(index=1)
            expect(ui("#title")).to_have_text(title)
            ui('[data-next="1"]').click()
            expect(ui("#launch")).to_be_hidden()
            ui("#openWork").click()
            expect(ui("#code")).to_have_value(lesson_data["starter.py"])
            ui("#code").fill(lesson_data["negative.py"])
            ui("#submitCode").click()
            expect(ui("#score")).to_have_text("이번 제출 80점", timeout=120000)
            expect(ui("#checks")).to_contain_text("0/20점")
            ui("#code").fill(lesson_data["solution.py"])
            ui("#submitCode").click()
            expect(ui("#score")).to_have_text("이번 제출 100점 · 이전 최고 80점", timeout=120000)
            require(finish_in_browser(console) == 200)
        require(not any((Path(env["HOME"]) / "Library/Caches").rglob("*.app")))
    require(not shelf.parent.exists())
    return dict(lesson=name, synthetic=True, cdhash=code, approved_for_production=False, imported=True, restored=True,
                library_off={"02-signal": [60, 100], "no_library_saved": True}, ide_installed=False,
                first=80, revised=100, previous_best=80, temporary_home_removed=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("app", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--screens", type=Path)
    args = parser.parse_args()
    if args.screens:
        args.screens.mkdir(mode=0o700, exist_ok=False)
    try:
        print(json.dumps(run(args.app, args.archive, args.screens), sort_keys=True))
    except Exception as exc:
        # No capability URLs or ephemeral credentials in console logs.
        import traceback
        for item in traceback.extract_tb(exc.__traceback__):
            if Path(item.filename).parent == Path(__file__).parent:
                print(item.name, item.lineno)
        sys.exit(type(exc).__name__)
