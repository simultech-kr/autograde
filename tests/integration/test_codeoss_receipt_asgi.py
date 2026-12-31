"""Submission confirmation over the deployed Uvicorn adapter on real loopback sockets."""
import threading

import pytest

pytest.importorskip("uvicorn", minversion="0.54.0")
from autograde.asgi_server import create_asgi_server
from test_accepted_assignment_catalog import accept
from test_codeoss_api_failure_scenarios import COURSE, bundle
from test_codeoss_receipt_lookup import FIRST_KEY, SECOND_KEY, _call, _lookup, _records, _upload
from test_course_portal import API, portal


def test_asgi_lookup_is_exact_and_does_not_resubmit(portal, tmp_path):
    # Share only the synthetic facade. Device exchange, submission and every
    # lookup below travel through the real ASGI listener, not the pilot socket.
    notices = []
    portal[2][COURSE].notify_bundle_submission = notices.append
    with create_asgi_server(("127.0.0.1", 0), portal[1].facade, public_base_url=API) as api:
        thread = threading.Thread(target=api.serve_forever, daemon=True)
        thread.start()
        try:
            assert api.wait_started()
            site = (portal[0], api, *portal[2:])
            token = accept(site)["access_token"]
            body = bundle(site, tmp_path)
            first = _upload(site, token, body, FIRST_KEY)
            second = _upload(site, token, body, SECOND_KEY)
            assert first != second
            before = _records(site)
            assert _lookup(site, token, FIRST_KEY, latest=second)["submission_id"] == first
            assert _lookup(site, token, SECOND_KEY, latest=second)["submission_id"] == second
            assert _lookup(site, token, "asgi-unknown") is None
            for keys in ([], [FIRST_KEY, SECOND_KEY]):
                assert _call(site, token, keys, expected=(400,)) == "invalid_idempotency_key"
            assert _records(site) == before and notices == [first, second]
        finally:
            api.request_shutdown()
            thread.join(5)
            assert not thread.is_alive()
    assert api.socket.fileno() == -1
