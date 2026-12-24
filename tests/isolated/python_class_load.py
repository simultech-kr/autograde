"""Two synchronized HTTPS submission waves in the disposable Python classroom.

All student actions go through the reverse proxy. Local SQLite is read for
timing and reconciliation, never used to create a session, receipt or score.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from importlib.resources import files
import json
from math import ceil
import os
from pathlib import Path
import re
import runpy
import secrets
import tempfile
import threading
import time

from autograde.platform_bundle import BundleStore


def _timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _seconds(samples):
    """Nearest-rank p95, including slow but successful requests."""
    ordered = sorted(samples)
    assert ordered and ordered[0] >= 0
    return {"p95": round(ordered[ceil(.95 * len(ordered)) - 1], 3), "max": round(ordered[-1], 3)}


def _enroll(service, course, students, existing):
    # Distinct synthetic credentials, issued for this run only.
    pins = {}
    used = set(existing.values())
    while len(pins) < students:
        pin = secrets.token_hex(12)
        if pin not in used:
            used.add(pin)
            pins[f"998{len(pins):03d}"] = pin
    demo = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/demo_python_class.py"))
    # Stay below the real registration limit of 60 accounts per minute, including
    # the three students already signed up for this classroom.
    batch_size = 60 - len(existing)
    entries = list(pins.items())
    for offset in range(0, len(entries), batch_size):
        if offset:
            time.sleep(61)
        demo["seed_members"](service.state, course, dict(entries[offset:offset + batch_size]))
    return pins


def _answers(students):
    # Keep the client archive store separate so the server really has to ingest each upload.
    private = files("autograde").joinpath("workshops", "python_bicycle", "instructor")
    result = []
    with tempfile.TemporaryDirectory() as folder:
        client = BundleStore(Path(folder) / "archives")
        source = Path(folder) / "workspace"
        source.mkdir()
        for filename in ("partial.py", "solution.py"):
            code = private.joinpath(filename).read_bytes()
            attempts = []
            for _ in range(students):
                (source / "main.py").write_bytes(code + b"\n# " + secrets.token_hex(8).encode() + b"\n")
                archive = client.create_from_directory(source, kind="submission")
                attempts.append((archive.path.read_bytes(), archive.digest, secrets.token_hex(16)))
            result.append(attempts)
    assert len({digest for wave in result for _, digest, _ in wave}) == students * 2
    return result


def _deadline(admin, course, assignment, *, final):
    now = datetime.now(timezone.utc)
    due = _timestamp(admin.state.get_bundle_assignment(assignment).due_at)
    margin = timedelta(seconds=25)
    if due < now + margin:
        release = admin.extend_deadline(course, assignment, now + margin, "합성 수업의 동시 제출 점검")
        due = _timestamp(release.due_at)
    if final:
        # Fast machines still exercise the last 25 seconds of a real server deadline.
        wait = (due - now - margin).total_seconds()
        assert wait < 120, "Use the short-lived test deadline"
        time.sleep(max(0, wait))
    return due


def _observe(state, assignment, previous, futures):
    """Record the server's actual RUNNING timestamp before publication replaces it."""
    running = {}
    stop = time.monotonic() + 360
    while time.monotonic() < stop:
        for task in futures:
            if task.done():
                task.result()  # Surface transport failures immediately.
        with state._connection() as connection:
            rows = connection.execute(
                "SELECT submission_id,state,updated_at FROM bundle_submission_requests WHERE assignment_id=?",
                (assignment,),
            ).fetchall()
        current = [row for row in rows if row["submission_id"] not in previous]
        published = set()
        for row in current:
            status, sid = row["state"], row["submission_id"]
            if status == "running":
                running[sid] = _timestamp(row["updated_at"])
            elif status == "published":
                published.add(sid)
            else:
                assert status in {"accepted", "queued", "graded"}, "Grading did not succeed: " + status
        if len(published) == len(futures):
            assert set(running) == published, "Missing RUNNING timestamps, cannot certify queue latency"
            return running
        time.sleep(.1)
    raise TimeoutError("The class was not fully graded and published within 360 seconds")


