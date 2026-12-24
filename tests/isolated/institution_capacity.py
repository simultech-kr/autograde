"""Capacity rehearsal against a newly installed server. Only disposable, local HTTPS sessions."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import http.client
import io
import json
import os
import re
import secrets
import tarfile
import threading
import time
from urllib.parse import urlsplit

from institution_capacity_export import verify_exports
from python_class_load import _answers, _observe, _seconds, _setup_seats, _timestamp, wave_timing


@dataclass(repr=False)
class Seat:
    portal: object
    client: object
    csrf: str


def _guard(web, api, root, students):
    if (type(students) is not int or not 20 <= students <= 60 or not __debug__
            or root.name != "data" or root.parent.name != "server"
            or not root.parent.parent.name.startswith("ag-setup-")
            or not all(re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", s.public_base_url)
                       and 1 <= int(s.public_base_url.rsplit(":", 1)[1]) <= 65535
                       for s in (web, api)) or web.public_base_url == api.public_base_url):
        raise ValueError("A fresh loopback HTTPS installation with 20–60 simulated students is required")


def _roster(count, existing):
    pins, used = {}, {existing}
    while len(pins) < count:
        pin = secrets.token_hex(12)
        if pin not in used:
            used.add(pin)
            pins[f"998{len(pins):03d}"] = pin
    return pins


def _enroll(demo, teacher, web, course, pins):
    """Use the instructor's actual CSV template, multipart preview and confirmation."""
    path = f"/courses/{course}/instructor/registrations"
    csrf = demo["field"](teacher.request(path), "csrf")
    template = teacher.request(path + "/template.csv").decode("utf-8-sig")
    header = template.splitlines()[0]
    assert header == "student_key"
    csv = header + "\n" + "".join(f"{key}\n" for key in pins)
    boundary = secrets.token_hex(24)
    part = f'--{boundary}\r\nContent-Disposition: form-data; name='
    body = (f'{part}"csrf"\r\n\r\n{csrf}\r\n{part}"file"; filename="trial.csv"\r\n'
            f'Content-Type: text/csv\r\n\r\n{csv}\r\n--{boundary}--\r\n').encode()
    origin = urlsplit(web.public_base_url)
    conn = http.client.HTTPSConnection(origin.hostname, origin.port, timeout=30, context=web.demo_tls_context)
    try:
        conn.request("POST", path + "/roster", body, {
            "Cookie": teacher.cookie, "Origin": web.public_base_url,
            "Content-Type": f"multipart/form-data; boundary={boundary}"})
        with conn.getresponse() as response:
            if response.status == 429:
                print("ROSTER_PREVIEW_LIMITED", flush=True)
            assert response.status == 200, f"Roster CSV preview returned HTTP {response.status}"
            preview = response.read()
    finally:
        conn.close()
    assert f"<dt>새 학번</dt><dd>{len(pins)}명</dd>".encode() in preview
    _confirm_roster(demo, teacher, course, csrf, preview, len(pins))
    for index, (student, password) in enumerate(pins.items()):
        if index == 59:
            # One existing member is already counted by the global 60/minute signup limit.
            time.sleep(61)
        _activate_member(demo, teacher, web, course, student, password, csrf)


def _confirm_roster(demo, teacher, course, csrf, preview, count):
    applied = teacher.request(f"/courses/{course}/instructor/registrations/roster/confirm", form=dict(
        csrf=csrf, confirm="yes", change_id=demo["field"](preview, "change_id")))
    assert f"추가 {count}명".encode() in applied


def enroll_one(demo, teacher, course, student):
    """Exercise single-student allow-list confirmation, then sign up as the student."""
    base = f"/courses/{course}/instructor"
    csrf = demo["field"](teacher.request(base + "/students"), "csrf")
    preview = teacher.request(base + "/students", form=dict(csrf=csrf, student_key=student))
    _confirm_roster(demo, teacher, course, csrf, preview, 1)
    password = secrets.token_hex(12)
    _activate_member(demo, teacher, teacher.server, course, student, password, csrf)
    return password


def _activate_member(demo, teacher, web, course, student, password, instructor_csrf):
    portal = demo["Browser"](web)
    csrf = portal.request("/student/api/bootstrap")["result"]["csrf"]
    signup = portal.request("/student/api/register", form=dict(
        student_key=student, password=password, csrf=csrf))["result"]
    assert signup["student"] == {"student_key": student, "verified": False}
    pending = portal.request("/student/api/enroll", form=dict(
        csrf=signup["csrf"], course_keys=json.dumps([course])))["result"]
    selected, = [row for row in pending["courses"] if row["course_key"] == course]
    assert selected["eligible"] and selected["status"] == "pending" and not selected["enrolled"]
    receipt = teacher.request(f"/courses/{course}/instructor/registrations/code", form=dict(
        csrf=instructor_csrf, student_key=student, purpose="activate",
        reason="Synthetic student identity check", confirm="yes"))
    token, = re.findall(rb'<input readonly value="(ACT1-[A-Za-z0-9_-]+)"', receipt)
    activated = portal.request("/student/api/activate", form=dict(
        csrf=pending["csrf"], token=token.decode("ascii")))["result"]
    assert activated["student"] == {"student_key": student, "verified": True}
    course_row, = [row for row in activated["courses"] if row["course_key"] == course]
    assert course_row["enrolled"] and course_row["status"] == "matched"
    portal.request("/student/api/logout", form=dict(csrf=activated["csrf"]))


