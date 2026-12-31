"""Install a sealed first-class portal on Apple Silicon and teach through local HTTPS."""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import subprocess
import sys
import traceback
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_installed_shared_seat as seat
from check_rubric_installation import Installation, ROOT, _login, _open_section, _assignment_admin
from institution_capacity import _connect
import first_class_publications as trial
import plistlib
from scripts.qa_files import _cli_path, _read
from autograde.python_workshop import build_workshop, QUICK_START



PIN = "4747ec622bb756fcd5391c8da16613780ce51394ad47582c83a13c3fb13a619b"
REV = "7b9bba1fb0d4"


def verify_status(app, expected):
    def stamp():
        return [(p.relative_to(app.root).as_posix(), p.stat().st_mtime_ns, p.stat().st_ino)
                for p in sorted((app.root / "data").rglob("*"))]

    before = None if expected == "service-active" else stamp()
    result = app.invoke("setup-status")
    assert result == dict(first_admin=expected, next_step={
        "create": "init-admin", "resume": "init-admin", "ready": "start",
        "service-active": "status"}[expected], will_change=False)
    assert before is None or before == stamp()
    app.log.setdefault("first_admin", []).append(expected)
    print("first admin", expected, flush=True)


def premature_start(app):
    service = plistlib.loads((app.root / "services/autograde.plist").read_bytes())
    path = app.root / "services/launchd.log"
    assert service["Umask"] == 0o077 and service["StandardErrorPath"] == service["StandardOutPath"] == str(path)
    # Simulate the log open that launchd performs before the supervisor runs.
    path.touch(exist_ok=False)
    assert app.invoke("recover-upgrade") == {"status": "no-pending-upgrade", "started": False}
    for verb in ("start", "proxy-start"):
        proc = subprocess.run([*app.entry, verb, "--profile", app.profile], cwd=app.source,
                              env=app.env, capture_output=True, timeout=30)
        assert proc.returncode == 1 and "setup-status" in json.loads(proc.stderr)["message"]
    assert not (app.root / "run/supervisor.lock").exists()
    verify_status(app, "create")
    app.log.update(launchd_log_simulated=True, premature_start_blocked=True, no_spurious_lock=True)


def grade(app, owner, faculty):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    other, _ = _login(demo, app.web, "faculty", faculty)
    base, course = _open_section(app, demo, owner, other)
    teacher, _ = _login(demo, app.web, "faculty", faculty)
    first, second = seat.STUDENTS
    accounts = trial.prepare(app, demo, teacher, base, course)
    print('kit, roster, personal materials, gradebook', flush=True)
    assignment = demo["publish"](teacher, base, course, _assignment_admin(app.root, seat.IMAGE), preset=QUICK_START)
    example = build_workshop(QUICK_START)
    with ZipFile(BytesIO(example["starter"])) as archive:
        starter = {"main.py": archive.read("main.py")}
    student = _connect(demo, starter, app.web, app.api, course, first, accounts[first], assignment)
    bundles = seat.BundleStore(app.stage / "client")
    receipts = set()
    with ZipFile(BytesIO(example["grading"])) as private:
        for role, score in (("solution", 100), ("negative", 60)):
            source = private.read(role + "/main.py")
            ref, result = demo["submit"](student.client, assignment, bundles, source)
            assert result["score"] == score and ref not in receipts
            receipts.add(ref)
            print("addition", score, flush=True)
    from institution_capacity import _login as student_login
    peer, _ = student_login(demo, app.web, second, accounts[second])
    for portal, submitted in ((student.portal, True), (peer, False)):
        page = portal.request(f"/courses/{course}/results").decode()
        block = page.split(f'data-score-assignment="{assignment}"', 1)[1]
        if submitted:
            assert block.index("60 / 100점") < block.index("100 / 100점")
        else:
            assert not any(r in page for r in receipts) and "60 / 100점" not in page
    app.log.update(assignment=QUICK_START, submissions=2, current=60, prior_best=100,
                   second_student_no_submission=True, mfa_verified=True)


def run(args):
    media = args.media
    candidate = media / ("Autograde-Portal-Review-" + REV) / "candidate"
    seat.verify(candidate, PIN)
    info = json.loads(_read(candidate / "portal/release.json", 8192))
    server = info["editions"][args.operator]
    args.archive = candidate / "portal" / server["file"]
    args.sha256, args.image = server["zip_sha256"], seat.IMAGE
    seat.RunnerImageAvailabilityChecker().check(seat.normalize_runner_image(seat.IMAGE))
    with seat.exclusive_rehearsal(), seat.qa_run.attempt(args.output, media, mac_grading=True) as (folder, log):
        app = Installation(folder, args, log)
        app.install()
        guide = (app.source.parent / "START-HERE.md").read_text()
        assert "setup-status" in guide and "모의 수업 준비" in guide
        verify_status(app, "create")
        premature_start(app)
        subprocess.run([*app.identity(), "init"], env=app.env, capture_output=True,
                       timeout=20, check=True, cwd=app.root)
        verify_status(app, "resume")
        owner, faculty = (secrets.token_urlsafe(26) for _ in range(2))
        app.accounts(owner, faculty)
        assert app.invoke("init-admin", "--username", "owner", "--name", "시험 관리자") == {
            "account_created": False, "first_admin": "ready", "next_step": "start"}
        log["duplicate_prevented"] = True
        verify_status(app, "ready")
        with app.serving():
            verify_status(app, "service-active")
            grade(app, owner, faculty)
        seat.check_ports()
        verify_status(app, "ready")
        seat.verify(candidate, PIN)
        log.update(passed=True, local_https=True, synthetic=True, production_approved=False,
                   candidate_sha256=PIN, installer_sha256=args.sha256, bytes=seat._size(folder))
    result = json.loads(_read(args.output / "summary.json", 65536))
    assert (result == dict(log, scratch_removed=True) and not os.path.lexists(folder)
            or result == dict(log, scratch_removed=False, retained_empty_directories=4)
            and seat._size(folder) == 0 and len(list(folder.rglob("*"))) == 3)
    print("verified", args.operator, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--operator", choices=("standard", "google"), required=True)
    parser.add_argument("--offline", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    if (not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or os.geteuid() == 0
            or sys.version_info[:2] != (3, 12) or (sys.platform, platform.machine()) != ("darwin", "arm64")
            or not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(args.output))
            or args.output.parent.resolve(strict=True) != args.output.parent
            or args.output.parent.stat().st_uid != os.geteuid() or args.output.parent.stat().st_mode & 0o077
            or os.path.lexists(args.output) or args.output.is_relative_to(args.offline.resolve())):
        parser.error("Apple Silicon 일반 계정에서 Python 3.12 -IB와 전용 임시 경로를 사용하세요.")
    os.umask(0o077)
    try:
        run(args)
    except BaseException as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
