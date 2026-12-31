"""Fast, offline checks of the portal-only HTTPS acceptance harness."""
import base64
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from types import SimpleNamespace

import pytest

import institution_web_capacity as web


TRIAL = SimpleNamespace(course="py101", assignment="bicycle", first="seed1", final="seed2",
                        first_digest="first-seed", final_digest="second-seed", pin="000042")
STUDENT = "998000"
SCOPE = "/student/api/course/py101/assignments/bicycle"
REVISION = "a"*64
ACCEPTED = "2026-10-10T00:00:00Z"
PUBLISHED = "2026-10-10T00:00:02Z"
WEB = SimpleNamespace(public_base_url="https://127.0.0.1:20010")
API = SimpleNamespace(public_base_url="https://127.0.0.1:20000")


def _projection(student=STUDENT, rows=()):
    item = dict(assignment_id=TRIAL.assignment, practice_zip=True, web_submission_revision=REVISION)
    return dict(student_key=student, course={"course_key": TRIAL.course}, assignment_scope=TRIAL.assignment,
                overview=dict(assignments=[item], latest=rows[:1], history=rows), csrf="course-token")


@pytest.mark.parametrize("change", [None, "student", "course", "scope", "assignment", "practice", "revision", "prior"])
def test_login_requires_scoped_empty_portal_and_both_grants_without_ide_calls(change):
    def request(path, *, form=None):
        if path == "/student/api/bootstrap":
            return {"result": {"csrf": "login-token"}}
        if path == "/student/api/login":
            assert form == dict(student_key=STUDENT, password="synthetic", csrf="login-token")
            return {"result": dict(student={"verified": True, "student_key": STUDENT}, csrf="logout-token")}
        assert path == SCOPE and form is None
        projection = _projection()
        item, = projection["overview"]["assignments"]
        if change == "student":
            projection["student_key"] = "other"
        if change == "course":
            projection["course"]["course_key"] = "other"
        if change == "scope":
            projection["assignment_scope"] = "other"
        if change == "assignment":
            item["assignment_id"] = "other"
        if change == "practice":
            item["practice_zip"] = False
        if change == "revision":
            item["web_submission_revision"] = "invalid"
        if change == "prior":
            projection["overview"]["history"] = [{"submission_id": "previous"}]
        return {"result": projection}

    portal = SimpleNamespace(request=request)
    args = dict(Browser=lambda _: portal), WEB, API, TRIAL.course, STUDENT, "synthetic", TRIAL.assignment
    if change:
        with pytest.raises(AssertionError):
            web._connect(*args)
    else:
        assert web._connect(*args) == web.WebSeat(portal, "logout-token", SCOPE, "course-token", REVISION)


def test_every_concurrent_practice_download_matches_instructor_bytes():
    def request(path, *, form):
        assert path == SCOPE + "/practice.zip" and form.keys() == {"csrf"}
        return b"wrong" if form["csrf"] == "stale" else b"practice"

    seats = [web.WebSeat(SimpleNamespace(request=request), "", SCOPE, str(i), REVISION) for i in range(20)]
    digest = sha256(b"practice").digest()
    assert web._practice(seats, digest)["max"] >= 0
    seats[-1].course_csrf = "stale"
    with pytest.raises(AssertionError):
        web._practice(seats, digest)


@pytest.mark.parametrize("change", [None, "stale", "stale_score", "best", "digest", "history", "infra_failed", "assessment_failed"])
def test_resubmission_waits_for_the_right_visible_attempt_and_checks_prior_best(monkeypatch, change):
    monkeypatch.setattr(web.time, "sleep", lambda _: None)
    prior = ("first", 100, "digest1", b"first")
    current = ("second", 60, "digest2", b"second")
    row = dict(assignment_id=TRIAL.assignment, submission_id="second", score=60, max_score=100,
               code_version="digest2", published_at=PUBLISHED, state="published",
               previous_best_id="first", previous_best_score=100)
    pending = dict(row, state="queued", score=None, published_at=None)
    former = dict(row, submission_id="first", score=100, code_version="digest1")
    if change == "stale":
        pending["submission_id"] = "first"
    if change == "stale_score":
        pending["score"] = 100
    if change == "best":
        row["previous_best_score"] = 60
    if change == "digest":
        row["code_version"] = "digest1"
    interrupted = change in {"infra_failed", "assessment_failed"}
    if interrupted:
        pending["state"] = change
    feed = iter([[pending, former], [row] if change == "history" else [row, former]])
    portal = SimpleNamespace(request=lambda _: {"result": _projection(rows=next(feed))})
    seat = web.WebSeat(portal, "", SCOPE, "synthetic", REVISION)
    args = seat, TRIAL, STUDENT, current, prior
    if interrupted:
        with pytest.raises(web._GradeInterrupted, match="Grading stopped after receipt"):
            web._visible(*args)
        assert next(feed) == [row, former]
    elif change:
        with pytest.raises(AssertionError):
            web._visible(*args)
    else:
        assert web._visible(*args) == PUBLISHED


