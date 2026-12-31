"""Two simultaneous Python portal submission waves on the disposable HTTPS installation.

The existing one-student installer probe is kept in both instructor exports.
Only the new web-only class is counted in the timing and workload report.
"""
import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import io
import json
import os
import re
import secrets
import threading
import time
import zipfile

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


def _renew_class(seats, pins, trial, roster):
    """Act like a student using the editor's explicit password check before resubmitting."""
    def renew(seat, student):
        old_cookie = seat.portal.cookie
        form = dict(student_key=student, password=pins[student], csrf=seat.csrf)
        auth = seat.portal.request("/student/api/login", form=form)["result"]
        assert auth["student"] == {"student_key": student, "verified": True}
        assert seat.portal.cookie and old_cookie != seat.portal.cookie
        assert auth["csrf"] and auth["csrf"] != seat.csrf
        overview, course_csrf, revision = _overview(seat.portal, seat.scope, trial.course, student, trial.assignment)
        assert revision == seat.revision and course_csrf and course_csrf != seat.course_csrf
        prior, = roster[student]
        latest, = overview["latest"]
        assert (latest["submission_id"], latest["score"], latest["code_version"]) == prior[:3]
        seat.csrf, seat.course_csrf = auth["csrf"], course_csrf

    assert len(seats) == len(pins) == len(roster) and list(pins) == list(roster)
    with ThreadPoolExecutor(max_workers=len(seats)) as pool:
        list(pool.map(renew, seats, pins))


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


class _GradeVisibilityTimeout(TimeoutError):
    """The portal accepted this receipt but never returned a published score."""


class _GradeInterrupted(RuntimeError):
    """A verified receipt reached a terminal grading failure."""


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
        if latest["state"] in ("infra_failed", "assessment_failed"):
            raise _GradeInterrupted("Grading stopped after receipt")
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
    raise _GradeVisibilityTimeout("Portal grade did not become visible within 360 seconds")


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
        # Report only a closed stage name. A network timeout, wrong score or
        # mismatched receipt must not be diagnosed as slow grading.
        try:
            results = [job.result() for job in jobs]
        except (_GradeVisibilityTimeout, _GradeInterrupted) as exc:
            wave = "final" if second else "first"
            reason = "visibility_timeout" if isinstance(exc, _GradeVisibilityTimeout) else "interrupted"
            print(f"WEB_CLASS_STAGE {wave}_{reason}", flush=True)
            raise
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


_PRIVATE = "qa-private-guidance-"


def _publish_guidance(demo, teacher, course, student, sid, revision, message):
    detail = f"/courses/{course}/instructor/submissions/{sid}"
    target = detail + "/guidance"
    form, = re.findall(rb'<form [^>]*data-form-kind="guidance"[^>]*>.*?</form>', teacher.request(detail), re.S)
    assert f'action="{target}"'.encode() in form and f"<strong>{student} · ".encode() in form
    fields = {key: demo["field"](form, key) for key in ("csrf", "submission_id", "revision", "action")}
    assert fields["submission_id"] == sid and fields["revision"] == str(revision) and fields["action"] == "publish"
    redirect = teacher.request(target, form=dict(fields, message=message), expected=(303,))
    assert redirect == detail + "#submission-guidance"


def _guidance_detail(seat, trial, student, record):
    sid, score, digest, _ = record
    reply = seat.portal.request(f"/student/api/course/{trial.course}/submissions/{sid}")["result"]
    assert (reply["student_key"], reply["course_key"], reply["assignment_id"], reply["submission_id"]) == (
        student, trial.course, trial.assignment, sid)
    grade = reply["result"]
    assert (grade["submission_id"], grade["score"], grade["source_sha256"]) == (sid, score, digest)
    note = reply.get("instructor_guidance")
    assert json.dumps(reply).count(_PRIVATE) == int(note is not None)
    return note


