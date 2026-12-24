"""Teach the bundled cafe course in the isolated, installed Mac trial with synthetic records."""
from __future__ import annotations

import argparse
import csv
from difflib import unified_diff
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import queue
import re
import sys
import tempfile
import time
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import check_mac_trial_authoring as author
    import check_mac_trial_faculty as faculty
    import check_mac_trial_term as term
finally:
    sys.path.pop(0)


# These four fixtures contain executable code. Never automate the trust
# decisions below for an arbitrary instructor archive supplied on the CLI.
PINS = {
    "01-functions": "d4978b6bea7c86f35bc000d923e33ee83db9255efbeae997a662f0b3aa071a52",
    "02-validation": "c18fc9c4ac90f1765aa88d511bf4cf1a4a96db34179896f01be447be490fbeb5",
    "03-receipt": "21a86e3bc2fbcd116757c6e8b3c98f8810a5672e549f46af50a1f3facd3d2aa1",
    "3": "67ff1bb568a2c21c6a184be09d2138adbdcf4e9d1542cdfafd1602b95ef8fe10",
}


def instructor(delivery, key):
    name = f"Cafe-{key}-Instructor-Only.zip"
    data = (delivery / "instructor" / name).read_bytes()
    if sha256(data).hexdigest() != PINS[key]:
        raise ValueError("Unexpected course fixture")
    return dict(name=name, mimeType="application/zip", buffer=data)


def read_lessons(file):
    lessons = {}
    with ZipFile(BytesIO(file["buffer"])) as bundle:
        for i, key in enumerate(list(PINS)[:3]):
            doc = json.loads(bundle.read(f"{i}/problem.json"))
            code = {}
            for role in ("starter", "negative", "solution"):
                with ZipFile(BytesIO(bundle.read(f"{i}/{role}.zip"))) as archive:
                    code[role] = archive.read("main.py").decode()
            lessons[key] = (doc, code)
    return lessons


def publish(ui, doc, code, evidence):
    ui.guide.bring_to_front()
    item = ui.guide.locator("#draft-list .draft-row").filter(has_text=doc["title"])
    item.locator("[data-draft-open]").click()
    assert ui.step()
    page = ui.pages["author"]
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    expect(page.locator("#draft-problem [name=title]")).to_have_value(doc["title"])
    draft = urlsplit(page.url)._replace(query="", fragment="").geturl()
    expect(page.locator("[name=trusted_code]")).not_to_be_checked()
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    link = page.locator("#draft-publish [data-student-preview-link]")
    deadline = time.monotonic() + 100
    while not link.is_visible():
        if time.monotonic() >= deadline:
            raise AssertionError("Server validation timed out")
        page.wait_for_timeout(800)
        assert page.goto(draft).ok
    with page.context.expect_page() as opened:
        link.click()
    preview = opened.value
    expect(preview.locator("[data-preview-before]")).to_be_visible()
    assert preview.locator("[data-preview-source]").text_content() == code["starter"]
    readme = preview.locator("[data-preview-readme]").text_content()
    assert code["solution"] not in readme and all(t["input"] not in readme for t in doc["tests"][2:])
    preview.locator("[data-preview-before]").screenshot(path=evidence / "preview.png")
    page.bring_to_front()
    form = page.locator('form[action$="/publish"]')
    expect(form.locator("[name=confirm]")).not_to_be_checked()
    form.locator("[name=confirm]").check()
    form.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    assert preview.reload().status == 409
    preview.close()


def enable(ui, title):
    entry, = (a for a in author.refresh(ui) if title in a["title"])
    assert not entry["ready"] and not entry["sample"]
    author.choose(ui, entry)
    author.no_examples(ui)
    expect(ui.guide.locator("#student")).to_be_disabled()
    ui.guide.locator("#setup").click()
    assert ui.step()
    panel = ui.pages["teacher"].locator("#browser-setup")
    form = panel.get_by_test_id("browser-setup")
    expect(panel.get_by_role("heading")).to_contain_text("0/2")
    for permission in ("confirm_practice", "confirm_web"):
        box = form.locator(f"[name={permission}]")
        expect(box).not_to_be_checked()
        box.check()
    form.get_by_role("button").click()
    expect(panel.get_by_role("heading")).to_contain_text("2/2")
    selected, = (a for a in author.refresh(ui) if entry["token"] == a["token"])
    assert selected["ready"] and ui.display["attempts"] == 0
    return selected


