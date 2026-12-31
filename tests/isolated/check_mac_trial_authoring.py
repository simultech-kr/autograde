"""Exercise authoring through the prepared Mac trial and its real synthetic classroom."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import plistlib
from pathlib import Path
import queue
import re
import sys
import tempfile
import time
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect


TITLE = "실습 01 · 두 정수의 합과 부호"
NOTE = "두 값의 합이 0인 경우도 직접 실행해 보세요."
STARTER = "# 계산식을 완성하세요.\nx, y = map(int, input().split())\n"
PARTIAL = STARTER + "print(abs(x + y))\n"
SOLUTION = STARTER + "print(x + y)\n"
HINT = "합이 음수인 경우의 부호를 확인하세요."


def refresh(ui):
    ui.last_check = 0
    assert ui.step()
    return ui.display["assignments"]


def show(ui, role):
    ui.guide.bring_to_front()
    ui.guide.locator("#" + role).click()
    assert ui.step()
    assert role in ui.pages and not ui.pages[role].is_closed(), role
    return ui.pages[role]


def choose(ui, item):
    ui.guide.bring_to_front()
    picker = ui.guide.locator("#assignment")
    picker.select_option(value=item["token"])
    assert ui.step()
    assert ui.display["selected"] == item["token"]
    expect(picker).to_have_value(item["token"])


def no_examples(ui):
    expect(ui.guide.locator("#examples")).to_be_hidden()
    for key in ("partial", "solution"):
        assert ui.display[key] == ""
        expect(ui.guide.locator(f"#{key}-source")).to_have_value("")
        expect(ui.guide.locator("#" + key)).to_be_disabled()


def public_only(text, *, feedback=False):
    assert not any(secret in text for secret in ("-10 1", "부호 확인", "print(abs(x + y))", "print(x + y)"))
    if not feedback:
        assert HINT not in text


def author(ui, sample, evidence):
    page = show(ui, "author")
    card = page.locator("[data-python-quick-start]")
    expect(card.locator("[name=preset]")).to_have_value("python-addition")
    card.locator("button[type=submit]").click()
    revision = page.locator("[data-draft-revision]")
    expect(revision).to_have_text("1")
    draft = page.url.split("?")[0].split("#")[0]
    form = page.locator('form[data-form-kind="problem"]')
    form.locator("[name=title]").fill(TITLE)
    description = form.locator("[name=description]")
    text = description.input_value().strip() + "\n\n" + NOTE
    description.fill(text)
    assert refresh(ui) == [sample]
    chooser = show(ui, "author")
    assert chooser != page and not page.is_closed()
    expect(chooser.locator("[data-python-quick-start]")).to_be_visible()
    assert show(ui, "author") == chooser
    ui.guide.bring_to_front()
    ui.guide.locator("#draft-list [data-draft-open]").click()
    assert ui.step() and ui.pages["author"] == page
    expect(description).to_have_value(text)
    form.locator("button[type=submit]").click()
    expect(revision).to_have_text("2")
    expect(page.locator("[data-draft-title]")).to_have_text(TITLE)
    assert refresh(ui) == [sample]
    return publish(ui, sample, evidence, page, draft, text)


def publish(ui, sample, evidence, page, draft, text):
    page.bring_to_front()
    expect(page.locator("[name=trusted_code]")).not_to_be_checked()
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    link = page.locator("#draft-publish [data-student-preview-link]")
    deadline = time.monotonic() + 100
    while not link.is_visible():
        if time.monotonic() >= deadline:
            raise AssertionError("No student preview after 100 seconds of server validation")
        page.wait_for_timeout(800)
        assert page.goto(draft).ok
    assert refresh(ui) == [sample]
    with page.context.expect_page(timeout=8_000) as opened:
        link.click()
    preview = opened.value
    expect(preview.locator("[data-preview-before]")).to_contain_text(NOTE)
    expect(preview.locator("[data-preview-result]")).to_contain_text(HINT)
    assert preview.locator("[data-preview-source]").text_content() == STARTER
    readme = preview.locator("[data-preview-readme]").text_content()
    assert NOTE in readme and "기본 덧셈" in readme
    public_only(readme)
    public_only(preview.content(), feedback=True)
    preview.locator("[data-preview-before]").screenshot(path=evidence / "preview.png")
    page.bring_to_front()
    publish = page.locator('form[action$="/publish"]')
    expect(publish.locator("[name=confirm]")).not_to_be_checked()
    publish.locator("[name=confirm]").check()
    publish.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    assert preview.reload().status == 409
    preview.close()
    print("Edited, validated and previewed private draft, then published", flush=True)
    return page, draft, text, readme


def grant(ui, evidence):
    custom, = [row for row in refresh(ui) if not row["sample"]]
    assert TITLE in custom["title"] and not custom["ready"]
    choose(ui, custom)
    no_examples(ui)
    expect(ui.guide.locator("#student")).to_be_disabled()
    expect(ui.guide.locator("#readiness")).to_have_text(custom["hint"])
    ui.guide.screenshot(path=evidence / "before-permission.png", full_page=True)
    ui.guide.locator("#setup").click()
    assert ui.step()
    owner = ui.pages["teacher"]
    assert owner.url.endswith("#browser-setup")
    panel = owner.locator("#browser-setup")
    form = panel.get_by_test_id("browser-setup")
    expect(panel.get_by_role("heading")).to_contain_text("0/2")
    for permission in ("confirm_practice", "confirm_web"):
        box = form.locator(f"[name={permission}]")
        expect(box).not_to_be_checked()
        box.check()
    form.get_by_role("button").click()
    expect(panel.get_by_role("heading")).to_contain_text("2/2")
    expect(form).to_have_count(0)
    panel.screenshot(path=evidence / "permissions.png")
    ready, = [row for row in refresh(ui) if row["token"] == custom["token"]]
    assert ready["ready"] and not ready["sample"]
    expect(ui.guide.locator("#setup")).to_be_hidden()
    expect(ui.guide.locator("#student")).to_be_enabled()
    no_examples(ui)
    return ready


def practice(student, description):
    with student.expect_response("**/practice.zip") as response:
        student.get_by_test_id("practice-open").click()
    assert response.value.status == 200
    # Compare the actual downloaded lesson and the entire pinned public shell.
    with ZipFile(BytesIO(response.value.body())) as archive:
        assert archive.namelist() == ["Autograde-Python-Lab.html"]
        html = archive.read("Autograde-Python-Lab.html")
    marker = b'<script type="application/json" id="data">{"lessons":'
    start = html.index(marker) + len(marker)
    end = html.index(b',"worker":', start)
    shell = sha256(memoryview(html)[:start])
    shell.update(memoryview(html)[end:])
    assert shell.hexdigest() == "560c076de7dad22c810c649193175e8ae9eee8f521db68dbd55c9094868f8b3c"
    assert json.loads(html[start:end]) == [dict(id="assigned", topic="수업 과제", title=TITLE,
        task=description, starter=STARTER, cases=[dict(name="기본 덧셈", input="2 3\n", output="5\n")])]
    field = student.get_by_test_id("practice-editor-code")
    expect(field).to_be_visible(timeout=22_000)
    return field


def submit(ui, sample, custom, text, evidence, *, partial=PARTIAL):
    student = show(ui, "student")
    assert len({student.context, ui.pages["teacher"].context, ui.guide.context}) == 3
    assert not ui.profiles["guide"].cookies()
    assert student.evaluate("async () => (await fetch('/instructor/api/v1/bootstrap')).status") in (401, 403)
    task = student.locator("article[data-assignment]").filter(has_text=TITLE)
    expect(task).to_be_visible()
    public_only(student.content())
    assignment = task.get_attribute("data-assignment")
    assert assignment
    get = student.get_by_test_id
    posts, receipts = [], set()
    student.on("request", lambda r: posts.append(1) if r.method == "POST" and
               r.url.endswith("/submissions") else None)
    for index, (payload, grade) in enumerate(((partial, 60), (SOLUTION, 100))):
        field = practice(student, text)
        expect(field).to_have_value(partial if index else STARTER)
        if not index:
            public_only(student.content())
            field.fill(partial)
            choose(ui, sample)
            other = show(ui, "student")
            assert other != student
            expect(other.get_by_test_id("practice-open")).to_be_visible()
            choose(ui, custom)
            no_examples(ui)
            assert show(ui, "student") == student
            expect(field).to_be_visible()
            expect(field).to_have_value(partial)
        else:
            field.fill(payload)
        get("practice-editor-run").click()
        expect(get("practice-editor-results")).to_have_text("1 / 1 통과", timeout=30_000)
        get("practice-editor-use").click()
        expect(get("web-submission-preview")).to_have_text(payload)
        send = get("web-submission-send")
        expect(send).to_be_disabled()
        refresh(ui)
        assert len(posts) == ui.display["attempts"] == index
        get("web-submission-confirm").check()
        with student.expect_response("**/submissions") as accepted:
            send.click()
        assert accepted.value.status == 202
        result = accepted.value.json()["result"]
        assert not result["replayed"] and result["submission_id"] not in receipts
        receipts.add(result["submission_id"])
        assert len(posts) == index + 1
        article = student.locator(f'article[data-score-assignment="{assignment}"]')
        expect(article.locator("dd").nth(0)).to_have_text(f"{grade} / 100점", timeout=60_000)
        expect(article.locator("dd").nth(1)).to_have_text("60 / 100점" if index else "—")
        if not index:
            article.get_by_role("button", name=re.compile("^평가 항목")).first.click()
            failed = article.locator("details[data-status][open]").filter(has_text=HINT)
            expect(failed).to_be_visible()
            assert "-10 1" not in failed.inner_text()
        else:
            expect(article.get_by_text("+40점", exact=True)).to_be_visible()
        public_only(article.inner_text(), feedback=True)
        article.screenshot(path=evidence / f"score-{grade}.png")
        refresh(ui)
        assert ui.display["attempts"] == index + 1 and ui.display["latest"] == ui.display["best"] == grade
        expect(ui.guide.locator("#latest")).to_have_text(f"{grade}점")
        expect(ui.guide.locator("#best")).to_have_text(f"{grade}점")
        if not index:
            article.get_by_text("과제로 돌아가기", exact=True).click()
            expect(get("practice-open")).to_contain_text("이어서 실습")
        print("Custom assignment · public 1/1 · official", grade, flush=True)
    choose(ui, sample)
    assert ui.display["attempts"] == 0 and ui.display["latest"] is None and ui.display["best"] is None
    choose(ui, custom)
    assert ui.display["attempts"] == 2 and ui.display["latest"] == ui.display["best"] == 100
    no_examples(ui)
    ui.guide.screenshot(path=evidence / "custom-scores.png", full_page=True)


def download_archives(ui, downloads, author_page, readme):
    page = show(ui, "downloads")
    assert page.context == author_page.context and TITLE in page.content()
    for kind in ("delivery", "all"):
        page.bring_to_front()
        with page.expect_download() as saved:
            page.locator(f'a[href$="/downloads/{kind}.zip"]').click()
        assert not saved.value.failure()
        assert ui.step()
        file, = downloads.glob(f"*-{kind}.zip")
        assert file.read_bytes() == saved.value.path().read_bytes()
        with ZipFile(file) as archive:
            assert archive.testzip() is None
            if kind == "delivery":
                assert sorted(archive.namelist()) == ["README.md", "main.py"]
                assert archive.read("main.py").decode() == STARTER
                assert archive.read("README.md").decode() == readme
            else:
                original = file
    assert show(ui, "semester").context == author_page.context
    new_page = show(ui, "author")
    assert new_page != author_page and new_page.context == author_page.context
    expect(new_page.locator("[data-python-quick-start]")).to_be_visible()
    print("Student ZIP and original ZIP saved separately", flush=True)
    return original


def restore(ui, original, draft, text):
    before = refresh(ui)
    sample, = before
    assert sample["sample"] and sample["ready"] and ui.display["attempts"] == 0
    importer = show(ui, "author")
    importer.get_by_role("link", name="이전 과제 가져오기", exact=True).click()
    form = importer.locator('form[action$="/assignments/import"]')
    form.locator("[name=file]").set_input_files(original)
    form.locator("[name=no_deadline]").check()
    form.locator("[data-import-preview]").click()
    expect(form.locator("[data-import-summary]")).to_be_visible()
    form.get_by_role("button", name="비공개 초안으로 가져오기").click()
    expect(importer.locator("[data-draft-revision]")).to_have_text("1")
    assert urlsplit(importer.url).path != urlsplit(draft).path
    expect(importer.locator("#draft-problem [name=title]")).to_have_value(TITLE)
    expect(importer.locator("#draft-problem [name=description]")).to_have_value(text)
    assert float(importer.locator("#negative_score").input_value()) == 60
    expect(importer.locator("[data-student-preview-link]")).to_have_count(0)
    expect(importer.locator('form[action$="/publish"]')).to_have_count(0)
    assert refresh(ui) == before and ui.display["attempts"] == 0
    print("Original restored as private draft in a clean classroom", flush=True)
    return importer


def finish(ui):
    ui.guide.bring_to_front()
    ui.guide.locator("#finish").click()
    ui.guide.locator("#confirm-finish").click()
    assert not ui.step()


def check(root: Path, evidence: Path):
    resources = root / "Autograde Python.app/Contents/Resources"
    source = root / ".runtime/Autograde-Institution-Python/source"
    sys.path.insert(0, str(resources))
    import trial

    assert trial.RESOURCES == resources and resources.parents[2] == root
    trial.verify_source(source)
    trial.verify_web(source)
    trial.docker_check()
    sys.path[:0] = [str(source / p) for p in ("src", "scripts", "tests/isolated")]
    evidence.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as temp:
        downloads = Path(temp).resolve() / "trial"
        with trial.running_class(source) as room:
            with trial.windows(room, queue.SimpleQueue(), downloads, headless=True) as ui:
                sample, = refresh(ui)
                assert sample["sample"] and sample["ready"]
                page, draft, text, readme = author(ui, sample, evidence)
                custom = grant(ui, evidence)
                submit(ui, sample, custom, text, evidence)
                original = download_archives(ui, downloads, page, readme)
                finish(ui)
        assert original.is_file() and all(not p.exists() for p in room["temporary"])
        with trial.running_class(source) as clean:
            with trial.windows(clean, queue.SimpleQueue(), downloads, headless=True) as ui:
                restore(ui, original, draft, text)
                finish(ui)
        assert original.is_file() and all(not p.exists() for p in clean["temporary"])
    assert not downloads.exists()
    summary = dict(passed=True, release="R" + plistlib.loads((resources.parent / "Info.plist").read_bytes())["CFBundleShortVersionString"], synthetic=True, local=True, production_approved=False,
                   source_manifest_sha256=sha256((source / ".autograde-source-manifest.json").read_bytes()).hexdigest(),
                   application_sha256=sha256((resources / "trial.py").read_bytes()).hexdigest(),
                   guide_sha256=sha256((resources / "guide.html").read_bytes()).hexdigest(),
                   private_until_publish=True, separate_permissions=True, unsaved_work_preserved=True,
                   student_bundle_verified=True, public_cases_passed=[1, 1], scores=[60, 100],
                   previous_best=[None, 60], distinct_submissions=2, private_reimport=True,
                   restored_after_cleanup=True, student_hint=True,
                   exports=["delivery.zip", "all.zip"], temporary_directories_removed=True)
    (evidence / "authoring.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("Verified custom Python authoring, submission, reimport and temporary cleanup")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve())
