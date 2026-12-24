"""Two simultaneous Python portal submission waves on the disposable HTTPS installation.

The existing one-student installer probe is kept in both instructor exports.
Only the new web-only class is counted in the timing and workload report.
"""
import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import re
import secrets
import threading
import time

from institution_capacity import _enroll, _guard, _login, _logout_portal, _reconcile, _roster
from institution_capacity_export import verify_exports
from python_class_load import _observe, _seconds, _setup_seats, _timestamp, wave_timing


@dataclass(repr=False)
class WebSeat:
    portal: object
    csrf: str
    scope: str
    course_csrf: str
    revision: str


def _grant(demo, teacher, detail, action):
    form, = re.findall(rb'<form [^>]*data-testid="' + action.encode() + rb'".*?</form>',
                       teacher.request(detail), re.S)
    fields = {key: demo["field"](form, key) for key in ("csrf", "revision", "state")}
    assert fields["state"] == "on"
    teacher.request(detail + "/" + action, form=dict(fields, confirm="yes"), expected=(303,))


def _overview(portal, scope, course, student, assignment):
    current = portal.request(scope)["result"]
    assert current["student_key"] == student and current["course"]["course_key"] == course
    assert current["assignment_scope"] == assignment
    item, = current["overview"]["assignments"]
    assert item["assignment_id"] == assignment and item["practice_zip"] is True
    assert re.fullmatch("[0-9a-f]{64}", item["web_submission_revision"])
    return current["overview"], current["csrf"], item["web_submission_revision"]


def _connect(demo, web, _api, course, student, pin, assignment):
    portal, csrf = _login(demo, web, student, pin)
    scope = f"/student/api/course/{course}/assignments/{assignment}"
    overview, course_csrf, revision = _overview(portal, scope, course, student, assignment)
    assert not overview["latest"] and not overview["history"]
    return WebSeat(portal, csrf, scope, course_csrf, revision)


def _practice(seats, digest):
    barrier = threading.Barrier(len(seats), timeout=30)

    def download(seat):
        barrier.wait()
        start = time.monotonic()
        body = seat.portal.request(seat.scope + "/practice.zip", form=dict(csrf=seat.course_csrf))
        elapsed = time.monotonic() - start
        assert sha256(body).digest() == digest
        return elapsed

    with ThreadPoolExecutor(max_workers=len(seats)) as pool:
        return _seconds(list(pool.map(download, seats)))


def _post(seat, form):
    # The browser helper already handles 429. Only retry a busy gateway/server
    # with exactly the same source, revision, CSRF proof and request identifier.
    for attempt in range(3):
        try:
            return seat.portal.request(seat.scope + "/submissions", form=form, expected=(202,))["result"]
        except RuntimeError as exc:
            if getattr(exc, "status", None) not in (502, 503, 504) or attempt == 2:
                raise
            seat.portal.retries_busy += 1
            time.sleep(.5 * 2**attempt)


def _visible(seat, trial, student, record, prior):
    sid, score, digest, _ = record
    start = time.monotonic()
    # Match the active portal. Read immediately, then poll without staggering
    # the cohort. Skip a timer tick if its previous GET is still in flight.
    while time.monotonic() - start < 360:
        requested = time.monotonic()
        overview, _, revision = _overview(seat.portal, seat.scope, trial.course, student, trial.assignment)
        assert revision == seat.revision
        latest, = overview["latest"]
        assert (latest["assignment_id"], latest["submission_id"], latest["code_version"]) == (
            trial.assignment, sid, digest)
        assert (latest["previous_best_id"], latest["previous_best_score"]) == (prior[:2] if prior else (None, None))
        if latest["state"] == "published" and latest["published_at"] is not None:
            assert (latest["score"], latest["max_score"]) == (score, 100)
            expected = [record[:3]] + ([prior[:3]] if prior else [])
            assert [(r["submission_id"], r["score"], r["code_version"]) for r in overview["history"]] == expected
            return latest["published_at"]
        # A publication can race the projection's earlier visibility cutoff.
        assert latest["state"] in ("accepted", "queued", "running", "graded", "published")
        assert latest["score"] is None and latest["published_at"] is None
        interval = 3 if requested - start < 60 else 15
        time.sleep(interval - (time.monotonic() - requested) % interval)
    raise TimeoutError("Portal grade did not become visible within 360 seconds")


