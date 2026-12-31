"""Run the released 70/30 addition lesson in a disposable installed Mac classroom.

Use the installed .local/venv/bin/python -IB and a new --evidence folder.
No real portal, credentials, instructor uploads or existing downloads are used.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import plistlib
import queue
import re
import runpy
import sys
import tempfile
from time import monotonic
from zipfile import ZipFile

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
AUTHOR = runpy.run_path(str(HERE / "check_mac_trial_authoring.py"))
SHOW, REFRESH = AUTHOR["show"], AUTHOR["refresh"]
ARCHIVE = "fc86dc9a085d2c02cbc0f4ebb27ae69b38d2b1d9222ccd4419a4aa59a649e8dc"
MANIFEST = "192f3269c1d12b6f3d89bb31667ece425cbcf8fff2f00c14cc28caac55af6565"
STATIC = "a159c96ad3c88b09775f15dbe10a4e31ea4116e3fb2f3ad76b6eb75f4c2d56b5"
BUILDS = {
    "10.49.7": (MANIFEST, STATIC, "3ac8fdbfce29340d87917dec8a0979c0605913c7131be5e3dfad63140e168eb6"),
    "10.49.8": ("f95e22f993eada6f0b009a32d9e77e1ba5d029768c2994e43610880f9abaea59",
                "805848d59d98bc0cd05f9acd11c6436012352900dd25e3333255fe1730604d99",
                "9f857c1a409a6b886df3f61277480d832114e8f5e6abc3b1bf95a874d72e35bc"),
}
PAGE = "Autograde-Python-Lab.html"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def import_lesson(ui, upload, title, evidence):
    sample, = REFRESH(ui)
    assert sample["ready"] and sample["sample"]
    guide = ui.guide
    guide.locator("#workflow > summary").click()
    expect(guide.locator("#addition-demo")).to_contain_text("70")
    expect(guide.locator("#import-assignment")).to_be_enabled()
    assert guide.evaluate("document.documentElement.scrollWidth <= innerWidth")
    guide.screenshot(path=evidence / "guide.png", full_page=True)
    # Opening the import shortcut twice must preserve a selected file in the first tab.
    page = SHOW(ui, "import-assignment")
    assert page.url == ui.room["base"] + "/assignments/import"
    field = page.locator("#assignment-archive")
    field.set_input_files(dict(name="Autograde-Instructor-Python.zip", mimeType="application/zip", buffer=upload))
    page.locator("[data-import-preview]").click()
    expect(page.locator("[data-import-summary]")).to_contain_text(title)
    other = SHOW(ui, "import-assignment")
    assert page != other and page.context == other.context and other.url == page.url
    assert field.evaluate("f => f.files.length === 1")
    assert other.locator("#assignment-archive").evaluate("f => !f.files.length")
    other.close()
    page.bring_to_front()
    page.locator("form:has(#assignment-archive) [name=no_deadline]").check()
    page.get_by_role("button", name="비공개 초안으로 가져오기", exact=True).click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    expect(page.locator("[data-draft-title]")).to_have_text(title)
    assert float(page.locator("#negative_score").input_value()) == 70
    assert REFRESH(ui) == [sample]
    edit = page.url
    expect(page.locator("[name=trusted_code]")).not_to_be_checked()
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    publish = page.locator('form[action$="/publish"]')
    until = monotonic() + 100
    while not publish.is_visible():
        assert monotonic() < until, "Validation did not produce a publishable lesson"
        page.wait_for_timeout(800)
        assert page.goto(edit).ok
    assert REFRESH(ui) == [sample]
    expect(publish.locator("[value=ide]")).to_be_checked()
    publish.locator("[name=delivery][value=browser]").check()
    for key in ("confirm_practice", "confirm_web", "confirm"):
        box = publish.locator(f"[name={key}]")
        expect(box).not_to_be_checked()
        box.check()
    publish.screenshot(path=evidence / "publish.png")
    publish.get_by_role("button", name="과제와 브라우저 실습 함께 공개", exact=True).click()
    expect(page).to_have_url(re.compile(r"/assignments/[^?#]+#student-handoff$"))
    assignment = page.url.split("#")[0].rsplit("/", 1)[1]
    assert re.fullmatch(r"[a-zA-Z0-9_-]+", assignment)
    link = page.locator("[data-handoff-url]").input_value()
    assert link == f'{ui.room["origin"]}/app/student?course_key={ui.room["course"]}&assignment={assignment}'
    custom, = [row for row in REFRESH(ui) if not row["sample"]]
    assert custom["title"] == title and custom["ready"] and not custom["closed"]
    AUTHOR["choose"](ui, custom)
    assert ui.picker.selected_id == assignment
    expect(guide.locator("#setup")).to_be_hidden()
    AUTHOR["no_examples"](ui)
    print("Fresh import tab, private validation, one-step browser publication and student link verified.", flush=True)
    return page, assignment, link


def practice_file(ui, student, card, task, temp):
    """Run only the reviewed public exercise and send the actual saved file back to the portal."""
    with student.expect_download() as saved:
        card.get_by_test_id("practice-download").click()
    assert not saved.value.failure() and ui.step()
    archive, = ui.downloads.glob("*.zip")
    assert digest(archive) == digest(saved.value.path())
    with ZipFile(archive) as package:
        assert package.namelist() == [PAGE]
        html = package.read(PAGE)
    marker = b'<script type="application/json" id="data">{"lessons":'
    start = html.index(marker) + len(marker)
    end = html.index(b',"worker":', start)
    shell = sha256(memoryview(html)[:start])
    shell.update(memoryview(html)[end:])
    assert shell.hexdigest() == "560c076de7dad22c810c649193175e8ae9eee8f521db68dbd55c9094868f8b3c"
    assert json.loads(html[start:end]) == [dict(id="assigned", topic="수업 과제", title=task["title"],
        task=task["description"], starter=AUTHOR["STARTER"], cases=[dict(name="기본 덧셈", input="2 3\n", output="5\n")])]
    exercise = temp / PAGE
    exercise.write_bytes(html)
    context = ui.browser.new_context(offline=True, service_workers="block")
    try:
        offline = context.new_page()
        offline.goto(exercise.as_uri())
        expect(offline.locator("#source")).to_have_value(AUTHOR["STARTER"])
        offline.locator("#source").fill(AUTHOR["PARTIAL"])
        offline.locator("#run").click()
        expect(offline.locator("#count")).to_have_text("1 / 1 통과", timeout=30_000)
        offline.locator("#export").click()
        with offline.expect_download() as answer:
            offline.get_by_role("button", name="파일 저장", exact=True).click()
        assert answer.value.suggested_filename == "main.py"
        file = temp / "main.py"
        answer.value.save_as(file)
        assert file.read_bytes() == AUTHOR["PARTIAL"].encode()
    finally:
        context.close()
    student.bring_to_front()
    student.get_by_test_id("web-submission-open").click()
    student.get_by_test_id("web-submission-file").set_input_files(file)


def send(ui, student, assignment, source, score, previous):
    get = student.get_by_test_id
    expect(get("web-submission-preview")).to_have_text(source)
    send_button = get("web-submission-send")
    expect(send_button).to_be_disabled()
    get("web-submission-confirm").check()
    scope = f'{ui.room["origin"]}/student/api/course/{ui.room["course"]}/assignments/{assignment}'
    with student.expect_response(scope + "/submissions") as response:
        send_button.click()
    assert response.value.status == 202
    receipt = response.value.json()["result"]
    assert not receipt["replayed"]
    result = student.locator(f'article[data-score-assignment="{assignment}"]')
    expect(result.locator("dd").nth(0)).to_have_text(f"{score} / 100점", timeout=60_000)
    expect(result.locator("dd").nth(1)).to_have_text(previous)
    assert student.evaluate("!localStorage.length && !sessionStorage.length")
    REFRESH(ui)
    assert ui.display["latest"] == ui.display["best"] == score
    expect(ui.guide.locator("#latest")).to_have_text(f"{score}점")
    return result, receipt["submission_id"]


def lesson(ui, upload, task, temp, evidence):
    teacher, assignment, link = import_lesson(ui, upload, task["title"], evidence)
    student = SHOW(ui, "student")
    assert len({student.context, teacher.context, ui.guide.context}) == 3
    assert not ui.guide.context.cookies()
    assert student.evaluate("async () => (await fetch('/instructor/api/v1/bootstrap')).status") in (401, 403)
    expect(student).to_have_url(link)
    card = student.locator(f'article[data-assignment="{assignment}"]')
    expect(card).to_contain_text(task["title"])
    practice_file(ui, student, card, task, temp)
    result, first = send(ui, student, assignment, AUTHOR["PARTIAL"], 70, "—")
    assert ui.display["attempts"] == 1
    result.get_by_role("button", name="평가 항목·수정 힌트 보기").click()
    expect(result).to_contain_text(task["tests"][1]["hint"])
    assert "-10 1" not in result.inner_text() and "print(abs(" not in result.inner_text()
    result.screenshot(path=evidence / "feedback.png")
    result.get_by_text("과제로 돌아가기", exact=True).click()
    get = student.get_by_test_id
    expect(get("practice-submitted-open")).to_contain_text("버전 1")
    card.screenshot(path=evidence / "resume.png")
    get("practice-submitted-open").click()
    expect(get("practice-editor-code")).to_have_value(AUTHOR["PARTIAL"], timeout=20_000)
    get("practice-editor-code").fill(AUTHOR["SOLUTION"])
    get("practice-editor-run").click()
    expect(get("practice-editor-results")).to_have_text("1 / 1 통과", timeout=30_000)
    get("practice-editor-use").click()
    result, second = send(ui, student, assignment, AUTHOR["SOLUTION"], 100, "70 / 100점")
    assert first != second and ui.display["attempts"] == 2
    expect(result.get_by_text("+30점", exact=True)).to_be_visible()
    result.screenshot(path=evidence / "corrected.png")
    ui.guide.bring_to_front()
    ui.guide.locator("#class-tab").click()
    for metric, count in (("submitted", 1), ("missing", 2), ("perfect", 1), ("improved", 1)):
        expect(ui.guide.locator("#class-" + metric)).to_have_text(f"{count}명")
    ui.guide.locator("#class-panel").screenshot(path=evidence / "class.png")
    results = teacher.context.new_page()
    assert results.goto(f'{ui.room["origin"]}/app?course_key={ui.room["course"]}&assignment_id={assignment}').ok
    expect(results.get_by_test_id("assignment-select")).to_have_value(assignment)
    expect(results.get_by_test_id("results-summary")).to_contain_text("제출 학생 1명")
    expect(results.get_by_test_id("result-row")).to_have_count(3)
    expect(results.get_by_test_id("current-score").first).to_contain_text("100 / 100점")
    expect(results.get_by_test_id("previous-best").first).to_contain_text("70 / 100점")
    expect(results.get_by_test_id("case-resolved-2")).to_contain_text("1명")
    results.get_by_test_id("case-resolved-2").click()
    expect(results.get_by_test_id("result-row")).to_have_count(1)
    expect(results.get_by_test_id("result-row")).to_contain_text("990002")
    results.locator("[data-result-list]").screenshot(path=evidence / "roster.png")
    print("Offline main.py → 70 → same-tab file correction → 100. Teacher sees the improved student.", flush=True)
    AUTHOR["finish"](ui)


def check(root, instructor, evidence):
    os.umask(0o077)
    assert instructor.is_file() and instructor.stat().st_size < 65536
    upload = instructor.read_bytes()
    assert sha256(upload).hexdigest() == ARCHIVE
    with ZipFile(BytesIO(upload)) as archive:
        task = json.loads(archive.read("document.json"))
    resources = root / "Autograde Python.app/Contents/Resources"
    source = root / ".runtime/Autograde-Institution-Python/source"
    version = plistlib.loads((resources.parent / "Info.plist").read_bytes())["CFBundleShortVersionString"]
    manifest, static, app = BUILDS[version]
    assert digest(source / ".autograde-source-manifest.json") == manifest
    assert digest(root / ".runtime/static-portal/inventory.json") == static
    assert digest(resources / "trial.py") == app
    runpy.run_path(str(HERE / "check_mac_trial_startup.py"))["check_private_runtime"](root)
    os.environ["PATH"] = (f"{root}/.local/nginx/commands:{root}/.local/bin:/usr/local/bin:"
                          "/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    sys.path.insert(0, str(resources))
    import trial

    assert trial.RESOURCES == resources and trial.STATIC_WEB == static and trial.COMBINED_PUBLICATION
    trial.verify_source(source)
    trial.verify_web(source)
    trial.docker_check()
    sys.path[:0] = [str(source / p) for p in ("src", "scripts", "tests/isolated")]
    evidence.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp).resolve()
        with trial.running_class(source) as room:
            with trial.windows(room, queue.SimpleQueue(), temp / "downloads", headless=True) as ui:
                browser = ui.browser.version
                lesson(ui, upload, task, temp, evidence)
        assert all(not p.exists() for p in room["temporary"])
    assert not temp.exists()
    report = dict(release=version, passed=True, synthetic=True, local=True, production_approved=False,
                  browser=browser, source_manifest_sha256=manifest, static_inventory_sha256=static,
                  instructor_zip_sha256=ARCHIVE, application_sha256=digest(resources / "trial.py"),
                  guide_sha256=digest(resources / "guide.html"), import_tab_preserved=True,
                  private_until_publish=True, browser_enabled_on_publish=True, submitted_offline_file=True,
                  exact_file_resumed=True, feedback_visible=True, public_passes=[1, 1], scores=[70, 100],
                  previous_best=70, distinct_receipts=True, submitted=1, missing=2, improved=1,
                  teacher_saw_submission=True, temporary_directories_removed=True,
                  screens={p.name: digest(p) for p in sorted(evidence.glob("*.png"))})
    (evidence / "lesson.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Confirmed temporary classroom and exported test files were removed.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--instructor", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    check(args.prepared.resolve(strict=True), args.instructor.resolve(strict=True), args.evidence.absolute())