def _acknowledge(seat, course, sid, revision, status=200):
    path = f"/student/api/course/{course}/submissions/{sid}/guidance/acknowledge"
    form = dict(csrf=seat.course_csrf, revision=str(revision))
    reply = seat.portal.request(path, form=form, expected=(status,))
    if status != 200:
        assert "result" not in reply and _PRIVATE not in json.dumps(reply)
        assert reply["error"]["code"] == {409: "guidance_changed", 404: "guidance_unavailable"}[status]
        return
    return reply["result"]


def _guidance_wave(demo, teacher, seats, trial, roster):
    """Publish through each review form and confirm the version read by its owner."""
    first = next(iter(roster))
    sid = roster[first][0][0]
    initial = _PRIVATE + secrets.token_hex(12)
    _publish_guidance(demo, teacher, trial.course, first, sid, 0, initial)
    old = _guidance_detail(seats[0], trial, first, roster[first][0])
    assert old["revision"] == 1 and old["message"] == initial and old["acknowledged_at"] is None

    messages = {}
    for student, (record,) in roster.items():
        message = "31분과 41분의 요금을 비교하세요. " + _PRIVATE + secrets.token_hex(12)
        _publish_guidance(demo, teacher, trial.course, student, record[0], int(student == first), message)
        messages[student] = message
    assert len(set(messages.values())) == len(seats)
    _acknowledge(seats[0], trial.course, sid, old["revision"], 409)
    denied = seats[1].portal.request(f"/student/api/course/{trial.course}/submissions/{sid}", expected=(404,))
    assert denied["error"]["code"] == "result_not_available" and "result" not in denied
    assert _PRIVATE not in json.dumps(denied)
    _acknowledge(seats[1], trial.course, sid, 2, 404)

    path = (f"/instructor/api/v1/courses/{trial.course}/results?assignment_id={trial.assignment}"
            "&status=guidance_pending&page_size=100")
    pending = teacher.request(path)
    assert _PRIVATE not in json.dumps(pending) and pending["total"] == len(pending["rows"]) == len(seats)
    rows = {row["student_key"]: row for row in pending["rows"]}
    assert rows.keys() == roster.keys()
    notes = {}
    for student, seat in zip(roster, seats, strict=True):
        record, = roster[student]
        note = _guidance_detail(seat, trial, student, record)
        assert note["message"] == messages[student] and note["acknowledged_at"] is None
        assert note["version"] == 1 and note["revision"] == (2 if student == first else 1)
        assert rows[student]["submission_id"] == record[0]
        assert rows[student]["instructor_guidance"] == {
            key: note[key] for key in ("revision", "updated_at", "acknowledged_at")}
        notes[student] = note

    barrier = threading.Barrier(len(seats), timeout=30)

    def confirm(student, seat):
        receipt = roster[student][0][0]
        note = notes[student]
        barrier.wait()
        reply = _acknowledge(seat, trial.course, receipt, note["revision"])
        acknowledged = reply["instructor_guidance"]["acknowledged_at"]
        assert _timestamp(acknowledged) >= _timestamp(note["updated_at"])
        assert reply == dict(student_key=student, course_key=trial.course, assignment_id=trial.assignment,
                             submission_id=receipt, instructor_guidance=dict(note, acknowledged_at=acknowledged))
        return reply

    with ThreadPoolExecutor(max_workers=len(seats)) as pool:
        replies = list(pool.map(confirm, roster, seats))
    assert _acknowledge(seats[0], trial.course, sid, 2) == replies[0]
    pending = teacher.request(path)
    assert pending["total"] == 0 and not pending["rows"] and _PRIVATE not in json.dumps(pending)
    return {reply["student_key"]: reply["instructor_guidance"] for reply in replies}


