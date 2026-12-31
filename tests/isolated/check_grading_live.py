"""Check the standalone grading tool against one disposable Mac installation.

Use the QA Python 3.12 environment with -IB and the offline dependencies for
one edition. --check only verifies input bytes. Never supply an existing root.
"""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from hashlib import sha256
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
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from scripts.portal_update import classwork_release as releases
from scripts.qa_files import _cli_path, _read

VERSIONS = {commit[:12]: key for key, commit in releases.COMMITS.items()}


def inputs(args):
    args.archive = (args.media / ("Autograde-Portal-Review-" + args.release) / "candidate/portal"
                    / f"Autograde-Portal-{args.operator}.zip")
    args.sha256 = releases.INSTALLERS[args.operator, VERSIONS[args.release]]
    assert sha256(_read(args.archive, 34 << 20)).hexdigest() == args.sha256
    payload = _read(args.tool, 2 << 20)
    assert sha256(payload).hexdigest() == args.tool_sha256
    return payload


def probe(app, tool, scope, course, sid):
    """The CLI gets no session or credentials. Only the receipt query gets stdin."""
    command = [sys.executable, "-ISB", tool, "--root", app.root, "--json"]
    data = b""
    if scope == "course":
        command.extend(["--course", course])
    elif scope == "receipt":
        command.append("--receipt-stdin")
        data = (sid + "\n").encode("ascii")
    proc = subprocess.run(command, input=data, cwd=app.stage, env={"PATH": "/usr/bin:/bin"},
                          capture_output=True, timeout=25)
    assert proc.returncode == 0 and not proc.stderr and len(proc.stdout) <= 65536
    row = json.loads(proc.stdout)
    assert row["status"] == "clear" and row["scope"] == scope
    assert row["release"] == app.log["source_commit"][:12]
    assert row["edition"] == app.log["operator_zip"] and row["platform"] == "macos"
    assert all(value not in json.dumps(row, ensure_ascii=False)
               for value in (sid, course, str(app.root), "bsub_", "brcp_", "basn_"))
    counts = row["counts"]
    assert counts["published"] == int(scope == "receipt")
    assert all(type(n) is int and n == 0 for k, n in counts.items() if k != "published")
    assert row["log"] == "not_needed" and not any(row["events"].values())
    return dict(scope=scope, status="clear", published=counts["published"])


def audit(app, course, task, sid, digest, *, stopped=False):
    """Compare only the synthetic grading rows. Live reads must include WAL frames."""
    dbfile = app.root / "data/state.sqlite3"
    assert dbfile.resolve(strict=True) == dbfile
    uri = dbfile.as_uri() + "?mode=ro" + ("&immutable=1" if stopped else "")
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        if stopped:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            assert db.execute("SELECT MAX(version) FROM platform_schema_migrations").fetchone() == (29,)
        rows = db.execute("""
            SELECT r.submission_id, r.assignment_id, t.course_key, r.source_digest, r.state,
                   a.active, a.ready, g.score, t.receipt_id, g.result_id, g.published_at, r.updated_at
              FROM bundle_submission_requests r
              LEFT JOIN bundle_submission_receipts t USING(submission_id, student_id, assignment_id, source_digest)
              LEFT JOIN bundle_submission_results g USING(submission_id, student_id, source_digest)
              LEFT JOIN bundle_assignment_releases a USING(assignment_id, course_key)
        """).fetchall()
        row, = rows
        assert row[:8] == (sid, task, course, digest, "published", 1, 1, 100) and all(row[8:])
        retry, = db.execute("SELECT submission_id,course_key,failure_code,actor_id FROM bundle_grading_retries")
        assert retry[:3] == (sid, course, "sandbox_execution_failed") and retry[3] and retry[3] != "shared-instructor"
        return row


@contextmanager
def temporary_endpoint(app):
    """Only the child portal sees this link; the real engine stays available to the host."""
    endpoint = app.env["DOCKER_HOST"]
    assert endpoint.startswith("unix:///")
    socket = Path(endpoint[7:]).resolve(strict=True)
    assert socket.is_socket()
    alias = app.stage / "check.sock"
    assert app.root == app.stage / "server" and len(os.fsencode(alias)) <= 100
    assert app.stage.resolve(strict=True) == app.stage and not os.path.lexists(alias)
    stamp = socket.stat()
    alias.symlink_to(socket)
    try:
        app.env["DOCKER_HOST"] = "unix://" + str(alias)
        yield alias, socket, stamp
    finally:
        app.env["DOCKER_HOST"] = endpoint
        if os.path.lexists(alias):
            assert alias.is_symlink() and alias.readlink() == socket
            alias.unlink()


