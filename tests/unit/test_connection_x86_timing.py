"""Check expiry precedence without a network, account, credential, or wall-clock wait."""
from hashlib import sha256
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Depends on the Ubuntu trial host", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_connection_x86 as run
    import connection_x86_inputs as stage
finally:
    sys.path[:] = saved


def trial():
    raw = stage.seat.helpers()["connection_update_ide.py"]
    source = stage.delayed_rollback(raw)
    env = {"__name__": "synthetic"}
    # This isolated fixture needs no portal server or real login.
    exec(compile(source.replace(b"import institution_capacity as seats", b"seats = None"), "lesson", "exec"), env)
    return env


@pytest.mark.parametrize("elapsed", [1, 299.999, 300, 355])
@pytest.mark.parametrize("after", [False, True])
@pytest.mark.parametrize("reason", ["expired_token", "access_denied", "invalid_grant", "ok"])
def test_only_expected_reason_at_boundary(elapsed, after, reason):
    env = trial()
    env["monotonic"] = lambda: elapsed
    state = SimpleNamespace(result_path="result", access="mock", refresh="mock", approved="mock",
                            unclaimed={}, deadline=300)
    requests = []
    expected = {"result": (401, "invalid_token"), "/v1/tokens/refresh": (401, "invalid_grant"),
                env["_AUTH"] + "/token": (400, reason), env["_REDEEM"]: (403, "assignment_claim_denied")}

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, route, **kwargs):
            http, code = expected[route]
            requests.append(route)
            assert kwargs["expected"] == (http,)
            return {"error": {"code": code}}

    def check():
        env["_denied"](SimpleNamespace(api=None), dict(Browser=Client), state, rollback=after)

    if reason == ("expired_token" if after and elapsed >= 300 else "access_denied"):
        check()
        assert requests == list(expected)
    else:
        with pytest.raises(AssertionError):
            check()


def test_actual_input_remains_pinned_when_retiring_previous_trials():
    name = "connection_update_ide.py"
    raw = stage.seat.helpers()[name]
    with pytest.raises(ValueError):
        stage.delayed_rollback(raw + b"\n")
    new = stage.delayed_rollback(raw)
    original = {name: sha256(raw).hexdigest()}
    now = {name: sha256(new).hexdigest()}
    assert now != original and b'assert type(device["expires_in"]) is int and device["expires_in"] == 300' in new
    key = run.retry_key("standard", Path("/test"), original, {})
    assert run.retry_key("standard", Path("/test"), now, {}) == key
    assert run.retry_key("standard", Path("/test"), {name: sha256(new + b"\n").hexdigest()}, {}) != key
    assert run.retry_key("standard", Path("/test"), now, {"driver": b"other"}) != key
