"""Unprivileged student and teacher clients for one disposable, offline Ubuntu recovery drill."""
import argparse
from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import re
import runpy
import secrets
import sqlite3
import sys
import time


STUDENT = "990001"
IMAGE = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
FAILURE = "sandbox_execution_failed"


def expect(marker):
    assert sys.stdin.buffer.readline(32) == marker.encode("ascii") + b"\n"


def interrupted(client, sid):
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        row = client.request("/v1/submissions/" + sid)["submission"]
        assert row["submission_id"] == sid
        if row["state"] == "infra_failed":
            assert row["failure"]["code"] == FAILURE
            return row
        assert row["state"] in ("accepted", "queued", "running")
        time.sleep(.35)
    raise TimeoutError("interruption")


def check_receipt(path, submitted, failure_at, count, *, recovered):
    sid = submitted["submission_id"]
    assert path.resolve(strict=True) == path and path.stat().st_dev == Path("/dev/vda").stat().st_rdev
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        receipt, = db.execute("SELECT * FROM bundle_submission_receipts WHERE submission_id=?", (sid,))
        assert receipt["receipt_id"] and receipt["source_digest"] == submitted["source_sha256"]
        assert receipt["received_at"] == submitted["received_at"]
        assert db.execute("SELECT count(*) FROM bundle_submission_receipts").fetchone()[0] == count
        results = list(db.execute("SELECT score FROM bundle_submission_results WHERE submission_id=?", (sid,)))
        audits = list(db.execute("SELECT * FROM bundle_grading_retries WHERE submission_id=?", (sid,)))
        if recovered:
            audit, = audits
            assert audit["actor_id"] and audit["actor_id"] != "shared-instructor"
            assert audit["retry_id"] and audit["requested_at"] and audit["course_key"] == receipt["course_key"]
            assert (audit["failure_code"], audit["failure_at"]) == (FAILURE, failure_at)
            assert [r["score"] for r in results] == [60]
        else:
            assert not audits and not results
        return tuple(receipt)


def verify_history(client, assignment, records):
    history = client.request(f"/v1/assignments/{assignment}/history")
    assert not history["has_more"]
    assert [(r["submission_id"], r["source_sha256"]) for r in history["submissions"]] == [
        (sid, digest) for sid, _, digest in reversed(records)]
    for sid, score, digest in records:
        result = client.request(f"/v1/submissions/{sid}/result")["result"]
        assert (result["submission_id"], result["score"], result["source_sha256"]) == (sid, score, digest)
        source = client.request(f"/v1/submissions/{sid}/source")
        assert "sha256:" + sha256(source).hexdigest() == digest


def recover(mode, send, demo, course, assignment, teacher, seat, records, artifact, database):
    from check_installed_class import _verify, _wait

    api, portal = seat.client, seat.portal
    best = records[0]
    route = f"/v1/assignments/{assignment}/submissions"
    body = artifact.path.read_bytes()
    assert "sha256:" + sha256(body).hexdigest() == artifact.digest
    assert artifact.digest not in {r[2] for r in records}
    key = secrets.token_hex(16)
    send(mode + "-ready")
    expect("submit" if mode == "running" else "offline")
    accepted = api.request(route, archive=body, idempotency_key=key, expected=(202,))
    submitted = accepted["submission"]
    sid = submitted["submission_id"]
    assert not accepted["replayed"] and submitted["source_sha256"] == artifact.digest
    assert sid not in {r[0] for r in records} and submitted["received_at"]
    send(mode + "-accepted")
    if mode == "running":
        expect("offline")
    failed = interrupted(api, sid)
    assert all(failed[k] == submitted[k] for k in ("submission_id", "source_sha256", "received_at", "assignment_id"))
    assert (failed["previous_best"]["submission_id"], failed["previous_best"]["score"]) == best[:2]
    before = check_receipt(database, submitted, failed["updated_at"], len(records) + 1, recovered=False)
    assert "result" not in api.request(f"/v1/submissions/{sid}/result", expected=(404,))
    page = portal.request(f"/student/api/course/{course}/assignments/{assignment}")["result"]
    latest, = page["overview"]["latest"]
    assert latest["state"] == "infra_failed" and latest["grading_interrupted"] is True
    assert (latest["submission_id"], latest["code_version"], latest["received_at"]) == (
        sid, artifact.digest, submitted["received_at"])
    assert latest["score"] is latest["published_at"] is None
    assert (latest["previous_best_id"], latest["previous_best_score"]) == best[:2]

    base = f"/courses/{course}/instructor/submissions"
    path = base + "/" + sid
    assert path.encode() in teacher.request(base + "/interrupted")
    panel = teacher.request(path)
    assert (path + "/retry").encode() in panel and "0점으로 처리되지 않았습니다".encode() in panel
    field = demo["field"]
    form = dict(csrf=field(panel, "csrf"), failure_at=field(panel, "failure_at"), confirm="yes")
    assert form["failure_at"] == failed["updated_at"]
    send(mode + "-interrupted")
    expect("retry")
    # Re-registering the image cannot authorize a retry or change a student's original receipt.
    assert api.request(f"/v1/submissions/{sid}")["submission"]["state"] == "infra_failed"
    assert check_receipt(database, submitted, form["failure_at"], len(records) + 1, recovered=False) == before
    assert teacher.request(path + "/retry", form=form, expected=(303,)) == path
    teacher.request(path + "/retry", form=form, expected=(409,))
    result = _wait(api, sid, 0)
    _verify(seat, course, assignment, sid, artifact.digest, 60, best, result, STUDENT)
    replay = api.request(route, archive=body, idempotency_key=key, expected=(202,))
    assert replay["replayed"] and replay["submission"]["submission_id"] == sid
    records.append((sid, 60, artifact.digest))
    assert check_receipt(database, submitted, form["failure_at"], len(records), recovered=True) == before
    assert path.encode() not in teacher.request(base + "/interrupted")
    assert "복구를 1회 요청했습니다".encode() in teacher.request(path)
    verify_history(api, assignment, records)
    send(mode + "-recovered")
    expect("observed")