def check_examples(ui, key, entry, code):
    guide = ui.guide
    assert ui.display["selected"] == entry["token"] and not entry["sample"]
    assert ui.display["cafe"] == "python-cafe-" + key
    assert not ui.display["thirdExample"] and ui.display["cohortStage"] is None
    expect(guide.locator("#sample")).to_be_visible()
    expect(guide.locator("#custom")).to_be_hidden()
    expect(guide.locator("#sample-note")).not_to_contain_text("31분")
    expect(guide.locator("#partial-label")).to_contain_text("공개 예제")
    for name, role in (("partial", "negative"), ("solution", "solution")):
        expect(guide.locator("#" + name)).to_be_enabled()
        expect(guide.locator(f"#{name}-source")).to_have_value(code[role])
    expected = ("partial", "solution", None)[ui.display["attempts"]]
    next_action = guide.locator("#sample [data-next]")
    if expected:
        expect(next_action).to_have_id(expected)
    else:
        expect(next_action).to_have_count(0)
    expect(guide.locator("#partial")).not_to_contain_text("3차")


def choose_example(ui, student, name):
    ui.guide.bring_to_front()
    ui.guide.locator("#" + name).click()
    assert ui.step() and not ui.display.get("message"), ui.display.get("message")
    assert ui.pages["student"] == student


def check_review(ui, student, doc, code, receipts, evidence):
    owner = ui.profiles["teacher"]
    review = author.show(ui, "review-latest")
    assert review.context == owner and review.url.endswith("/submissions/" + receipts[-1])
    feedback = review.get_by_test_id("submission-feedback")
    expect(feedback).to_be_visible()
    if len(receipts) == 1:
        expect(ui.guide.locator("#review-compare")).to_be_disabled()
        for case in doc["tests"][3:]:
            expect(feedback).to_contain_text(case["hint"])
        return
    page = author.show(ui, "review-compare")
    assert page.context == owner and page.url.endswith(f"/submissions/{receipts[1]}/compare/{receipts[0]}")
    changes = page.get_by_test_id("submission-case-changes")
    expect(changes).to_contain_text("새로 통과 2개")
    expect(changes).to_contain_text("계속 통과 3개")
    expect(changes.locator("tbody tr")).to_have_count(5)
    # Comparison rows deliberately show learner-facing evaluation criteria,
    # never the private test name. Changed results are sorted ahead of passes.
    for index, case in enumerate(doc["tests"], 1):
        row = changes.locator("tbody tr").filter(has_text=case["evaluation"])
        expect(row.get_by_role("rowheader")).to_contain_text(f"테스트 {index}")
        expect(row).to_contain_text("새로 통과" if index >= 4 else "계속 통과")
    expected = unified_diff(code["negative"].splitlines(), code["solution"].splitlines(),
                            fromfile="이전 제출", tofile="현재 제출", lineterm="")
    assert page.locator("pre.source-code code").text_content() == "\n".join(expected)
    assert all(receipt not in ui.guide.content() for receipt in receipts)
    assert student.evaluate("async url => (await fetch(url, {redirect:'manual'})).status", page.url) in (0, 401, 403)
    page.screenshot(path=evidence / "teacher-compare.png")


def check_hand_edit(ui, key, entry, student, code, evidence):
    # Neither submitted answer is supplied by this test. Type only a harmless
    # comment after grading, switch assignments, then attempt a replacement.
    choose_example(ui, student, "partial")
    field = student.get_by_test_id("practice-editor-code")
    expect(field).to_have_value(code["negative"])
    field.evaluate("el => el.setSelectionRange(el.value.length, el.value.length)")
    field.press("Enter")
    field.press_sequentially("# preserve my edit")
    edited = code["negative"] + "\n# preserve my edit"
    expect(field).to_have_value(edited)
    sample, = (item for item in author.refresh(ui) if item["sample"])
    author.choose(ui, sample)
    assert not ui.display.get("cafe") and ui.display["attempts"] == 0
    expect(ui.guide.locator("#solution-source")).to_have_value(ui.room["samples"]["solution"])
    assert author.show(ui, "student") != student
    author.choose(ui, entry)
    check_examples(ui, key, entry, code)
    assert ui.display["attempts"] == 2
    ui.guide.locator("#solution").click()
    assert ui.step() and "직접 작성" in ui.display["message"]
    expect(ui.guide.locator("#feedback")).to_contain_text("직접 작성")
    ui.guide.screenshot(path=evidence / "preserve-edit.png", full_page=True)
    assert author.show(ui, "student") == student
    expect(field).to_have_value(edited)
    author.refresh(ui)
    assert ui.display["attempts"] == 2 and ui.display["latest"] == ui.display["best"] == 100


