"""Check a synthetic student's IDE disconnection on both sides of a rollback."""
from dataclasses import dataclass
import re
import secrets

import institution_capacity as seats


_AUTH = "/v1/device-authorizations"
_REDEEM = "/v1/assignment-claims/redeem"


@dataclass(frozen=True, repr=False)
class _Disconnected:
    """Keep only in memory between the two servers. Never write this to a trial report."""
    api: object
    result_path: str
    access: str
    refresh: str
    approved: str
    unclaimed: dict


def _local(app):
    if not __debug__ or app.web.public_base_url == app.api.public_base_url or not all(
            re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", s.public_base_url)
            for s in (app.web, app.api)):
        raise ValueError("Use the isolated HTTPS classroom and IDE listeners")


def _denied(app, demo, state):
    client = demo["Browser"](app.api, authorization="Bearer " + state.access)
    assert client.request(state.result_path, expected=(401,))["error"]["code"] == "invalid_token"
    api = demo["Browser"](app.api)
    for route, fields, status, reason in (
        ("/v1/tokens/refresh", {"refresh_token": state.refresh}, 401, "invalid_grant"),
        (_AUTH + "/token", {"device_code": state.approved}, 400, "access_denied"),
        (_REDEEM, state.unclaimed, 403, "assignment_claim_denied"),
    ):
        assert api.request(route, payload=fields, expected=(status,))["error"]["code"] == reason


def revoke(app, demo, course, assignment, student, password, latest_sid):
    _local(app)
    if student != "990001" or not re.fullmatch("[a-z0-9_-]{1,96}", course) or not all(
            re.fullmatch("[a-zA-Z0-9_-]{1,256}", item) for item in (assignment, latest_sid)):
        raise ValueError("Use only the first student in the synthetic update trial")
    portal, csrf = seats._login(demo, app.web, student, password)
    base = "/student/api/course/" + course
    page = portal.request(base)["result"]
    assert page["student_key"] == student and page["course"]["course_key"] == course
    api = demo["Browser"](app.api)

    def prepare(*, approve):
        issued = portal.request(base + "/claims", form=dict(
            csrf=page["csrf"], assignment_id=assignment, request_id=secrets.token_hex(16)))["result"]
        claim = issued["claim"]
        assert issued["student_key"] == student and claim["assignment_id"] == assignment
        assert claim["api_url"] == app.api.public_base_url
        device = api.request(_AUTH, payload=dict(device_name="Synthetic IDE", claim_code=claim["code"]),
                             expected=(201,))
        payload = dict(device_code=device["device_code"], claim_code=claim["code"])
        if approve:
            accepted = api.request(_REDEEM, payload=payload)
            assert (accepted["course_key"], accepted["assignment_id"]) == (course, assignment)
        return payload

    active = prepare(approve=True)
    tokens = api.request(_AUTH + "/token", payload={"device_code": active["device_code"]})
    state = _Disconnected(app.api, f"/v1/submissions/{latest_sid}/result",
                          tokens["access_token"], tokens["refresh_token"],
                          prepare(approve=True)["device_code"], prepare(approve=False))
    ide = demo["Browser"](app.api, authorization="Bearer " + state.access)
    result = ide.request(state.result_path)["result"]
    assert result["submission_id"] == latest_sid and result["score"] == 60
    assert result["previous_best"]["score"] == 100
    endpoint = base + "/ide-connection"
    reviewed = portal.request(endpoint, form=dict(action="review", csrf=page["csrf"]))["result"]
    counts = ("session_count", "approval_count", "claim_count")
    assert (reviewed["course_key"], reviewed["student_key"]) == (course, student)
    assert tuple(reviewed[k] for k in counts) == (1, 1, 1) and reviewed["review"]
    closed = portal.request(endpoint, form=dict(action="disconnect", confirm="disconnect",
                            csrf=page["csrf"], review=reviewed["review"]))["result"]
    assert closed["disconnected"] and closed["review"] is None and all(closed[k] == 0 for k in counts)
    _denied(app, demo, state)
    assert portal.request(base)["result"]["student_key"] == student
    portal.request("/student/api/logout", form=dict(csrf=csrf))
    return state


def verify_rollback(app, demo, state):
    _local(app)
    assert isinstance(state, _Disconnected) and state.api is app.api
    _denied(app, demo, state)
