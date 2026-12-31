"""Prove that the selected server can continue a real Python quiz after recovery.

Only disposable classes, localhost listeners, temporary browser profiles and
the preloaded, pinned local Docker image are used. No live data path is accepted.
"""
from __future__ import annotations

from argparse import ArgumentParser, SUPPRESS
from base64 import urlsafe_b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CLI = ("import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); "
       "runpy.run_module('autograde.operations_cli', run_name='__main__')")
STUDENT, PEER = "990001", "990002"


def operate(site, *args, denied=None, receipt=None):
    """Use the CLI in the wheel, in another process with no access to developer imports."""
    run = subprocess.run([sys.executable, "-ISB", "-c", CLI, site, *args], cwd=site.parent,
                         capture_output=True, timeout=90)
    result = json.loads(run.stdout)
    assert run.returncode == (1 if denied else 0) and result["ok"] is (not denied), (
        args[0], result.get("error"), result.get("message"))
    if receipt is not None:
        assert args[0] == "rehearse-restore"
        assert not any(value.encode() in run.stdout for value in (STUDENT, PEER, "draft_", "AK1-", "streak-70", "/Users/"))
        with receipt.open("xb") as stream:
            stream.write(run.stdout)
    if denied:
        assert result["error"] == denied, (args[0], result["error"])
        assert not any(value.encode() in run.stdout for value in (STUDENT, PEER, "draft_", "AK1-", "streak-70"))
        return denied
    return result["result"]


def portal(session, student):
    import demo_python_class as demo
    web, _, _, _, passwords, *_ = session
    client = demo.Browser(web)
    csrf = client.request("/student/api/bootstrap")["result"]["csrf"]
    client.request("/student/api/login", form=dict(student_key=student, password=passwords[student], csrf=csrf))
    return client


def draft(client, scope, expected_code, *, previous=None, peer=False):
    detail = client.request(scope)["result"]
    item, = detail["overview"]["assignments"]
    encoded = urlsafe_b64encode(expected_code).decode().rstrip("=")
    assert encoded not in json.dumps(detail)
    if peer:
        assert detail["student_key"] == PEER and item["practice_draft"] is None
        return
    assert detail["student_key"] == STUDENT and item["practice_draft"] == previous
    endpoint = scope + "/practice-draft"
    common = dict(csrf=detail["csrf"], revision=item["web_submission_revision"])
    if previous is None:
        saved = client.request(endpoint, form=dict(common, action="save", version="none", source=encoded))["result"]
        assert "source" not in saved
        previous = saved["practice_draft"]
    restored = client.request(endpoint, form=dict(common, action="restore", version=previous["version"]))["result"]
    assert restored["practice_draft"] == previous and restored["source"] == encoded
    return previous


def blocked(site, snapshot, previous, target, code, output):
    """Both paths must fail without modifying the latest copy or publishing any data."""
    options = [snapshot["archive"], "--sha256", snapshot["sha256"], "--compare-data-root", previous]
    state = previous / "state.sqlite3"
    before = sha256(state.read_bytes()).digest()
    operate(site, "rehearse-restore", *options, denied=code, receipt=output / (code + ".json"))
    operate(site, "restore", *options, "--target", target, denied=code)
    assert before == sha256(state.read_bytes()).digest() and not target.exists()


def check_erased(paths, course, courses, snapshot, first, saved_source):
    """Check raw pages as well as the newly created backup before removing this drill."""
    import tarfile

    marker = first.encode()
    def has_id(archive):
        with tarfile.open(archive["archive"], "r:gz") as package:
            return any(marker in package.extractfile(item).read() for item in package if item.isfile())

    before = snapshot()
    assert marker in paths.database.read_bytes() and has_id(before)
    preview = courses.privacy_archive_preview(course)
    courses.set_status(course, "archived", expected_state=preview["expected_state"])
    assert courses.archive_status(course)["cleanup_status"] == "complete"
    assert marker not in paths.database.read_bytes() and saved_source not in paths.database.read_bytes()
    assert not has_id(snapshot())