def exercise(app, demo, owner, password, send):
    from check_installed_class import _connect, _course, _verify, kit

    teacher, base, course = _course(app, demo, owner, password)
    admin = kit._assignment_admin(app.root, app.log["image"])
    pin = kit.enroll_one(demo, teacher, course, STUDENT)
    assignment = demo["publish"](teacher, base, course, admin)
    lesson = app.source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (lesson / "starter/main.py").read_bytes()}
    seat = _connect(demo, starter, app.web, app.api, course, STUDENT, pin, assignment)
    uploads = kit.BundleStore(app.stage / "uploads")
    solved = (lesson / "instructor/solution.py").read_bytes()
    partial = (lesson / "instructor/partial.py").read_bytes()
    good = demo["_submission_bundle"](uploads, solved + b"\n# baseline\n")
    sid, result = demo["submit_bundle"](seat.client, assignment, good)
    _verify(seat, course, assignment, sid, good.digest, 100, None, result, STUDENT)
    records = [(sid, 100, good.digest)]
    send("baseline")
    # Keep one managed case visible long enough for the guest controller to observe it.
    for mode, code in (("offline", partial + b"\n# offline\n"),
                       ("running", b"import time\ntime.sleep(.45)\n" + partial)):
        artifact = demo["_submission_bundle"](uploads, code)
        recover(mode, send, demo, course, assignment, teacher, seat, records, artifact,
                app.root / "data/state.sqlite3")
    assert len(records) == 3
    seat.client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    seat.client.request("/v1/accepted-assignments", expected=(401,))
    seat.portal.request("/student/api/logout", form=dict(csrf=seat.csrf))
    assert not seat.portal.request("/student/api/bootstrap")["result"]["authenticated"]
    teacher.request("/instructor/logout", form=dict(csrf=demo["field"](teacher.request(base + "/students"), "csrf")), expected=(303,))
    teacher.request("/instructor/api/v1/bootstrap", expected=(401,))


def main(send):
    if not (__debug__ and sys.platform == "linux" and os.uname().machine == "aarch64"
            and os.getuid() == os.geteuid() == 1000 and Path.cwd() == Path("/home/ubuntu/qa")
            and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
            and os.listdir("/sys/class/net") == ["lo"]):
        raise RuntimeError("Offline classroom guest required")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from check_engine_class import Installation, _ARCHIVES, _workers, kit

    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--operator", choices=tuple(_ARCHIVES), required=True)
    cli.add_argument("--sha256", required=True)
    cli.add_argument("--image", required=True)
    for key in ("archive", "offline"):
        cli.add_argument("--" + key, required=True, type=Path)
    args = cli.parse_args()
    assert args.sha256 == _ARCHIVES[args.operator]
    assert args.image == f"docker.io/library/autograde-kit-python-312-{IMAGE[:16]}@sha256:{IMAGE}"
    args.archive, args.offline = args.archive.absolute(), args.offline.absolute()
    with kit.exclusive_rehearsal():
        stage = Path.cwd() / "stage"
        stage.mkdir(mode=0o700)
        app = Installation(stage, args, {})
        owner, password = (secrets.token_urlsafe(26) for _ in range(2))
        demo = runpy.run_path(str(kit.ROOT / "scripts/demo_python_class.py"))
        app.install()
        app.accounts(owner, password)
        with app.serving():
            exercise(app, demo, owner, password, send)
        _workers(app, app.root, 1)
        app.backup(0, receipts=3)
        kit.check_ports()
    send("clean")


if __name__ == "__main__":
    os.umask(0o077)
    with os.fdopen(os.dup(1), "w", encoding="ascii", buffering=1) as channel, open(os.devnull, "w") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
        try:
            main(lambda marker: print(marker, file=channel, flush=True))
        except Exception as error:
            # Only class names and source line numbers may cross the guest boundary.
            trace, lines = error.__traceback__, []
            while trace:
                lines.append(str(trace.tb_lineno))
                trace = trace.tb_next
            kind = type(error).__name__
            if not re.fullmatch("[A-Za-z]{1,40}", kind):
                kind = "Exception"
            if kind == "DemoHTTPError" and type(getattr(error, "status", None)) is int:
                lines.append(str(error.status))
            print("failure", kind, ",".join(lines[-12:]), file=channel, flush=True)
            sys.exit(1)
