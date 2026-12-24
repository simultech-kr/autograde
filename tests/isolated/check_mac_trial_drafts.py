"""Verify opt-in private draft backup and recovery in two disposable Mac classes."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import plistlib
from pathlib import Path
import queue
import sys
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect

# Isolated Python (-IB) omits the directory containing this script.
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from check_mac_trial_authoring import NOTE, STARTER, TITLE, finish, public_only, refresh, restore, show
finally:
    sys.path.pop(0)


def draft_state(ui, sample, revision, *, dirty, saved):
    assert refresh(ui) == [sample]
    assert ui.display["selected"] == sample["token"] and ui.display["attempts"] == 0
    draft, = ui.display["drafts"]
    assert draft["token"] and draft["revision"] == revision
    assert draft["dirty"] is dirty and draft["saved"] is saved
    if revision >= 2:
        assert draft["title"] == TITLE
    public_only(json.dumps(draft, ensure_ascii=False))
    assert not ui.profiles["guide"].cookies()
    button = ui.guide.locator("[data-draft-save]")
    expect(button).to_be_visible()
    expect(ui.guide.locator("#draft-list .draft-state")).to_contain_text(
        "ZIP 보관 완료" if saved else "ZIP 미보관")
    if dirty:
        expect(button).to_be_disabled()
    elif not saved:
        expect(button).to_be_enabled()


def check_archive(file, draft_url, description):
    # This is a teacher-only importable ZIP, never a student download or class snapshot.
    assert file.is_file() and not file.is_symlink()
    with ZipFile(file) as archive:
        assert archive.testzip() is None
        assert sorted(archive.namelist()) == [
            "document.json", "download-info.json", "grading.zip", "negative.zip", "solution.zip", "starter.zip"]
        assert json.loads(archive.read("download-info.json")) == {
            "origin": "web", "unavailable": {}, "assignment_id": None,
            "draft_id": urlsplit(draft_url).path.rsplit("/", 1)[1],
        }
        document = json.loads(archive.read("document.json"))
        assert document["title"] == TITLE and document["description"] == description
        assert document["language"] == "python" and document["negative_score"] == 60
        assert [test["public"] for test in document["tests"]] == [True, False]
        assert document["tests"][1]["input"] == "-10 1\n"
        for role, line in (("starter", STARTER), ("solution", "print(x + y)"), ("negative", "print(abs(x + y))")):
            with ZipFile(BytesIO(archive.read(role + ".zip"))) as source:
                assert line in source.read("main.py").decode("utf-8")
    # Exercise the actual importer without writing a draft to the source class.
    from autograde.assignment_admin import _read_assignment_archive
    restored, _ = _read_assignment_archive(file.read_bytes())
    assert restored == document


def backup(ui, downloads, sample, url, revision, text):
    existing = set(downloads.glob("*.zip"))
    ui.guide.bring_to_front()
    ui.guide.locator("[data-draft-save]").click()
    assert ui.step()
    draft_state(ui, sample, revision, dirty=False, saved=True)
    file, = set(downloads.glob("*.zip")) - existing
    check_archive(file, url, text)
    return file


def edit_and_export(ui, downloads, evidence):
    sample, = refresh(ui)
    assert sample["sample"] and sample["ready"] and not ui.display["drafts"]
    page = show(ui, "author")
    card = page.locator("[data-python-quick-start]")
    expect(card.locator("[name=preset]")).to_have_value("python-addition")
    card.locator("button[type=submit]").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    url = page.url
    form = page.locator('form[data-form-kind="problem"]')
    description = form.locator("[name=description]")
    text = description.input_value().strip() + "\n\n" + NOTE
    form.locator("[name=title]").fill(TITLE)
    description.fill(text)
    draft_state(ui, sample, 1, dirty=True, saved=False)
    ui.guide.bring_to_front()
    ui.guide.screenshot(path=evidence / "unsaved.png", full_page=True)
    ui.guide.locator("#finish").click()
    expect(ui.guide.locator("#confirm-finish")).to_be_visible()
    expect(ui.guide.locator("#draft-warning")).to_contain_text("수정 중인 초안")
    ui.guide.screenshot(path=evidence / "finish-warning.png", full_page=True)
    ui.guide.locator("#cancel-finish").click()
    assert ui.step()
    expect(ui.guide.locator("#confirm-finish")).to_be_hidden()
    expect(description).to_have_value(text)
    page.bring_to_front()
    form.locator("button[type=submit]").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("2")
    draft_state(ui, sample, 2, dirty=False, saved=False)
    page.close()
    listing = show(ui, "drafts")
    assert listing.context == page.context
    expect(listing.locator("body")).to_contain_text(TITLE)
    draft_state(ui, sample, 2, dirty=False, saved=False)
    ui.guide.bring_to_front()
    ui.guide.locator("[data-draft-open]").click()
    assert ui.step()
    reopened = ui.pages["author"]
    assert reopened != page and reopened.context == listing.context
    assert urlsplit(reopened.url).path == urlsplit(url).path
    expect(reopened.locator("[data-draft-revision]")).to_have_text("2")
    second = reopened.locator('form[data-form-kind="problem"]')
    expect(second.locator("[name=description]")).to_have_value(text)
    expect(reopened.locator("[data-student-preview-link]")).to_have_count(0)
    assert not list(downloads.glob("*"))
    print("Dirty editor protected, cancellation preserved input, private editor reopened", flush=True)
    first = backup(ui, downloads, sample, url, 2, text)
    original = first.read_bytes()
    new_text = text + "\n\n음수와 양수를 한 개씩 입력하는 경우도 확인하세요."
    reopened.bring_to_front()
    second.locator("[name=description]").fill(new_text)
    second.locator("button[type=submit]").click()
    expect(reopened.locator("[data-draft-revision]")).to_have_text("3")
    draft_state(ui, sample, 3, dirty=False, saved=False)
    assert list(downloads.glob("*")) == [first]
    ui.guide.bring_to_front()
    ui.guide.screenshot(path=evidence / "revision-changed.png", full_page=True)
    latest = backup(ui, downloads, sample, url, 3, new_text)
    assert latest != first and first.read_bytes() == original
    assert latest.name.startswith("교수자용-") and "-v3-" in latest.name
    assert set(downloads.glob("*")) == {first, latest}
    expect(ui.guide.locator("#draft-warning")).to_be_empty()
    ui.guide.screenshot(path=evidence / "backed-up.png", full_page=True)
    # Change another window between presentation and confirmation, before
    # regular polling. The old confirmation must not destroy the new edits.
    ui.guide.locator("#finish").click()
    field = second.locator("[name=description]")
    field.fill(new_text + "\n변경 중")
    ui.guide.locator("#confirm-finish").click()
    assert ui.step()
    expect(ui.guide.locator("#draft-warning")).to_contain_text("수정 중인 초안")
    expect(field).to_have_value(new_text + "\n변경 중")
    ui.guide.locator("#cancel-finish").click()
    field.fill(new_text)
    draft_state(ui, sample, 3, dirty=False, saved=True)
    # A moved file can no longer be vouched for at its recorded location.
    relocated = latest.rename(latest.with_name("recovered.zip"))
    draft_state(ui, sample, 3, dirty=False, saved=False)
    expect(ui.guide.locator("#draft-warning")).not_to_be_empty()
    print("Saved two distinct private backup revisions without publishing or overwriting", flush=True)
    return relocated, url, new_text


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
                latest, url, text = edit_and_export(ui, downloads, evidence)
                finish(ui)
        assert latest.is_file() and all(not path.exists() for path in room["temporary"])
        with trial.running_class(source) as clean:
            with trial.windows(clean, queue.SimpleQueue(), downloads, headless=True) as ui:
                assert not ui.display["drafts"]
                restore(ui, latest, url, text)
                sample, = refresh(ui)
                draft_state(ui, sample, 1, dirty=False, saved=False)
                draft, = ui.display["drafts"]
                assert draft["title"] == TITLE
                finish(ui)
        assert latest.is_file() and all(not path.exists() for path in clean["temporary"])
    assert not downloads.exists()
    summary = dict(passed=True, release="R" + plistlib.loads((resources.parent / "Info.plist").read_bytes())["CFBundleShortVersionString"], synthetic=True, local=True, production_approved=False,
                   source_manifest_sha256=sha256((source / ".autograde-source-manifest.json").read_bytes()).hexdigest(),
                   application_sha256=sha256((resources / "trial.py").read_bytes()).hexdigest(),
                   drafts_sha256=sha256((resources / "trial_drafts.py").read_bytes()).hexdigest(),
                   guide_sha256=sha256((resources / "guide.html").read_bytes()).hexdigest(),
                   dirty_export_disabled=True, cancellation_preserved_input=True, closed_editor_reopened=True,
                   revisions=[2, 3], explicit_backups=2, older_backup_preserved=True, no_publication=True,
                   stale_confirmation_prevented=True, moved_file_detected=True,
                   restored_after_cleanup=True, private_reimport=True, temporary_directories_removed=True)
    (evidence / "drafts.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("Verified unpublished draft recovery across temporary classroom cleanup")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve())