def wave_timing(state, assignment, running, submission_ids):
    """Aggregate server timestamps, not polling times or differences of percentiles.

    RUNNING starts before workspace preparation. GRADED is the timestamp passed
    to record_bundle_graded_result. These are not isolated process CPU times.
    """
    ids = tuple(submission_ids)
    if not ids or len(set(ids)) != len(ids) or set(ids) != set(running):
        raise ValueError("Each submission must have exactly one RUNNING timestamp")
    placeholders = ",".join("?" for _ in ids)
    with state._connection() as db:
        rows = db.execute(f"""
            SELECT r.submission_id, t.accepted_at, g.created_at, g.published_at
            FROM bundle_submission_requests r
            JOIN bundle_submission_receipts t USING (submission_id, student_id)
            JOIN bundle_submission_results g USING (submission_id, student_id)
            WHERE r.assignment_id=? AND r.submission_id IN ({placeholders})
              AND r.state='published' AND g.published_at IS NOT NULL
        """, (assignment, *ids)).fetchall()
    if len(rows) != len(ids) or {row[0] for row in rows} != set(ids):
        raise ValueError("Expected one published result for each submission in the wave")
    waits, grades, releases, totals = [], [], [], []
    for sid, receipt, created, published in rows:
        accepted, graded, released = map(_timestamp, (receipt, created, published))
        started = running[sid]
        if (any(at.utcoffset() is None for at in (accepted, started, graded, released))
                or not accepted <= started <= graded <= released):
            raise ValueError("Expected chronological server timestamps with time zones")
        waits.append((started - accepted).total_seconds())
        grades.append((graded - started).total_seconds())
        releases.append((released - graded).total_seconds())
        totals.append((released - accepted).total_seconds())
    return dict(submissions=len(rows), receipt_to_running_seconds=_seconds(waits),
                running_to_graded_seconds=_seconds(grades), graded_to_publication_seconds=_seconds(releases),
                receipt_to_publication_seconds=_seconds(totals))


def _wave(admin, assignment, clients, attempts, due, previous):
    count = len(clients)
    gate = threading.Barrier(count, timeout=20)
    route = f"/v1/assignments/{assignment}/submissions"

    def submit(index):
        data, digest, key = attempts[index]
        gate.wait()
        started = time.monotonic()
        reply = clients[index].request(route, archive=data, idempotency_key=key, expected=(202,))
        elapsed = time.monotonic() - started
        assert not reply["replayed"] and reply["submission"]["source_sha256"] == digest
        sid = reply["submission"]["submission_id"]
        if index % 5 == 0:
            retry = clients[index].request(route, archive=data, idempotency_key=key, expected=(202,))
            assert retry["replayed"] and retry["submission"]["submission_id"] == sid
        return sid, elapsed

    with ThreadPoolExecutor(max_workers=count) as pool:
        futures = [pool.submit(submit, i) for i in range(count)]
        running = _observe(admin.state, assignment, set(previous), futures)
        ids, latency = zip(*(task.result() for task in futures))
    assert len(set(ids)) == count and set(ids) == set(running)
    expected = 100 if previous else 60
    waiting, published, margins = [], [], []
    for index, sid in enumerate(ids):
        receipt = admin.state.get_bundle_receipt(sid)
        result = clients[index].request(f"/v1/submissions/{sid}/result")["result"]
        assert receipt.submission_id == result["submission_id"] == sid
        assert receipt.source_digest == result["source_sha256"] == attempts[index][1]
        assert receipt.runner_image == admin.runner_image and _timestamp(receipt.due_at) == due
        assert result["score"] == expected and result["max_score"] == 100
        best = result["previous_best"]
        if previous:
            assert best["submission_id"] == previous[index] and best["score"] == 60
        else:
            assert not best
        accepted = _timestamp(receipt.accepted_at)
        margins.append((due - accepted).total_seconds())
        assert margins[-1] > 0
        waiting.append((running[sid] - accepted).total_seconds())
        published.append((_timestamp(result["published_at"]) - accepted).total_seconds())
        assert published[-1] >= waiting[-1]
    if os.environ.get("AUTOGRADE_CAPACITY_TIMING") == "1":
        timing = wave_timing(admin.state, assignment, running, ids)
        assert timing["receipt_to_running_seconds"] == _seconds(waiting)
        assert timing["receipt_to_publication_seconds"] == _seconds(published)
        print("CLASS_TIMING", "final" if previous else "first", json.dumps(timing, allow_nan=False), flush=True)
    return ids, {
        "published": count, "score": expected, "verified_replays": len(range(0, count, 5)),
        "https_receipt_seconds": _seconds(latency), "receipt_to_running_seconds": _seconds(waiting),
        "receipt_to_publication_seconds": _seconds(published),
        "last_receipt_before_deadline_seconds": round(min(margins), 3),
        "first_receipt_before_deadline_seconds": round(max(margins), 3),
        "published_after_deadline": sum(delay >= left for delay, left in zip(published, margins)),
    }