def teach(ui, key, doc, code, evidence, delivery, *, guide_examples):
    evidence.mkdir()
    publish(ui, doc, code, evidence)
    entry = enable(ui, doc["title"])
    if guide_examples:
        check_examples(ui, key, entry, code)
        ui.guide.screenshot(path=evidence / "guide.png", full_page=True)
    student = author.show(ui, "student")
    assert len({student.context, ui.pages["teacher"].context, ui.guide.context}) == 3
    task = student.locator("article[data-assignment]").filter(has_text=doc["title"])
    expect(task).to_be_visible()
    assignment = task.get_attribute("data-assignment")
    assert assignment and assignment == ui.picker.selected_id
    get = student.get_by_test_id
    receipts, posts = [], []
    student.on("request", lambda r: posts.append(r.url) if r.method == "POST" and r.url.endswith("/submissions") else None)
    for i, (role, grade) in enumerate((("negative", 60), ("solution", 100))):
        with student.expect_response("**/practice.zip") as response:
            if guide_examples:
                choose_example(ui, student, "solution" if i else "partial")
            else:
                get("practice-open").click()
        assert response.value.status == 200
        with ZipFile(BytesIO(response.value.body())) as actual, ZipFile(
            delivery / f"student/Autograde-{key}.zip"
        ) as supplied:
            assert actual.namelist() == supplied.namelist() == ["Autograde-Python-Lab.html"]
            assert actual.read(actual.namelist()[0]) == supplied.read(supplied.namelist()[0])
        field = get("practice-editor-code")
        if guide_examples:
            expect(task.get_by_test_id("practice-editor-code")).to_have_value(code[role], timeout=22_000)
            expect(get("practice-editor-results")).not_to_contain_text("통과")
            if not i:
                assert code["solution"] not in student.content()
        else:
            expect(field).to_have_value(code["negative" if i else "starter"], timeout=22_000)
            field.fill(code[role])
        get("practice-editor-run").click()
        expect(get("practice-editor-results")).to_have_text("2 / 2 통과", timeout=30_000)
        get("practice-editor-use").click()
        expect(get("web-submission-preview")).to_have_text(code[role])
        send = get("web-submission-send")
        expect(send).to_be_disabled()
        expect(get("web-submission-confirm")).not_to_be_checked()
        author.refresh(ui)
        assert len(posts) == ui.display["attempts"] == i and ui.picker.selected_id == assignment
        get("web-submission-confirm").check()
        with student.expect_response("**/submissions") as accepted:
            send.click()
        assert accepted.value.status == 202
        receipt = accepted.value.json()["result"]
        assert not receipt["replayed"] and receipt["submission_id"] not in receipts
        receipts.append(receipt["submission_id"])
        assert len(posts) == i + 1
        article = student.locator(f'article[data-score-assignment="{assignment}"]')
        expect(article.locator("dd").nth(0)).to_have_text(f"{grade} / 100점", timeout=60_000)
        expect(article.locator("dd").nth(1)).to_have_text("60 / 100점" if i else "—")
        if not i:
            article.get_by_role("button", name=re.compile("^평가 항목")).first.click()
            for case in doc["tests"][3:]:
                expect(article.locator("details[data-status][open]").filter(has_text=case["hint"])).to_be_visible()
        else:
            expect(article.get_by_text("+40점", exact=True)).to_be_visible()
        assert all(t["input"] not in article.inner_text() for t in doc["tests"][2:])
        article.screenshot(path=evidence / f"score-{grade}.png")
        author.refresh(ui)
        assert ui.display["attempts"] == i + 1 and ui.display["latest"] == ui.display["best"] == grade
        if guide_examples:
            check_examples(ui, key, entry, code)
            check_review(ui, student, doc, code, receipts, evidence)
        elif not i:
            article.get_by_text("과제로 돌아가기", exact=True).click()
            expect(get("practice-open")).to_contain_text("이어서 실습")
        print(key, "public 2/2 · official", grade, flush=True)
    if guide_examples:
        ui.guide.bring_to_front()
        ui.guide.locator("#class-tab").click()
        expect(ui.guide.locator("#class-example")).to_be_hidden()
        expect(ui.guide.locator("#class-submitted")).to_have_text("1명")
        ui.guide.locator("#practice-tab").click()
        check_hand_edit(ui, key, entry, student, code, evidence)
        assert len(posts) == 2
        print(key, "guide examples, paired review, switch and hand edit verified", flush=True)
    return receipt["submission_id"]


