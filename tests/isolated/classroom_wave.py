"""Time one synthetic class over two independent loopback HTTPS origins."""
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from http.client import IncompleteRead
import secrets
from threading import Barrier
import time
from types import SimpleNamespace

from autograde.platform_bundle import BundleStore
import gradebook_class_load as lesson

web, ide, load = lesson.web, lesson.ide, lesson.load


def practice(seats, package):
    """Keep the original synchronized browser requests and never retry an incomplete body."""
    assert len(seats) == 20 and package.startswith(b"PK")
    expected = sha256(package).digest()

    def observer(seat):
        def request(path, *, form):
            try:
                payload = seat.portal.request(path, form=form)
            except IncompleteRead as err:
                print("Incomplete practice response", len(err.partial), "received,", err.expected,
                      "remaining,", len(package), "expected ZIP bytes", flush=True)
                raise
            assert len(payload) == len(package)
            return payload
        return SimpleNamespace(scope=seat.scope, course_csrf=seat.course_csrf, portal=SimpleNamespace(request=request))

    measured = web._practice([observer(s) for s in seats], expected)
    print("Practice ZIP bytes verified for", len(seats), "students:", len(package), flush=True)
    return measured


def attempts(app):
    """Build all answers before timing. Vary only runtime, not correctness or network access."""
    unit = app.source / "src/autograde/workshops/python_bicycle/instructor"
    client = BundleStore(app.stage / "client-archives")
    folder = app.stage / "answers"
    folder.mkdir()
    result = {}
    for correct, name in ((False, "partial.py"), (True, "solution.py")):
        raw = (unit / name).read_bytes()
        for index in range(40):
            # Five per route are slower in each wave. Alternate within each route.
            second = (index % 2 == 0) == correct
            slow = index % 8 in ((2, 7) if second else (0, 5))
            prefix = b"import time\ntime.sleep(0.20)\n" if slow else b""
            body = prefix + raw + b"\n# " + secrets.token_hex(8).encode() + b"\n"
            (folder / "main.py").write_bytes(body)
            item = client.create_from_directory(folder, kind="submission")
            data = item.path.read_bytes()
            assert item.digest == "sha256:" + sha256(data).hexdigest()
            result[correct, index] = data, item.digest, body, secrets.token_hex(16), slow
    assert len({v[1] for v in result.values()}) == 80
    return result


def _observed(state, task, running, readings):
    """Pair client and persisted timestamps by receipt. Keep no student or submission identifier."""
    measured = load.wave_timing(state, task.assignment, running, [r[0][0] for r in readings])
    with state._connection() as db:
        rows = db.execute("""
            SELECT t.submission_id,t.accepted_at,g.created_at,g.published_at
            FROM bundle_submission_receipts AS t JOIN bundle_submission_results AS g
            USING(submission_id, student_id) WHERE t.course_key=? AND t.assignment_id=?
        """, (task.course, task.assignment)).fetchall()
    timeline = {sid: tuple(map(load._timestamp, times)) for sid, *times in rows}
    samples = []
    for record, route, slow, retry, due, receipt, visible, observed in readings:
        sid = record[0]
        accepted, graded, disclosed = timeline[sid]
        started = running[sid]
        def us(start, end):
            assert start <= end
            return round((end-start).total_seconds()*1_000_000)
        samples.append(dict(route=route, slow=slow, replay=retry, margin=us(accepted, due),
                            receipt=receipt, visible=visible, wait=us(accepted, started),
                            grade=us(started, graded), release=us(graded, disclosed),
                            published=us(accepted, disclosed), read=us(disclosed, observed)))
    # Avoid preserving row-to-seat order. Evidence contains only elapsed microseconds.
    samples.sort(key=lambda row: (row["route"], row["visible"], row["receipt"]))
    return dict(samples=samples, server=measured)


def run(admin, task, seats, roster, sources, due, second):
    assert len(roster) == len(seats) == 40
    previous = {r[0] for entries in roster.values() for r in entries}
    assert len(previous) == 40 * int(second)
    barrier = Barrier(40, timeout=40)
    endpoint = f"/v1/assignments/{task.assignment}/submissions"

    def send(i, student, seat):
        correct = (i % 2 == 0) == second
        blob, digest, content, key, slow = sources[correct, i]
        retry = not second and i % 5 == 0
        browser = isinstance(seat, web.WebSeat)
        if browser:
            _, seat.course_csrf, seat.revision = web._overview(
                seat.portal, seat.scope, task.course, student, task.assignment)
            form = dict(csrf=seat.course_csrf, revision=seat.revision, request_id=key,
                        source=base64.urlsafe_b64encode(content).decode("ascii").rstrip("="))
        barrier.wait()
        start = time.monotonic_ns()
        if browser:
            reply = web._post(seat, form)
            elapsed = (time.monotonic_ns() - start) // 1000
            assert (reply["student_key"], reply["course_key"], reply["assignment_id"]) == (
                student, task.course, task.assignment)
            sid = reply["submission_id"]
            if retry:
                assert web._post(seat, form) == dict(reply, replayed=True)
        else:
            reply = seat.client.request(endpoint, archive=blob, idempotency_key=key, expected=(202,))
            elapsed = (time.monotonic_ns() - start) // 1000
            sid = reply["submission"]["submission_id"]
            assert reply["submission"]["source_sha256"] == digest
            if retry:
                replay = seat.client.request(endpoint, archive=blob, idempotency_key=key, expected=(202,))
                assert replay["replayed"] and replay["submission"]["submission_id"] == sid
                assert replay["submission"]["source_sha256"] == digest
        assert reply["replayed"] is False
        receipt = admin.state.get_bundle_receipt(sid)
        assert receipt.runner_image == admin.runner_image
        record = sid, 100 if correct else 60, receipt.source_digest, content
        prior = roster[student][0] if second else None
        if browser:
            lesson.mixed._result(task, seat, student, i, record, prior)
        else:
            assert receipt.source_digest == digest
            result = ide._wait(seat.client, sid, i / 40)
        visible = (time.monotonic_ns() - start) // 1000
        observed = datetime.now(timezone.utc)
        if not browser:
            ide._verify(seat, task.course, task.assignment, sid, digest, record[1], prior, result, student)
        return record, "web" if browser else "ide", slow, retry, due, elapsed, visible, observed

    with ThreadPoolExecutor(max_workers=40) as pool:
        futures = [pool.submit(send, i, k, s) for i, (k, s) in enumerate(zip(roster, seats, strict=True))]
        running = load._observe(admin.state, task.assignment, previous, futures)
        readings = [f.result() for f in futures]
    result = _observed(admin.state, task, running, readings)
    for entries, row in zip(roster.values(), readings, strict=True):
        entries.append(row[0])
    return result
