"""Check one new portal installer and the actual delivered checker in an isolated Mac classroom."""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import sqlite3
import subprocess
import sys
import time
import traceback
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_grading_live as live
from scripts import build_operations_check as kit
from scripts.operations_check import profile
from scripts.operations_check.cli import SCHEMA
from scripts.qa_files import _cli_path, _read

ROOT = HERE.parents[1]
BOARD = "/instructor/operations"
JUMP = BOARD + "/interruptions"


def inputs(args):
    args.archive = (args.media / ("Autograde-Portal-Review-" + profile.RELEASE[:12]) / "candidate/portal"
                    / f"Autograde-Portal-{args.operator}.zip")
    args.sha256 = profile.INSTALLERS[args.operator, 3]
    assert sha256(_read(args.archive, 34 << 20)).hexdigest() == args.sha256
    archive = args.media / (kit.NAME + ".zip")
    info = kit.build(archive, check=True)
    data = _read(archive, 1 << 20)
    assert sha256(data).hexdigest() == info["archive_sha256"] == args.diagnostic_sha256
    with ZipFile(BytesIO(data)) as z:
        payload = z.read(kit.NAME + "/" + kit.PROGRAM)
    assert sha256(payload).hexdigest() == info["tool_sha256"]
    return payload


def board(app, admin, teacher, base, course, sid, total):
    teacher.request(JUMP, expected=(403,))
    page = admin.request(JUMP).decode()
    assert sid not in page and 'bsub_' not in page
    link = f'href="{base}/submissions/interrupted"'
    if total:
        assert link in page and "미해결 1건" in page and "격리 실행 오류 1건" in page
    else:
        assert link not in page and "현재 미해결 채점 중단이 없습니다" in page
    assert f'href="{JUMP}"'.encode() in admin.request(BOARD)
    until = time.monotonic() + 40
    while True:
        response = admin.request(BOARD + "/status")
        assert response["schema"] == "autograde-operations-board-v1"
        view = response["overview"]
        assert not any(k in json.dumps(view, ensure_ascii=False) for k in (course, sid, "bsub_", "brcp_"))
        active = any(r["key"] == "grading_interrupted" for r in view["alerts"])
        if active == bool(total) and f"미해결 채점 중단 (접수일 무관)  {total}건" in view["support_text"]:
            break
        if time.monotonic() > until:
            raise TimeoutError("operations aggregate")
        time.sleep(1)
    app.log.setdefault("unresolved", []).append(total)


def diagnostic(app, tool, sid, course):
    command = [sys.executable, "-ISB", tool, "--root", app.root, "--course", course, "--receipt-stdin"]
    def read(mode):
        job = subprocess.run([*command, mode], input=(sid + "\n").encode("ascii"), env={"PATH": "/usr/bin:/bin"},
                             capture_output=True, timeout=30, cwd=app.stage)
        assert job.returncode == 1 and not job.stderr and len(job.stdout) <= 65536
        text = job.stdout.decode()
        assert not any(k in text for k in (course, sid, str(app.root), "bsub_", "brcp_", "basn_"))
        return text
    row = json.loads(read("--json"))
    assert row["schema"] == SCHEMA and row["release"] == profile.RELEASE[:12]
    assert row["scope"] == "receipt" and row["status"] == "interrupted" and row["log"] == "complete"
    assert row["counts"]["sandbox_execution_failed"] == row["counts"]["latest"] == 1
    assert sum(row["counts"].values()) == 2 and sum(row["events"].values()) == 1
    phase, = [k for k, n in row["events"].items() if n]
    # Only the child portal lost its Engine endpoint. Nonzero image-inspect
    # means lookup failed and does not prove that the image is absent.
    assert phase == "runner_image_missing"
    html = read("--html")
    assert "bundle_" + phase in html and all(label in html for label in profile.PHASES[phase])
    return phase