def create_presets(ui, lessons, evidence):
    editors = []
    for key, (doc, code) in lessons.items():
        page = author.show(ui, "author")
        assert page not in editors and all(not old.is_closed() for old in editors)
        catalog = page.locator("#campus-cafe")
        card = catalog.locator(f'[data-cafe-preset="python-cafe-{key}"]')
        expect(card).to_be_visible()
        expect(catalog.locator("article")).to_have_count(3)
        expect(card.get_by_role("heading")).to_have_accessible_name(doc["title"])
        assert code["solution"] not in page.content()
        assert not any(c["hint"] in page.content() for c in doc["tests"][2:])
        card.locator("summary").click()
        expect(card.locator("pre").first).to_have_text(doc["tests"][0]["input"].strip())
        if not editors:
            for width in (320, 375, 768, 1366):
                page.set_viewport_size(dict(width=width, height=880))
                page.emulate_media(color_scheme="dark" if width == 375 else "light")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                assert catalog.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                catalog.screenshot(path=evidence / f"picker-{width}.png")
        card.get_by_role("button").click()
        expect(page.locator("#draft-problem [name=title]")).to_have_value(doc["title"])
        editors.append(page)
        if len(editors) == 1:
            description = page.locator("#draft-problem [name=description]")
            original = description.input_value()
            description.fill(original + "\nkeep my edit")
        author.refresh(ui)
        assert ui.display["publishedRisk"] == 0
    row = ui.guide.locator(".draft-row").filter(has_text=lessons["01-functions"][0]["title"])
    ui.guide.bring_to_front()
    expect(row.locator("[data-draft-save]")).to_be_disabled()
    row.locator("[data-draft-open]").click()
    assert ui.step() and ui.pages["author"] == editors[0]
    expect(description).to_have_value(original + "\nkeep my edit")
    description.fill(original)
    author.refresh(ui)
    expect(row.locator("[data-draft-save]")).to_be_enabled()
    print("Created all presets without file selection, preserved dirty first editor", flush=True)


def confirm_backup(ui, evidence, lessons):
    ui.guide.bring_to_front()
    assert ui.display["publishedRisk"] == 3
    ui.guide.locator("#finish").click()
    warning = ui.guide.locator("#published-warning")
    expect(warning).to_contain_text("3개")
    ui.guide.locator("#ending").screenshot(path=evidence / "unsaved.png")
    ui.guide.locator("#backup-before-finish").click()
    expect(ui.guide.locator("#term-preview")).to_be_focused()
    plan = term.command(ui, "preview")
    assert plan["mode"] == "save" and plan["count"] == 3, plan["notice"]
    assert term.command(ui, "save")["success"]
    path = ui.term.last_export[0]
    assert path.is_file() and path.parent == ui.downloads and ui.display["publishedRisk"] == 0
    archived = read_lessons({"buffer": path.read_bytes()})
    # The shelf can return an order different from publication order.
    assert {doc["title"]: code for doc, code in archived.values()} == {
        doc["title"]: code for doc, code in lessons.values()}
    ui.guide.locator("#finish").click()
    expect(warning).to_be_hidden()
    # Only move the test's own temporary export. The stale confirmation
    # must not close the class if the file disappears before finalization.
    moved = path.with_suffix(".moved")
    path.rename(moved)
    ui.guide.locator("#confirm-finish").click()
    assert ui.step() and ui.display["publishedRisk"] == 3
    if ui.guide.locator("#ending").is_visible():
        ui.guide.locator("#cancel-finish").click()
    assert term.command(ui, "preview")["count"] == 3
    assert term.command(ui, "save")["success"] and ui.display["publishedRisk"] == 0
    print("Protected three publications, checked ZIP loss during exit and saved again", flush=True)