def _login(demo, web, student, pin):
    portal = demo["Browser"](web)
    csrf = portal.request("/student/api/bootstrap")["result"]["csrf"]
    auth = portal.request("/student/api/login", form=dict(student_key=student, password=pin, csrf=csrf))["result"]
    assert auth["student"] == {"student_key": student, "verified": True}
    return portal, auth["csrf"]


def _connect(demo, starter, web, api, course, student, pin, assignment):
    portal, csrf = _login(demo, web, student, pin)
    path = "/student/api/course/" + course
    current = portal.request(path)["result"]
    assert current["student_key"] == student and current["course"]["course_key"] == course
    issued = portal.request(path + "/claims", form=dict(
        assignment_id=assignment, csrf=current["csrf"], request_id=secrets.token_hex(16)))["result"]
    claim = issued["claim"]
    assert issued["student_key"] == student and claim["assignment_id"] == assignment
    assert claim["api_url"] == api.public_base_url
    client = demo["redeem"](api, claim["code"], assignment, starter_source=starter["main.py"])
    return Seat(portal, client, csrf)


def _wait(client, sid, offset):
    deadline = time.monotonic() + 360
    # Stagger status reads across a shared IP. Uploads themselves start together.
    time.sleep(.5 + offset * 2)
    while time.monotonic() < deadline:
        state = client.request(f"/v1/submissions/{sid}")["submission"]["state"]
        if state == "published":
            return client.request(f"/v1/submissions/{sid}/result")["result"]
        if state not in {"accepted", "queued", "running", "graded"}:
            raise RuntimeError("Class submission did not reach publication")
        time.sleep(3)
    raise TimeoutError("Class grading exceeded 360 seconds")


def _verify(seat, course, assignment, sid, digest, score, prior, result, student):
    assert (result["submission_id"], result["source_sha256"], result["score"], result["max_score"]) == (
        sid, digest, score, 100)
    best = result["previous_best"]
    if prior:
        assert (best["submission_id"], best["score"]) == prior[:2]
    else:
        assert not best
    url = f"/student/api/course/{course}/assignments/{assignment}"
    selected = seat.portal.request(url)["result"]
    assert selected["student_key"] == student and selected["course"]["course_key"] == course
    assert selected["assignment_scope"] == assignment
    latest, = selected["overview"]["latest"]
    assert (latest["assignment_id"], latest["submission_id"], latest["score"], latest["code_version"]) == (
        assignment, sid, score, digest)
    assert (latest["previous_best_id"], latest["previous_best_score"]) == (prior[:2] if prior else (None, None))


def _wave(admin, trial, seats, roster, sources, second, *, measure=False):
    barrier = threading.Barrier(len(seats), timeout=30)
    assignment = trial.assignment
    route = f"/v1/assignments/{assignment}/submissions"

    def submit(i, seat, student):
        correct = (i % 2 == 0) == second
        score = 100 if correct else 60
        bundle, digest, key = sources[int(correct)][i]
        with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as archive:
            content = archive.extractfile("main.py").read()
        assert "sha256:" + sha256(bundle).hexdigest() == digest
        barrier.wait()
        start = time.monotonic()
        reply = seat.client.request(route, archive=bundle, idempotency_key=key, expected=(202,))
        elapsed = time.monotonic() - start
        assert not reply["replayed"] and reply["submission"]["source_sha256"] == digest
        sid = reply["submission"]["submission_id"]
        if i % 5 == 0:
            retry = seat.client.request(route, archive=bundle, idempotency_key=key, expected=(202,))
            assert retry["replayed"] and retry["submission"]["submission_id"] == sid
            assert retry["submission"]["source_sha256"] == digest
        result = _wait(seat.client, sid, i / len(seats))
        previous = roster[student][0] if second else None
        _verify(seat, trial.course, assignment, sid, digest, score, previous, result, student)
        receipt = admin.state.get_bundle_receipt(sid)
        assert receipt.source_digest == digest and receipt.runner_image == admin.runner_image
        delay = (_timestamp(result["published_at"]) - _timestamp(receipt.accepted_at)).total_seconds()
        return (sid, score, digest, content), elapsed, delay

    with ThreadPoolExecutor(max_workers=len(seats)) as pool:
        jobs = {key: pool.submit(submit, i, seat, key) for i, (key, seat) in enumerate(zip(roster, seats, strict=True))}
        if measure:
            previous = {trial.first, trial.final}
            previous.update(record[0] for records in roster.values() for record in records)
            running = _observe(admin.state, assignment, previous, jobs.values())
        results = [job.result() for job in jobs.values()]
    delays = _seconds([r[2] for r in results])
    if measure:
        timing = wave_timing(admin.state, assignment, running, (r[0][0] for r in results))
        assert timing["receipt_to_publication_seconds"] == delays
        print("CLASS_TIMING", "final" if second else "first", json.dumps(timing, allow_nan=False), flush=True)
    for records, (record, _, _) in zip(roster.values(), results, strict=True):
        records.append(record)
    return _seconds([r[1] for r in results]), delays


