"""Recover saved Python lessons after losing a disposable Mac trial and its browser."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import queue
import secrets
import sys
import tempfile
import time
from zipfile import ZipFile

from playwright.sync_api import Error, expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import check_mac_trial_authoring as lesson
    from check_mac_trial_term import panel
finally:
    sys.path.pop(0)


UNSAVED = "이 문장은 저장하지 않았습니다."


def secret(guide, name, value):
    field = guide.locator("#recovery-" + name)
    expect(field).to_have_attribute("type", "password")
    expect(field).to_have_attribute("autocomplete", "off")
    expect(field).to_be_editable()
    try:
        field.fill(value)
    except Error:
        # Playwright call logs may otherwise contain the fill argument.
        raise AssertionError("Could not enter a synthetic recovery password") from None


def command(ui, verb, password=None):
    panel(ui)
    guide = ui.guide
    old = ui.display["recovery"]["token"]
    if password is not None:
        secret(guide, "password", password)
        if verb == "enable":
            secret(guide, "repeat", password)
    guide.locator("#recovery-" + verb).click()
    deadline = time.monotonic() + 20
    while ui.display["recovery"]["token"] == old:
        assert time.monotonic() < deadline, f"No response to {verb}"
        assert ui.step()
    state = ui.display["recovery"]
    expect(guide.locator("#recovery-panel")).to_have_attribute("aria-busy", "false")
    assert not guide.locator("#recovery-password").input_value()
    assert not guide.locator("#recovery-repeat").input_value()
    if password is not None:
        assert password not in json.dumps(ui.display) and password not in guide.content()
    assert not ui.profiles["guide"].cookies()
    if state["message"]:
        expect(guide.locator("#recovery-message")).to_have_text(state["message"])
    return state


def confirm(ui, verb, slot):
    # First cancel, then affirm. Neither opening the dialog nor cancelling may
    # affect the stored file or the active classroom.
    panel(ui)
    guide = ui.guide
    before = slot.read_bytes()
    drafts = ui.display["drafts"]
    for cancel in (True, False):
        guide.locator("#recovery-" + verb).click()
        expect(guide.locator("#recovery-confirm")).to_be_visible()
        expect(guide.locator("#recovery-cancel")).to_be_focused()
        if cancel:
            guide.locator("#recovery-cancel").click()
            expect(guide.locator("#recovery-confirm")).to_be_hidden()
        assert ui.step() and ui.display["drafts"] == drafts and slot.read_bytes() == before
    return command(ui, "confirm")


def peer_row(room, expected):
    state = room["instructor"].assignments.state
    rows = state.list_bundle_dashboard_rows(course_key=room["course"], assignment_id=room["assignment"])
    assert {r.student_key: r.submission_count for r in rows} == {"990001": expected, "990002": 0, "990003": 0}
    return next(r for r in rows if r.student_key == "990001")


def peer_attempts(ui):
    guide = ui.guide
    guide.locator("#class-tab").click()
    guide.locator("#class-example").click()
    guide.locator("#class-start").click()
    assert ui.step()
    deadline = time.monotonic() + 160
    while ui.display["cohortStage"] != "done":
        assert ui.display["cohortStage"] in ("running", "partial")
        assert time.monotonic() < deadline, "Peer grading timed out"
        guide.wait_for_timeout(250)
        ui.refresh()
    guide.locator("#practice-tab").click()
    peer = peer_row(ui.room, 2)
    assert peer.latest_score == 100 and peer.latest_submission_id
    return peer.latest_submission_id


def verify_slot(ui, slot, password, description, peer):
    vault = ui.recovery.vault
    assert vault.folder == slot.parent
    assert list(slot.parent.iterdir()) == [slot] and slot.stat().st_mode & 0o777 == 0o600
    encrypted = slot.read_bytes()
    for text in (password, lesson.TITLE, lesson.NOTE, lesson.SOLUTION, "manifest.json", peer):
        assert text.encode() not in encrypted
    # Verify contents in memory only, without creating a plaintext export.
    _, payload = vault.unlock(password, vault.status())
    excluded = (password, peer, ui.room["assignment"], ui.room["course"], UNSAVED,
                "student_key", "submission_id", "receipt_id", "draft_id", "assignment_id",
                '"990001"', '"990002"', '"990003"')
    with ZipFile(BytesIO(payload)) as bundle:
        assert sorted(bundle.namelist()) == [
            "0/negative.zip", "0/problem.json", "0/solution.zip", "0/starter.zip", "manifest.json",
        ]
        doc = json.loads(bundle.read("0/problem.json"))
        assert doc["title"] == lesson.TITLE and doc["description"] == description
        for name in bundle.namelist():
            data = bundle.read(name)
            if name.endswith(".zip"):
                with ZipFile(BytesIO(data)) as inner:
                    assert "main.py" in inner.namelist() and set(inner.namelist()) <= {"main.py", "README.md"}
                    data = b"\n".join(inner.read(item) for item in inner.namelist())
            assert all(item.encode() not in data for item in excluded)
    return encrypted


def current(ui, slot, previous=None):
    deadline = time.monotonic() + 15
    while True:
        state = ui.display["recovery"]
        assert state["mode"] == "active"
        if state["current"] and slot.is_file() and slot.read_bytes() != previous:
            assert state["count"] == 1 and state["savedAt"]
            return slot.read_bytes()
        assert time.monotonic() < deadline, "Saved revision not backed up on a regular refresh"
        assert ui.step()


def author(ui, slot, password, evidence):
    sample, = lesson.refresh(ui)
    assert sample["sample"] and ui.display["recovery"]["mode"] == "empty"
    peer = peer_attempts(ui)
    page = lesson.show(ui, "author")
    card = page.locator("[data-python-quick-start]")
    expect(card.locator("[name=preset]")).to_have_value("python-addition")
    card.locator("button[type=submit]").click()
    revision = page.locator("[data-draft-revision]")
    expect(revision).to_have_text("1")
    lesson.refresh(ui)
    assert len(ui.display["drafts"]) == 1 and not slot.exists()
    panel(ui)
    secret(ui.guide, "password", password)
    secret(ui.guide, "repeat", secrets.token_hex(24))
    ui.guide.locator("#recovery-enable").click()
    expect(ui.guide.locator("#recovery-message")).to_be_visible()
    assert ui.step() and ui.display["recovery"]["mode"] == "empty" and not slot.exists()
    assert command(ui, "enable", password)["mode"] == "active"
    initial = current(ui, slot)

    page.bring_to_front()
    form = page.locator('form[data-form-kind="problem"]')
    field = form.locator("[name=description]")
    text = field.input_value().strip() + "\n\n" + lesson.NOTE
    form.locator("[name=title]").fill(lesson.TITLE)
    field.fill(text)
    lesson.refresh(ui)
    assert ui.display["drafts"][0]["dirty"] and slot.read_bytes() == initial
    form.locator("button[type=submit]").click()
    expect(revision).to_have_text("2")
    # No forced refresh, export, or manual backup for this revision.
    saved = current(ui, slot, initial)
    assert ui.display["drafts"][0]["revision"] == 2
    panel(ui)
    expect(ui.guide.locator("#recovery-message")).to_be_visible()
    ui.guide.locator("#recovery").screenshot(path=evidence / "active.png")
    page.bring_to_front()
    field.fill(text + "\n" + UNSAVED)
    lesson.refresh(ui)
    assert ui.display["drafts"][0]["dirty"]
    assert verify_slot(ui, slot, password, text, peer) == saved
    assert not list(ui.downloads.glob("*.zip"))
    return text, saved


def restore(ui, slot, password, text, saved, evidence):
    sample, = lesson.refresh(ui)
    assert sample["sample"] and not ui.display["drafts"] and "teacher" not in ui.profiles
    locked = ui.display["recovery"]
    assert locked["mode"] == "available" and not locked["canRestore"] and not locked["canEnable"]
    assert not locked["count"] and not locked["savedAt"]
    assert lesson.TITLE not in ui.guide.content()
    panel(ui)
    failed = command(ui, "unlock", secrets.token_hex(24))
    assert failed["mode"] == "available" and failed["danger"] and failed["message"]
    assert lesson.refresh(ui) == [sample] and not ui.display["drafts"] and slot.read_bytes() == saved
    # The shelf may be hidden until a teacher page opens. Check the server directly too.
    assert ui.shelf._catalog(ui.faculty_context()[0]) == ([], False)
    opened = command(ui, "unlock", password)
    assert opened["mode"] == "unlocked" and opened["canRestore"] and not opened["canEnable"]
    assert opened["count"] == 1 and opened["savedAt"] and not ui.display["drafts"]
    assert ui.shelf._catalog(ui.faculty_context()[0]) == ([], False)
    for width in (320, 375, 768, 1260):
        ui.guide.set_viewport_size(dict(width=width, height=800))
        ui.guide.emulate_media(color_scheme="dark" if width == 375 else "light")
        assert ui.guide.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        ui.guide.locator("#recovery").screenshot(path=evidence / f"unlocked-{width}.png")

    restored = confirm(ui, "restore", slot)
    assert restored["mode"] == "unlocked" and restored["canEnable"] and not restored["canRestore"]
    assert slot.read_bytes() == saved
    assert lesson.refresh(ui) == [sample] and ui.display["attempts"] == 0 and ui.display["latest"] is None
    peer_row(ui.room, 0)
    draft, = ui.display["drafts"]
    assert draft["title"] == lesson.TITLE and draft["revision"] == 1 and not draft["dirty"]
    ui.guide.locator("#recovery").screenshot(path=evidence / "restored.png")
    ui.guide.locator("#draft-list [data-draft-open]").click()
    assert ui.step()
    editor = ui.pages["author"]
    expect(editor.locator("[data-draft-revision]")).to_have_text("1")
    expect(editor.locator('form[action$="/publish"]')).to_have_count(0)
    expect(editor.locator('form[data-form-kind="problem"] [name=description]')).to_have_value(text)
    student = lesson.show(ui, "student")
    expect(student.locator("article[data-assignment]").filter(has_text=lesson.TITLE)).to_have_count(0)
    lesson.public_only(student.content())

    # A real edit after restore must not replace the original without opt-in.
    editor.bring_to_front()
    form = editor.locator('form[data-form-kind="problem"]')
    form.locator("[name=description]").fill(text + "\n두 수가 모두 음수인 경우도 확인하세요.")
    form.locator("button[type=submit]").click()
    expect(editor.locator("[data-draft-revision]")).to_have_text("2")
    lesson.refresh(ui)
    assert ui.display["recovery"]["mode"] == "unlocked" and slot.read_bytes() == saved
    assert command(ui, "resume")["mode"] == "active"
    current(ui, slot, saved)
    assert command(ui, "save")["current"]
    assert command(ui, "pause")["mode"] == "unlocked" and slot.is_file()
    assert confirm(ui, "delete", slot)["mode"] == "empty"
    assert not slot.exists() and lesson.refresh(ui) == [sample]
    assert [d["title"] for d in ui.display["drafts"]] == [lesson.TITLE]
    assert not list(ui.downloads.glob("*.zip"))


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
        scratch = Path(temp).resolve()
        slot = scratch / "Recovery/current.agrec"
        password = secrets.token_hex(24)
        with trial.running_class(source) as first:
            with trial.windows(first, queue.SimpleQueue(), scratch / "first", headless=True,
                               recovery_folder=slot.parent) as ui:
                assert ui.recovery.vault.folder == slot.parent
                text, saved = author(ui, slot, password, evidence)
                # Drop Chrome and the temporary server without the normal
                # finish flow. The next classroom gets no session object.
                ui.browser.close()
        del ui
        assert all(not p.exists() for p in first["temporary"]) and slot.read_bytes() == saved
        print("Verified encrypted opt-in, automatic revision update and loss of the first classroom.", flush=True)
        with trial.running_class(source) as second:
            with trial.windows(second, queue.SimpleQueue(), scratch / "second", headless=True,
                               recovery_folder=slot.parent) as ui:
                assert ui.recovery.vault.folder == slot.parent
                restore(ui, slot, password, text, saved, evidence)
                lesson.finish(ui)
        assert all(not p.exists() for p in second["temporary"]) and not slot.exists()
    assert not scratch.exists()
    files = ("guide.html", "trial.py", "trial_recovery.py", "trial_storage.py", "trial_vault.py")
    summary = dict(passed=True, synthetic=True, automated=True, production_approved=False,
                   source_sha256={name: sha256((resources / name).read_bytes()).hexdigest() for name in files},
                   explicit_opt_in=True, automatic_saved_revision=2, unsaved_edit_excluded=True,
                   lost_browser_and_classroom=True, wrong_password_rejected=True, student_data_excluded=True,
                   peer_submissions_before=2, peer_submissions_after=0, restored_private=True,
                   restore_and_delete_cancelled_before_confirmation=True, explicit_resume=True,
                   backup_deleted_without_affecting_class=True, temporary_directories_removed=True)
    (evidence / "vault.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("Verified private restore in a fresh class, explicit resume, pause, deletion and session cleanup.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve())