def drill(site, lab, work, output, browser, image):
    import demo_python_class as demo
    import check_score_catalog as quiz
    from check_workbook_portal import open_teacher
    from autograde import python_lab_browser, python_term_import
    from autograde.settings import AppPaths

    install = work / "school"
    config = operate(site, "configure", "--directory", install, "--api-url", "https://127.0.0.1:18080",
                     "--web-url", "https://127.0.0.1:18081", "--runner-image", image)["config"]
    paths = AppPaths(install / "data").ensure()
    page = paths.root / "python-lab" / python_lab_browser.PAGE
    page.parent.mkdir()
    page.write_bytes(python_lab_browser.read_template(lab, packaged=True))
    offline, overlap = quiz.offline_zips(browser, quiz.TEACHING)
    lessons = list(quiz.lessons_from(offline["buffer"]))
    lesson = lessons[1]
    starter = lesson[2]["main.py"].encode()
    saved_source = starter + "# 다음 시간에 이어서 작성합니다.\n".encode()
    with demo._serve_demo(paths, image, "docker") as first_session:
        web, api, course, _, pins, admin, _ = first_session
        teacher, base, errors = open_teacher(first_session, browser)
        url = quiz.review(teacher, base, first_session, offline, overlap, lessons, output)
        token = urlsplit(url).path.rsplit("/", 1)[-1]
        client, assignment, first, partial = quiz.publish_and_submit_first(teacher, first_session, url, lesson)
        receipt = python_term_import.receipt(admin, course, token)
        assert len(receipt) == 3 and [r["published"] for r in receipt] == [None, assignment, None]
        scope = f"/student/api/course/{course}/assignments/{assignment}"
        student = portal(first_session, STUDENT)
        version = draft(student, scope, saved_source)
        draft(portal(first_session, PEER), scope, saved_source, peer=True)
        assert not errors
        teacher.context.close()
    print("First score 60, two hints, private unsent code and three instructor records saved", flush=True)

    vault = work / "vault"
    vault.mkdir(mode=0o700)

    def snapshot():
        snap = operate(site, "backup", "--config", config, "--destination", vault,
                       "--release-id", "quiz-recovery-local")
        assert sha256(Path(snap["archive"]).read_bytes()).hexdigest() == snap["sha256"]
        return snap

    saved = snapshot()
    options = [saved["archive"], "--sha256", saved["sha256"]]
    basic = operate(site, "verify-backup", *options)
    assert basic["checks"]["assignment_history_compared"] is False
    ledger = vault / "closures.json"
    history = operate(site, "export-closure-history", "--config", config, "--output", ledger)
    archived = paths.root.rename(work / "stopped")
    limited = operate(site, "rehearse-restore", *options, "--closure-history", ledger, "--closure-sha256",
                      history["sha256"], receipt=output / "closure-only.json")
    assert limited["access_review_required"] and not limited["checks"]["assignment_history_compared"]
    options.extend(["--compare-data-root", archived])
    trial = operate(site, "rehearse-restore", *options, receipt=output / "rehearsal.json")
    checks = trial["checks"]
    assert not trial["restored"] and not trial["services_started"] and not paths.root.exists()
    assert trial["offline_checks_passed"] and trial["snapshot_id"] == saved["snapshot_id"]
    assert checks["assignments"] == checks["submission_receipts"] == 1
    for check in ("assignment", "submission", "closure", "identity", "seat"):
        assert checks[check + "_history_compared"] is True
    restored = operate(site, "restore", *options, "--target", paths.root)
    assert restored["restored"] and restored["checks"] == checks and restored["snapshot_id"] == saved["snapshot_id"]
    print("CLI snapshot, verification, rehearsal and stopped restore passed", flush=True)

    with demo._serve_demo(paths, image, "docker", restored=(course, pins)) as resumed:
        new_web, new_api, _, _, _, current, _ = resumed
        demo.Browser(new_api, client.authorization).request("/v1/accepted-assignments", expected=(401,))
        expired = demo.Browser(new_web)
        expired.cookie = student.cookie
        expired.request(scope, expected=(401, 403))
        fresh = portal(resumed, STUDENT)
        draft(fresh, scope, saved_source, previous=version)
        draft(portal(resumed, PEER), scope, saved_source, peer=True)
        assert python_term_import.receipt(current, course, token) == receipt
        session = demo.connect(new_web, new_api, course, STUDENT, pins[STUDENT], assignment, starter_source=starter)
        prior = session.request(f"/v1/submissions/{first}/result")["result"]
        assert prior["score"] == partial["score"] and prior["rubric"] == partial["rubric"]
        teacher, base, errors = open_teacher(resumed, browser)
        assert teacher.goto(base + "/assignments/import-term/receipts/" + token).ok
        assert teacher.locator("[data-transfer-receipt]").count() == 1
        outcome = quiz.resubmit_and_check(teacher, base, resumed, lesson, output, session, assignment, first, prior)
        assert not errors
        teacher.context.close()
    print("New login, original receipt, draft isolation, resubmission 100, earlier 60 and CSV passed", flush=True)
    second = snapshot()
    stopped = paths.root.rename(work / "after-resubmission")
    blocked(site, saved, stopped, paths.root, "submission_history_mismatch", output)
    stopped.rename(paths.root)
    with demo._serve_demo(paths, image, "docker", restored=(course, pins)) as third:
        again = third[-2]
        courses = third[1].facade.courses
        again.delete_draft(course, receipt[0]["draft_id"], 1)
        assert python_term_import.receipt(again, course, token)[0] is None
    latest = paths.root.rename(work / "after-deletion")
    blocked(site, second, latest, paths.root, "assignment_history_mismatch", output)
    latest.rename(paths.root)
    check_erased(paths, course, courses, snapshot, first, saved_source)
    return dict(**outcome, checks=checks, raw_submission_id_removed=True, post_archive_backup_scanned=True,
                draft_restored_exactly=True, draft_hidden_from_peer=True,
                previous_browser_session_rejected=True, previous_device_session_rejected=True,
                transfer_receipt_preserved=True, damaged_history_refused=[
                    "submission_history_mismatch", "assignment_history_mismatch"],
                repeated_on=["rehearse-restore", "restore"], synthetic=True, loopback=True,
                teacher_drafts_before_restore=2, teacher_drafts_after_restore=2, browser=browser.version,
                grading=image, production_approved=False, backend="wheel", trial=True)


