"""Two simultaneous submission channels on a disposable, installed portal."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.client import HTTPSConnection
import io
import json
import tarfile
from threading import Barrier
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

import check_rubric_installation as kit
from check_installed_class import _course, _reject_duplicate
import institution_capacity as ide
import institution_web_capacity as web
from institution_capacity_export import verify_exports
import python_class_load as load
from test_institution_outage import _owned_supervisor


N = 40


def _lookup(client, assignment, key, *, record, latest):
    """Check an IDE receipt over the rehearsal's own loopback TLS connection."""
    origin = urlsplit(client.server.public_base_url)
    assert origin.scheme == "https" and origin.port and origin.netloc == f"127.0.0.1:{origin.port}"
    assert not (origin.path or origin.query or origin.fragment)
    assert client.authorization.startswith("Bearer ")
    conn = HTTPSConnection(origin.hostname, origin.port, timeout=20, context=client.server.demo_tls_context)
    try:
        conn.request("GET", f"/v1/assignments/{assignment}/submission-receipt",
                     headers={"Authorization": client.authorization, "Idempotency-Key": key})
        response = conn.getresponse()
        assert response.status == 200
        value = json.loads(response.read(64 << 10))
    finally:
        conn.close()
    assert value["lookup"] == "bundle-receipt-v1"
    assert value["key_sha256"] == sha256(key.encode("ascii")).hexdigest()
    assert value["latest_submission_id"] == latest
    row = value["submission"]
    assert row["submission_id"] == record[0] and row["source_sha256"] == record[2]
    assert row["assignment_id"] == assignment and row["state"] == "published"
    assert row["source_size_bytes"] > 0 and row["received_at"] and "score" not in row


@contextmanager
def _controlled(app):
    config = kit._local_config(app.root, app.ports)
    try:
        with _owned_supervisor(app.root, app.env, app.invoke) as child, kit._proxy(
                app.root, config, app.env, app.web):
            health = app.invoke("check")
            checks = {k: health[k] for k in ("internal", "https")}
            assert all(len(v) >= 8 and all(v.values()) for v in checks.values())
            app.log["routes"].append(checks)
            yield child
    finally:
        config.unlink()


def _pending(state, trial):
    with state._connection() as db:
        count, pending = db.execute("""
            SELECT count(*), count(*) - count(g.published_at)
            FROM bundle_submission_receipts t LEFT JOIN bundle_submission_results g USING(submission_id,student_id)
            WHERE t.assignment_id=? AND t.course_key=?""", (trial.assignment, trial.course)).fetchone()
    assert count == 2 * N
    return pending


