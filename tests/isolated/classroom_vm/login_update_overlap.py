"""Exercise a new web login from each synthetic seat during real IDE grading."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import tarfile
from threading import Barrier
import time

import institution_capacity as ide


N = 40


def _status(state, assignment, ids):
    with state._connection() as db:
        rows = db.execute(
            "SELECT submission_id,state FROM bundle_submission_requests WHERE assignment_id=?",
            (assignment,),
        ).fetchall()
    active = [row["state"] for row in rows if row["submission_id"] in ids]
    assert len(active) == N and set(active) <= {"accepted", "queued", "running", "graded", "published"}
    return dict(pending=N - active.count("published"), running=active.count("running"))


def graded_logins(app, demo, admin, trial, seats, roster, pins, sources, owner, teacher):
    ide._guard(app.web, app.api, admin.paths.root, N)
    keys = list(roster)
    assert len(keys) == len(seats) == N and list(pins) == keys
    assert all(len(attempts) == 1 for attempts in roster.values())
    path = f"/v1/assignments/{trial.assignment}/submissions"
    submit_gate = Barrier(N, timeout=30)
    login_gate = Barrier(N, timeout=30)

    def prepare(i):
        portal = demo["Browser"](app.web)
        csrf = portal.request("/student/api/bootstrap")["result"]["csrf"]
        return portal, csrf

    def submit(i):
        correct = i % 2 == 0
        bundle, digest, key = sources[int(correct)][i]
        with tarfile.open(fileobj=BytesIO(bundle), mode="r:gz") as archive:
            content = archive.extractfile("main.py").read()
        assert "sha256:" + sha256(bundle).hexdigest() == digest
        submit_gate.wait()
        client = seats[i].client
        reply = client.request(path, archive=bundle, idempotency_key=key, expected=(202,))
        sid = reply["submission"]["submission_id"]
        assert reply["replayed"] is False and reply["submission"]["source_sha256"] == digest
        if i % 5 == 0:
            retry = client.request(path, archive=bundle, idempotency_key=key, expected=(202,))
            assert retry["replayed"] and retry["submission"]["submission_id"] == sid
            assert retry["submission"]["source_sha256"] == digest
        return sid, 100 if correct else 60, digest, content

    def login(i):
        portal, token = anonymous[i]
        form = dict(student_key=keys[i], password=pins[keys[i]], csrf=token)
        login_gate.wait()
        started = time.monotonic_ns()
        # Never replay the password even when the HTTPS test client normally retries a 429.
        response = portal.request("/student/api/login", form=form, expected=(200, 429, 503))
        elapsed = (time.monotonic_ns() - started + 999999) // 1000000
        assert response.get("ok") is True and response["result"]["student"] == {
            "student_key": keys[i], "verified": True}
        assert portal.retries_429 == 0
        # Login invalidates the old browser session. Keep the original IDE client.
        seats[i].portal, seats[i].csrf = portal, response["result"]["csrf"]
        return elapsed

    def verify(i):
        sid, score, digest, _ = submitted[i]
        outcome = ide._wait(seats[i].client, sid, i / N)
        ide._verify(seats[i], trial.course, trial.assignment, sid, digest, score,
                    roster[keys[i]][0], outcome, keys[i])
        receipt = admin.state.get_bundle_receipt(sid)
        assert receipt.source_digest == digest and receipt.runner_image == admin.runner_image

    with ThreadPoolExecutor(max_workers=N) as pool:
        anonymous = list(pool.map(prepare, range(N)))
        submitted = list(pool.map(submit, range(N)))
        ids = {row[0] for row in submitted}
        assert len(ids) == N
        stop = time.monotonic() + 20
        before = _status(admin.state, trial.assignment, ids)
        while not before["running"] and before["pending"] and time.monotonic() < stop:
            time.sleep(.05)
            before = _status(admin.state, trial.assignment, ids)
        assert 1 <= before["running"] <= 2 and before["pending"] > before["running"]
        timings = sorted(pool.map(login, range(N)))
        after = _status(admin.state, trial.assignment, ids)
        assert 0 <= after["running"] <= 2 and after["pending"] <= before["pending"]
        list(pool.map(verify, range(N)))
    assert _status(admin.state, trial.assignment, ids) == dict(pending=0, running=0)
    for key, record in zip(keys, submitted, strict=True):
        roster[key].append(record)
    route = "/instructor/operations"
    teacher.request(route + "/status", expected=(403,))
    rows = owner.request(route + "/status")["overview"]["student_login_requests"]
    assert rows[0] == ["로그인 성공 (200)", "80건"] and len(rows) == 6
    assert all(count == "0건" for _, count in rows[1:])
    page = owner.request(route)
    assert b'data-ops-group="student_login_requests"' in page and "80건".encode() in page
    return dict(before=before, after=after, retries=0, login_successes=len(timings),
                operations_successes=80, p95_ms=timings[37], max_ms=timings[-1], results_verified=len(ids))