def _wave(admin, trial, seats, roster, sources, second, *, measure=False):
    barrier = threading.Barrier(len(seats), timeout=30)

    def submit(i, student, seat):
        correct = (i % 2 == 0) == second
        content = sources[int(correct)] + b"\n# " + secrets.token_hex(8).encode() + b"\n"
        form = dict(csrf=seat.course_csrf, revision=seat.revision, request_id=secrets.token_hex(16),
                    source=base64.urlsafe_b64encode(content).decode("ascii").rstrip("="))
        barrier.wait()
        start = time.monotonic()
        response = _post(seat, form)
        elapsed = time.monotonic() - start
        assert (response["student_key"], response["course_key"], response["assignment_id"]) == (
            student, trial.course, trial.assignment)
        assert response["replayed"] is False
        sid = response["submission_id"]
        if i % 5 == 0:
            assert _post(seat, form) == dict(response, replayed=True)
        receipt = admin.state.get_bundle_receipt(sid)
        assert receipt.runner_image == admin.runner_image and receipt.accepted_at == response["received_at"]
        record = (sid, 100 if correct else 60, receipt.source_digest, content)
        prior = roster[student][0] if second else None
        published = _visible(seat, trial, student, record, prior)
        visible = time.monotonic() - start
        delay = (_timestamp(published) - _timestamp(receipt.accepted_at)).total_seconds()
        return record, elapsed, delay, visible

    with ThreadPoolExecutor(max_workers=len(seats)) as pool:
        jobs = [pool.submit(submit, i, student, seat)
                for i, (student, seat) in enumerate(zip(roster, seats, strict=True))]
        if measure:
            # Publication overwrites RUNNING's timestamp. Observe the new wave
            # while each portal continues its usual asynchronous status reads.
            previous = {trial.first, trial.final}
            previous.update(record[0] for records in roster.values() for record in records)
            running = _observe(admin.state, trial.assignment, previous, jobs)
        results = [job.result() for job in jobs]
    metrics = tuple(_seconds([row[i] for row in results]) for i in (1, 2, 3))
    if measure:
        timing = wave_timing(admin.state, trial.assignment, running, (r[0][0] for r in results))
        assert timing["receipt_to_publication_seconds"] == metrics[1]
        print("WEB_CLASS_TIMING", "final" if second else "first", json.dumps(timing, allow_nan=False), flush=True)
    for records, result in zip(roster.values(), results, strict=True):
        records.append(result[0])
    return metrics


def _web_only(state, trial, students):
    # The schema needs one inert, already revoked FK anchor per web student.
    # Count every session, including unexpected active ones, and even unused claims.
    with state._connection() as db:
        rows = db.execute(f"""
            SELECT p.student_key, count(s.session_id), count(g.assignment_grant_id),
                   count(CASE WHEN s.revoked_at IS NOT NULL AND s.access_token_hash GLOB 'web:*'
                         AND f.revoked_at IS NOT NULL AND d.state='expired'
                         AND d.device_code_hash GLOB 'web:*' THEN 1 END)
            FROM platform_students p
            JOIN platform_enrollments e ON e.student_id=p.id AND e.course_key=?
            LEFT JOIN platform_assignment_grants g ON g.enrollment_id=e.id
            LEFT JOIN platform_sessions s ON s.student_id=p.id AND s.course_key=e.course_key
            LEFT JOIN platform_token_families f ON f.token_family_id=s.token_family_id
            LEFT JOIN device_authorizations d ON d.authorization_id=s.device_authorization_id
            WHERE p.student_key IN ({','.join('?' for _ in students)})
            GROUP BY p.student_key""", (trial.course, *students)).fetchall()
    assert len(rows) == len(students)
    assert all(tuple(row)[1:] == (1, 0, 1) for row in rows)