@pytest.mark.parametrize("change", [None, "wrong_student", "changed_id", "no_replay", "first_replayed", "conflict"])
def test_web_wave_retries_busy_payload_identically_and_requires_true_replay(monkeypatch, change):
    monkeypatch.setattr(web.time, "sleep", lambda _: None)
    monkeypatch.setattr(web, "_visible", lambda *_: PUBLISHED)
    calls = []

    def request(path, *, form, expected):
        assert path == SCOPE + "/submissions" and expected == (202,)
        calls.append(form.copy())
        assert calls[-1] == calls[0] and form["csrf"] == "course-token" and form["revision"] == REVISION
        if len(calls) == 1:
            err = RuntimeError("busy")
            err.status = 409 if change == "conflict" else 503
            raise err
        replay = len(calls) == 3
        return {"result": dict(student_key="other" if change == "wrong_student" else STUDENT,
                               course_key=TRIAL.course, assignment_id=TRIAL.assignment, received_at=ACCEPTED,
                               submission_id="new" if replay and change == "changed_id" else "accepted",
                               replayed=change == "first_replayed" or replay and change != "no_replay")}

    portal = SimpleNamespace(request=request, retries_busy=0)
    receipt = SimpleNamespace(accepted_at=ACCEPTED, runner_image="local", source_digest="digest")
    admin = SimpleNamespace(state=SimpleNamespace(get_bundle_receipt=lambda _: receipt), runner_image="local")
    roster = {STUDENT: []}
    args = admin, TRIAL, [web.WebSeat(portal, "", SCOPE, "course-token", REVISION)], roster, (b"bad", b"ok"), False
    if change:
        with pytest.raises(RuntimeError if change == "conflict" else AssertionError):
            web._wave(*args)
        assert not roster[STUDENT]
        assert len(calls) == (1 if change == "conflict" else 2 if change in {"wrong_student", "first_replayed"} else 3)
    else:
        _, delay, _ = web._wave(*args)
        assert delay == dict(p95=2, max=2) and portal.retries_busy == 1 and len(calls) == 3
        sid, mark, digest, content = roster[STUDENT][0]
        assert (sid, mark, digest) == ("accepted", 60, "digest") and content.startswith(b"bad\n# ")
        assert base64.urlsafe_b64encode(content).decode().rstrip("=") == calls[0]["source"]