def _wave(app, admin, trial, seats, roster, sources, *, second):
    barrier = Barrier(N, timeout=45)
    route = f"/v1/assignments/{trial.assignment}/submissions"
    due = load._deadline(admin, trial.course, trial.assignment, final=second)

    def submit(i, student, seat):
        good = (i % 2 == 0) == second
        bundle, digest, key = sources[int(good)][i]
        with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as archive:
            content = archive.extractfile("main.py").read()
        retry = not second and i % 5 == 0
        if isinstance(seat, web.WebSeat):
            # The deadline is part of the revision. Refresh after an extension.
            if second:
                _, seat.course_csrf, seat.revision = web._overview(
                    seat.portal, seat.scope, trial.course, student, trial.assignment)
            form = dict(csrf=seat.course_csrf, revision=seat.revision, request_id=key,
                        source=base64.urlsafe_b64encode(content).decode("ascii").rstrip("="))
            barrier.wait()
            start = time.monotonic()
            response = web._post(seat, form)
            elapsed = time.monotonic() - start
            assert (response["student_key"], response["course_key"], response["assignment_id"]) == (
                student, trial.course, trial.assignment)
            sid = response["submission_id"]
            if retry:
                assert web._post(seat, form) == dict(response, replayed=True)
        else:
            barrier.wait()
            start = time.monotonic()
            response = seat.client.request(route, archive=bundle, idempotency_key=key, expected=(202,))
            elapsed = time.monotonic() - start
            assert response["submission"]["source_sha256"] == digest
            sid = response["submission"]["submission_id"]
            if retry:
                repeated = seat.client.request(route, archive=bundle, idempotency_key=key, expected=(202,))
                assert repeated["replayed"] and repeated["submission"]["submission_id"] == sid
        assert response["replayed"] is False
        receipt = admin.state.get_bundle_receipt(sid)
        assert receipt.runner_image == admin.runner_image
        if isinstance(seat, ide.Seat):
            assert receipt.source_digest == digest
        margin = (due - load._timestamp(receipt.accepted_at)).total_seconds()
        assert margin >= 0 and (not second or margin <= 25.1)
        record = (sid, 100 if good else 60, receipt.source_digest, content)
        if not second:
            _result(trial, seat, student, i, record, None)
        return record, elapsed, margin

    name = "second" if second else "first"
    with ThreadPoolExecutor(max_workers=N) as pool:
        jobs = [pool.submit(submit, i, key, seat) for i, (key, seat) in enumerate(zip(roster, seats, strict=True))]
        if not second:
            running = load._observe(admin.state, trial.assignment, set(), jobs)
        results = [job.result() for job in jobs]
    for records, row in zip(roster.values(), results, strict=True):
        records.append(row[0])
    app.log[name] = dict(receipt_seconds=load._seconds([row[1] for row in results]),
                         min_remaining_seconds=round(min(row[2] for row in results), 3),
                         max_remaining_seconds=round(max(row[2] for row in results), 3))
    if not second:
        app.log["timing"] = load.wave_timing(admin.state, trial.assignment, running, [r[0][0] for r in results])
    print(name, app.log[name], flush=True)


def _result(trial, seat, student, i, record, prior):
    if isinstance(seat, web.WebSeat):
        # Practice downloads close at the deadline, receipt and score access remain.
        stop = time.monotonic() + 360
        while time.monotonic() < stop:
            response = seat.portal.request(seat.scope)["result"]
            assert response["student_key"] == student and response["course"]["course_key"] == trial.course
            assert response["assignment_scope"] == trial.assignment
            seat.course_csrf = response["csrf"]
            latest, = response["overview"]["latest"]
            assert (latest["assignment_id"], latest["submission_id"], latest["code_version"]) == (
                trial.assignment, record[0], record[2])
            previous = (latest["previous_best_id"], latest["previous_best_score"])
            assert previous == (prior[:2] if prior else (None, None))
            if latest["state"] == "published" and latest["published_at"] is not None:
                assert (latest["score"], latest["max_score"]) == (record[1], 100)
                rows = response["overview"]["history"]
                assert [(r["submission_id"], r["score"], r["code_version"]) for r in rows] == (
                    [record[:3], prior[:3]] if prior else [record[:3]])
                return
            assert latest["state"] in ("accepted", "queued", "running", "graded", "published")
            assert latest["score"] is None
            time.sleep(3)
        raise TimeoutError("No published web result after 360 s")
    else:
        sid, score, digest, _ = record
        result = ide._wait(seat.client, sid, i / N)
        ide._verify(seat, trial.course, trial.assignment, sid, digest, score, prior, result, student)


def _resume(app, demo, trial, pins, roster, seats, sources):
    def confirm(i, student, old):
        portal, csrf = ide._login(demo, app.web, student, pins[student])
        if isinstance(old, web.WebSeat):
            seat = web.WebSeat(portal, csrf, old.scope, "", "")
        else:
            seat = ide.Seat(portal, old.client, csrf)
        prior, latest = roster[student]
        _result(trial, seat, student, i, latest, prior)
        for record in (prior, latest):
            key = sources[int(record[1] == 100)][i][-1]
            if isinstance(seat, web.WebSeat):
                form = dict(action="lookup", csrf=seat.course_csrf, request_id=key)
                reply = portal.request(seat.scope + "/submissions", form=form)["result"]
                assert reply["replayed"] and reply["submission_id"] == record[0]
            else:
                _lookup(seat.client, trial.assignment, key, record=record, latest=latest[0])
        return seat

    with ThreadPoolExecutor(max_workers=10) as pool:
        return list(pool.map(confirm, range(N), pins, seats))