def interrupted_probe(app, tool, sid, course):
    cmd = [sys.executable, "-ISB", tool, "--root", app.root, "--course", course, "--receipt-stdin", "--json"]
    job = subprocess.run(cmd, input=(sid + "\n").encode("ascii"), env={"PATH": "/usr/bin:/bin"},
                         capture_output=True, timeout=30)
    assert job.returncode == 1 and not job.stderr and len(job.stdout) <= 65536
    row = json.loads(job.stdout)
    assert not any(term in json.dumps(row, ensure_ascii=False)
                   for term in (sid, course, str(app.root), "bsub_", "brcp_", "basn_"))
    assert row["scope"] == "receipt" and row["status"] == "interrupted"
    assert row["counts"]["latest"] == row["counts"]["sandbox_execution_failed"] == 1
    assert sum(row["counts"].values()) == 2
    assert row["log"] == "complete" and sum(row["events"].values()) == 1
    phase, = [name for name, count in row["events"].items() if count]
    assert phase in ("sandbox_create_failed", "sandbox_cleanup_failed", "fixed_stdio_execution_failed",
                     "sandbox_execution_failed")
    return phase


def interrupt_and_recover(app, tool, endpoint, demo, teacher, seat, course, task, bundle):
    from check_installed_class import _wait
    from field_recovery_session import interrupted
    from check_fast_classroom_upgrade import verify_grader
    link, socket, stamp = endpoint
    api = seat.client
    assert link == app.stage / "check.sock" and link.is_symlink() and link.readlink() == socket
    path = f"/v1/assignments/{task}/submissions"
    body, key = bundle.path.read_bytes(), secrets.token_hex(16)
    assert bundle.digest == "sha256:" + sha256(body).hexdigest()
    link.unlink()
    try:
        accepted = api.request(path, archive=body, idempotency_key=key, expected=(202,))
        sid = accepted["submission"]["submission_id"]
        assert not accepted["replayed"] and accepted["submission"]["source_sha256"] == bundle.digest
        failure = interrupted(api, sid)
    finally:
        assert os.path.samestat(socket.stat(), stamp) and not os.path.lexists(link)
        link.symlink_to(socket)
    verify_grader("macos-arm64", app.env, app.stage)
    assert failure["received_at"] == accepted["submission"]["received_at"]
    assert "result" not in api.request(f"/v1/submissions/{sid}/result", expected=(404,))

    def preserved():
        uri = (app.root / "data/state.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.execute("BEGIN")
            original, = db.execute("SELECT * FROM bundle_submission_receipts WHERE submission_id=?", (sid,))
            assert db.execute("SELECT count(*) FROM bundle_submission_receipts").fetchone() == (1,)
            return original

    before = preserved()
    phase = interrupted_probe(app, tool, sid, course)
    assert api.request(f"/v1/submissions/{sid}")["submission"]["state"] == "infra_failed"
    root = f"/courses/{course}/instructor/submissions"
    detail = f"{root}/{sid}"
    assert detail.encode() in teacher.request(root + "/interrupted")
    page = teacher.request(detail)
    assert "0점으로 처리되지 않았습니다".encode() in page
    for label in ("접수 정보와 점수 기준", "제출 ID", "이전 채점 작업이 중지된 것을 확인했습니다", "이 접수로 채점 복구"):
        assert label.encode() in page
    assert f"제출 ID <code>{sid}</code>".encode() in page
    field = demo["field"]
    form = dict(csrf=field(page, "csrf"), failure_at=field(page, "failure_at"), confirm="yes")
    assert form["failure_at"] == failure["updated_at"] and preserved() == before
    assert teacher.request(detail + "/retry", form=form, expected=(303,)) == detail
    teacher.request(detail + "/retry", form=form, expected=(409,))
    result = _wait(api, sid, 0)
    assert detail.encode() not in teacher.request(root + "/interrupted")
    assert preserved() == before
    app.log["recovery"] = dict(phase=phase, sandbox_unavailable=True, earlier_score_absent=True,
                               same_receipt=True, duplicate_denied=True, instructor_confirmed=True,
                               receipt_location_verified=True, interrupted_exit=1, duplicate_status=409)
    return sid, result


def stage_retained_copy(stage):
    """Move just the verified synthetic first attempt out of the shared Docker mount.

    An interrupted attempt is deliberately retained by the production server.
    The QA runner needs its mount empty; it retires this sibling only after
    persisting its own successful verification record.
    """
    import stat
    from scripts.maintenance import verified_builds as guard
    assert __debug__ and os.getuid() == os.geteuid() != 0
    assert re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test/work-[a-z0-9_]{8}", str(stage))
    data = stage / "server/data"
    mount = data / "workspaces"
    assert mount.resolve(strict=True) == mount and stage.stat().st_uid == os.getuid()
    database = data / "state.sqlite3"
    assert database.resolve(strict=True) == database and database.is_file()
    assert all(not os.path.lexists(str(database) + tag) for tag in ("-wal", "-shm", "-journal"))
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        (sid, digest, receipt, result), = db.execute("""
            SELECT r.submission_id,r.source_digest,t.receipt_id,g.result_id
              FROM bundle_submission_requests r
              JOIN bundle_submission_receipts t USING(submission_id,assignment_id,student_id,source_digest)
              JOIN bundle_submission_results g USING(submission_id,student_id,source_digest)
              JOIN bundle_grading_retries h USING(submission_id,course_key)
             WHERE r.state='published' AND g.score=100 AND h.failure_code='sandbox_execution_failed'""")
        assert receipt and result and re.fullmatch(r"bsub_[a-zA-Z0-9_-]{24}", sid)
        assert db.execute("SELECT count(*) FROM bundle_submission_requests").fetchone() == (1,)
    lock = ".prepare-" + sha256(sid.encode()).hexdigest() + ".lock"
    assert set(os.listdir(mount)) == {sid, lock}
    folder = mount / sid
    guard.folder(stage, folder)
    datafiles = {"manifest.json", "assessment/fixed-stdio.json", "assessment/grade.py", "data/tests.json",
                 "submission/main.py", "submission/AUTOGRADE-BUNDLE.json"}
    assert {p.relative_to(folder).as_posix() for p in folder.rglob("*")} == datafiles | {
        "assessment", "submission", "data"}
    for sub in ("assessment", "submission", "data"):
        guard.folder(stage, folder / sub)
    for name in datafiles:
        info = (folder / name).lstat()
        assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
    meta = json.loads(_read(folder / "manifest.json", 128 << 10))
    assert meta["workspace_key"] == sid and meta["source"]["verified"] is True
    assert "sha256:" + meta["source"]["sha256"] == digest
    signal = (mount / lock).lstat()
    assert stat.S_ISREG(signal.st_mode) and signal.st_size == 0 and signal.st_nlink == 1
    assert signal.st_uid == os.getuid()
    dest = stage / "synthetic-interruption"
    stamps = {part: guard.stamp((mount / part).lstat()) for part in (sid, lock)}
    for part in stamps:
        guard.idle(mount / part)
    dest.mkdir(mode=0o700)
    for part, stamp in stamps.items():
        assert guard.stamp((mount / part).lstat()) == stamp and not os.path.lexists(dest / part)
        (mount / part).rename(dest / part)
    assert not os.listdir(mount) and set(os.listdir(dest)) == {sid, lock}


def exercise(app, tool, trial):
    from check_installed_class import _course
    from classwork_course import _guard
    kit = trial.kit
    _guard(app)
    app.install()
    owner, password = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.accounts(owner, password)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    work = app.source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (work / "starter/main.py").read_bytes()}
    student = trial.STUDENTS[0]
    with temporary_endpoint(app) as endpoint, app.serving():
        teacher, base, course = _course(app, demo, owner, password)
        pin = kit.enroll_one(demo, teacher, course, student)
        task = demo["publish"](teacher, base, course, kit._assignment_admin(app.root, app.log["image"]))
        seat = trial.ide._connect(demo, starter, app.web, app.api, course, student, pin, task)
        try:
            bundles = kit.BundleStore(app.stage / "client")
            artifact = demo["_submission_bundle"](bundles, (work / "instructor/solution.py").read_bytes())
            sid, result = interrupt_and_recover(app, tool, endpoint, demo, teacher, seat, course, task, artifact)
            assert re.fullmatch(r"bsub_[A-Za-z0-9_-]{1,122}", sid)
            digest = result["source_sha256"]
            trial.ide._verify(seat, course, task, sid, digest, 100, None, result, student)
            record = audit(app, course, task, sid, digest)
            app.log["probes"] = [probe(app, tool, scope, course, sid)
                                 for scope in ("institution", "course", "receipt")]
            assert record == audit(app, course, task, sid, digest)
            assert seat.client.request(f"/v1/submissions/{sid}/result")["result"] == result
        finally:
            trial.ide._logout(seat)
    assert app.invoke("status")["running"] is False
    trial.update._fingerprint(app.root)  # Fail on pending writes before using immutable SQLite.
    assert record == audit(app, course, task, sid, digest, stopped=True)
    stage_retained_copy(app.stage)
    app.log.update(stopped=True, schema=29, integrity_checked=True, grading_rows_unchanged=True,
                   receipts=1, published=1, retries=1, student_result_verified=True, synthetic_result=100)