@pytest.mark.parametrize("change", [None, "issued", "active", "wrong_marker", "wrong_device", "missing"])
def test_web_only_snapshot_detects_unconsumed_ide_grants_and_active_sessions(change):
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE platform_students(id, student_key);
            CREATE TABLE platform_enrollments(id, student_id, course_key);
            CREATE TABLE platform_assignment_grants(assignment_grant_id, enrollment_id);
            CREATE TABLE platform_sessions(session_id, student_id, course_key, access_token_hash, revoked_at,
                                           token_family_id, device_authorization_id);
            CREATE TABLE platform_token_families(token_family_id, revoked_at);
            CREATE TABLE device_authorizations(authorization_id, state, device_code_hash);
            INSERT INTO platform_students VALUES(1,'990001'), (2,'998000');
            INSERT INTO platform_enrollments VALUES(1,1,'py101'), (2,2,'py101');
            INSERT INTO platform_assignment_grants VALUES('seed',1);
            INSERT INTO platform_sessions VALUES('w',2,'py101','web:w',1,'f','d');
            INSERT INTO platform_token_families VALUES('f',1);
            INSERT INTO device_authorizations VALUES('d','expired','web:w');
        """)
        state = SimpleNamespace(_connection=lambda: db)
        if change is None:
            web._web_only(state, TRIAL, [STUDENT])
        else:
            db.execute({"issued": "INSERT INTO platform_assignment_grants VALUES ('unused',2)",
                        "active": "UPDATE platform_sessions SET revoked_at=NULL",
                        "wrong_marker": "UPDATE platform_sessions SET access_token_hash='real'",
                        "wrong_device": "UPDATE device_authorizations SET state='consumed'",
                        "missing": "DELETE FROM platform_students WHERE id=2"}[change])
            with pytest.raises(AssertionError):
                web._web_only(state, TRIAL, [STUDENT])


@pytest.mark.parametrize("timing", [None, "0", "true", "1"])
def test_web_evidence_counts_only_the_new_cohort_and_both_exports_include_seed(monkeypatch, tmp_path, capsys, timing):
    if timing is None:
        monkeypatch.delenv("AUTOGRADE_CAPACITY_TIMING", raising=False)
    else:
        monkeypatch.setenv("AUTOGRADE_CAPACITY_TIMING", timing)
    n = 21
    root = tmp_path / "ag-setup-test/server/data"
    admin = SimpleNamespace(paths=SimpleNamespace(root=root), grading_runtime="docker", state=object())
    for name in ("partial", "solution"):
        (tmp_path / (name + ".py")).write_bytes(name.encode())
    granted = []

    def teacher_request(path, *, form=None, expected=(200,)):
        if form:
            assert form["confirm"] == "yes" and expected == (303,)
            granted.append(path.rsplit("/", 1)[1])
        elif path.endswith("/downloads/practice.zip"):
            return b"practice"
        else:
            return b'<form data-testid="practice-sharing"></form><form data-testid="web-submission"></form>'

    class Browser:
        def __init__(self, server):
            assert server is WEB
            self.cookie = ""
            self.retries_busy = self.retries_429 = 0

        def request(self, path, *, form=None):
            # Simulate one 429 retry per request, even on replay of the
            # pre-logout session cookie. The report must include all phases.
            self.retries_429 += 1
            if path == "/student/api/bootstrap":
                return {"result": dict(csrf="login-token", authenticated=False)}
            if path == "/student/api/login":
                self.student = form["student_key"]
                self.cookie = "token"
                return {"result": dict(student={"verified": True, "student_key": self.student}, csrf="proof")}
            if path == SCOPE:
                return {"result": _projection(self.student)}
            if path == SCOPE + "/practice.zip":
                return b"practice"
            assert path == "/student/api/logout" and form == {"csrf": "proof"}
            self.cookie = ""

    teacher = SimpleNamespace(server=WEB, request=teacher_request)
    monkeypatch.setattr(web, "_enroll", lambda *_: None)
    monkeypatch.setattr(web, "_private_results", lambda *_: None)
    monkeypatch.setattr(web, "_web_only", lambda *_: None)
    monkeypatch.setattr(web, "_reconcile", lambda *args, web_users: None)

    def wave(admin, trial, seats, roster, sources, second, *, measure):
        assert measure is (timing == "1")
        assert len(roster) == len(seats) == n
        for seat in seats:
            seat.portal.retries_busy += 1
        for key in roster:
            roster[key].append(("private-" + key, 60, "private", b"secret"))
        return (dict(p95=.2, max=.5),)*3

    exported = []
    monkeypatch.setattr(web, "_wave", wave)
    monkeypatch.setattr(web, "verify_exports", lambda *args: exported.append(args[-1]))
    demo = dict(field=lambda *args: "on", Browser=Browser)
    options = {"workers": 8} if timing == "1" else {}
    metrics = web.exercise_web_capacity(demo, teacher, WEB, API, admin, TRIAL, tmp_path, n, lambda *_: None, **options)
    assert metrics["workers"] == options.get("workers", 4)
    assert granted == ["practice-sharing", "web-submission"]
    assert len(exported[0]) == n+1 and exported[0]["990001"][-1][-1] == b"solution"
    assert metrics["students"] == metrics["practice_downloads"] == metrics["verified_logouts"] == n
    assert metrics["web_submissions"] == metrics["portal_results"] == 2*n and metrics["replays"] == 10
    assert metrics["ide_claims"] == 0 and metrics["cross_student_denials"] == 1
    assert metrics["improved"] == 11 and metrics["regressed"] == 10 and metrics["verified_exports"] == 2
    assert metrics["retries"] == dict(web_429=6*n, web_busy=2*n)
    assert metrics["retry_stages"] == {
        "login": dict(web_429=3*n, web_busy=0),
        "practice": dict(web_429=n, web_busy=0),
        "first": dict(web_429=0, web_busy=n),
        "final": dict(web_429=0, web_busy=n),
        "export": dict(web_429=0, web_busy=0),
        "logout": dict(web_429=2*n, web_busy=0),
    }
    log = capsys.readouterr().out
    stages = "enroll login practice first final export logout".split()
    assert log.splitlines() == ["WEB_CLASS_STAGE " + key for key in stages]
    assert all(private not in json.dumps(metrics) for private in ("private", "secret", STUDENT, TRIAL.pin, "990001"))


def test_immediate_receipt_read_then_portal_refresh_cadence_and_bounded_timeout(monkeypatch):
    now = [0.]
    reads = []

    def request(path):
        assert path == SCOPE
        reads.append(now[0])
        if now[0] == 3:
            now[0] += 4    # The timer at six seconds must not overlap the read.
        row = dict(assignment_id=TRIAL.assignment, submission_id="latest", score=None, code_version="digest",
                   published_at=None, state="queued", previous_best_id=None, previous_best_score=None)
        return {"result": _projection(rows=[row])}

    def sleep(seconds):
        now[0] += seconds

    monkeypatch.setattr(web, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=sleep))
    seat = web.WebSeat(SimpleNamespace(request=request), "", SCOPE, "", REVISION)
    with pytest.raises(TimeoutError):
        web._visible(seat, TRIAL, STUDENT, ("latest", 60, "digest", b"source"), None)
    assert reads == [0, 3, *range(9, 60, 3), *range(60, 360, 15)]


@pytest.mark.parametrize("change", [None, "wrong_receipt", "stale_score", "unrelated_404", "leak"])
def test_other_student_must_get_a_result_specific_denial_for_an_existing_receipt(change):
    path = "/student/api/course/py101/submissions/latest"
    requests = []

    def owner(url):
        requests.append(url)
        return {"result": dict(assignment_id=TRIAL.assignment, feedback_available=True, result=dict(
            submission_id="other" if change == "wrong_receipt" else "latest",
            score=100 if change == "stale_score" else 60, source_sha256="digest"))}

    def other(url, *, expected):
        assert expected == (404,)
        requests.append(url)
        result = dict(error={"code": "not_found" if change == "unrelated_404" else "result_not_available"})
        if change == "leak":
            result["result"] = {"score": 60}
        return result

    seats = [SimpleNamespace(portal=SimpleNamespace(request=fn)) for fn in (owner, other)]
    args = seats, TRIAL, ("latest", 60, "digest", b"source")
    if change is None:
        web._private_results(*args)
        assert requests == [path, path]
    else:
        with pytest.raises(AssertionError):
            web._private_results(*args)


def test_detail_counts_include_seed_and_distinguish_ide_acceptance_from_all_submitters():
    web._participant_counts("수락 1명 · 접수 82건", 40)
    web._participant_counts("전체 제출 41명 · IDE 수락 1명 · 접수 82건 (재제출 포함)", 40)
    for bad in ("전체 제출 40명 · IDE 수락 1명 · 접수 82건", "전체 제출 41명 · IDE 수락 41명 · 접수 82건",
                "전체 제출 41명 · IDE 수락 1명 · 접수 80건"):
        with pytest.raises(AssertionError):
            web._participant_counts(bad, 40)


@pytest.mark.parametrize("issue", ["", "best_only", "wrong_owner", "unexpected_read", "grant_lost"])
def test_restore_wave_checks_exact_latest_bytes_binding_and_denials(issue):
    # The two accounts have opposite score trends and unique contents.
    roster = {
        "1": [("first1", 100, "a", b"full"), ("last1", 60, "b", b"lower score\n")],
        "2": [("first2", 60, "c", b"partial"), ("last2", 100, "d", b"full score\n")],
    }

    def client(student):
        prior, current = roster[student]

        def request(path, *, form=None, expected=(200,)):
            if path == SCOPE:
                rows = [dict(submission_id=record[0]) for record in (current, prior)]
                view = _projection(student, rows)
                view["overview"]["assignments"][0]["web_restore_available"] = issue != "grant_lost"
                return {"result": view}
            assert path == SCOPE + "/submissions"
            assert form["action"] == "restore" and form["csrf"] == "course-token" and form["revision"] == REVISION
            if form["submission_id"] != current[0]:
                assert student == "1" and form["submission_id"] in {"first1", "last2"} and expected == (404,)
                denied = {"error": {"code": "restore_not_available"}}
                if issue == "unexpected_read":
                    denied["result"] = {}
                return denied
            content = prior[3] if issue == "best_only" and student == "1" else current[3]
            return {"result": dict(schema_version=1, course_key=TRIAL.course, assignment_id=TRIAL.assignment,
                                   student_key="2" if issue == "wrong_owner" else student,
                                   submission_id=current[0], revision=REVISION,
                                   source=base64.urlsafe_b64encode(content).decode().rstrip("="))}

        return web.WebSeat(SimpleNamespace(request=request), "csrf", SCOPE, "course-token", REVISION)

    seats = [client(key) for key in roster]
    if issue:
        with pytest.raises(AssertionError):
            web._restore_wave(seats, TRIAL, roster)
    else:
        result = web._restore_wave(seats, TRIAL, roster)
        assert result["verified_latest"] == 2 and result["stale_denied"] == result["other_student_denied"] == 1
        assert set(result["restore_seconds"]) == {"p95", "max"}
