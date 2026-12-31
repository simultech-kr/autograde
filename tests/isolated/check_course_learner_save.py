"""Run Chrome offline on the current course ZIP, studio download and combined café lab.

Run with Python 3.12, Playwright and pytest, --lab pointing to the verified
Autograde-Python-Lab.zip and --evidence to a fresh private directory.
Only reviewed, synthetic lessons run. Screenshots include the synthetic solution.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "src"), str(ROOT / "scripts")]
try:
    import build_python_first_class as cafe
    import check_studio_case_isolation as fixture
    from autograde import python_faculty_studio as studio, python_lab_browser as lab
    from autograde.python_lab_export import practice_lesson
    from check_python_first_lab import check_cases, offline
    from check_python_learner_save_4919 import layout, warn
    from test_faculty_studio import _save
finally:
    del sys.path[:3]


def export_studio(browser, folder, runtime):
    (folder / "python-lab").mkdir()
    (folder / "python-lab" / lab.PAGE).write_bytes(runtime)
    path = folder / "studio.html"
    raw = studio.render(SimpleNamespace(paths=SimpleNamespace(root=folder)))
    assert sha256(raw).hexdigest() == studio.STUDIO_SHA256
    path.write_bytes(raw)
    with offline(browser, path) as context:
        page = context.new_page()
        page.goto(path.as_uri())
        fixture.author(page, fixture.CASES)
        fixture.verify_grading(page, cancel=False)
        return _save(page, "#student-export", "student")


def save(page, code, shortcut):
    source = page.locator("#source")
    expect(source).to_have_value(code)
    source.press(shortcut)
    expect(page.locator("#body")).to_contain_text("공용 PC")
    expect(page.locator("#body")).to_contain_text("제출되지는 않습니다")
    with page.expect_download() as transfer:
        page.locator("#modal .solid").click()
    assert transfer.value.suggested_filename == "main.py"
    assert transfer.value.path().read_bytes() == code.encode()
    expect(page.locator("#ackDownload")).to_be_visible()
    assert warn(page)
    return transfer.value


def reset(page):
    page.locator("#clear").click()
    page.locator("#modal .solid").click()
    assert not warn(page)
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    expect(page.locator("#ackDownload")).to_be_hidden()
    expect(page.locator("#history")).to_be_disabled()


def check_single(browser, folder, kind, payload, public, evidence):
    with ZipFile(BytesIO(payload)) as archive:
        assert archive.namelist() == [lab.PAGE] and not archive.comment
        raw = archive.read(lab.PAGE)
    # Check the student ZIP, not just the rendered text. Private tests and
    # reference answers in the source would still be readable offline.
    assert raw.count(lab._PREFIX) == raw.count(lab._SUFFIX) == 1
    assert json.loads(raw.split(lab._PREFIX)[1].split(lab._SUFFIX)[0]) == [public]
    for secret in (fixture.SOLUTION, fixture.NEGATIVE, fixture.CASES[-1]["title"],
                   fixture.CASES[-1]["output"].strip()):
        assert secret.encode() not in raw and json.dumps(secret, ensure_ascii=False).encode() not in raw
    path = folder / (kind + ".html")
    path.write_bytes(raw)
    with offline(browser, path) as context:
        page = context.new_page()
        page.goto(path.as_uri())
        find = page.locator
        source = find("#source")
        expect(source).to_have_value(fixture.STARTER)
        assert not warn(page)
        source.fill(fixture.SOLUTION)
        find("#run").click()
        expect(find("#count")).to_have_text("2 / 2 통과", timeout=40_000)
        expect(find("#feedback")).to_contain_text("아직 제출되지 않았습니다")
        check_cases(find, public["cases"], ran=True)
        copy = folder / ("copy-" + kind + ".py")
        save(page, fixture.SOLUTION, "Control+s").save_as(copy)
        layout(page, evidence, kind)
        find("#ackDownload").click()
        assert not warn(page)
        source.fill("# 수정\n" + fixture.SOLUTION)
        assert warn(page)
        expect(find("#ackDownload")).to_be_hidden()
        source.press("Meta+s")
        page.keyboard.press("Escape")
        expect(source).to_have_value("# 수정\n" + fixture.SOLUTION)
        assert warn(page)
        reset(page)
        expect(source).to_have_value(fixture.STARTER)
        find("#replace").click()
        find("#codeFile").set_input_files(copy)
        expect(find("#importPreview")).to_have_text(fixture.SOLUTION)
        find("#applyImport").click()
        expect(source).to_have_value(fixture.SOLUTION)
        expect(find("#saveNote")).to_contain_text("불러왔습니다")
        assert not warn(page)
        source.press("End")
        source.press("Enter")
        assert warn(page)
        reset(page)
        page.reload()
        expect(source).to_have_value(fixture.STARTER)


def check_combined(browser, folder, runtime, evidence):
    lessons = [cafe.material(key)[2] for key in cafe.TOPICS]
    single = lab._render_zip(runtime, lessons[0], course=True)
    path = folder / "combined.html"
    path.write_bytes(cafe.classroom(single, lessons))
    with offline(browser, path) as context:
        page = context.new_page()
        page.goto(path.as_uri())
        find = page.locator
        tabs, source, ack = find("#lessons button"), find("#source"), find("#ackDownload")
        expect(tabs).to_have_count(3)
        assert not warn(page)
        drafts = [f"# 모의 연습 {n}\n" + item["starter"] for n, item in enumerate(lessons)]
        for n, code in enumerate(drafts):
            tabs.nth(n).click()
            expect(source).to_have_value(lessons[n]["starter"])
            source.fill(code)
        tabs.first.click()
        copy = folder / "first.py"
        save(page, drafts[0], "Meta+s").save_as(copy)
        layout(page, evidence, "combined")
        # Pending confirmation belongs only to the saved lesson, even after
        # cancellation of the exit prompt or selecting a different file.
        tabs.nth(1).click()
        expect(source).to_have_value(drafts[1])
        expect(ack).to_be_hidden()
        find("#replace").click()
        find("#codeFile").set_input_files(copy)
        expect(find("#importMessage")).to_contain_text(lessons[0]["title"])
        page.keyboard.press("Escape")
        expect(source).to_have_value(drafts[1])
        tabs.first.click()
        expect(source).to_have_value(drafts[0])
        ack.click()
        assert warn(page)
        find("#clear").click()
        expect(find("#body")).to_contain_text("세 실습")
        page.keyboard.press("Escape")
        # At this point only inactive tabs need saving. Check a real reload.
        page.once("dialog", lambda dialog: dialog.dismiss())
        with page.expect_event("dialog") as dialog:
            page.evaluate("() => { location.reload(); }")
        assert dialog.value.type == "beforeunload"
        for n in (1, 2):
            tabs.nth(n).click()
            save(page, drafts[n], "Control+s")
            ack.click()
            assert warn(page) == (n == 1)
        tabs.first.click()
        expect(source).to_have_value(drafts[0])
        assert not warn(page)
        # The same code in two distinct lessons still has two save states.
        source.fill(drafts[1])
        assert warn(page)
        tabs.nth(1).click()
        expect(source).to_have_value(drafts[1])
        expect(find("#saveNote")).to_contain_text("main.py 확인")
        assert warn(page)
        reset(page)
        for n, lesson in enumerate(lessons):
            tabs.nth(n).click()
            expect(source).to_have_value(lesson["starter"])
            expect(ack).to_be_hidden()
            expect(find("#saveNote")).to_contain_text("시작 코드")
    return sha256(path.read_bytes()).hexdigest()


def run(template, evidence):
    runtime = lab.read_template(template.absolute(), packaged=True)
    public = practice_lesson(fixture.TITLE, fixture.TASK, fixture.STARTER,
                             [test for test in fixture.CASES if test["public"]])
    course = lab._render_zip(runtime, public, course=True)
    assert lab._class_zip(runtime, public) == course == lab._class_zip(runtime, public)
    evidence.mkdir(parents=True, mode=0o700, exist_ok=False)
    with TemporaryDirectory(prefix="course-save-") as temp, sync_playwright() as pw, pw.chromium.launch(
        channel="chrome", chromium_sandbox=True,
    ) as browser:
        folder = Path(temp).resolve()
        check_single(browser, folder, "course", course, public, evidence)
        print("PASS · course and classroom ZIP", flush=True)
        handout = export_studio(browser, folder, runtime)
        check_single(browser, folder, "studio", handout, public, evidence)
        print("PASS · instructor rehearsal and student ZIP", flush=True)
        combined = check_combined(browser, folder, runtime, evidence)
        print("PASS · three independent lessons and inactive draft warning", flush=True)
        report = dict(browser=browser.version, passed=True, synthetic=True, production_approved=False,
                      runtime=lab.PACKAGE_SHA256, studio=studio.STUDIO_SHA256,
                      course_zip=sha256(course).hexdigest(), studio_zip=sha256(handout).hexdigest(),
                      combined_html=combined, widths=[320, 375, 768, 1366], external_requests=0,
                      private_cases_excluded=True, public_tests_per_zip=2, verified_downloads=5,
                      copies_reopened=2, inactive_drafts_warned=True, full_reset=True)
    assert not folder.exists()
    (evidence / "verified.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions are required.")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    run(args.lab, args.evidence)
