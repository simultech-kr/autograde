"""Conditional IDE submissions through the pilot and ASGI loopback listeners."""
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from datetime import datetime, timedelta, timezone
import http.client
import json
import threading

import pytest

from autograde.platform_bundle import BundleStore
from autograde.platform_portal import CourseAPI
from autograde.platform_service import SubmissionPolicy
from test_accepted_assignment_catalog import accept, clone_release
from test_codeoss_api_failure_scenarios import COURSE, FIRST
from test_codeoss_receipt_lookup import FIRST_KEY, SECOND_KEY, _lookup, _records
from test_course_portal import API, SECRET, portal, register_member, serving


@pytest.fixture(params=["pilot", "asgi"])
def site(portal, request):
    if request.param == "pilot":
        yield portal
        return

    pytest.importorskip("uvicorn", minversion="0.54.0")
    from autograde.asgi_server import create_asgi_server

    with create_asgi_server(("127.0.0.1", 0), portal[1].facade, public_base_url=API) as api:
        thread = threading.Thread(target=api.serve_forever, daemon=True)
        thread.start()
        try:
            assert api.wait_started()
            yield (portal[0], api, *portal[2:])
        finally:
            api.request_shutdown()
            thread.join(5)
            assert not thread.is_alive()


@pytest.fixture
def answers(tmp_path):
    # A rejected upload must leave no copy in the server's bundle store.
    store = BundleStore(tmp_path / "client")
    source = tmp_path / "work"
    source.mkdir()

    def make(text):
        (source / "answer.txt").write_text(text)
        return store.create_from_directory(source, kind="submission").path.read_bytes()

    return make("first"), make("second")


def post(api, token, body, key, *expected, assignment=FIRST):
    connection = http.client.HTTPConnection(*api.server_address[:2], timeout=10)
    try:
        connection.putrequest("POST", f"/v1/assignments/{assignment}/submissions")
        connection.putheader("Authorization", "Bearer " + token)
        connection.putheader("Content-Type", "application/gzip")
        connection.putheader("Content-Length", str(len(body)))
        connection.putheader("Idempotency-Key", key)
        for value in expected:
            connection.putheader("Autograde-Expected-Latest", value)
        connection.endheaders(body)
        response = connection.getresponse()
        assert "no-store" in response.getheader("Cache-Control", "")
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def accepted(reply, *, replay=False):
    status, result = reply
    assert status == 202
    assert result["replayed"] is replay
    return result["submission"]["submission_id"]


def changed(reply):
    status, result = reply
    assert status == 409
    assert set(result) == {"error"} and set(result["error"]) == {"code", "message"}
    assert result["error"]["code"] == "submission_changed"
    assert not any(value in result["error"]["message"] for value in ("bsub_", "20260001", "20260002"))


def test_header_is_optional_but_when_present_must_be_a_single_baseline(site, answers):
    api = site[1]
    token = accept(site)["access_token"]
    before = _records(site)
    files = set(site[4].root.rglob("*"))
    for values in (("",), ("None",), ("*",), ("bsub_",), ("bsub_a.b",), ("bsub_" + "x" * 124,),
                   ("none, none",), ("none", "none"), ("bsub_a", "none")):
        status, result = post(api, token, answers[0], FIRST_KEY, *values)
        assert status == 400 and result["error"]["code"] == "invalid_expected_latest"
    changed(post(api, token, answers[0], FIRST_KEY, "bsub_" + "x" * 123))
    assert _records(site) == before and set(site[4].root.rglob("*")) == files
    first = accepted(post(api, token, answers[0], FIRST_KEY, "none"))
    second = accepted(post(api, token, answers[0], SECOND_KEY))
    assert first != second