def _setup_seats(connect, web, api, course, assignment, pins, concurrent):
    gate = threading.Barrier(len(pins), timeout=20) if concurrent else None

    def start_seat(entry):
        if gate is not None:
            gate.wait()
        student, pin = entry
        start = time.monotonic()
        try:
            client = connect(web, api, course, student, pin, assignment)
        except (TimeoutError, ConnectionError) as exc:
            raise RuntimeError("Student login, claim or starter download interrupted") from exc
        return client, time.monotonic() - start

    with ThreadPoolExecutor(max_workers=len(pins) if concurrent else 1) as pool:
        # map keeps the roster order even when the last student finishes first.
        clients, setup = zip(*pool.map(start_seat, pins.items()))
    return clients, _seconds(setup)


def exercise_python_class(session, assignment, *, connect, students=20, concurrent_login=False):
    """Run only against scripts/demo_python_class.py's disposable HTTPS teaching fixture."""
    web, api, course, _, existing, admin, _ = session
    if not (20 <= students <= 60 and admin.paths.root.parent.name.startswith("autograde-python-demo-")
            and all(re.fullmatch(r"https://127\.0\.0\.1:\d+", server.public_base_url) for server in (web, api))):
        raise ValueError("A local HTTPS demo classroom and 20–60 synthetic students are required")
    assert admin.grading_runtime in {"docker", "podman"}
    assert admin.state.get_bundle_assignment(assignment).course_key == course
    pins = _enroll(web.facade.instructor.students, course, students, existing)
    partial, solution = _answers(students)
    _deadline(admin, course, assignment, final=False)
    clients, setup = _setup_seats(connect, web, api, course, assignment, pins, concurrent_login)
    print("HTTPS ready for concurrent submissions", len(clients), setup, flush=True)
    first_due = _deadline(admin, course, assignment, final=False)
    first_ids, first = _wave(admin, assignment, clients, partial, first_due, ())
    final_due = _deadline(admin, course, assignment, final=True)
    final_ids, final = _wave(admin, assignment, clients, solution, final_due, first_ids)
    assert final["first_receipt_before_deadline_seconds"] <= 25.1

    # A lost response from before close is recoverable; a new attempt is not accepted.
    time.sleep(max(0, (final_due - datetime.now(timezone.utc)).total_seconds()) + .05)
    route = f"/v1/assignments/{assignment}/submissions"
    data, _, key = solution[0]
    retry = clients[0].request(route, archive=data, idempotency_key=key, expected=(202,))
    assert retry["replayed"] and retry["submission"]["submission_id"] == final_ids[0]
    refused = clients[0].request(route, archive=data, idempotency_key=secrets.token_hex(16), expected=(403,))
    assert refused["error"]["code"] == "assignment_closed"
    clients[1].request(f"/v1/submissions/{final_ids[0]}/result", expected=(403, 404))

    rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=assignment)
    selected = {row.student_key: row for row in rows if row.student_key in pins}
    assert len(selected) == students
    for student, sid in zip(pins, final_ids):
        row = selected[student]
        assert row.latest_submission_id == sid and row.submission_count == 2 and row.latest_score == 100
        assert row.download_count == 1 and row.acceptance_count == 1
    with admin.state._connection() as connection:
        counts = connection.execute(
            """SELECT count(*), count(DISTINCT r.student_id), count(DISTINCT t.receipt_id),
                      count(DISTINCT g.result_id), count(g.published_at)
               FROM bundle_submission_requests r
               LEFT JOIN bundle_submission_receipts t USING(submission_id, student_id)
               LEFT JOIN bundle_submission_results g USING(submission_id, student_id)
               WHERE r.assignment_id=?""", (assignment,)).fetchone()
    assert tuple(counts) == (2 * students, students, 2 * students, 2 * students, 2 * students)
    for client in clients:
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    return {"students": students, "workers": web.readiness_check.workers[0].worker_count,
            "unique_receipts": counts[2], "unique_results": counts[3],
            "concurrent_login": concurrent_login, "setup_seconds_per_student": setup,
            "web_retries_429": sum(client.web_retries_429 for client in clients),
            "first": first, "resubmission": final, "previous_best_verified": students,
            "late_retry_recovered": True, "late_new_attempt_refused": True,
            "result_read_retries": sum(client.result_retries for client in clients),
            "catalog_read_retries": sum(client.catalog_retries for client in clients),
            "api_retries_busy": sum(client.retries_busy for client in clients),
            "api_retries_429": sum(client.retries_429 for client in clients)}
