"""Fast checks of installed capacity evidence, without HTTPS, Nginx or grading."""
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import pytest

import institution_capacity as capacity
import institution_web_capacity as web_capacity
import test_python_institution_install as install


WEB = SimpleNamespace(public_base_url="https://127.0.0.1:20010")
API = SimpleNamespace(public_base_url="https://127.0.0.1:20000")
TRIAL = SimpleNamespace(course="synthetic", assignment="bicycle")
STUDENT = "998000"


@pytest.mark.parametrize("sizes", [(20, None), (None, 60)])
def test_institution_workers_are_opt_in_and_bounded(sizes):
    assert install._requested_workers(None, None, None) is None
    assert install._requested_workers(None, *sizes) == 4
    for count in (1, 4, 8, 16):
        assert install._requested_workers(count, *sizes) == count
    for count in (0, 17, True, 8.0, "8"):
        with pytest.raises(pytest.UsageError):
            install._requested_workers(count, *sizes)
    for malformed in ((None, None), (20, 60)):
        with pytest.raises(pytest.UsageError):
            install._requested_workers(4, *malformed)


@pytest.mark.parametrize("change", [None, "config", "duplicate-config", "missing-config", "workers", "float",
                                    "missing", "duplicate", "wrong-web", "wrong-api", "unhealthy", "local"])
def test_institution_workers_match_installed_csv_and_live_startup(tmp_path, change):
    (tmp_path / "logs").mkdir()
    csv = {"config": [4], "duplicate-config": [8, 8], "missing-config": []}.get(change, [8])
    (tmp_path / "pilot.csv").write_text("key,value\n" + "".join(f"bundle_worker_count,{n}\n" for n in csv))
    startup = dict(ok=change != "unhealthy", grading="pilot-local" if change == "local" else "docker",
                   api=WEB.public_base_url if change == "wrong-api" else API.public_base_url,
                   web=API.public_base_url if change == "wrong-web" else WEB.public_base_url,
                   workers={"workers": 4, "float": 8.0}.get(change, 8))
    copies = {"duplicate": 2, "missing": 0}.get(change, 1)
    (tmp_path / "logs/portal.log").write_text("Other output\n[]\n" + (json.dumps(startup) + "\n") * copies)
    if change is None:
        assert install._installed_workers(tmp_path, WEB, API, 8) == 8
    else:
        with pytest.raises(AssertionError, match="worker count"):
            install._installed_workers(tmp_path, WEB, API, 8)


@pytest.mark.parametrize("options", [{}, {"workers": 8}])
def test_ide_capacity_reports_the_selected_worker_count(monkeypatch, tmp_path, options):
    trial = SimpleNamespace(course="synthetic", assignment="bicycle", pin="pin", first="seed-partial",
                            final="seed-final", first_digest="partial", final_digest="solution")
    admin = SimpleNamespace(paths=SimpleNamespace(root=tmp_path / "ag-setup-test/server/data"),
                            grading_runtime="docker", state=object())
    for name in ("partial", "solution"):
        (tmp_path / (name + ".py")).write_text(name)
    client = SimpleNamespace(request=lambda *a, **k: None, retries_429=0, retries_busy=0,
                             result_retries=0, catalog_retries=0)
    seats = [capacity.Seat(SimpleNamespace(retries_429=0), client, "token") for _ in range(20)]
    for name in ("_enroll", "_logout", "_reconcile", "verify_exports"):
        monkeypatch.setattr(capacity, name, lambda *args: None)
    monkeypatch.setattr(capacity, "_answers", lambda *_: None)
    monkeypatch.setattr(capacity, "_setup_seats", lambda *_: (seats, {}))

    def wave(admin, trial, seats, roster, sources, second, *, measure):
        for key in roster:
            roster[key].append((key, 100, "digest", b"code"))
        return {}, {}

    monkeypatch.setattr(capacity, "_wave", wave)
    metrics = capacity.exercise_capacity({}, SimpleNamespace(server=WEB), WEB, API, admin, trial,
                                         tmp_path, {"main.py": b"starter"}, 20, **options)
    assert metrics["workers"] == options.get("workers", 4)


