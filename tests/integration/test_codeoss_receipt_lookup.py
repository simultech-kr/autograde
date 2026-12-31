"""Exact-key receipt lookup through the real loopback IDE API and a synthetic SQLite class."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import http.client
import json

import pytest

from test_accepted_assignment_catalog import accept, clone_release
from test_codeoss_api_failure_scenarios import COURSE, FIRST, bundle, decoded, submit
from test_course_portal import portal, register_member, request
from test_submission_timeline import grade


FIRST_KEY = "Synthetic-Key:one.1"
SECOND_KEY = "Synthetic-Key:two.2"
PUBLIC_FIELDS = {"submission_id", "assignment_id", "delivery_mode", "state", "received_at", "updated_at",
                 "source_sha256", "source_size_bytes"}


def _call(portal, token, keys, *, assignment=FIRST, query="", body=None, method="GET", expected=(200,)):
    # putheader preserves separate duplicate fields. No credential or key belongs in the URL.
    conn = http.client.HTTPConnection(*portal[1].server_address[:2], timeout=10)
    try:
        conn.putrequest(method, f"/v1/assignments/{assignment}/submission-receipt{query}")
        if token:
            conn.putheader("Authorization", "Bearer " + token)
        for key in keys:
            conn.putheader("Idempotency-Key", key)
        if body is not None:
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        response = conn.getresponse()
        raw = response.read()
        if response.status not in expected:
            pytest.fail(f"receipt lookup returned HTTP {response.status}, expected {expected}", pytrace=False)
        assert "no-store" in response.getheader("Cache-Control", "")
        assert response.getheader("Set-Cookie") is None
        if any(secret and secret.encode() in raw for secret in (token, *keys)):
            pytest.fail("receipt response disclosed an authentication or request header", pytrace=False)
        reply = json.loads(raw)
        if response.status != 200:
            assert set(reply) == {"error"}
            return reply["error"]["code"]
        return reply
    finally:
        conn.close()


def _lookup(portal, token, key, *, assignment=FIRST, latest=None):
    row = _call(portal, token, [key], assignment=assignment)
    assert set(row) == {"lookup", "key_sha256", "submission", "latest_submission_id"}
    assert row["lookup"] == "bundle-receipt-v1"
    assert row["key_sha256"] == sha256(key.encode("ascii")).hexdigest()
    assert row["latest_submission_id"] == latest
    if latest is None:
        assert row["submission"] is None
    else:
        item = row["submission"]
        # Never expose previous_best or a grade, even after publication.
        assert set(item) == PUBLIC_FIELDS
        assert item["assignment_id"] == assignment and item["delivery_mode"] == "bundle"
    return row["submission"]


def _records(portal):
    """Ignore ordinary session activity. No change to receipts, grades, attempts or coursework."""
    tables = ("bundle_submission_requests", "bundle_submission_idempotency_keys", "bundle_submission_receipts",
              "bundle_submission_admission_counters", "bundle_submission_results", "bundle_grading_retries",
              "bundle_download_events", "platform_assignment_acceptances", "bundle_assignment_releases",
              "platform_enrollments")
    with portal[2][COURSE].state._connection() as db:
        return {
            table: sha256(repr([tuple(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]).encode()).digest()
            for table in tables
        }


def _upload(portal, token, body, key, *, assignment=FIRST):
    result = decoded(submit(portal, token, body, key=key, assignment=assignment), 202)
    assert result["replayed"] is False
    return result["submission"]["submission_id"]


def test_repeated_code_and_equal_times_select_exact_attempt_without_grades_or_write(portal, tmp_path):
    service = portal[2][COURSE]
    instant = datetime.now(timezone.utc)
    service._now = lambda: instant
    notices = []
    service.notify_bundle_submission = notices.append
    token = accept(portal)["access_token"]
    body = bundle(portal, tmp_path)
    empty = _records(portal)
    assert _lookup(portal, token, FIRST_KEY) is None
    assert _records(portal) == empty and not notices

    first = _upload(portal, token, body, FIRST_KEY)
    grade(service.state, first, 10, at=instant)
    second = _upload(portal, token, body, SECOND_KEY)
    assert first != second
    current = _lookup(portal, token, SECOND_KEY, latest=second)
    assert current["submission_id"] == second and current["state"] == "accepted"
    grade(service.state, second, 6, at=instant)
    assert service.state.get_bundle_previous_best(second)["score"] == 10

    before = _records(portal)
    # Case-sensitive, unknown, and not reserved by the read.
    assert _lookup(portal, token, FIRST_KEY.lower()) is None
    for key, sid in ((SECOND_KEY, second), (FIRST_KEY, first), (SECOND_KEY, second)):
        item = _lookup(portal, token, key, latest=second)
        assert item["submission_id"] == sid and item["state"] == "published"
        assert item["source_sha256"] == "sha256:" + sha256(body).hexdigest()
        assert item["source_size_bytes"] == len(body)
        assert item["received_at"] == current["received_at"]
    assert _records(portal) == before and notices == [first, second]
    replay = decoded(submit(portal, token, body, key=FIRST_KEY), 202)
    assert replay["replayed"] is True and replay["submission"]["submission_id"] == first
    assert _records(portal) == before and notices == [first, second]


def test_key_is_scoped_to_student_and_current_assignment_even_after_fresh_login(portal, tmp_path):
    token = accept(portal)["access_token"]
    body = bundle(portal, tmp_path)
    first = _upload(portal, token, body, FIRST_KEY)
    register_member(portal[2][COURSE].state, "20260002", [COURSE])
    other = accept(portal, student="20260002")["access_token"]
    assert _lookup(portal, other, FIRST_KEY) is None
    theirs = _upload(portal, other, body, FIRST_KEY)
    assert theirs != first
    assert _lookup(portal, other, FIRST_KEY, latest=theirs)["submission_id"] == theirs
    assert _lookup(portal, token, FIRST_KEY, latest=first)["submission_id"] == first

    clone_release(portal, "asn_second")
    second = accept(portal, "asn_second")["access_token"]
    _call(portal, token, [FIRST_KEY], expected=(401,))
    _call(portal, second, [FIRST_KEY], expected=(403, 404))
    assert _lookup(portal, second, FIRST_KEY, assignment="asn_second") is None
    renewed = accept(portal)["access_token"]
    assert _lookup(portal, renewed, FIRST_KEY, latest=first)["submission_id"] == first
    assert request(portal[1], "/v1/sessions/current", method="DELETE", token=renewed)[0] == 204
    _call(portal, renewed, [FIRST_KEY], expected=(401,))


def test_closed_deadline_does_not_hide_a_valid_receipt_but_withdrawal_does(portal, tmp_path):
    service = portal[2][COURSE]
    now = datetime.now(timezone.utc)
    service._now = lambda: now
    assignment = "asn_lookup_deadline"
    clone_release(portal, assignment, due_at=now + timedelta(seconds=30))
    token = accept(portal, assignment)["access_token"]
    body = bundle(portal, tmp_path)
    sid = _upload(portal, token, body, FIRST_KEY, assignment=assignment)
    now += timedelta(seconds=30)
    before = _records(portal)
    assert _lookup(portal, token, FIRST_KEY, assignment=assignment, latest=sid)["submission_id"] == sid
    assert _lookup(portal, token, SECOND_KEY, assignment=assignment) is None
    assert _records(portal) == before
    credential = service.state.get_student_password_credential(course_key=COURSE, student_key="20260001")
    service.state.upsert_enrollment(student_id=credential.student_id, course_key=COURSE, active=False)
    _call(portal, token, [FIRST_KEY], assignment=assignment, expected=(401, 403))


def test_only_one_valid_header_bearer_and_bodyless_get_are_accepted(portal):
    token = accept(portal)["access_token"]
    before = _records(portal)
    for keys in ([], [""], ["7short!"], ["a" * 129], ["-invalid"], ["key with space"], [FIRST_KEY, FIRST_KEY],
                 [FIRST_KEY, SECOND_KEY]):
        assert _call(portal, token, keys, expected=(400,)) == "invalid_idempotency_key"
    for key in ("a" * 8, "A" * 128):
        assert _lookup(portal, token, key) is None
    _call(portal, None, [FIRST_KEY], expected=(401,))
    _call(portal, "invalid-synthetic-token", [FIRST_KEY], expected=(401,))
    _call(portal, token, [FIRST_KEY], body=b"{}", expected=(400,))
    _call(portal, token, [FIRST_KEY], query="?page=1", expected=(400,))
    _call(portal, token, [FIRST_KEY], method="POST", expected=(405,))
    assert _records(portal) == before


@pytest.mark.parametrize("damage", ["missing-key", "key-hash", "both-hashes", "missing-receipt",
                                    "source-size", "wrong-target"])
def test_inconsistent_records_are_unavailable_not_an_absent_or_different_receipt(portal, tmp_path, damage):
    token = accept(portal)["access_token"]
    body = bundle(portal, tmp_path)
    sid = _upload(portal, token, body, FIRST_KEY)
    other = _upload(portal, token, body, SECOND_KEY)
    assert _lookup(portal, token, FIRST_KEY, latest=other)["submission_id"] == sid
    state = portal[2][COURSE].state
    assert state.database.resolve() == (tmp_path / "state.sqlite3").resolve()
    with state._write() as db:
        if damage == "missing-key":
            db.execute("DELETE FROM bundle_submission_idempotency_keys WHERE submission_id=?", (sid,))
        elif damage in {"key-hash", "both-hashes"}:
            db.execute("UPDATE bundle_submission_idempotency_keys SET request_hash=? WHERE submission_id=?",
                       ("f" * 64, sid))
            if damage == "both-hashes":
                # Equality of two corrupted copies is insufficient. Recompute from the original receipt.
                db.execute("UPDATE bundle_submission_requests SET request_hash=? WHERE submission_id=?",
                           ("f" * 64, sid))
        elif damage == "missing-receipt":
            db.execute("DELETE FROM bundle_submission_receipts WHERE submission_id=?", (sid,))
        elif damage == "source-size":
            db.execute("UPDATE bundle_submission_requests SET source_size_bytes=source_size_bytes+1 WHERE submission_id=?",
                       (sid,))
        else:
            db.execute("UPDATE bundle_submission_idempotency_keys SET submission_id=? WHERE submission_id=?", (other, sid))
    before = _records(portal)
    assert _call(portal, token, [FIRST_KEY], expected=(503,)) == "receipt_unavailable"
    assert _records(portal) == before
