"""Verify an actual Mac trial's edited semester export in a fresh institutional classroom.

Use Python 3.12 with Playwright, Chrome, Docker and a verified local Apple Silicon
trial. The Mac session runs with its own Python in a separate process so it can
never import the destination server's code. Only synthetic classes are created.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import plistlib
import queue
import runpy
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
try:
    import check_mac_trial_term as mac
    import check_python_term_transfer as transfer
finally:
    sys.path.pop(0)


def export(root, scratch, image):
    """Run only in the Mac trial's private interpreter."""
    app = root / "Autograde Python.app/Contents"
    resources = app / "Resources"
    source = root / ".runtime/Autograde-Institution-Python/source"
    sys.path.insert(0, str(resources))
    import trial

    assert trial.RESOURCES == resources and trial.IMAGE == image
    trial.verify_source(source)
    trial.verify_web(source)
    trial.docker_check()
    sys.path[:0] = [str(source / p) for p in ("src", "scripts", "tests/isolated")]
    with trial.running_class(source) as room:
        with trial.windows(room, queue.SimpleQueue(), scratch / "downloads", headless=True) as ui:
            mac.panel(ui)
            guide = ui.guide
            normal = guide.evaluate("({width: innerWidth, height: innerHeight})")
            guide.set_viewport_size({"width": 320, "height": 800})
            steps = guide.locator("#term-transfer")
            toggle = steps.locator("summary")
            expect(toggle).to_have_text("저장한 학기 ZIP을 학교 수업으로 옮기는 방법")
            expect(steps.locator("ol")).to_be_hidden()
            toggle.focus()
            toggle.press("Enter")
            expect(steps.locator("ol")).to_be_visible()
            expect(steps.locator("li")).to_have_count(3)
            for text in ("학생에게 보내지 마세요", "교과목과 분반", "비공개 초안"):
                expect(steps).to_contain_text(text)
            assert guide.evaluate("document.documentElement.scrollWidth <= innerWidth")
            toggle.press("Space")
            expect(steps.locator("ol")).to_be_hidden()
            guide.set_viewport_size(normal)
            archive, _ = mac.save(ui, scratch)
            data = archive.read_bytes()
            mac.lesson.finish(ui)
    assert all(not p.exists() for p in room["temporary"])
    assert archive.read_bytes() == data
    assert all(Path(m.__file__).resolve().is_relative_to(source / "src") for k, m in sys.modules.items()
               if k == "autograde" or k.startswith("autograde."))
    archive.rename(scratch / "instructor.zip")


def mac_zip(root, scratch, image):
    local = root / ".local"
    python = local / "venv/bin/python"
    assert python.resolve(strict=True) == local / "python/bin/python3.12"
    env = {k: os.environ[k] for k in ("HOME", "USER", "TMPDIR", "LOGNAME", "LANG", "LC_CTYPE",
                                     "DOCKER_CONTEXT", "DOCKER_HOST") if k in os.environ}
    env["PATH"] = (f"{local}/nginx/commands:{local}/bin:/usr/local/bin:"
                   "/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    command = ("import runpy,sys;from pathlib import Path;"
               "runpy.run_path(sys.argv[1])['export'](Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])")
    subprocess.run([python, "-IB", "-c", command, Path(__file__).resolve(), root, scratch, image],
                   env=env, check=True)
    return (scratch / "instructor.zip").read_bytes()


