"""Verify an explicit instructor-only term backup across two disposable Mac classrooms."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import queue
import sys
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import check_mac_trial_authoring as lesson
finally:
    sys.path.pop(0)


KST = timezone(timedelta(hours=9))
MARKER = "synthetic-student-only-7e03"
COUNTS = {"count": 3, "scheduled": 2, "lessons": 2}


def panel(ui):
    guide = ui.guide
    guide.bring_to_front()
    section = guide.locator("#term-panel")
    if section.is_hidden():
        guide.locator("#term-toggle").click()
    expect(section).to_be_visible()
    return section


def command(ui, verb):
    panel(ui)
    ui.guide.locator("#term-" + verb).click()
    assert ui.step()
    if verb == "plan":
        return ui.pages["plan"]
    state = ui.display["term"]
    lesson.public_only(json.dumps(state, ensure_ascii=False))
    assert not ui.profiles["guide"].cookies()
    return state


def verify_counts(state, mode):
    assert state["mode"] == mode, state["notice"]
    assert all(state[k] == v for k, v in COUNTS.items())


def weekly_plan(ui):
    page = lesson.show(ui, "author")
    picker = page.locator("#semester-lessons")
    if not picker.evaluate("element => element.open"):
        picker.locator("summary").click()
    for code in ("02", "10"):
        picker.locator(f'[name="lesson_{code}"]').check()
    start = (datetime.now(KST) + timedelta(days=10)).replace(hour=13, minute=50, second=0, microsecond=0)
    end = start + timedelta(hours=2)
    for name, value in (("term_start", start), ("term_due", end)):
        picker.locator(f'[name="{name}"]').fill(value.strftime("%Y-%m-%dT%H:%M"))
    picker.locator("button[type=submit]").click()
    review = page.locator("[data-term-schedule]")
    expect(review.locator("[data-term-row]")).to_have_count(2)
    # A skipped week must survive backup, not be silently recomputed.
    expect(review.locator("[name=start_10]")).to_have_value((start + timedelta(weeks=1)).strftime("%Y-%m-%dT%H:%M"))
    review.locator('[data-term-row="10"] [data-weeks="1"]').click()
    dates = {"02": (start, end), "10": (start + timedelta(weeks=2), end + timedelta(weeks=2))}
    for code, pair in dates.items():
        for name, value in zip(("start", "due"), pair):
            expect(review.locator(f'[name="{name}_{code}"]')).to_have_value(value.strftime("%Y-%m-%dT%H:%M"))
    review.locator("[data-term-confirm]").click()
    expect(page.locator("[data-term-result] a")).to_have_count(2)
    return dates


def overview(ui, dates):
    page = command(ui, "plan")
    section = page.locator("[data-term-overview]")
    expect(section.locator("[data-term-lesson]")).to_have_count(len(dates))
    for code, (start, end) in dates.items():
        row = section.locator(f'[data-term-lesson="{code}"]')
        expect(row.locator(".term-state")).to_contain_text("초안 · 검증 전")
        expect(row.locator(".term-limits")).to_contain_text(start.strftime("수령 %Y-%m-%d %H:%M"))
        expect(row.locator(".term-limits")).to_contain_text(end.strftime("마감 %Y-%m-%d %H:%M"))
    return section


def verify_file(path, dates, room, description):
    from autograde.python_semester import bank
    from autograde.python_workshop import _addition

    expected_materials = bank() | {None: _addition()}
    expected = {"manifest.json"}
    lessons = set()
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        manifest = json.loads(archive.read("manifest.json"))
        assert set(manifest) == {"format", "items"}
        assert manifest["format"] == "autograde.python.authoring.v3"
        assert len(manifest["items"]) == 3
        for index, item in enumerate(manifest["items"]):
            document = f"{index}/problem.json"
            expected.add(document)
            body = archive.read(document)
            assert sha256(body).hexdigest() == item["document"]
            doc = json.loads(body)
            key = item.get("lesson")
            assert set(item) == ({"document", "uploads", "lesson"} if key else {"document", "uploads"})
            material = expected_materials[key]
            if key:
                lessons.add(key)
                assert tuple(datetime.fromisoformat(doc[k]) for k in ("opens_at", "due_at")) == dates[key[:2]]
            else:
                assert doc["title"] == lesson.TITLE and doc["description"] == description
                assert doc["opens_at"] is None and doc["due_at"] is None
            assert set(item["uploads"]) == {"starter", "solution", "negative"}
            for role, digest in item["uploads"].items():
                zip_name = f"{index}/{role}.zip"
                expected.add(zip_name)
                data = archive.read(zip_name)
                assert sha256(data).hexdigest() == digest
                with ZipFile(BytesIO(data)) as inner:
                    assert "main.py" in inner.namelist()
                    assert set(inner.namelist()) <= {"main.py", "README.md"}
                    assert inner.read("main.py") == material[role + ".py"].encode()
                    for name in inner.namelist():
                        assert MARKER.encode() not in inner.read(name)
        assert lessons == {"02-signal", "10-summary"}
        assert sorted(expected) == sorted(archive.namelist())
        for name in expected:
            raw = archive.read(name)
            for value in (room["course"], room["assignment"], MARKER, '"990001"', '"990002"', '"990003"',
                          "submission_id", "student_key", "receipt_id", "draft_id", "assignment_id"):
                assert value.encode() not in raw


def save(ui, evidence):
    sample, = lesson.refresh(ui)
    _, _, description, _ = lesson.author(ui, sample, evidence)
    custom = lesson.grant(ui, evidence)
    lesson.submit(ui, sample, custom, description, evidence, partial=lesson.PARTIAL + "# " + MARKER + "\n")
    dates = weekly_plan(ui)
    plan = overview(ui, dates)
    assert len(lesson.refresh(ui)) == 2 and len(ui.display["drafts"]) == 2
    verify_counts(command(ui, "preview"), "save")
    assert not list(ui.downloads.glob("*.zip"))
    assert command(ui, "cancel")["mode"] == "idle"
    assert not list(ui.downloads.glob("*.zip"))
    # An editor can change after preview and before explicit confirmation.
    plan.page.bring_to_front()
    plan.locator('[data-term-lesson="02"] a').click()
    field = plan.page.locator('form[data-form-kind="problem"] [name=description]')
    text = field.input_value()
    verify_counts(command(ui, "preview"), "save")
    field.fill(text + "\n아직 저장하지 않은 문장")
    if ui.guide.locator("#term-save").is_enabled():
        assert not command(ui, "save")["success"]
    assert not list(ui.downloads.glob("*.zip"))
    field.fill(text)
    lesson.refresh(ui)
    if ui.display["term"]["mode"] == "save":
        command(ui, "cancel")
    verify_counts(command(ui, "preview"), "save")
    panel(ui).screenshot(path=evidence / "save-preview.png")
    saved = command(ui, "save")
    assert saved["mode"] == "idle" and saved["success"], saved["notice"]
    file, = ui.downloads.glob("교수자용-Python-수업*.zip")
    verify_file(file, dates, ui.room, description)
    lesson.refresh(ui)
    assert len(ui.display["drafts"]) == 2 and all(d["saved"] and d["bundled"] for d in ui.display["drafts"])
    print("Verified edited weekly schedule and instructor-only ZIP after official retries", flush=True)
    return file, dates


def restore(ui, evidence, file, dates):
    sample, = lesson.refresh(ui)
    assert sample["sample"] and not ui.display["drafts"]
    # The first action in the new room is restore, before opening any role window.
    assert "teacher" not in ui.profiles
    panel(ui)
    picker = ui.guide.locator("#term-file")
    picker.set_input_files(dict(name="damaged.zip", mimeType="application/zip", buffer=file.read_bytes()[:-20]))
    failure = command(ui, "inspect")
    assert failure["mode"] != "restore" and not failure["success"]
    assert lesson.refresh(ui) == [sample] and not ui.display["drafts"]
    picker.set_input_files(file)
    verify_counts(command(ui, "inspect"), "restore")
    assert not ui.display["drafts"]
    picker.set_input_files([])
    expect(ui.guide.locator("#term-restore")).to_be_hidden()
    picker.set_input_files(file)
    verify_counts(command(ui, "inspect"), "restore")
    assert command(ui, "cancel")["mode"] == "idle"
    assert not ui.display["drafts"]
    picker.set_input_files(file)
    verify_counts(command(ui, "inspect"), "restore")
    for width in (320, 375, 768, 1260):
        ui.guide.set_viewport_size(dict(width=width, height=800))
        ui.guide.emulate_media(color_scheme="dark" if width == 375 else "light")
        assert ui.guide.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        panel(ui).screenshot(path=evidence / f"restore-preview-{width}.png")
    state = command(ui, "restore")
    assert state["mode"] == "idle" and state["success"], state["notice"]
    assert lesson.refresh(ui) == [sample] and ui.display["attempts"] == 0
    drafts = ui.display["drafts"]
    assert len(drafts) == 3 and lesson.TITLE in {d["title"] for d in drafts}
    assert all(d["revision"] == 1 and not d["dirty"] and not d["saved"] for d in drafts)
    panel(ui).screenshot(path=evidence / "restored.png")
    # A second import cannot append a duplicate, even if the same file is selected again.
    if picker.is_enabled():
        picker.set_input_files(file)
        if ui.guide.locator("#term-inspect").is_enabled():
            second = command(ui, "inspect")
            if second["mode"] == "restore":
                second = command(ui, "restore")
            assert not second["success"]
    assert lesson.refresh(ui) == [sample] and ui.display["drafts"] == drafts
    section = overview(ui, dates)
    section.screenshot(path=evidence / "restored-schedule.png")
    student = lesson.show(ui, "student")
    expect(student.locator("article[data-assignment]").filter(has_text=lesson.TITLE)).to_have_count(0)
    lesson.public_only(student.content())
    print("Verified fresh private drafts, preserved dates, corrupt-file and repeat-import rejection", flush=True)

    # The professor must be able to teach from a restored copy, starting with
    # a fresh validation, publish decision, two separate grants and zero grades.
    replay = evidence / "new-class"
    replay.mkdir()
    ui.guide.bring_to_front()
    item = ui.guide.locator("#draft-list .draft-row").filter(has_text=lesson.TITLE)
    item.locator("[data-draft-open]").click()
    assert ui.step()
    editor = ui.pages["author"]
    expect(editor.locator("[data-draft-revision]")).to_have_text("1")
    expect(editor.locator('form[action$="/publish"]')).to_have_count(0)
    task = editor.locator('form[data-form-kind="problem"] [name=description]').input_value()
    assert lesson.NOTE in task
    url = urlsplit(editor.url)._replace(query="", fragment="").geturl()
    lesson.publish(ui, sample, replay, editor, url, task)
    ready = lesson.grant(ui, replay)
    assert ui.display["attempts"] == 0 and ui.display["latest"] is None
    lesson.submit(ui, sample, ready, task, replay)
    overview(ui, dates)
    print("Verified fresh validation, 0/2 to 2/2, and new 60 and 100 point submissions after restore", flush=True)


def check(root, evidence):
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
        with trial.running_class(source) as first:
            with trial.windows(first, queue.SimpleQueue(), downloads, headless=True) as ui:
                file, dates = save(ui, evidence)
                original = file.read_bytes()
                lesson.finish(ui)
        assert file.is_file() and all(not p.exists() for p in first["temporary"])
        with trial.running_class(source) as second:
            with trial.windows(second, queue.SimpleQueue(), downloads, headless=True) as ui:
                restore(ui, evidence, file, dates)
                lesson.finish(ui)
        assert file.read_bytes() == original and all(not p.exists() for p in second["temporary"])
    assert not downloads.exists()
    files = ("guide.html", "trial.py", "trial_drafts.py", "trial_term.py", "trial_storage.py", "Library.py")
    summary = dict(passed=True, synthetic=True, automated=True, production_approved=False,
                   source_sha256={name: sha256((resources / name).read_bytes()).hexdigest() for name in files},
                   **COUNTS, student_data_excluded=True, skipped_week_preserved=True, restored_private=True,
                   malformed_rejected=True, duplicate_prevented=True, temporary_directories_removed=True,
                   selection_change_invalidates_preview=True, restore_without_prior_teacher_tab=True,
                   revalidated_and_republished=True, fresh_permissions=True, scores_after_restore=[60, 100])
    (evidence / "term.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("Verified two isolated classes and temporary session cleanup.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve())