def recover(app, tool, endpoint, demo, admin, teacher, seat, base, course, task, artifact):
    from check_installed_class import _wait
    from field_recovery_session import interrupted
    from check_fast_classroom_upgrade import verify_grader

    api = seat.client
    link, socket, stamp = endpoint
    assert link == app.stage / "check.sock" and link.is_symlink() and link.readlink() == socket
    body = artifact.path.read_bytes()
    assert artifact.digest == "sha256:" + sha256(body).hexdigest()
    link.unlink()
    try:
        received = api.request(f"/v1/assignments/{task}/submissions", archive=body,
                               idempotency_key=secrets.token_hex(16), expected=(202,))
        sid = received["submission"]["submission_id"]
        assert re.fullmatch(r"bsub_[A-Za-z0-9_-]{24}", sid)
        assert not received["replayed"] and received["submission"]["source_sha256"] == artifact.digest
        failure = interrupted(api, sid)
    finally:
        assert os.path.samestat(socket.stat(), stamp) and not os.path.lexists(link)
        link.symlink_to(socket)
    verify_grader("macos-arm64", app.env, app.stage)
    assert failure["received_at"] == received["submission"]["received_at"]
    assert "result" not in api.request(f"/v1/submissions/{sid}/result", expected=(404,))

    def receipt():
        uri = (app.root / "data/state.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            original, = db.execute("SELECT * FROM bundle_submission_receipts")
            return original

    original = receipt()
    board(app, admin, teacher, base, course, sid, 1)
    phase = diagnostic(app, tool, sid, course)
    detail = f"{base}/submissions/{sid}"
    assert detail.encode() in teacher.request(base + "/submissions/interrupted")
    page = teacher.request(detail)
    assert "0점으로 처리되지 않았습니다".encode() in page and f"제출 ID <code>{sid}</code>".encode() in page
    assert "이 접수로 채점 복구".encode() in page
    form = dict(csrf=demo["field"](page, "csrf"), failure_at=demo["field"](page, "failure_at"), confirm="yes")
    assert failure["updated_at"] == form["failure_at"] and original == receipt()
    assert teacher.request(detail + "/retry", form=form, expected=(303,)) == detail
    teacher.request(detail + "/retry", form=form, expected=(409,))
    result = _wait(api, sid, 0)
    assert detail.encode() not in teacher.request(base + "/submissions/interrupted")
    board(app, admin, teacher, base, course, sid, 0)
    assert original == receipt()
    app.log["recovery"] = dict(phase=phase, interrupted_exit=1, html_verified=True, earlier_score_absent=True,
                               same_receipt=True, teacher_denied=403, duplicate_status=409, instructor_confirmed=True)
    return sid, result


def exercise(app, tool, trial):
    from classwork_course import _guard

    _guard(app)
    app.install()
    owner, password = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.accounts(owner, password)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    work = app.source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (work / "starter/main.py").read_bytes()}
    student = trial.STUDENTS[0]
    with live.temporary_endpoint(app) as endpoint, app.serving():
        admin, teacher, base, course = trial.readiness._section(app, demo, owner, password)
        trial.kit._check_results_settings(admin, base, course, demo["field"])
        pin = trial.kit.enroll_one(demo, teacher, course, student)
        task = demo["publish"](teacher, base, course, trial.kit._assignment_admin(app.root, app.log["image"]))
        seat = trial.ide._connect(demo, starter, app.web, app.api, course, student, pin, task)
        try:
            bundles = trial.kit.BundleStore(app.stage / "client")
            artifact = demo["_submission_bundle"](bundles, (work / "instructor/solution.py").read_bytes())
            sid, result = recover(app, tool, endpoint, demo, admin, teacher, seat, base, course, task, artifact)
            digest = result["source_sha256"]
            trial.ide._verify(seat, course, task, sid, digest, 100, None, result, student)
            record = live.audit(app, course, task, sid, digest)
            app.log["probes"] = [live.probe(app, tool, scope, course, sid)
                                 for scope in ("institution", "course", "receipt")]
            assert record == live.audit(app, course, task, sid, digest)
            assert seat.client.request(f"/v1/submissions/{sid}/result")["result"] == result
        finally:
            trial.ide._logout(seat)
    assert app.invoke("status")["running"] is False
    trial.update._fingerprint(app.root)
    assert record == live.audit(app, course, task, sid, digest, stopped=True)
    args = app.backup(0, receipts=1)
    proof = app.invoke("rehearse-restore", *args, "--compare-data-root", app.root / "data", ops=True)
    assert proof["offline_checks_passed"] and not proof["restored"] and not proof["services_started"]
    checks = proof["checks"]
    assert checks["submission_receipts"] == 1 and checks["submission_history_compared"] is True
    # This assignment has no lab report template. Those counts are conditional.
    assert not {"report_templates", "report_revisions", "report_history_compared"}.intersection(checks)
    app.log["comparisons"] = [dict(receipts=1, offline_match=True, restored=False, report_assigned=False)]
    trial.update._fingerprint(app.root)
    assert record == live.audit(app, course, task, sid, digest, stopped=True)
    live.stage_retained_copy(app.stage)
    app.log.update(stopped=True, schema=29, integrity_checked=True, grading_rows_unchanged=True,
                   receipts=1, published=1, retries=1, student_result_verified=True, synthetic_result=100)


