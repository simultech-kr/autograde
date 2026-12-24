"""Exercise a native quit request and two real Chrome losses in one synthetic Mac class."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import queue
import sys
import tempfile
from threading import Timer
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from check_mac_trial_authoring import NOTE, TITLE, refresh, show
    from check_mac_trial_drafts import backup, draft_state
finally:
    sys.path.pop(0)


def private_draft(ui):
    sample, = refresh(ui)
    assert sample["sample"] and sample["ready"] and not ui.display["drafts"]
    page = show(ui, "author")
    card = page.locator("[data-python-quick-start]")
    expect(card.locator("[name=preset]")).to_have_value("python-addition")
    card.locator("button[type=submit]").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    form = page.locator('form[data-form-kind="problem"]')
    field = form.locator("[name=description]")
    text = field.input_value().strip() + "\n\n" + NOTE
    form.locator("[name=title]").fill(TITLE)
    field.fill(text)
    form.locator("button[type=submit]").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("2")
    draft_state(ui, sample, 2, dirty=False, saved=False)
    return page.url, text


def reopen(ui, url, text):
    ui.guide.locator("[data-draft-open]").click()
    assert ui.step()
    page = ui.pages["author"]
    assert urlsplit(page.url).path == urlsplit(url).path
    expect(page.locator("[data-draft-revision]")).to_have_text("2")
    form = page.locator('form[data-form-kind="problem"]')
    expect(form.locator("[name=title]")).to_have_value(TITLE)
    expect(form.locator("[name=description]")).to_have_value(text)
    expect(page.locator("[data-student-preview-link]")).to_have_count(0)


def exercise(trial, room, downloads, evidence):
    windows = trial.windows
    commands = queue.SimpleQueue()
    opened, browsers, events, failures, timeouts = [], [], [], [], []
    sequence = ["READY", "EXIT_REVIEW", "PAUSED", "REOPENING", "READY", "PAUSED", "REOPENING", "READY"]
    url = text = path = digest = None

    @contextmanager
    def observe(*args, **kwargs):
        with windows(*args, **kwargs) as ui:
            assert ui.room is room and ui.commands is commands and ui.downloads == downloads
            opened.append(ui)
            browsers.append(ui.browser)
            yield ui

    def drive(line):
        nonlocal url, text, path, digest
        event, _, value = line.partition(" ")
        if event == "PROGRESS":
            return
        events.append(event)
        assert events == sequence[:len(events)], events
        ui = opened[-1]
        if event == "PAUSED":
            assert value.isdigit() and 0 < int(value) <= 300
            timeouts.append(int(value))
            assert all(p.exists() for p in room["temporary"])
            assert ui.browser is None and ui.guide is None and not ui.profiles and not ui.pages
            assert not ui.shelf.editors and ui.term.pending is None
            commands.put("show")
        elif event == "EXIT_REVIEW":
            expect(ui.guide.locator("#ending")).to_be_visible()
            expect(ui.guide.locator("#draft-warning")).to_contain_text("초안 1개")
            ui.guide.screenshot(path=evidence / "quit-review.png", full_page=True)
            ui.guide.locator("#cancel-finish").click()
            expect(ui.guide.locator("#ending")).to_be_hidden()
            assert not list(downloads.glob("*"))
            for profile in ui.profiles.values():
                for page in list(profile.pages):
                    page.close()
            assert ui.browser.is_connected() and not any(profile.pages for profile in ui.profiles.values())
        elif event == "READY":
            if len(opened) == 1:
                url, text = private_draft(ui)
                commands.put("review-exit")
                return
            assert browsers[-2] != ui.browser and not browsers[-2].is_connected()
            expect(ui.guide.locator("#feedback")).to_contain_text("같은 수업")
            sample, = ui.display["assignments"]
            assert sample["sample"]
            draft_state(ui, sample, 2, dirty=False, saved=len(opened) == 3)
            if len(opened) == 2:
                assert not list(downloads.glob("*"))
                ui.guide.screenshot(path=evidence / "private-draft.png", full_page=True)
                reopen(ui, url, text)
                path = backup(ui, downloads, sample, url, 2, text)
                digest = sha256(path.read_bytes()).digest()
                ui.browser.close()
                assert not ui.browser.is_connected()
            else:
                assert list(downloads.glob("*")) == [path] and sha256(path.read_bytes()).digest() == digest
                expect(ui.guide.locator("#draft-warning")).to_be_empty()
                ui.guide.screenshot(path=evidence / "retained-backup.png", full_page=True)
                ui.guide.locator("#finish").click()
                ui.guide.locator("#confirm-finish").click()

    def fail(exc):
        failures.append(exc)
        commands.put("finish")

    def report(line):
        if not failures:
            try:
                drive(line)
            except Exception as exc:
                # The production loop handles lost browser pipes. Surface test
                # failures outside that loop, even if the last page just closed.
                fail(exc)

    deadline = Timer(90, fail, args=(TimeoutError("Trial recovery exceeded 90 seconds"),))
    deadline.start()
    try:
        with patch.object(trial, "windows", observe), patch.object(trial, "report", report):
            trial.run_portals(room, commands, downloads, headless=True)
    finally:
        deadline.cancel()
        deadline.join()
        if failures:
            raise failures[0]
    assert events == sequence and len(opened) == 3
    assert opened[-1].display["stage"] == "closing"
    assert all(not browser.is_connected() for browser in browsers)
    return path, events, timeouts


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
        with trial.running_class(source) as room:
            path, events, timeouts = exercise(trial, room, downloads, evidence)
        assert path.is_file() and all(not p.exists() for p in room["temporary"])
    assert not downloads.exists()
    report = dict(passed=True, synthetic=True, local=True, production_approved=False,
                  application_sha256=sha256((resources / "trial.py").read_bytes()).hexdigest(),
                  events=events, pause_seconds=timeouts, private_draft_revision=2,
                  quit_cancelled=True, last_page_recovered=True, browser_disconnect_recovered=True,
                  explicit_backups=1, backup_preserved=True, confirmed_exit=True, temporary_directories_removed=True)
    (evidence / "recovery.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Verified quit review, two Chrome recoveries, one private backup and classroom cleanup.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve())
