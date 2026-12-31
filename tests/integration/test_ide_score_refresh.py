"""Only a public, still-owned grade can populate an IDE after reconnecting."""
from datetime import datetime, timedelta, timezone
import pytest

from test_course_portal import portal, register_member, request
from test_accepted_assignment_catalog import accept
from test_codeoss_api_failure_scenarios import COURSE, bundle, decoded
from test_codeoss_receipt_lookup import _upload, _lookup, _records, FIRST_KEY, SECOND_KEY
from test_submission_timeline import grade


def latest(site, token):
    item, = decoded(request(site[1], "/v1/accepted-assignments", token=token), 200)["assignments"]
    return item.get("latest_submission")


def status(site, token, receipt):
    return decoded(request(site[1], f"/v1/submissions/{receipt}", token=token), 200)["submission"]


def test_refresh_shows_the_public_latest_and_distinct_best_across_a_fresh_claim(portal, tmp_path):
    service = portal[2][COURSE]
    now = datetime.now(timezone.utc)
    service._now = lambda: now
    token = accept(portal)["access_token"]
    body = bundle(portal, tmp_path)
    first = _upload(portal, token, body, FIRST_KEY)
    grade(service.state, first, 10, at=now)
    second = _upload(portal, token, body, SECOND_KEY)
    assert latest(portal, token)["submission_id"] == second
    assert "score" not in latest(portal, token)
    grade(service.state, second, 0, at=now)
    for reopen in (False, True):
        active = token
        if reopen:
            active = accept(portal)["access_token"]
            assert active != token
            assert request(portal[1], "/v1/accepted-assignments", token=token)[0] == 401
        before = _records(portal)
        for result in (latest(portal, active), status(portal, active, second)):
            assert result["submission_id"] == second
            assert (result["score"], result["max_score"]) == (0, 10)
            assert result["previous_best"]["submission_id"] == first
            assert result["previous_best"]["score"] == 10
            assert not {"diagnostics", "rubric", "source_path"}.intersection(result)
        assert status(portal, active, first)["previous_best"] is None
        result = decoded(request(portal[1], f"/v1/submissions/{second}/result", token=active), 200)["result"]
        assert (result["score"], result["previous_best"]["score"]) == (0, 10)
        _lookup(portal, active, FIRST_KEY, latest=second)
        assert _records(portal) == before
    register_member(service.state, "20260002", [COURSE])
    other = accept(portal, student="20260002")["access_token"]
    assert latest(portal, other) is None
    assert request(portal[1], f"/v1/submissions/{second}", token=other)[0] == 404


@pytest.mark.parametrize("case", ["waiting", "future", "inconsistent", "receipt_time", "source", "withdrawn"])
def test_no_provisional_or_mismatched_grade_after_refresh(portal, tmp_path, case):
    service = portal[2][COURSE]
    now = datetime.now(timezone.utc)
    service._now = lambda: now
    token = accept(portal)["access_token"]
    receipt = _upload(portal, token, bundle(portal, tmp_path), FIRST_KEY)
    grade(service.state, receipt, 6, publish=case != "waiting",
          at=now + timedelta(minutes=1) if case == "future" else now)
    if case == "inconsistent":
        with service.state._write() as db:
            db.execute("UPDATE bundle_submission_results SET max_score=11 WHERE submission_id=?", (receipt,))
    if case == "receipt_time":
        with service.state._write() as db:
            db.execute("UPDATE bundle_submission_requests SET received_at=? WHERE submission_id=?",
                       ("2025-01-01T00:00:00.000000Z", receipt))
    if case == "source":
        with service.state._write() as db:
            db.execute("UPDATE bundle_submission_results SET source_digest=? WHERE submission_id=?",
                       ("sha256:" + "a"*64, receipt))
    if case == "withdrawn":
        with service.state._write() as db:
            db.execute("UPDATE bundle_assignment_releases SET active=0")
    rows = [status(portal, token, receipt)]
    if case != "withdrawn":
        rows.append(latest(portal, token))
    for result in rows:
        assert result["submission_id"] == receipt
        assert "score" not in result and "max_score" not in result
        assert not result.get("previous_best")
    assert request(portal[1], f"/v1/submissions/{receipt}/result", token=token)[0] == 404
    if case == "future":
        service._now = lambda: now + timedelta(minutes=2)
        assert latest(portal, token)["score"] == 6
        assert request(portal[1], f"/v1/submissions/{receipt}/result", token=token)[0] == 200


def test_refresh_uses_a_single_snapshot_during_a_concurrent_resubmission(portal, tmp_path, monkeypatch):
    from autograde import student_portal_data as data
    service = portal[2][COURSE]
    now = datetime.now(timezone.utc)
    service._now = lambda: now
    token = accept(portal)["access_token"]
    body = bundle(portal, tmp_path)
    first = _upload(portal, token, body, FIRST_KEY)
    grade(service.state, first, 10, at=now)
    query, other = data._receipt_query, []

    def interleave(db, *args, **kwargs):
        # Delay a read after selecting the ID but before reading the public mark.
        if not other:
            assert db.in_transaction
            other.append(_upload(portal, token, body, SECOND_KEY))
            grade(service.state, other[0], 6, at=now)
            assert db.execute("SELECT COUNT(*) FROM bundle_submission_requests").fetchone()[0] == 1
        return query(db, *args, **kwargs)

    monkeypatch.setattr(data, "_receipt_query", interleave)
    old = latest(portal, token)
    assert len(other) == 1 and (old["submission_id"], old["score"]) == (first, 10)
    fresh = latest(portal, token)
    assert (fresh["submission_id"], fresh["score"]) == (other[0], 6)
    assert fresh["previous_best"]["submission_id"] == first