def semester_before_finish(ui, evidence):
    guide = ui.guide
    guide.bring_to_front()
    guide.locator("#finish").click()
    expect(guide.locator("#semester-before-finish")).to_be_visible()
    expect(guide.locator("#cancel-finish")).to_be_focused()
    for width in (320, 375, 768, 1280):
        guide.set_viewport_size(dict(width=width, height=880))
        guide.emulate_media(color_scheme="dark" if width == 375 else "light")
        buttons = guide.locator("#ending button:visible")
        expect(buttons).to_have_count(4)
        rects = [button.bounding_box() for button in buttons.all()]
        assert all(0 <= r["x"] and r["x"] + r["width"] <= width and r["height"] >= 44 for r in rects)
        assert rects[-2]["y"] == rects[-1]["y"] and rects[-2]["x"] < rects[-1]["x"]
        if width >= 768:
            assert len({r["y"] for r in rects}) == 1
        else:
            assert rects[0]["y"] < rects[1]["y"] < rects[2]["y"]
        guide.locator("#ending").screenshot(path=evidence / f"semester-before-finish-{width}.png")
    guide.locator("#semester-before-finish").click()
    assert ui.step()
    expect(guide.locator("#ending")).to_be_hidden()
    page = ui.pages["semester"]
    assert page.context == ui.profiles["teacher"] and urlsplit(page.url).path.endswith("/semester-results")
    assert ui.display["publishedRisk"] == 3
    return page


def cold_start(ui, lessons, evidence):
    """A first click on the guide must also work without a prior student tab."""
    key = "02-validation"
    doc, code = lessons[key]
    evidence.mkdir()
    publish(ui, doc, code, evidence)
    entry = enable(ui, doc["title"])
    check_examples(ui, key, entry, code)
    guide = ui.guide
    guide.bring_to_front()
    for width in (375, 1280):
        guide.set_viewport_size(dict(width=width, height=900))
        guide.emulate_media(color_scheme="dark" if width == 375 else "light")
        expect(guide.locator("#partial")).to_be_visible()
        assert guide.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        guide.screenshot(path=evidence / f"guide-{width}.png", full_page=True)
    assert "student" not in ui.pages
    guide.locator("#partial").click()
    assert ui.step() and not ui.display.get("message"), ui.display.get("message")
    editor = ui.pages["student"].get_by_test_id("practice-editor-code")
    expect(editor).to_have_value(code["negative"])
    guide.locator("#examples summary").click()
    expect(guide.locator("#solution-source")).to_be_visible()
    # Removing an instructor grant must purge both examples even if the old
    # editor still exists. It must not erase a learner's own local buffer.
    owner = ui.pages["teacher"]
    owner.bring_to_front()
    owner.get_by_test_id("practice-sharing").get_by_role("button").click()
    expect(owner.locator("#browser-setup-heading")).to_contain_text("1/2")
    author.refresh(ui)
    author.no_examples(ui)
    assert ui.display["attempts"] == 0 and not ui.display.get("cafe")
    expect(editor).to_have_value(code["negative"])
    expect(guide.locator("#student")).to_be_disabled()
    print("Verified first click with no prior student tab and revoked practice sharing", flush=True)


