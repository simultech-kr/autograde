"""Exercise an offline institution restore with two real, differently graded web receipts.

All identities and files are created under a disposable local installation. Never accepts
a data root, a snapshot or a login from an operator.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_first_course import (IMAGE, NUMBER, certificate_flag, create_class, enroll, exercise,
                                first_course_server, permission_setup, publish, setup_roster)
from autograde.platform_bundle import BundleStore


def operations(session, *args, refused=None):
    root = session.paths.root.parent
    result = subprocess.run([sys.executable, "-B", "-m", "autograde.operations_cli", *map(str, args)],
                            cwd=root, env=dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONNOUSERSITE="1"),
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
    data = json.loads(result.stdout)
    assert NUMBER.encode() not in result.stdout and b"RC-" not in result.stdout
    if refused:
        assert result.returncode == 1 and not data["ok"] and data["error"] == refused, data.get("error")
        assert not any(word in result.stdout for word in (b"/Users/", b"AK1-", b"print(", b"Bearer "))
        return
    assert result.returncode == 0 and data["ok"], data.get("error")
    return data["result"]


def snapshot(session, config, directory, count):
    saved = operations(session, "backup", "--config", config, "--destination", directory,
                       "--release-id", "first-course-recovery")
    archive = Path(saved["archive"])
    assert archive.parent == directory and sha256(archive.read_bytes()).hexdigest() == saved["sha256"]
    args = (archive, "--sha256", saved["sha256"])
    checks = operations(session, "verify-backup", *args)["checks"]
    assert checks["external_digest_checked"] and not checks["submission_history_compared"]
    assert checks["submission_receipts"] == count
    return args


def student_login(page, invite, password, version):
    assert page.goto(invite).ok
    form = page.locator("form:has(input[name=student_key])")
    form.locator("[name=student_key]").fill(NUMBER)
    form.locator("[name=password]").fill(password)
    form.locator("button").click()
    reopen = page.get_by_test_id("restore-server-submission")
    expect(reopen).to_contain_text(f"버전 {version}", timeout=20_000)
    later = page.get_by_role("button", name="나중에 선택", exact=True)
    if later.is_visible():
        later.click()
    assert page.url == invite


def teacher_login(page, base, assignment, password, factors):
    # Keep the pre-restore cookies. They must no longer authorize this request.
    assert page.goto(base).ok
    assert urlsplit(page.url).path == "/instructor/login"
    form = page.locator('form[action="/instructor/login"]')
    form.locator("[name=username]").fill("python_teacher")
    form.locator("[name=password]").fill(password)
    form.locator("[name=factor]").fill(next(factors))
    form.locator("button").click()
    page.wait_for_url("**/instructor")
    assert page.goto(base + "/submissions?assignment_id=" + assignment).ok
    latest = page.locator('[data-result-key][data-submitted="yes"]')
    expect(latest).to_have_count(1)
    expect(latest).to_contain_text(NUMBER)
    expect(latest.locator(".result-score-value")).to_have_text("100 / 100점")
    expect(page.locator('a[href^="/instructor/accounts"]')).to_have_count(0)


def receipts(session, assignment, expected):
    store = BundleStore(session.paths.bundles)
    with session.state._connection() as db:
        rows = db.execute("""SELECT r.submission_id, r.source_digest, r.source_path, r.received_at,
                                 g.score, g.max_score, g.result_id, g.published_at
                             FROM bundle_submission_receipts r
                             JOIN bundle_submission_results g USING(submission_id)
                             WHERE r.assignment_id=? ORDER BY r.received_at""", (assignment,)).fetchall()
    assert {r[0] for r in rows} == expected and len(rows) == 2
    assert [r[4] for r in rows] == [60, 100]
    for row, formula in zip(rows, ("print(abs(x + y))", "print(x + y)"), strict=True):
        path = Path(row[2])
        if not path.is_absolute():
            path = session.paths.root / path
        assert path.resolve(strict=True).is_relative_to(session.paths.root)
        assert row[5] == 100 and row[7]
        assert store.get(row[1]).path == path
        with tempfile.TemporaryDirectory(dir=session.paths.root.parent) as work:
            files = store.materialize_directory(row[1], Path(work) / "answer", read_only=False)
            assert (files / "main.py").read_text() == "x, y = map(int, input().split())\n" + formula + "\n"
    return [tuple(row) for row in rows]


def recover(session, backup, directory, *, receipts=2):
    target = session.paths.root
    with session.offline() as config:
        saved = snapshot(session, config, directory, receipts)
        previous = directory / "stopped"
        assert target.parent == directory.parent and not previous.exists()
        target.rename(previous)
        compare = ("--compare-data-root", previous)
        if backup is not None:
            for command, extra in (("rehearse-restore", ()), ("restore", ("--target", target))):
                operations(session, command, *backup, *compare, *extra, refused="submission_history_mismatch")
                assert not target.exists() and not list(target.parent.glob("data.restored-config-*"))
            print("PASS · older backup refused by rehearsal and restore, target untouched", flush=True)
        check = operations(session, "rehearse-restore", *saved, *compare)
        assert check["offline_checks_passed"] and not check["restored"] and not target.exists()
        assert check["checks"]["submission_history_compared"]
        case = operations(session, "restore", *saved, *compare, "--target", target)
        assert case["restored"] and case["snapshot_id"] == check["snapshot_id"]
        assert all(case["checks"][name] for name in ("identity_history_compared", "seat_history_compared",
                                                    "closure_history_compared", "submission_history_compared"))
        assert case["checks"]["submission_receipts"] == receipts and previous.is_dir()


def verify(web):
    with first_course_server(web, IMAGE) as session, sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=True,
            args=[certificate_flag(session.proxy), "--no-proxy-server"]) as browser:
        def isolated():
            ctx = browser.new_context(base_url=session.origin, locale="ko-KR", service_workers="block")
            ctx.set_default_timeout(12_000)
            ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(session.origin + "/")
                      else route.abort())
            return ctx.new_page()

        directory = session.paths.root.parent / "offline"
        directory.mkdir(mode=0o700)
        admin, teacher, student = isolated(), isolated(), isolated()
        base, codes = create_class(admin, session)
        password, factors = permission_setup(admin, session, base, codes, teacher, directory)
        invite = setup_roster(teacher, base, directory)
        secret = enroll(teacher, student, base, invite, directory)
        assignment = publish(teacher, base, directory)
        print("PASS · instructor, MFA, roster, registration and active assignment", flush=True)
        backup = None

        def interrupt():
            nonlocal backup
            with session.offline() as config:
                backup = snapshot(session, config, directory, 1)
            print("PASS · verified first backup after 60/100", flush=True)
            student_login(student, invite, secret, 1)

        ids = exercise(student, invite, assignment, directory, interrupt=interrupt)
        before = receipts(session, assignment, ids)
        print("PASS · server version 1 restored, second submission graded 100/100", flush=True)
        assert teacher.goto(base).ok and urlsplit(teacher.url).path == base
        assert backup
        recover(session, backup, directory)
        assert receipts(session, assignment, ids) == before
        teacher_login(teacher, base, assignment, password, factors)
        student_login(student, invite, secret, 2)
        assert student.goto(invite + "&view=scores&assignment=" + assignment).ok
        result = student.locator(f'article[data-score-assignment="{assignment}"]')
        expect(result.locator("dd").first).to_have_text("100 / 100점")
        expect(result.locator("dd").nth(1)).to_have_text("60 / 100점")
        later = student.get_by_role("button", name="나중에 선택", exact=True)
        if later.is_visible():
            later.click()
        result.get_by_text("복습하러 가기", exact=True).click()
        student.get_by_test_id("restore-server-submission").click()
        expect(student.get_by_test_id("practice-editor-code")).to_have_value(
            "x, y = map(int, input().split())\nprint(x + y)\n", timeout=20_000)
        print("PASS · restored original receipts, code, publication, MFA and two fresh logins", flush=True)
    assert not session.paths.root.exists()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions are required.")
    parser = ArgumentParser()
    parser.add_argument("--web", type=Path, required=True)
    verify(parser.parse_args().web)
