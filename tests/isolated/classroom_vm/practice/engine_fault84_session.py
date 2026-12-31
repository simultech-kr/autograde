"""Guest-only operator exercise. Submit and recover through the shipped HTTPS endpoints."""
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
from types import SimpleNamespace


def signal(text):
    os.write(3, (text + "\n").encode("ascii"))


def expect(message):
    assert sys.stdin.buffer.readline(32) == message.encode("ascii") + b"\n"


def receipt(database, sid, submitted, *, after):
    """Only inspect the persistent record. The HTTP instructor alone can authorize a retry."""
    assert database.resolve(strict=True) == database and database.is_file()
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        row, = db.execute("SELECT * FROM bundle_submission_receipts WHERE submission_id=?", (sid,))
        assert row["receipt_id"] and row["submission_id"] == sid
        assert (row["source_digest"], row["received_at"]) == (submitted["source_sha256"], submitted["received_at"])
        count, = db.execute("""SELECT count(*) FROM bundle_submission_receipts
                               WHERE assignment_id=? AND student_id=?""",
                            (row["assignment_id"], row["student_id"])).fetchone()
        results = db.execute("SELECT score FROM bundle_submission_results WHERE submission_id=?", (sid,)).fetchall()
        retries = db.execute("SELECT failure_code FROM bundle_grading_retries WHERE submission_id=?", (sid,)).fetchall()
        assert [r[0] for r in results] == ([60] if after else [])
        assert [r[0] for r in retries] == (["sandbox_execution_failed"] if after else [])
        return tuple(row), count


def wait_for(client, sid, expected):
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        row = client.request("/v1/submissions/" + sid)["submission"]
        assert row["submission_id"] == sid
        state = row["state"]
        if state in ("infra_failed", "assessment_failed", "published", "failed", "rejected"):
            if state != expected:
                signal("unexpected " + state)
                raise ValueError("Unexpected terminal state")
            return row
        assert state in ("accepted", "queued", "running", "graded")
        time.sleep(.4)
    raise TimeoutError("receipt")


def failure_visible(submission, failed, latest, best):
    assert failed["state"] == "infra_failed" and failed["failure"]["code"] == "sandbox_execution_failed"
    for field in ("submission_id", "source_sha256", "received_at", "assignment_id"):
        assert failed[field] == submission[field]
    assert (failed["previous_best"]["submission_id"], failed["previous_best"]["score"]) == best[:2]
    assert (latest["submission_id"], latest["code_version"], latest["received_at"]) == (
        submission["submission_id"], submission["source_sha256"], submission["received_at"])
    assert latest["state"] == "infra_failed" and latest["grading_interrupted"] is True
    assert latest["score"] is latest["published_at"] is None
    assert (latest["previous_best_id"], latest["previous_best_score"]) == best[:2]


def recover(mode, course, handles, state, records, source, database):
    from recovered_python_class import _check_history, _check_portal

    teacher, portal, api, field, bundle = handles
    endpoint = course + "/assignments/" + state.assignment
    detail = f"/courses/{state.course}/instructor/submissions"
    interrupted = detail + "/interrupted"
    best = (state.final, 100, state.final_digest)
    artifact = bundle(source)
    assert artifact.digest not in (r[2] for r in records)
    signal(mode + "-ready")
    expect("offline" if mode == "offline" else "submit")
    request = api.request("/v1/assignments/" + state.assignment + "/submissions",
                          archive=artifact.path.read_bytes(), expected=(202,))
    sub = request["submission"]
    sid = sub["submission_id"]
    assert sid not in (r[0] for r in records) and sub["source_sha256"] == artifact.digest
    assert request["replayed"] is False and sub["received_at"]
    signal(mode + "-accepted")
    if mode == "running":
        expect("offline")
    failed = wait_for(api, sid, "infra_failed")
    before = receipt(database, sid, sub, after=False)
    assert before[1] == len(records) + 1
    signal(mode + "-persisted")
    assert not api.request("/v1/submissions/" + sid + "/result", expected=(404,)).get("result")
    latest, = portal.request(endpoint)["result"]["overview"]["latest"]
    failure_visible(sub, failed, latest, best)
    signal(mode + "-separate")
    page = teacher.request(interrupted)
    path = detail + "/" + sid
    assert path.encode() in page
    panel = teacher.request(path)
    assert (path + "/retry").encode() in panel and "0점으로 처리되지 않았습니다".encode() in panel
    form = dict(csrf=field(panel, "csrf"), failure_at=field(panel, "failure_at"), confirm="yes")
    assert form["failure_at"] == failed["updated_at"]
    signal(mode + "-interrupted")
    expect("retry")
    # A fresh engine must not have altered the failed request or silently scored it.
    assert api.request("/v1/submissions/" + sid)["submission"]["state"] == "infra_failed"
    assert receipt(database, sid, sub, after=False) == before
    assert teacher.request(path + "/retry", form=form, expected=(303,)) == path
    signal(mode + "-requested")
    complete = wait_for(api, sid, "published")
    assert "failure" not in complete and sub["received_at"] == complete["received_at"]
    assert receipt(database, sid, sub, after=True) == before
    record = (sid, 60, artifact.digest)
    _check_portal(portal, course, state.assignment, record, best)
    result = api.request("/v1/submissions/" + sid + "/result")["result"]
    assert (result["previous_best"]["submission_id"], result["previous_best"]["score"]) == best[:2]
    records.insert(0, record)
    _check_history(api, state.assignment, records)
    assert path.encode() not in teacher.request(interrupted)
    assert "복구를 1회 요청했습니다".encode() in teacher.request(path)
    signal(mode + "-recovered")