def _retained_guidance(teacher, seats, trial, roster, confirmed):
    """The earlier comment and exact confirmation must stay on the earlier code."""
    retained = 0
    for student, seat in zip(roster, seats, strict=True):
        prior, latest = roster[student]
        note = confirmed[student]
        assert _guidance_detail(seat, trial, student, prior) == note
        assert _guidance_detail(seat, trial, student, latest) is None
        overview, _, _ = _overview(seat.portal, seat.scope, trial.course, student, trial.assignment)
        assert _PRIVATE not in json.dumps(overview)
        current, = overview["latest"]
        new, old = overview["history"]
        assert old["submission_id"] == prior[0] and old["instructor_guidance"] == {
            key: note[key] for key in ("revision", "updated_at", "acknowledged_at")}
        for row in (current, new):
            assert row["submission_id"] == latest[0] and "instructor_guidance" not in row
            assert "previous_guidance_pending" not in row
        page = teacher.request(f"/courses/{trial.course}/instructor/submissions/{prior[0]}").decode()
        assert f'<p class="guidance-message">{note["message"]}</p>' in page
        assert f'학생 확인 <time datetime="{note["acknowledged_at"]}">' in page
        assert 'data-form-kind="guidance"' not in page
        retained += 1
    return dict(messages=len(roster), acknowledged=len(confirmed), retained=retained,
                other_student_denied=1, stale_denied=1, replay_verified=1)