@pytest.fixture
def timing_db():
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE bundle_submission_requests(submission_id, student_id, assignment_id, state);
            CREATE TABLE bundle_submission_receipts(submission_id, student_id, accepted_at);
            CREATE TABLE bundle_submission_results(submission_id, student_id, created_at, published_at);
        """)
        yield db


def _at(seconds):
    return f"2026-10-10T00:00:{seconds:06.3f}Z"


def _record(db, sid, *, accepted=0, graded=1, released=2):
    db.execute("INSERT INTO bundle_submission_requests VALUES (?,?,?,'published')", (sid, 1, TRIAL.assignment))
    db.execute("INSERT INTO bundle_submission_receipts VALUES (?,?,?)", (sid, 1, _at(accepted)))
    db.execute("INSERT INTO bundle_submission_results VALUES (?,?,?,?)", (sid, 1, _at(graded), _at(released)))


def test_stage_timings_join_by_submission_and_measure_each_interval_before_ranking(timing_db):
    running = {}
    _record(timing_db, "previous", graded=50, released=58)
    # Identical total times mask opposing extremes in queue and grading time.
    for index in range(20):
        sid = f"private-{index}"
        _record(timing_db, sid, accepted=1, graded=21, released=21.125)
        running[sid] = capacity._timestamp(_at(index + 1))
    timing_db.execute("PRAGMA query_only = ON")
    state = SimpleNamespace(_connection=lambda: timing_db)
    report = capacity.wave_timing(state, TRIAL.assignment, running, reversed(running))
    assert report == {
        "submissions": 20, "receipt_to_running_seconds": {"p95": 18, "max": 19},
        "running_to_graded_seconds": {"p95": 19, "max": 20},
        "graded_to_publication_seconds": {"p95": .125, "max": .125},
        "receipt_to_publication_seconds": {"p95": 20.125, "max": 20.125},
    }


@pytest.mark.parametrize("change", [
    "wrong-assignment", "wrong-student", "duplicate", "unpublished", "graded-only", "missing-receipt",
    "missing-start", "different-start", "empty", "replay", "early", "late", "reversed", "naive",
])
def test_stage_timings_reject_incomplete_or_mixed_observations(timing_db, change):
    _record(timing_db, "first")
    mutations = {
        "wrong-assignment": "UPDATE bundle_submission_requests SET assignment_id='other'",
        "wrong-student": "UPDATE bundle_submission_results SET student_id=2",
        "duplicate": "INSERT INTO bundle_submission_results SELECT * FROM bundle_submission_results",
        "unpublished": "UPDATE bundle_submission_results SET published_at=NULL",
        "graded-only": "UPDATE bundle_submission_requests SET state='graded'",
        "missing-receipt": "DELETE FROM bundle_submission_receipts",
        "early": f"UPDATE bundle_submission_receipts SET accepted_at='{_at(.8)}'",
        "late": f"UPDATE bundle_submission_results SET created_at='{_at(.2)}'",
        "reversed": f"UPDATE bundle_submission_results SET published_at='{_at(.7)}'",
        "naive": f"UPDATE bundle_submission_results SET published_at='{_at(2)[:-1]}'",
    }
    if change in mutations:
        timing_db.execute(mutations[change])
    ids = [] if change == "empty" else ["first"] * (2 if change == "replay" else 1)
    sid = "another" if change == "different-start" else "first"
    running = {} if change in ("empty", "missing-start") else {sid: capacity._timestamp(_at(.5))}
    with pytest.raises(ValueError):
        capacity.wave_timing(SimpleNamespace(_connection=lambda: timing_db), TRIAL.assignment, running, ids)


@pytest.mark.parametrize("count", [20, 40, 60])
def test_guard_accepts_only_disposable_loopback_pair(tmp_path, count):
    capacity._guard(WEB, API, tmp_path / "ag-setup-synthetic/server/data", count)


@pytest.mark.parametrize("change", [
    "plain-http", "external", "credentials", "path", "duplicate-origin", "zero-port", "invalid-port",
    "production", "wrong-parent", "wrong-root", "too-few", "too-many", "float",
])
def test_guard_denies_before_touching_the_install(tmp_path, change):
    origins = {"plain-http": "http://127.0.0.1:20010", "external": "https://campus.example:20000",
               "credentials": "https://user@127.0.0.1:20000", "path": API.public_base_url + "/api",
               "duplicate-origin": WEB.public_base_url, "zero-port": "https://127.0.0.1:0",
               "invalid-port": "https://127.0.0.1:65536"}
    api = SimpleNamespace(public_base_url=origins.get(change, API.public_base_url))
    root = tmp_path / {"production": "installed/server/data", "wrong-parent": "ag-setup-new/other/data",
                       "wrong-root": "ag-setup-new/server/private"}.get(change, "ag-setup-new/server/data")
    count = {"too-few": 19, "too-many": 61, "float": 40.0}.get(change, 40)
    admin = SimpleNamespace(paths=SimpleNamespace(root=root))
    with pytest.raises(ValueError, match="loopback HTTPS"):
        capacity.exercise_capacity({}, None, WEB, api, admin, TRIAL, None, None, count)
    assert not root.exists()


def test_roster_retries_collisions_and_preserves_leading_zeroes(monkeypatch):
    random_values = iter([42, 1, 1, 42, *range(2, 41)])
    monkeypatch.setattr(capacity.secrets, "token_hex", lambda n: f"{next(random_values):0{2*n}x}")
    pins = capacity._roster(40, f"{42:024x}")
    assert list(pins) == [f"998{n:03d}" for n in range(40)]
    assert list(pins.values()) == [f"{n:024x}" for n in range(1, 41)]
    assert "990001" not in pins


@pytest.mark.parametrize("change", [None, "auth", "current", "course", "issued", "assignment", "origin"])
def test_claim_is_redeemed_only_for_the_authenticated_student_course_and_api(change):
    def student(stage):
        return "998001" if change == stage else STUDENT

    def request(path, *, form=None):
        if path == "/student/api/bootstrap":
            return {"result": {"csrf": "before-login"}}
        if path == "/student/api/login":
            assert form["student_key"] == STUDENT and form["csrf"] == "before-login"
            return {"result": dict(student={"verified": True, "student_key": student("auth")}, csrf="logged-in")}
        if path == "/student/api/course/synthetic":
            key = "other" if change == "course" else TRIAL.course
            return {"result": dict(student_key=student("current"), course={"course_key": key}, csrf="course-token")}
        assert path == "/student/api/course/synthetic/claims"
        assert form["csrf"] == "course-token" and form["assignment_id"] == TRIAL.assignment
        claim = dict(assignment_id="other" if change == "assignment" else TRIAL.assignment, code="synthetic",
                     api_url=WEB.public_base_url if change == "origin" else API.public_base_url)
        return {"result": dict(student_key=student("issued"), claim=claim)}

    redeemed = []
    portal = SimpleNamespace(request=request)
    demo = {"Browser": lambda _: portal, "redeem": lambda *a, **kw: redeemed.append((a, kw))}
    options = (demo, {"main.py": b"starter"}, WEB, API, TRIAL.course, STUDENT, "synthetic", TRIAL.assignment)
    if change is None:
        seat = capacity._connect(*options)
        assert seat.portal is portal and seat.csrf == "logged-in"
        assert redeemed == [((API, "synthetic", TRIAL.assignment), {"starter_source": b"starter"})]
    else:
        with pytest.raises(AssertionError):
            capacity._connect(*options)
        assert not redeemed


def _check_result(scores, *, api_change=None, web_change=None, scope_change=None, duplicate=False):
    prior = ("first", scores[0], "sha256:first", b"first source") if len(scores) == 2 else None
    sid = "final" if prior else "first"
    digest = "sha256:" + sid
    score = scores[-1]
    result = dict(submission_id=sid, score=score, source_sha256=digest, max_score=100,
                  previous_best=dict(submission_id="first", score=scores[0]) if prior else None)
    row = dict(assignment_id=TRIAL.assignment, submission_id=sid, score=score, code_version=digest,
               previous_best_id="first" if prior else None, previous_best_score=scores[0] if prior else None)
    result.update(api_change or {})
    row.update(web_change or {})

    def request(path):
        assert path == "/student/api/course/synthetic/assignments/bicycle"
        scope = dict(student_key=STUDENT, course={"course_key": TRIAL.course}, assignment_scope=TRIAL.assignment,
                     overview={"latest": [row, row] if duplicate else [row]})
        return {"result": scope | (scope_change or {})}

    seat = capacity.Seat(SimpleNamespace(request=request), None, "synthetic")
    capacity._verify(seat, TRIAL.course, TRIAL.assignment, sid, digest, score, prior, result, STUDENT)


@pytest.mark.parametrize("scores", [(60,), (100,), (60, 100), (100, 60)])
def test_latest_grade_and_previous_best_are_independent(scores):
    _check_result(scores)


@pytest.mark.parametrize("change", [
    {"submission_id": "another-student"}, {"submission_id": "first"},
    {"source_sha256": "other-digest"}, {"score": 100}, {"max_score": 60},
    {"previous_best": {"submission_id": "another-student", "score": 100}},
    {"previous_best": {"submission_id": "first", "score": 60}},
])
def test_api_cannot_substitute_another_receipt_or_previous_score(change):
    with pytest.raises(AssertionError):
        _check_result((100, 60), api_change=change)


@pytest.mark.parametrize("change", [
    {"assignment_id": "different"}, {"submission_id": "another-student"}, {"submission_id": "first"},
    {"code_version": "other-digest"}, {"score": 100}, {"previous_best_id": "another-student"},
    {"previous_best_score": 60},
])
def test_portal_cannot_substitute_another_receipt_or_previous_score(change):
    with pytest.raises(AssertionError):
        _check_result((100, 60), web_change=change)


def test_portal_rejects_duplicate_latest_rows():
    with pytest.raises((AssertionError, ValueError)):
        _check_result((100, 60), duplicate=True)


@pytest.mark.parametrize("scope", [
    {"student_key": "998001"}, {"course": {"course_key": "other"}}, {"assignment_scope": None},
])
def test_portal_checks_student_and_scope_even_if_selected_row_is_correct(scope):
    with pytest.raises(AssertionError):
        _check_result((100, 60), scope_change=scope)


@pytest.mark.parametrize("change", [None, "replay-first", "fresh-retry", "other-receipt", "other-source"])
def test_wave_retries_same_bytes_and_key_without_creating_second_receipt(monkeypatch, change):
    sources = capacity._answers(1)
    archive, digest, key = sources[0][0]
    calls = []

    def request(route, **opts):
        assert route == "/v1/assignments/bicycle/submissions"
        calls.append(opts)
        retry = len(calls) == 2
        replayed = retry and change != "fresh-retry" or not retry and change == "replay-first"
        sid = "another" if retry and change == "other-receipt" else "first"
        source = "other" if not retry and change == "other-source" else digest
        return {"replayed": replayed, "submission": dict(submission_id=sid, source_sha256=source)}

    def wait(client, sid, offset):
        return dict(submission_id=sid, source_sha256=digest, score=60, max_score=100, previous_best=None,
                    published_at="2026-10-10T00:00:02Z")

    monkeypatch.setattr(capacity, "_wait", wait)
    latest = dict(assignment_id=TRIAL.assignment, submission_id="first", score=60, code_version=digest,
                  previous_best_id=None, previous_best_score=None)
    result = dict(student_key=STUDENT, course={"course_key": TRIAL.course}, assignment_scope=TRIAL.assignment,
                  overview={"latest": [latest]})
    portal = SimpleNamespace(request=lambda path: {"result": result})
    seat = capacity.Seat(portal, SimpleNamespace(request=request), "synthetic")
    receipt = SimpleNamespace(source_digest=digest, runner_image="local", accepted_at="2026-10-10T00:00:00Z")
    admin = SimpleNamespace(runner_image="local", state=SimpleNamespace(get_bundle_receipt=lambda sid: receipt))
    roster = {STUDENT: []}
    if change is None:
        _, delay = capacity._wave(admin, TRIAL, [seat], roster, sources, False)
        assert delay == {"p95": 2, "max": 2}
        assert calls == [dict(archive=archive, idempotency_key=key, expected=(202,))] * 2
        record, = roster[STUDENT]
        assert record[:3] == ("first", 60, digest) and record[3]
    else:
        with pytest.raises(AssertionError):
            capacity._wave(admin, TRIAL, [seat], roster, sources, False)
        assert roster[STUDENT] == []


def test_wave_diagnostic_excludes_prior_waves_and_never_prints_seat_ids(monkeypatch, timing_db, capsys):
    trial = SimpleNamespace(course=TRIAL.course, assignment=TRIAL.assignment, first="seed1", final="seed2")
    sources = capacity._answers(1)
    roster = {STUDENT: []}
    receipt = SimpleNamespace(runner_image="local", accepted_at=_at(0))
    state = SimpleNamespace(_connection=lambda: timing_db, get_bundle_receipt=lambda _: receipt)
    admin = SimpleNamespace(state=state, runner_image="local")
    monkeypatch.setattr(capacity, "_wait", lambda *_: dict(published_at=_at(2)))
    monkeypatch.setattr(capacity, "_verify", lambda *args: None)
    for second in (False, True):
        sid = f"private-{second}"
        _record(timing_db, sid)
        receipt.source_digest = sources[int(second)][0][1]
        calls = []

        def request(*args, **kwargs):
            calls.append(1)
            return dict(replayed=len(calls) == 2,
                        submission=dict(submission_id=sid, source_sha256=receipt.source_digest))

        def observe(store, assignment, previous, futures):
            assert store is state and assignment == trial.assignment and len(futures) == 1
            assert previous == ({"seed1", "seed2", "private-False"} if second else {"seed1", "seed2"})
            return {sid: capacity._timestamp(_at(.125))}

        monkeypatch.setattr(capacity, "_observe", observe)
        seat = capacity.Seat(None, SimpleNamespace(request=request), "synthetic")
        _, delay = capacity._wave(admin, trial, [seat], roster, sources, second, measure=True)
        output = capsys.readouterr().out
        marker, wave, summary = output.strip().split(" ", 2)
        assert marker == "CLASS_TIMING" and wave == ("final" if second else "first")
        assert STUDENT not in output and sid not in output and receipt.source_digest not in output
        report = json.loads(summary)
        assert report["submissions"] == 1 and report["receipt_to_publication_seconds"] == delay
        assert report["running_to_graded_seconds"] == {"p95": .875, "max": .875}


@pytest.mark.parametrize("fault", [None, "no-running", "wrong-publication"])
def test_web_wave_diagnostic_matches_portal_time_without_exposing_records(monkeypatch, timing_db, capsys, fault):
    trial = SimpleNamespace(course=TRIAL.course, assignment=TRIAL.assignment, first="seed1", final="seed2")
    roster = {STUDENT: []}
    receipt = SimpleNamespace(runner_image="local", accepted_at=_at(0), source_digest="private-hash")
    state = SimpleNamespace(_connection=lambda: timing_db, get_bundle_receipt=lambda _: receipt)
    admin = SimpleNamespace(state=state, runner_image="local")
    seat = web_capacity.WebSeat(None, "secret", "private-scope", "secret", "private-revision")
    monkeypatch.setattr(web_capacity, "_visible", lambda *_: _at(3 if fault == "wrong-publication" else 2))
    for second in (False, True):
        sid = f"private-{second}"
        _record(timing_db, sid)
        replay = iter((False, True))

        def post(seat, form):
            return dict(student_key=STUDENT, course_key=trial.course, assignment_id=trial.assignment,
                        received_at=receipt.accepted_at, submission_id=sid, replayed=next(replay))

        def observe(store, assignment, previous, futures):
            assert store is state and assignment == trial.assignment and len(futures) == 1
            assert previous == ({"seed1", "seed2", "private-False"} if second else {"seed1", "seed2"})
            return {} if fault == "no-running" else {sid: capacity._timestamp(_at(.125))}

        monkeypatch.setattr(web_capacity, "_post", post)
        monkeypatch.setattr(web_capacity, "_observe", observe)
        args = admin, trial, [seat], roster, (b"private-answer", b"private-fix"), second
        if fault:
            with pytest.raises(ValueError if fault == "no-running" else AssertionError):
                web_capacity._wave(*args, measure=True)
            assert not roster[STUDENT] and capsys.readouterr().out == ""
            return
        _, delay, _ = web_capacity._wave(*args, measure=True)
        output = capsys.readouterr().out
        marker, wave, summary = output.strip().split(" ", 2)
        assert marker == "WEB_CLASS_TIMING" and wave == ("final" if second else "first")
        assert STUDENT not in output and "private" not in output and "secret" not in output
        assert json.loads(summary) == {
            "submissions": 1,
            "receipt_to_running_seconds": {"p95": .125, "max": .125},
            "running_to_graded_seconds": {"p95": .875, "max": .875},
            "graded_to_publication_seconds": {"p95": 1, "max": 1},
            "receipt_to_publication_seconds": delay,
        }


@pytest.mark.parametrize("stale", [None, "ide", "portal"])
def test_logout_replays_original_session_and_checks_both_denials(stale):
    calls = []
    old = "synthetic=old"

    def api_request(path, *, method="GET", expected):
        calls.append(path)
        if path == "/v1/sessions/current":
            assert method == "DELETE" and expected == (204,)
        else:
            assert path == "/v1/accepted-assignments" and method == "GET" and expected == (401,)
            if stale == "ide":
                raise RuntimeError("Original IDE token still authorized")

    def web_request(path, *, form=None):
        calls.append(path)
        if path == "/student/api/logout":
            assert form == {"csrf": "synthetic-csrf"}
            portal.cookie = "synthetic=cleared"
            return {}
        assert path == "/student/api/bootstrap" and portal.cookie == old
        return {"result": {"authenticated": stale == "portal"}}

    portal = SimpleNamespace(request=web_request, cookie=old)
    seat = capacity.Seat(portal, SimpleNamespace(request=api_request), "synthetic-csrf")
    if stale is None:
        capacity._logout(seat)
    else:
        with pytest.raises(RuntimeError if stale == "ide" else AssertionError):
            capacity._logout(seat)
    expected = ["/v1/sessions/current", "/v1/accepted-assignments"]
    if stale != "ide":
        expected += ["/student/api/logout", "/student/api/bootstrap"]
    assert calls == expected


@pytest.mark.parametrize("change", [
    None, "other-student", "duplicate-row", "missing-attempt", "missing-receipt", "duplicate-receipt",
    "duplicate-result", "unpublished", "stale-dashboard", "double-download", "double-claim",
])
def test_dashboard_and_synthetic_sqlite_receipt_counts_must_agree(change):
    roster = {STUDENT: [("a", 100), ("b", 60)], "990001": [("c", 60), ("d", 100)]}
    rows = [SimpleNamespace(student_key=key, latest_submission_id=records[-1][0], latest_score=records[-1][1],
                            submission_count=2, acceptance_count=1, download_count=1)
            for key, records in roster.items()]
    if change == "other-student":
        rows[0].student_key = "unrelated"
    elif change == "duplicate-row":
        rows[1] = rows[0]
    elif change == "stale-dashboard":
        rows[0].latest_submission_id = "a"
    elif change == "double-download":
        rows[0].download_count = 2
    elif change == "double-claim":
        rows[0].acceptance_count = 2

    def dashboard(*, course_key, assignment_id):
        assert (course_key, assignment_id) == (TRIAL.course, TRIAL.assignment)
        return rows

    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE bundle_submission_requests(submission_id, student_id, assignment_id);
            CREATE TABLE bundle_submission_receipts(submission_id, student_id, receipt_id);
            CREATE TABLE bundle_submission_results(submission_id, student_id, result_id, published_at);
        """)
        for i, attempts in enumerate(roster.values()):
            for sid, _ in attempts:
                db.execute("INSERT INTO bundle_submission_requests VALUES (?,?,?)", (sid, i, TRIAL.assignment))
                db.execute("INSERT INTO bundle_submission_receipts VALUES (?,?,?)", (sid, i, "receipt-" + sid))
                db.execute("INSERT INTO bundle_submission_results VALUES (?,?,?,?)", (sid, i, "result-" + sid, 1))
        db.execute("INSERT INTO bundle_submission_requests VALUES ('another', 3, 'unrelated')")
        edits = {
            "missing-attempt": "DELETE FROM bundle_submission_requests WHERE submission_id='a'",
            "missing-receipt": "DELETE FROM bundle_submission_receipts WHERE submission_id='a'",
            "duplicate-receipt": "UPDATE bundle_submission_receipts SET receipt_id='receipt-b' WHERE submission_id='a'",
            "duplicate-result": "UPDATE bundle_submission_results SET result_id='result-b' WHERE submission_id='a'",
            "unpublished": "UPDATE bundle_submission_results SET published_at=NULL WHERE submission_id='a'",
        }
        if change in edits:
            db.execute(edits[change])
        state = SimpleNamespace(list_bundle_dashboard_rows=dashboard, _connection=lambda: db)
        if change is None:
            capacity._reconcile(state, TRIAL, roster)
        else:
            with pytest.raises(AssertionError):
                capacity._reconcile(state, TRIAL, roster)