def guest(site, lab, output):
    sys.path[:0] = [str(site), str(ROOT / "scripts"), str(HERE)]
    from autograde import backup_integrity, restore_students
    from playwright.sync_api import sync_playwright
    from faculty_live import IMAGE

    assert all(Path(module.__file__).resolve().is_relative_to(site) for module in (backup_integrity, restore_students))
    assert not os.environ.get("DOCKER_HOST") and subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        text=True, timeout=10).strip().startswith("unix:///")
    subprocess.run(["docker", "image", "inspect", IMAGE], check=True, timeout=15, stdout=subprocess.DEVNULL)
    output.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="ag-quiz-drill-") as tmp, sync_playwright() as pw:
        work = Path(tmp).resolve()
        with pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True) as browser:
            result = drill(site, lab, work, output, browser, IMAGE)
    assert not work.exists()
    result["temporary_class_removed"] = True
    (output / "check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check(server, wheels, output, target=45):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_bicycle_institution as installer
    if target == 46:
        import build_fast_classroom as release
    else:
        import build_quiz_recovery_institution as release

    output.mkdir(mode=0o700)
    results = {}
    for edition in release.ARCHIVES:
        data, lab, pin = release.read_verified(server, edition)
        with TemporaryDirectory() as temp:
            archive = Path(temp).resolve() / (edition + ".tar.gz")
            archive.write_bytes(data)
            with installer.installed_site(installer.builder(), archive, wheels) as (site, _):
                resource = site.parent / "Autograde-Python-Lab.zip"
                resource.write_bytes(lab)
                subprocess.run([sys.executable, "-IB", __file__, "--guest", site, resource, output / edition],
                               cwd=site.parent, timeout=350, check=True)
        results[edition] = json.loads((output / edition / "check.json").read_bytes())
        if target == 46:
            record = dict(results[edition], release=release.VERSION, archive=pin)
            (output / edition / "check.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(edition, pin, flush=True)
    assert results["standard"] == results["google"]


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 with assertions enabled")
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path)
    parser.add_argument("--target", type=int, choices=(45, 46), default=45)
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--guest", nargs=2, type=Path, help=SUPPRESS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.guest:
        guest(*args.guest, args.output.absolute())
    elif args.server and args.wheelhouse:
        check(args.server.absolute(), args.wheelhouse.resolve(strict=True), args.output.absolute(), args.target)
    else:
        parser.error("Provide --server and --wheelhouse.")