def test_replay_precedes_precondition_which_precedes_quota(site, answers):
    api, service = site[1], site[2][COURSE]
    now = datetime.now(timezone.utc)
    service._now = lambda: now  # Equal times must resolve by rowid, as on the assignment list.
    service.submission_policy = SubmissionPolicy(max_daily_per_student=2)
    notices = []
    service.notify_bundle_submission = notices.append
    token = accept(site)["access_token"]
    first = accepted(post(api, token, answers[0], FIRST_KEY, "none"))
    changed(post(api, token, answers[1], SECOND_KEY, "none"))
    second = accepted(post(api, token, answers[0], SECOND_KEY, first))
    assert second != first
    before = _records(site)
    files = set(site[4].root.rglob("*"))
    assert accepted(post(api, token, answers[0], FIRST_KEY, "none"), replay=True) == first
    assert _lookup(site, token, FIRST_KEY, latest=second)["submission_id"] == first
    status, result = post(api, token, answers[1], FIRST_KEY, "none")
    assert status == 409 and result["error"]["code"] == "idempotency_conflict"
    changed(post(api, token, answers[1], "third-key", first))
    status, result = post(api, token, answers[1], "third-key", second)
    assert status == 429 and result["error"]["code"] == "submission_limit_exceeded"
    assert _lookup(site, token, "third-key") is None
    assert notices == [first, second] and _records(site) == before
    assert set(site[4].root.rglob("*")) == files


@pytest.mark.parametrize("has_previous", [False, True])
def test_one_new_key_wins_per_baseline_across_independent_listeners(site, answers, monkeypatch, has_previous):
    service = site[2][COURSE]
    notices = []
    service.notify_bundle_submission = notices.append
    token = accept(site)["access_token"]
    baseline = (accepted(post(site[1], token, answers[0], "previous-key", "none"))
                if has_previous else "none")
    # The second frontend shares SQLite but has its own in-process locks.
    other = copy(service)
    other._submission_locks = tuple(threading.Lock() for _ in service._submission_locks)
    barrier = threading.Barrier(2, timeout=5)
    admit = service.state.create_accepted_bundle_submission

    def simultaneous(**kwargs):
        barrier.wait()
        return admit(**kwargs)

    monkeypatch.setattr(service.state, "create_accepted_bundle_submission", simultaneous)
    with serving(CourseAPI({COURSE: other}, SECRET), API) as peer, ThreadPoolExecutor(2) as pool:
        pending = [pool.submit(post, api, token, body, key, baseline)
                   for api, body, key in zip((site[1], peer), answers, (FIRST_KEY, SECOND_KEY))]
        replies = [future.result() for future in pending]
    assert sorted(status for status, _ in replies) == [202, 409]
    winner = next(index for index, (status, _) in enumerate(replies) if status == 202)
    sid = accepted(replies[winner])
    changed(replies[1 - winner])
    assert notices == ([baseline] if has_previous else []) + [sid]
    assert _lookup(site, token, (FIRST_KEY, SECOND_KEY)[1 - winner]) is None
    with service.state._connection() as db:
        for table in ("requests", "receipts", "idempotency_keys"):
            assert db.execute(f"SELECT COUNT(*) FROM bundle_submission_{table}").fetchone()[0] == len(notices)
        assert db.execute("SELECT SUM(attempts) FROM bundle_submission_admission_counters").fetchone()[0] == len(notices)
    assert not list(site[4].root.glob(".incoming-*"))
    stored = {path.read_bytes() for path in site[4].root.rglob("bundle.tar.gz")}
    assert stored.intersection(answers) == {answers[winner]} | ({answers[0]} if has_previous else set())


def test_guard_uses_only_this_student_and_assignment_and_respects_deadline(site, answers):
    api, service = site[1], site[2][COURSE]
    now = datetime.now(timezone.utc)
    service._now = lambda: now
    register_member(service.state, "20260002", [COURSE])
    token = accept(site)["access_token"]
    first = accepted(post(api, token, answers[0], FIRST_KEY, "none"))
    other = accept(site, student="20260002")["access_token"]
    changed(post(api, other, answers[0], FIRST_KEY, first))
    assert accepted(post(api, other, answers[0], FIRST_KEY, "none")) != first
    assignment = "asn_guard_deadline"
    clone_release(site, assignment, due_at=now + timedelta(seconds=30))
    assert post(api, token, answers[0], FIRST_KEY, "none", assignment=assignment)[0] in {403, 404}
    current = accept(site, assignment)["access_token"]
    changed(post(api, current, answers[0], FIRST_KEY, first, assignment=assignment))
    sid = accepted(post(api, current, answers[0], FIRST_KEY, "none", assignment=assignment))
    now += timedelta(seconds=30)
    before = _records(site)
    assert accepted(post(api, current, answers[0], FIRST_KEY, "none", assignment=assignment), replay=True) == sid
    status, result = post(api, current, answers[0], SECOND_KEY, "none", assignment=assignment)
    assert status == 403 and result["error"]["code"] == "assignment_closed"
    assert _records(site) == before