def _reconcile(state, trial, roster, *, web_users=()):
    rows = state.list_bundle_dashboard_rows(course_key=trial.course, assignment_id=trial.assignment)
    assert len(rows) == len(roster)
    assert {row.student_key for row in rows} == set(roster)
    for row in rows:
        sid, score, *_ = roster[row.student_key][-1]
        assert row.latest_submission_id == sid and row.latest_score == score and row.submission_count == 2
        expected = 0 if row.student_key in web_users else 1
        assert row.acceptance_count == expected and row.download_count == expected
    with state._connection() as db:
        counts = db.execute(
            """SELECT count(*), count(DISTINCT r.student_id), count(DISTINCT t.receipt_id),
                      count(DISTINCT g.result_id), count(g.published_at)
               FROM bundle_submission_requests r
               LEFT JOIN bundle_submission_receipts t USING(submission_id, student_id)
               LEFT JOIN bundle_submission_results g USING(submission_id, student_id)
               WHERE r.assignment_id=?""", (trial.assignment,)).fetchone()
    n = len(roster)
    assert tuple(counts) == (2*n, n, 2*n, 2*n, 2*n)


def _logout(seat):
    seat.client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    seat.client.request("/v1/accepted-assignments", expected=(401,))
    _logout_portal(seat)


def _logout_portal(seat):
    cookie = seat.portal.cookie
    seat.portal.request("/student/api/logout", form=dict(csrf=seat.csrf))
    seat.portal.cookie = cookie
    assert not seat.portal.request("/student/api/bootstrap")["result"]["authenticated"]


def exercise_capacity(demo, teacher, web, api, admin, trial, code, starter, students, *, workers=4):
    _guard(web, api, admin.paths.root, students)
    assert starter and teacher.server is web and admin.grading_runtime == "docker"
    print("CLASS_STAGE enroll", flush=True)
    pins = _roster(students, trial.pin)
    _enroll(demo, teacher, web, trial.course, pins)
    roster = {key: [] for key in pins}
    sources = _answers(students)
    print("CLASS_STAGE login", flush=True)
    seats, setup = _setup_seats(lambda *args: _connect(demo, starter, *args), web, api,
                                trial.course, trial.assignment, pins, True)
    # Extra read-only observation is opt-in for local pytest -s. Keep the
    # acceptance runner's CLASS_METRICS contract and default workload intact.
    measure = os.environ.get("AUTOGRADE_CAPACITY_TIMING") == "1"
    print("CLASS_STAGE first", flush=True)
    first = _wave(admin, trial, seats, roster, sources, False, measure=measure)
    print("CLASS_STAGE final", flush=True)
    final = _wave(admin, trial, seats, roster, sources, True, measure=measure)
    print("CLASS_STAGE export", flush=True)
    sid = next(iter(roster.values()))[-1][0]
    seats[1].client.request(f"/v1/submissions/{sid}/result", expected=(403, 404))
    roster["990001"] = [(trial.first, 60, trial.first_digest, (code / "partial.py").read_bytes()),
                        (trial.final, 100, trial.final_digest, (code / "solution.py").read_bytes())]
    _reconcile(admin.state, trial, roster)
    verify_exports(teacher, trial.course, trial.assignment, roster)
    print("CLASS_STAGE logout", flush=True)
    with ThreadPoolExecutor(max_workers=students) as pool:
        list(pool.map(_logout, seats))
    return dict(students=students, workers=workers, submissions=2*students, replays=2*len(range(0, students, 5)),
                improved=(students+1)//2, regressed=students//2, verified_exports=2, portal_results=2*students,
                previous_verified=students, verified_logouts=students, setup_seconds=setup,
                first_receipt_seconds=first[0], first_result_seconds=first[1],
                final_receipt_seconds=final[0], final_result_seconds=final[1],
                retries={name: sum(getattr(getattr(s, channel), attribute) for s in seats)
                         for name, channel, attribute in [
                             ("web_429", "portal", "retries_429"), ("api_429", "client", "retries_429"),
                             ("api_busy", "client", "retries_busy"), ("result", "client", "result_retries"),
                             ("catalog", "client", "catalog_retries")]})
