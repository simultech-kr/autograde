"""A disposable route check cannot be confused with an upload or consume quota."""
from hashlib import sha256
import http.client
import json

from autograde.submission_guard import GUARD_PATH, probe_headers
from test_codeoss_submission_precondition import (  # noqa: F401 -- synthetic API fixtures
    FIRST, FIRST_KEY, _lookup, _records, accept, accepted, answers, portal, post, site,
)


def _check(api, headers, *, path=GUARD_PATH, data=b""):
    conn = http.client.HTTPConnection(*api.server_address[:2], timeout=5)
    try:
        conn.putrequest("POST", path)
        conn.putheader("Content-Length", str(len(data)))
        for key, value in headers:
            conn.putheader(key, value)
        conn.endheaders(data)
        response = conn.getresponse()
        assert response.getheader("Set-Cookie") is None and "no-store" in response.getheader("Cache-Control", "")
        raw = response.read()
        for name, value in headers:
            if name in ("Idempotency-Key", "Autograde-Expected-Latest", "Cookie") and len(value) > 5:
                assert value.encode() not in raw
        return response.status, json.loads(raw)
    finally:
        conn.close()


def test_probe_has_no_authority_and_cannot_create_a_submission(site, answers):
    api = site[1]
    before = _records(site)
    files = set(site[4].root.rglob("*"))
    for initial in (True, False):
        headers, challenge = probe_headers(initial=initial)
        items = list(headers.items())
        assert _check(api, items) == (200, {"submission_guard": "ag1", "challenge": challenge})
        assert _check(api, items, path=f"/v1/assignments/{FIRST}/submissions")[0] == 401
        assert _check(api, items, data=answers[0])[0] == 400
        for key, value in [*items, ("Cookie", "unrelated=not-for-probe"), ("Authorization", "Bearer invalid")]:
            assert _check(api, items + [(key, value)])[0] in (400, 401)
        for missing, _ in items:
            assert _check(api, [(k, v) for k, v in items if k != missing])[0] == 400
        assert _check(api, {**headers, "Idempotency-Key": FIRST_KEY}.items())[0] == 400
    assert _records(site) == before and set(site[4].root.rglob("*")) == files


def test_envelope_is_validated_before_replay_and_lookup_still_uses_plain_key(site, answers):
    api = site[1]
    token = accept(site)["access_token"]
    wire = "ag1~" + FIRST_KEY + "~" + sha256(b"none").hexdigest()
    sid = accepted(post(api, token, answers[0], wire, "none"))
    before = _records(site)
    for key, values, error in (
        (wire, (), "invalid_expected_latest"),
        (wire, ("none", "none"), "invalid_expected_latest"),
        (wire, (sid,), "invalid_expected_latest"),
        (wire[:-1], ("none",), "invalid_idempotency_key"),
        (wire.replace("ag1~", "ag2~"), ("none",), "invalid_idempotency_key"),
        (wire.replace(FIRST_KEY, "small"), ("none",), "invalid_idempotency_key"),
    ):
        status, reply = post(api, token, answers[0], key, *values)
        assert status == 400 and reply["error"]["code"] == error
        assert FIRST_KEY not in str(reply) and sid not in str(reply)
    assert _lookup(site, token, FIRST_KEY, latest=sid)["submission_id"] == sid
    assert accepted(post(api, token, answers[0], wire, "none"), replay=True) == sid
    assert _records(site) == before