def check_drafts(admin, course, documents, items, expected):
    """Compare stored problem, private tests and all uploaded bytes to the original export."""
    drafts = admin.list_drafts(course)
    assert len(drafts) == len(expected)
    assert {d["title"] for d in drafts} == {documents[i]["title"] for i in expected}
    with admin.state._connection() as db:
        for table in ("instructor_assignment_jobs", "bundle_assignment_releases",
                      "platform_assignment_acceptances", "bundle_submission_requests"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
        for index, dates in expected.items():
            doc = documents[index]
            draft, = [d for d in drafts if d["title"] == doc["title"]]
            assert not draft["latest_check"] and not draft["published_assignment_id"]
            assert draft["revision"] == 1 and draft["visibility"] == "draft"
            for name, value in doc.items():
                if name not in ("opens_at", "due_at"):
                    assert draft[name] == value, name
            actual = tuple(datetime.fromisoformat(draft[k]) if draft[k] else None for k in ("opens_at", "due_at"))
            assert actual == dates
            rows = db.execute("SELECT role, archive FROM instructor_assignment_uploads WHERE draft_id=?",
                              (draft["draft_id"],)).fetchall()
            assert {role: sha256(data).hexdigest() for role, data in rows} == items[index]["uploads"]


def receive(browser, session, data):
    with ZipFile(BytesIO(data)) as z:
        items = json.loads(z.read("manifest.json"))["items"]
        docs = [json.loads(z.read(f"{i}/problem.json")) for i in range(len(items))]
    custom, = [i for i, item in enumerate(items) if "lesson" not in item]
    skipped, = [i for i, item in enumerate(items) if item.get("lesson") == "10-summary"]
    assert docs[custom]["title"] == mac.lesson.TITLE and mac.lesson.NOTE in docs[custom]["description"]
    assert docs[skipped]["opens_at"] and docs[skipped]["due_at"]
    course, admin = session[2], session[5]
    page, base, errors = transfer.open_import(browser, session)
    form = page.locator("form[data-term-import]")
    submit = form.locator("[type=submit]")
    receipt = page.locator("[data-transfer-receipt]")
    links = receipt.locator('a[href*="/drafts/"]')
    selected = sorted(set(range(3)) - {skipped})
    expected = {}

    def preview():
        form.locator("[name=file]").set_input_files(dict(name="instructor.zip", mimeType="application/zip",
                                                         buffer=data))
        form.locator("[data-term-preview]").click()
        expect(form.locator("[data-term-entry]")).to_have_count(3)
        expect(form.locator("[data-term-item]:disabled")).to_have_count(len(expected))
        expect(submit).to_be_disabled()
        check_drafts(admin, course, docs, items, expected)

    def confirm(count):
        form.locator("[name=confirmed]").check()
        submit.click()
        expect(links).to_have_count(count)
        assert page.reload().ok
        expect(links).to_have_count(count)
        check_drafts(admin, course, docs, items, expected)

    preview()
    form.locator(f'[data-term-item="{skipped}"]').uncheck()
    expect(form.locator("[name=selection]")).to_have_value(",".join(map(str, selected)))
    start = datetime(datetime.now(mac.KST).year + 1, 4, 6, 9, tzinfo=mac.KST)
    end = start + timedelta(hours=2)
    form.locator("[data-week-toggle]").check()
    form.locator("#week-open").fill(start.strftime("%Y-%m-%dT%H:%M"))
    form.locator("#week-due").fill(end.strftime("%Y-%m-%dT%H:%M"))
    form.locator("[data-week-build]").click()
    row = form.locator(f'[data-week-row="{selected[1]}"]')
    row.get_by_role("button", name="여기부터 1주 미루기").click()
    expected = {selected[0]: (start, end), selected[1]: (start + timedelta(weeks=2), end + timedelta(weeks=2))}
    confirm(2)
    links.nth(selected.index(custom)).click()
    problem = page.locator('form[data-form-kind="problem"]')
    expect(problem.locator("[name=title]")).to_have_value(mac.lesson.TITLE)
    expect(problem.locator("[name=description]")).to_have_value(docs[custom]["description"])
    assert urlsplit(page.url).path.startswith(urlsplit(base).path + "/drafts/")
    print("Imported only the two selected drafts with new KST dates and verified the edited problem", flush=True)

    # Only the skipped lesson is eligible on a second visit. Import it without
    # new dates and confirm that neither the old schedule nor duplicate rows survive.
    assert page.goto(base + "/assignments/import-term").ok
    preview()
    expect(form.locator("[name=selection]")).to_have_value(str(skipped))
    expected[skipped] = (None, None)
    confirm(1)
    assert page.goto(base + "/assignments/import-term").ok
    preview()
    assert not errors
    page.context.close()


def check(root, evidence, image, wheel):
    evidence.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="ag-mac-transfer-") as temp:
        data = mac_zip(root, Path(temp).resolve(), image)
    assert not Path(temp).exists()
    server = (wheel or ROOT / "src").resolve(strict=True)
    assert (server / "autograde/python_term_import.py").is_file()
    sys.path.insert(0, str(server))
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](image) as session, sync_playwright() as pw:
        destination = session[5].paths.root
        with pw.chromium.launch(channel="chrome", headless=True) as browser:
            receive(browser, session, data)
    assert not destination.exists()
    loaded = [Path(m.__file__).resolve() for k, m in sys.modules.items()
              if k == "autograde" or k.startswith("autograde.")]
    assert loaded and all(p.is_relative_to(server) for p in loaded)
    version = plistlib.loads((root / "Autograde Python.app/Contents/Info.plist").read_bytes())["CFBundleShortVersionString"]
    report = dict(passed=True, synthetic=True, production_approved=False, mac_version=version,
                  source_manifest_sha256=sha256((root / ".runtime/Autograde-Institution-Python/source/"
                                                ".autograde-source-manifest.json").read_bytes()).hexdigest(),
                  institution_import_sha256=sha256((server / "autograde/python_term_import.py").read_bytes()).hexdigest(),
                  institution_modules=len(loaded), extracted_wheel=bool(wheel), exported_sha256=sha256(data).hexdigest(),
                  source_scores=[60, 100], imports=[2, 1], instructor_edits=True, role_archives=9,
                  weekly_rescheduled=2, old_schedule_cleared=1, duplicates_blocked=3, private_drafts=3,
                  automatic_jobs=0, published=0, submissions_imported=0, temporary_classrooms_removed=True)
    (evidence / "handoff.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified edited Mac ZIP, original role files, private drafts, schedule reset and no duplicate import")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True, help="Installed portable Mac trial folder")
    parser.add_argument("--evidence", type=Path, required=True, help="New result directory")
    parser.add_argument("--image", required=True, help="Pinned Linux ARM64 Python image of this Mac trial")
    parser.add_argument("--wheel", type=Path, help="Extracted institutional wheel directory (default: repository src)")
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or os.geteuid() == 0:
        parser.error("Run as a standard user with python3.12 -IB and assertions enabled.")
    os.umask(0o077)
    check(args.prepared.resolve(strict=True), args.evidence.absolute(), args.image, args.wheel)