def exercise(app, demo, owner, password, *, replacement=False):
    with _controlled(app) as child:
        teacher, base, course = _course(app, demo, owner, password)
        admin = kit._assignment_admin(app.root, app.log["image"])
        ide._guard(app.web, app.api, admin.paths.root, N)
        pins = ide._roster(N, None)
        ide._enroll(demo, teacher, app.web, course, pins)
        print("Enrolled", N, flush=True)
        due = datetime.now(timezone.utc) + timedelta(seconds=90)
        assignment = demo["publish"](teacher, base, course, admin, due_at=due.isoformat())
        trial = SimpleNamespace(assignment=assignment, course=course)
        for action in ("practice-sharing", "web-submission"):
            web._grant(demo, teacher, base + "/assignments/" + assignment, action)
        starter = {"main.py": (app.source / "src/autograde/workshops/python_bicycle/starter/main.py").read_bytes()}
        roster = {key: [] for key in pins}
        web_users = set(list(pins)[N//2:])

        def connect(website, api, key, student, pin, task):
            if student in web_users:
                return web._connect(demo, website, api, key, student, pin, task)
            return ide._connect(demo, starter, website, api, key, student, pin, task)

        seats, setup = load._setup_seats(connect, app.web, app.api, course, assignment, pins, True)
        print("Setup", setup, flush=True)
        app.log.update(setup_seconds=setup, students=N, web=len(web_users), ide=N-len(web_users))
        sources = load._answers(N + 1)
        _wave(app, admin, trial, seats, roster, sources, second=False)
        assert not _reject_duplicate(app.root, seats[0], assignment, sources[0][0], sources[0][-1])
        _wave(app, admin, trial, seats, roster, sources, second=True)
        start = time.monotonic()
        child.kill()
        assert child.wait(timeout=10) < 0
        pending = _pending(admin.state, trial)
        assert 0 < pending <= N
        print("Own supervisor interrupted", pending, flush=True)

    for log in ("web.log", "portal.log"):
        assert b'"event":"supervisor_lost"' in (app.root / "logs" / log).read_bytes()
    leftover = _pending(admin.state, trial)
    assert 0 < leftover <= pending
    app.log.update(unpublished_on_stop=pending, unpublished_on_restart=leftover,
                   drain_seconds=round(time.monotonic() - start, 3))
    with app.serving():
        due = load._timestamp(admin.state.get_bundle_assignment(assignment).due_at)
        remaining = (due - datetime.now(timezone.utc)).total_seconds()
        assert remaining <= 26
        time.sleep(max(0, remaining + 0.1))
        active = _resume(app, demo, trial, pins, roster, seats, sources)
        assert not _pending(admin.state, trial)
        ide._reconcile(admin.state, trial, roster, web_users=web_users)
        teacher, _ = kit._login(demo, app.web, "faculty", password)
        verify_exports(teacher, course, assignment, roster)
        print("Reconciled", 2*N, flush=True)
    archive = app.backup(0, receipts=2*N)
    assert not list((app.root / "data/bundles").glob(".incoming-*"))
    app.log.update(submissions=2*N, published=2*N, receipt_lookups=2*N, replays=N//5,
                   rejected_upload_persisted=False, admission_check_passed=True,
                   verified_backup_receipts=2*N, lookup_after_deadline=True, exports=["latest", "best"])
    if replacement:
        from restore_class import replace_and_check
        replace_and_check(app, demo, admin, trial, pins, roster, active, teacher, password, archive)