class _PrivateExports:
    """Inspect the same bytes as verify_exports without downloading a second copy."""
    def __init__(self, teacher):
        self.teacher = teacher
        self.server = teacher.server

    def request(self, path):
        data = self.teacher.request(path)
        if path.partition("?")[0].endswith("/submissions.zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                assert sum(item.file_size for item in archive.infolist()) <= 8 * 1024 * 1024
                for item in archive.infolist():
                    assert _PRIVATE.encode() not in archive.read(item)
        else:
            assert _PRIVATE.encode() not in data
        return data


def _restore_wave(seats, trial, roster):
    """Recover each student's unique second file concurrently, including lower scores."""
    barrier = threading.Barrier(len(seats), timeout=30)

    def recover(student, seat):
        prior, latest = roster[student]
        sid, _, _, content = latest
        overview, token, revision = _overview(seat.portal, seat.scope, trial.course, student, trial.assignment)
        assert overview["assignments"][0].get("web_restore_available") is True and revision == seat.revision
        assert [item["submission_id"] for item in overview["history"]] == [sid, prior[0]]
        form = dict(action="restore", submission_id=sid, revision=revision, csrf=token)
        barrier.wait()
        start = time.monotonic()
        body = seat.portal.request(seat.scope + "/submissions", form=form, expected=(200,))["result"]
        elapsed = time.monotonic() - start
        expected = base64.urlsafe_b64encode(content).decode("ascii").rstrip("=")
        if body != dict(schema_version=1, student_key=student, course_key=trial.course,
                        assignment_id=trial.assignment, submission_id=sid, revision=revision, source=expected):
            raise AssertionError("Restored answer or owner did not match the latest receipt")
        return elapsed

    with ThreadPoolExecutor(max_workers=len(seats)) as pool:
        elapsed = list(pool.map(recover, roster, seats))
    first, second, *_ = roster.values()
    for record in (first[0], second[-1]):
        form = dict(action="restore", submission_id=record[0], revision=seats[0].revision, csrf=seats[0].course_csrf)
        denied = seats[0].portal.request(seats[0].scope + "/submissions", form=form, expected=(404,))
        assert denied["error"]["code"] == "restore_not_available" and "result" not in denied
    return dict(verified_latest=len(elapsed), stale_denied=1, other_student_denied=1,
                restore_seconds=_seconds(elapsed))


def _participant_counts(page, students):
    # Earlier installers do not yet distinguish web submitters in this label.
    if "전체 제출 " in page and "IDE 수락 " in page:
        assert f"전체 제출 {students + 1}명 · IDE 수락 1명" in page
        assert f"접수 {2 * (students + 1)}건" in page


def _student_retries(seats):
    return {"web_429": sum(s.portal.retries_429 for s in seats),
            "web_busy": sum(s.portal.retries_busy for s in seats)}


def exercise_web_capacity(demo, teacher, web, api, admin, trial, code, students, check_practice_zip, *,
                          workers=4, check_restore=False, check_guidance=False):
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
    login_start = time.monotonic()
    print("WEB_CLASS_STAGE login", flush=True)
    seats, setup = _setup_seats(lambda *args: _connect(demo, *args), web, api,
                                trial.course, trial.assignment, pins, True)
    # Count deltas only when every seat in the preceding wave has finished.
    # No route, identity, cookie or response text goes into this report.
    previous = _student_retries(seats)
    by_stage = {"login": previous}

    def checkpoint(stage):
        nonlocal previous
        current = _student_retries(seats)
        by_stage[stage] = {key: count - previous[key] for key, count in current.items()}
        previous = current

    print("WEB_CLASS_STAGE practice", flush=True)
    practice = _practice(seats, sha256(package).digest())
    checkpoint("practice")
    sources = [(code / filename).read_bytes() for filename in ("partial.py", "solution.py")]
    # Local pytest -s diagnostic only. WEB_CLASS_METRICS stays unchanged and
    # ordinary rehearsals perform no extra database polling.
    measure = os.environ.get("AUTOGRADE_CAPACITY_TIMING") == "1"
    print("WEB_CLASS_STAGE first", flush=True)
    first = _wave(admin, trial, seats, roster, sources, False, measure=measure)
    if check_guidance:
        print("WEB_CLASS_STAGE guidance", flush=True)
        confirmed = _guidance_wave(demo, teacher, seats, trial, roster)
    # The 10-minute login can expire midway through another 360-second wave.
    # Confirm the password in the same synthetic browser, never extend the
    # server timeout or replay a request after an authentication failure.
    if time.monotonic() - login_start >= 210:
        _renew_class(seats, pins, trial, roster)
        print("WEB_CLASS_STAGE renewed", flush=True)
    checkpoint("first")
    print("WEB_CLASS_STAGE final", flush=True)
    final = _wave(admin, trial, seats, roster, sources, True, measure=measure)
    if check_guidance:
        print("WEB_CLASS_STAGE guidance", flush=True)
        guidance = _retained_guidance(teacher, seats, trial, roster, confirmed)
    checkpoint("final")
    if check_restore:
        print("WEB_CLASS_STAGE restore", flush=True)
        restored = _restore_wave(seats, trial, roster)
        print("WEB_RESTORE_METRICS", json.dumps(restored, allow_nan=False), flush=True)
    if check_guidance:
        print("WEB_GUIDANCE_METRICS", json.dumps(guidance, allow_nan=False), flush=True)
    print("WEB_CLASS_STAGE export", flush=True)
    _private_results(seats, trial, next(iter(roster.values()))[-1])
    _web_only(admin.state, trial, pins)
    roster["990001"] = [(trial.first, 60, trial.first_digest, sources[0]),
                        (trial.final, 100, trial.final_digest, sources[1])]
    _reconcile(admin.state, trial, roster, web_users=pins)
    _participant_counts(teacher.request(detail).decode(), students)
    verify_exports(_PrivateExports(teacher) if check_guidance else teacher, trial.course, trial.assignment, roster)
    checkpoint("export")
    print("WEB_CLASS_STAGE logout", flush=True)
    with ThreadPoolExecutor(max_workers=students) as pool:
        list(pool.map(_logout_portal, seats))
    checkpoint("logout")
    # A seat retains the same browser through login, polls, practice, both
    # uploads and logout. Snapshot its cumulative counters only after logout.
    return dict(students=students, workers=workers, submissions=2*students, replays=2*len(range(0, students, 5)),
                improved=(students+1)//2, regressed=students//2, verified_exports=2, portal_results=2*students,
                previous_verified=students, verified_logouts=students, setup_seconds=setup,
                practice_downloads=students, web_submissions=2*students, ide_claims=0, cross_student_denials=1,
                practice_seconds=practice, first_visible_seconds=first[2], final_visible_seconds=final[2],
                first_receipt_seconds=first[0], first_result_seconds=first[1],
                final_receipt_seconds=final[0], final_result_seconds=final[1],
                retries=previous, retry_stages=by_stage)