def run(args):
    payload = inputs(args)
    if args.check:
        print(json.dumps(dict(release=args.release, edition=args.operator, archive_sha256=args.sha256,
                              tool_sha256=args.tool_sha256, installed_now=False), sort_keys=True))
        return
    import check_installed_classwork as installed
    from check_fast_classroom_upgrade import local_docker, verify_grader, grader_for
    trial, kit = installed.trial, installed.kit
    dest = args.output
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
            or dest.parent.resolve(strict=True) != dest.parent or os.path.lexists(dest)
            or dest.parent.stat().st_uid != os.getuid() or dest.parent.stat().st_mode & 0o077
            or any(dest.is_relative_to(folder.resolve()) for folder in (args.offline, args.media, ROOT))):
        raise ValueError("Use a new private Mac test directory")
    assert not any(os.getenv(k) for k in ("DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT"))
    endpoint = local_docker()
    args.image = installed.IMAGE
    assert args.image == trial.IMAGE == grader_for("macos-arm64")
    trial.RunnerImageAvailabilityChecker().check(trial.normalize_runner_image(args.image))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(dest, args.media, mac_grading=True) as (stage, log):
        tool = stage / "grading.pyz"
        with tool.open("xb") as output:
            output.write(payload)
        assert _read(tool, 2 << 20) == payload
        app = kit.Installation(stage, args, log)
        app.env["DOCKER_HOST"] = endpoint
        verify_grader("macos-arm64", app.env, stage)
        assert log["source_commit"] == releases.COMMITS[VERSIONS[args.release]]
        assert log["modified"] is False and log["google_available"] is (args.operator == "google")
        exercise(app, tool, trial)
        assert len(log["routes"]) == 1 and _read(tool, 2 << 20) == payload == inputs(args)
        log.update(passed=True, synthetic=True, local_https=True, production_approved=False,
                   tool_sha256=args.tool_sha256, bytes=trial._size(stage))
    summary = json.loads(_read(dest / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(stage)
    else:
        assert summary == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert {p.relative_to(stage).as_posix() for p in stage.rglob("*")} == {
            "server", "server/data", "server/data/workspaces"}
        assert all(p.is_dir() and not p.is_symlink() for p in stage.rglob("*"))
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--tool", required=True, type=_cli_path)
    cli.add_argument("--tool-sha256", required=True)
    cli.add_argument("--release", choices=VERSIONS, default="7e38d1d20d87")
    cli.add_argument("--operator", choices=("standard", "google"), default="standard")
    cli.add_argument("--check", action="store_true", help="Verify input hashes only")
    cli.add_argument("--offline", type=_cli_path)
    cli.add_argument("--output", type=_cli_path)
    args = cli.parse_args()
    if (args.check and (args.offline or args.output)) or (not args.check and not (args.offline and args.output)):
        cli.error("Use --check or both --offline and --output")
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        cli.error("Use Python 3.12 -IB with assertions enabled")
    if not args.check and not (sys.platform == "darwin" and platform.machine() == "arm64"
                               and os.getuid() == os.geteuid() != 0):
        cli.error("Use a non-root account on the dedicated Apple Silicon test host")
    os.umask(0o077)
    try:
        run(args)
    except Exception as exc:
        # Exclude request/response contents, paths, credentials and private records.
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