def check(root, delivery, evidence, *, presets=False, guide_examples=False):
    if not __debug__:
        raise RuntimeError("Test assertions must be enabled")
    archive = instructor(delivery, "3")
    lessons = read_lessons(archive)
    resources = root / "Autograde Python.app/Contents/Resources"
    source = root / ".runtime/Autograde-Institution-Python/source"
    sys.path.insert(0, str(resources))
    import trial

    assert trial.RESOURCES == resources and resources.parents[2] == root
    trial.verify_source(source)
    if presets:
        bank = source / "src/autograde/workshops/python_cafe.json"
        assert sha256(bank.read_bytes()).hexdigest() == "fc37fa27ad3f11b4b349cf77bfbf4a6c832154feb968599ad38d89cf4ddbfd3b"
    trial.verify_web(source)
    trial.docker_check()
    sys.path[:0] = [str(source / p) for p in ("src", "scripts", "tests/isolated")]
    evidence.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as temp:
        downloads = Path(temp).resolve() / "trial"
        with trial.running_class(source) as room:
            with trial.windows(room, queue.SimpleQueue(), downloads, headless=True) as ui:
                sample, = author.refresh(ui)
                if presets:
                    create_presets(ui, lessons, evidence)
                else:
                    term.panel(ui)
                    ui.guide.locator("#term-file").set_input_files(archive)
                    state = term.command(ui, "inspect")
                    assert state["mode"] == "restore", state["notice"]
                    assert (state["count"], state["lessons"], state["scheduled"]) == (3, 0, 0)
                    result = term.command(ui, "restore")
                    assert result["success"], result["notice"]
                assert author.refresh(ui) == [sample] and len(ui.display["drafts"]) == 3
                ui.guide.locator("#draft-panel").screenshot(path=evidence / "drafts.png")
                print("Three private drafts ready, no automatic publication", flush=True)
                solutions = {}
                for key, (doc, code) in lessons.items():
                    receipt = teach(ui, key, doc, code, evidence / key, delivery, guide_examples=guide_examples)
                    solutions[receipt] = code["solution"].encode()
                assert len(solutions) == 3 and not ui.display["drafts"]
                page = semester_before_finish(ui, evidence) if guide_examples else author.show(ui, "semester")
                sheet = faculty.download(ui, page, "grades.csv", "latest")
                with sheet.open(encoding="utf-8-sig", newline="") as stream:
                    grades = {row["학번"]: row for row in csv.DictReader(stream)}
                assert set(grades) == {"990001", "990002", "990003"}
                student = grades[trial.STUDENT]
                cells = {value: float(student[k.removesuffix("제출 ID") + "점수"])
                         for k, value in student.items() if k.endswith("] 제출 ID") and value}
                assert cells == dict.fromkeys(solutions, 100)
                with ZipFile(faculty.download(ui, page, "submissions.zip", "latest")) as bundle:
                    assert bundle.read("grades.csv") == sheet.read_bytes()
                    manifest = json.loads(bundle.read("manifest.json"))
                    records = manifest["students"]
                    assert manifest["policy"] == "latest" and len(records) == 3
                    for record in records:
                        for cell in record["cells"]:
                            if cell.get("submission_id"):
                                assert record["student_key"] == trial.STUDENT
                                assert cell["version"] == 2 and cell["score"] == cells[cell["submission_id"]]
                            else:
                                assert cell["score"] is None and cell["directory"] is None
                    delivered = {c["submission_id"]: bundle.read(c["directory"] + "/main.py")
                                 for s in records for c in s["cells"] if c.get("submission_id")}
                    assert delivered == solutions
                print("Matched semester CSV, receipts and all three latest submissions", flush=True)
                if presets or guide_examples:
                    confirm_backup(ui, evidence, lessons)
                author.finish(ui)
        assert all(not p.exists() for p in room["temporary"])
        with trial.running_class(source) as clean:
            with trial.windows(clean, queue.SimpleQueue(), downloads, headless=True) as ui:
                before = author.refresh(ui)
                for key, (doc, _) in lessons.items():
                    page = author.show(ui, "author")
                    page.get_by_role("link", name="이전 과제 가져오기", exact=True).click()
                    form = page.locator('form[action$="/assignments/import"]')
                    form.locator("[name=file]").set_input_files(instructor(delivery, key))
                    form.locator("[name=no_deadline]").check()
                    form.get_by_role("button", name="비공개 초안으로 가져오기").click()
                    expect(page.locator("[data-draft-revision]")).to_have_text("1")
                    expect(page.locator("#draft-problem [name=title]")).to_have_value(doc["title"])
                    assert author.refresh(ui) == before
                    if not presets:
                        page.close()  # Exercise the older ZIP-only workflow as well.
                    print(key, "imported individually", flush=True)
                assert len(ui.display["drafts"]) == 3
                if guide_examples:
                    cold_start(ui, lessons, evidence / "first-click")
                author.finish(ui)
        assert all(not p.exists() for p in clean["temporary"])
    print("Three separate imports passed, both temporary rooms removed", flush=True)
    (evidence / "result.json").write_text(json.dumps(dict(synthetic=True, verified=True, assignments=3,
        official_grades=[[60, 100]] * 3, public_cases_per_lesson=2, archive_hashes=PINS,
        semester_reconciled=True, built_in_presets=presets, backup_exit_tested=presets or guide_examples,
        guide_examples=guide_examples, hand_edit_protected=guide_examples, review_comparisons=3 if guide_examples else 0,
        semester_exit_shortcut=guide_examples, first_click_and_revocation=guide_examples,
        production_approved=False), indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for flag in ("prepared", "delivery", "evidence"):
        parser.add_argument("--" + flag, required=True, type=Path)
    parser.add_argument("--presets", action="store_true")
    parser.add_argument("--guide-examples", action="store_true",
                        help="Require the cafe guide actions, hand-edit protection and exit shortcut")
    args = parser.parse_args()
    check(args.prepared.resolve(), args.delivery.resolve(), args.evidence.absolute(),
          presets=args.presets, guide_examples=args.guide_examples)