def _private_results(seats, trial, record):
    sid, score, digest, _ = record
    path = f"/student/api/course/{trial.course}/submissions/{sid}"
    own = seats[0].portal.request(path)["result"]
    result = own["result"]
    assert own["assignment_id"] == trial.assignment and own["feedback_available"]
    assert (result["submission_id"], result["score"], result["source_sha256"]) == (sid, score, digest)
    denied = seats[1].portal.request(path, expected=(404,))
    assert denied["error"]["code"] == "result_not_available" and "result" not in denied


def _participant_counts(page, students):
    # Earlier installers do not yet distinguish web submitters in this label.
    if "전체 제출 " in page and "IDE 수락 " in page:
        assert f"전체 제출 {students + 1}명 · IDE 수락 1명" in page
        assert f"접수 {2 * (students + 1)}건" in page


def exercise_web_capacity(demo, teacher, web, api, admin, trial, code, students, check_practice_zip, *, workers=4):
    _guard(web, api, admin.paths.root, students)
    assert teacher.server is web and admin.grading_runtime == "docker"
    print("WEB_CLASS_STAGE enroll", flush=True)
    pins = _roster(students, trial.pin)
    _enroll(demo, teacher, web, trial.course, pins)
    roster = {student: [] for student in pins}
    detail = f"/courses/{trial.course}/instructor/assignments/{trial.assignment}"
    _grant(demo, teacher, detail, "practice-sharing")
    _grant(demo, teacher, detail, "web-submission")
    package = teacher.request(detail + "/downloads/practice.zip")
    check_practice_zip(admin.paths.root.parent, code, package)
    print("WEB_CLASS_STAGE login", flush=True)
    seats, setup = _setup_seats(lambda *args: _connect(demo, *args), web, api,
                                trial.course, trial.assignment, pins, True)
    print("WEB_CLASS_STAGE practice", flush=True)
    practice = _practice(seats, sha256(package).digest())
    sources = [(code / filename).read_bytes() for filename in ("partial.py", "solution.py")]
    # Local pytest -s diagnostic only. WEB_CLASS_METRICS stays unchanged and
    # ordinary rehearsals perform no extra database polling.
    measure = os.environ.get("AUTOGRADE_CAPACITY_TIMING") == "1"
    print("WEB_CLASS_STAGE first", flush=True)
    first = _wave(admin, trial, seats, roster, sources, False, measure=measure)
    print("WEB_CLASS_STAGE final", flush=True)
    final = _wave(admin, trial, seats, roster, sources, True, measure=measure)
    print("WEB_CLASS_STAGE export", flush=True)
    _private_results(seats, trial, next(iter(roster.values()))[-1])
    _web_only(admin.state, trial, pins)
    roster["990001"] = [(trial.first, 60, trial.first_digest, sources[0]),
                        (trial.final, 100, trial.final_digest, sources[1])]
    _reconcile(admin.state, trial, roster, web_users=pins)
    _participant_counts(teacher.request(detail).decode(), students)
    verify_exports(teacher, trial.course, trial.assignment, roster)
    print("WEB_CLASS_STAGE logout", flush=True)
    with ThreadPoolExecutor(max_workers=students) as pool:
        list(pool.map(_logout_portal, seats))
    # A seat retains the same browser through login, polls, practice, both
    # uploads and logout. Snapshot its cumulative counters only after logout.
    return dict(students=students, workers=workers, submissions=2*students, replays=2*len(range(0, students, 5)),
                improved=(students+1)//2, regressed=students//2, verified_exports=2, portal_results=2*students,
                previous_verified=students, verified_logouts=students, setup_seconds=setup,
                practice_downloads=students, web_submissions=2*students, ide_claims=0, cross_student_denials=1,
                practice_seconds=practice, first_visible_seconds=first[2], final_visible_seconds=final[2],
                first_receipt_seconds=first[0], first_result_seconds=first[1],
                final_receipt_seconds=final[0], final_result_seconds=final[1],
                retries=dict(web_429=sum(s.portal.retries_429 for s in seats),
                             web_busy=sum(s.portal.retries_busy for s in seats)))
