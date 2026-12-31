"""Exercise the exact reviewed installer on an isolated Apple Silicon host with synthetic accounts."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_course_readiness_install as lesson
import check_operations_candidate as release
import installed_google_connection
import installed_report_progress as progress
from scripts.qa_files import _cli_path, _read

kit = lesson.kit
BOARD = "/instructor/operations"
HISTORY = lesson.STATUS + "/history"
EXPIRY = "[external.certificate_expiring]"
EXAMPLE = "[validation.python_passed]"
BASIC = "[validation.image_only]"


def _history(app, admin, teacher, total):
    history = admin.request(HISTORY).decode()
    assert "수업 준비 점검 이력" in history and f"최근 점검 {total}건" in history
    assert f'href="{HISTORY}.txt"' in history
    text = admin.request(HISTORY + ".txt").decode()
    summary = admin.request(BOARD + "/status")["overview"]["support_text"]
    diagnostics = admin.request(BOARD + "/diagnostics.json")
    identity = diagnostics["installation"]
    assert identity["state"] == "matched"
    assert identity["fingerprint"] == app.release.rsplit("-", 1)[1]
    assert identity["fingerprint"] in summary and "설치 기록" in summary
    assert all(EXPIRY in data for data in (summary, history, text))
    assert all(EXAMPLE in data and "Python 예제 채점 요청" in data for data in (history, text))
    assert text.count(EXPIRY) == total and text.count(EXAMPLE) == 1
    if total == 1:
        assert EXAMPLE in summary and BASIC not in summary
    else:
        assert "직전 점검과 비교" in history and "점검 범위 변경" in history
        assert BASIC in summary and EXAMPLE not in summary
        assert BASIC in history and text.index(BASIC) < text.index(EXAMPLE)
    for item in (summary, text):
        assert not any(value in item for value in (str(app.stage), "127.0.0.1", "://",
                        admin.cookie, teacher.cookie, progress.DRAFT, progress.TITLE))
    for path in (HISTORY, HISTORY + ".txt", BOARD + "/diagnostics.json"):
        teacher.request(path, expected=(403,))
    assert admin.request(HISTORY + ".txt").decode() == text
    app.log.update(history_count=total, history_download=True, history_read_only=True,
                   history_teacher_denied=True, support_fingerprint=identity["fingerprint"],
                   release_name_registered=bool(identity["release"]), certificate_reason=True)


def _basic(admin, demo):
    """Wait for the actual cooldown. A basic check cannot imply another grade."""
    status = lesson.STATUS + "/status"
    report = admin.request(status)
    assert not report["checking"] and 0 <= report["retry_after_seconds"] <= 30
    if report["retry_after_seconds"]:
        time.sleep(report["retry_after_seconds"])
    fields = dict(csrf=demo["field"](admin.request(BOARD), "csrf"))
    assert admin.request(lesson.STATUS, form=fields, expected=(303,)) == BOARD + "#classroom-readiness"
    until = time.monotonic() + 60
    while True:
        latest = admin.request(status)
        if not latest["checking"] and latest["checked_at"] != report["checked_at"]:
            break
        assert time.monotonic() < until
        time.sleep(.3)
    checks = {item["id"]: item for item in latest["checks"]}
    assert all(checks[key]["state"] == "ok" for key in ("next", "portal", "validation", "exports", "workers"))
    assert checks["validation"]["reasons"] == ["image_only"]


def _classroom(app):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    owner, faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.install()
    if app.log["google_available"]:
        app.log["google_connection"] = installed_google_connection.exercise(app)
        print("Verified isolated Google sign-in and Classroom consent", flush=True)
    app.accounts(owner, faculty)
    with app.serving():
        admin, teacher, base, course = lesson._section(app, demo, owner, faculty)
        assert "최근 점검 0건" in admin.request(HISTORY).decode()
        lesson._check(app, demo, admin, teacher, base)
        _history(app, admin, teacher, 1)
        print("Verified history and support summary", flush=True)
        app.log.update(progress.check(app, demo, admin, teacher, base, course))
        print("Verified submissions and report versions", flush=True)
        _basic(admin, demo)
        _history(app, admin, teacher, 2)
        app.log["history_scope_change"] = True
        print("Verified second check and history download", flush=True)
    app.backup(0, receipts=2)
    app.log.update(backup_receipts=2, stopped=True)


def run(args):
    root, proof = release.checked(args.media, current=True)
    dest = args.output
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
            or dest.parent.resolve(strict=True) != dest.parent or os.path.lexists(dest)
            or dest.parent.stat().st_uid != os.getuid() or dest.parent.stat().st_mode & 0o077
            or dest.is_relative_to(args.offline.resolve())):
        raise ValueError("A new private Mac test directory is required")
    args.image = lesson.IMAGE
    args.archive = root / "portal" / f"Autograde-Portal-{args.operator}.zip"
    edition = proof["editions"][args.operator]
    args.sha256 = edition["zip_sha256"]
    if args.switch:
        import installed_operations_switch as switch
        switch_proof = switch.prepare(args, proof)
    lesson.RunnerImageAvailabilityChecker().check(lesson.normalize_runner_image(args.image))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(dest, args.media, mac_grading=True) as (stage, log):
        app = kit.Installation(stage, args, log)
        assert log["google_available"] is (args.operator == "google")
        if args.switch:
            log.update(switch_proof)
            switch.run(app, args, log, _history)
            assert switch.tool.pack(args.media / switch.tool.FOLDER, check=True)[0] == log["maintenance_sha256"]
        else:
            assert log["source_commit"] == release.REVISION and log["wheel_sha256"] == edition["wheel_sha256"]
            assert sha256(_read(app.source / ".autograde-source-manifest.json", 1 << 20)).hexdigest() == edition["manifest_sha256"]
            _classroom(app)
        assert release.checked(args.media, current=True) == (root, proof)
        log.update(passed=True, synthetic=True, local_https=True, production_approved=False, bytes=lesson._size(stage))
    result = json.loads(_read(dest / "summary.json", 65536))
    if result["scratch_removed"]:
        assert result == dict(log, scratch_removed=True) and not os.path.lexists(stage)
    else:
        assert result == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert lesson._size(stage) == 0 and all(p.is_dir() and not p.is_symlink() for p in stage.rglob("*"))
    print("Verified", args.operator, release.REVISION[:12], flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--switch", action="store_true", help="Test a two-student upgrade and rollback")
    cli.add_argument("--operator", choices=lesson.packages.EDITIONS, required=True)
    for name in ("media", "offline", "output"):
        cli.add_argument("--" + name, type=_cli_path, required=True)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Run with Python 3.12 -IB on the dedicated Apple Silicon test host.")
    os.umask(0o077)
    try:
        run(args)
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