def run(args):
    payload = inputs(args)
    if args.check:
        print(json.dumps(dict(release=profile.RELEASE[:12], edition=args.operator, archive_sha256=args.sha256,
                              tool_sha256=sha256(payload).hexdigest(), installed_now=False), sort_keys=True))
        return
    import check_installed_classwork as installed
    from check_fast_classroom_upgrade import local_docker, verify_grader, grader_for

    dest = args.output
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
            or dest.parent.resolve(strict=True) != dest.parent or os.path.lexists(dest)
            or dest.parent.stat().st_uid != os.getuid() or dest.parent.stat().st_mode & 0o077
            or any(dest.is_relative_to(folder.resolve()) for folder in (args.offline, args.media, ROOT))):
        raise ValueError("Use a new private Mac test directory")
    assert not any(os.getenv(k) for k in ("DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT"))
    endpoint = local_docker()
    trial = installed.trial
    args.image = installed.IMAGE
    assert args.image == trial.IMAGE == grader_for("macos-arm64")
    trial.RunnerImageAvailabilityChecker().check(trial.normalize_runner_image(args.image))
    with trial.kit.exclusive_rehearsal(), trial.kit.qa_run.attempt(dest, args.media, mac_grading=True) as (stage, log):
        tool = stage / "grading.pyz"
        with tool.open("xb") as output:
            output.write(payload)
        assert _read(tool, 2 << 20) == payload
        app = trial.kit.Installation(stage, args, log)
        app.env["DOCKER_HOST"] = endpoint
        verify_grader("macos-arm64", app.env, stage)
        assert log["source_commit"] == profile.RELEASE
        assert log["modified"] is False and log["google_available"] is (args.operator == "google")
        exercise(app, tool, trial)
        assert len(log["routes"]) == 1 and _read(tool, 2 << 20) == payload == inputs(args)
        log.update(passed=True, synthetic=True, local_https=True, production_approved=False,
                   tool_sha256=sha256(payload).hexdigest(), bytes=trial._size(stage))
    summary = json.loads(_read(dest / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(stage)
    else:
        assert summary == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert {p.relative_to(stage).as_posix() for p in stage.rglob("*")} == {
            "server", "server/data", "server/data/workspaces"}
        assert all(p.is_dir() and not p.is_symlink() for p in stage.rglob("*"))
    print("Rehearsal passed", args.operator, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--diagnostic-sha256", required=True)
    cli.add_argument("--operator", choices=("standard", "google"), required=True)
    cli.add_argument("--check", action="store_true", help="Verify input bytes only")
    cli.add_argument("--offline", type=_cli_path)
    cli.add_argument("--output", type=_cli_path)
    args = cli.parse_args()
    if (args.check and (args.offline or args.output)) or (not args.check and not (args.offline and args.output)):
        cli.error("Use --check or both --offline and --output")
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        cli.error("Use Python 3.12 -IB with assertions enabled")
    if not args.check and not (sys.platform == "darwin" and platform.machine() == "arm64"
                               and os.getuid() == os.geteuid() != 0):
        cli.error("Use the non-root Apple Silicon test account")
    os.umask(0o077)
    try:
        run(args)
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
