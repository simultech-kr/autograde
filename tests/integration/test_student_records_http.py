"""Student record pages use only the active web session and never an IDE bearer."""
import json

import pytest

from test_course_portal import WEB, claim, connect, portal, request
from test_student_course_api import course, member
from test_student_portal_home import submit

PATH = "/student/api/course/come3105/records"


def records(portal, auth, query="kind=assignments&page=1", status=200):
    code, headers, payload = request(portal[0], PATH + "?" + query, cookie=auth)
    assert code == status and headers["Cache-Control"] == "no-store"
    response = json.loads(payload)
    if status != 200:
        assert not response["ok"] and "result" not in response
        return response["error"]["code"]
    result = response["result"]
    assert result["schema_version"] == 1 and result["course_key"] == "come3105"
    assert result["student_key"] == "20260001"
    assert all(word not in payload for word in (b'access_token', b'assessment_path', b'worker_log', b'rubric'))
    return result


def test_no_student_selector_and_no_ide_route(portal):
    auth = member(portal)
    assert records(portal, None, status=401) == "login_required"
    assert request(portal[1], PATH, cookie=auth)[0] == 404
    assert request(portal[0], PATH, cookie=auth, method="POST", origin=WEB, data={"kind":"assignments"})[0] == 405
    for suffix in ("&student_key=20260002", "&kind=history", "&course=come2201", "&token=value", "&assignment=other"):
        assert request(portal[0], PATH+"?kind=assignments"+suffix, cookie=auth)[0] == 400
    assert request(portal[0], PATH.removesuffix("/records")+"?kind=history", cookie=auth)[0] == 400
    assert records(portal, auth, "kind=history&page=2", 400) == "invalid_request"
    assert records(portal, auth, "kind=history&assignment=asn_come2201", 404) == "records_unavailable"


def test_official_receipts_and_changed_page(portal, tmp_path):
    token = connect(portal[1], claim(portal[0], "come3105"))[1]["access_token"]
    first = submit(portal, tmp_path, number=1, token=token, score=8, published=True)
    auth = member(portal)
    view = records(portal, auth)
    assert view["csrf"] == course(portal[0], auth)[2]["result"]["csrf"]
    assert view["latest"][0]["submission_id"] == first and view["latest"][0]["score"] == 8
    latest = submit(portal, tmp_path, number=2, token=token)
    assert records(portal, auth, "kind=assignments&page=1&version="+view["version"], 409) == "records_changed"
    assignment = records(portal, auth)["latest"][0]
    assert assignment["submission_id"] == latest and assignment["score"] is None and assignment["previous_best_score"] == 8
    entries = records(portal, auth, "kind=history&assignment=asn_come3105&page=1")
    assert not entries["assignments"] and not entries["latest"]
    assert [r["submission_id"] for r in entries["history"]] == [latest,first]


def test_revoked_enrollment_discards_in_flight_page(portal, monkeypatch):
    from autograde import student_records
    auth = member(portal)
    original = student_records.read_records

    def read_then_revoke(state, credential, form):
        page = original(state, credential, form)
        with state._write() as db:
            db.execute("UPDATE platform_enrollments SET active=0 WHERE id=?", (credential.enrollment_id,))
        return page

    monkeypatch.setattr(student_records, "read_records", read_then_revoke)
    assert records(portal, auth, status=403) == "login_required"


@pytest.mark.parametrize("html", [False, True])
@pytest.mark.parametrize("scoped", [False, True])
def test_withdrawal_discards_rendered_grades(portal, tmp_path, monkeypatch, html, scoped):
    from autograde import student_records
    from test_student_portal_home import portal_login

    token = connect(portal[1], claim(portal[0], "come3105"))[1]["access_token"]
    receipt = submit(portal, tmp_path, number=1, token=token, score=8, published=True)
    auth = portal_login(portal[0], "results")[0] if html else member(portal)
    check = student_records.confirm_records

    def withdraw(state, credential, page):
        assert page["history"][0]["submission_id"] == receipt
        with state._write() as db:
            db.execute("UPDATE bundle_assignment_releases SET active=0, ready=0 WHERE assignment_id='asn_come3105'")
        check(state, credential, page)

    monkeypatch.setattr(student_records, "confirm_records", withdraw)
    url = "/courses/come3105/results" if html else PATH
    query = "?kind=history&page=1" + ("&assignment=asn_come3105" if scoped else "")
    status, headers, raw = request(portal[0], url + query, cookie=auth)
    assert status == (404 if scoped else 409)
    assert headers["Cache-Control"] == "no-store" and receipt.encode() not in raw