def exercise(root, state, web, origin):
    from autograde.platform_bundle import BundleStore
    from institution_capacity import _login
    from recovered_python_class import _check_history, _check_portal, _teacher

    base = Path(__file__).resolve().parents[2]
    demo = runpy.run_path(str(base / "scripts/demo_python_class.py"))
    admin, csrf = _teacher(demo, state, web)
    portal, token = _login(demo, web, "990001", state.pin)
    course = "/student/api/course/" + state.course
    records = [(state.final, 100, state.final_digest), (state.first, 60, state.first_digest)]
    _check_portal(portal, course, state.assignment, *records)
    selected = portal.request(course)["result"]
    claim = portal.request(course + "/claims", form=dict(assignment_id=state.assignment, csrf=selected["csrf"],
                           request_id=secrets.token_hex(16)))["result"]["claim"]
    assert claim["api_url"] == origin.public_base_url
    client = demo["redeem"](origin, claim["code"], state.assignment)
    _check_history(client, state.assignment, records)
    store = BundleStore(base / "fault-bundles")
    handles = (admin, portal, client, demo["field"], lambda source: demo["_submission_bundle"](store, source))
    partial = (base / "src/autograde/workshops/python_bicycle/instructor/partial.py").read_bytes()
    database = root / "data/state.sqlite3"
    assert database.stat().st_dev == Path("/dev/vda").stat().st_rdev
    signal("baseline")
    recover("offline", course, handles, state, records, partial + b"\n# offline\n", database)
    # A short bounded delay makes a running managed test observable without changing the grading limits.
    recover("running", course, handles, state, records, b"import time\ntime.sleep(.45)\n" + partial, database)
    assert len(records) == len({r[0] for r in records}) == len({r[2] for r in records}) == 4
    client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    client.request("/v1/accepted-assignments", expected=(401,))
    portal.request("/student/api/logout", form=dict(csrf=token))
    assert not portal.request("/student/api/bootstrap")["result"]["authenticated"]
    admin.request("/instructor/logout", form=dict(csrf=csrf), expected=(303,))
    admin.request("/instructor/api/v1/bootstrap", expected=(401,))
    signal("history")


def main():
    assert __debug__ and sys.platform == "linux" and os.geteuid() == os.getuid() == 1000
    assert os.environ["DOCKER_HOST"] == "unix:///run/autograde-grader/docker.sock"
    assert os.environ["DOCKER_CONFIG"] == "/run/autograde-grader/client"
    assert not os.path.lexists("/run/docker.sock") and os.listdir("/sys/class/net") == ["lo"]
    here = Path(__file__).resolve().parent
    root = here.parents[1]
    sys.path[:0] = [str(here), str(root), str(root / "src")]
    import engine_fault84_trial as trial
    from scripts.portal_update import receipt_install as current

    assert current.VERSION == "R10.49.62"
    trial.compact_release = {62: current}.__getitem__
    trial.exercise_faults = exercise
    kits = root / "standard/server"
    args = SimpleNamespace(kits=kits, release=62, edition="standard", page=None,
                           tool=kits / "Autograde-Setup.pyz", sha256=current.SETUP_PIN,
                           operations=kits / "Autograde-Operate.pyz", operations_sha256=current.OPERATIONS_PIN)
    stage = root / "stage"
    stage.mkdir(mode=0o700)
    with trial.exclusive_rehearsal():
        signal("setup")
        trial.run_trial(stage, args)
    signal("clean")


if __name__ == "__main__":
    os.set_inheritable(3, False)
    try:
        main()
    except Exception as exc:
        # Whitelisted stage codes and line numbers only, never URLs, bodies, IDs or credentials.
        if type(exc).__name__ == "DemoHTTPError" and type(getattr(exc, "status", None)) is int:
            signal(f"unexpected HTTP{exc.status:03d}")
        frames = []
        trace = exc.__traceback__
        sources = ["engine_fault84_session", "engine_fault84_trial", "test_python_institution_install",
                   "recovered_python_class", "check_fast_classroom_upgrade", "classroom_https",
                   "test_institution_outage", "demo_python_class", "institution_capacity"]
        while trace is not None:
            stem = Path(trace.tb_frame.f_code.co_filename).stem
            if stem in sources:
                frames.append(str(sources.index(stem)) + ":" + str(trace.tb_lineno))
            trace = trace.tb_next
        label = type(exc).__name__
        if not re.fullmatch(r"[a-zA-Z]{1,40}", label):
            label = "Exception"
        signal("failure " + label + " " + ",".join(frames[-6:]))
        sys.exit(1)
