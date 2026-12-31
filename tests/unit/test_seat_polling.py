"""The optional Mac acceptance receipt must prove a live session and expose no credentials."""
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = spec_from_file_location("seat_polling", ROOT / "tests/isolated/seat_polling.py")
probe = module_from_spec(spec)
spec.loader.exec_module(probe)
CLIENT = {"client_session_id": "synthetic-client"}
POLL = {**CLIENT, "action": "poll"}
DISABLED = {"error": {"code": "screen_share_disabled"}}
COMMANDS = {"commands": [{"message": "private class notice"}]}


def test_test_proxy_changes_only_the_two_poll_locations():
    local = (ROOT / "config/nginx-autograde-portal.conf.example").read_text()
    changed = probe.Polling.config(local, Path("/private/tmp/seat/server"))
    assert changed.count("proxy_pass http://unix:/private/tmp/seat/server/run/polls.sock:;") == 2
    assert changed.count("location = /v1/classroom/screen-share {") == 1
    assert changed.count("location = /v1/classroom/commands/poll {") == 1
    assert changed.count("access_log off;") == local.count("access_log off;") + 2
    assert changed.count("proxy_pass http://127.0.0.1:18080;") == local.count("proxy_pass http://127.0.0.1:18080;")
    with pytest.raises(AssertionError):
        probe.Polling.config(local + local, Path("/private/tmp/seat/server"))


@pytest.mark.parametrize("mode", ["legacy", "disabled"])
def test_continuation_requires_late_success_and_separates_restored_workspace(monkeypatch, mode):
    now = 100.0
    def advance(ms):
        nonlocal now
        now += ms / 1000

    monkeypatch.setattr(probe, "time", SimpleNamespace(monotonic=lambda: now))
    poll = probe.Polling(mode)
    commands = COMMANDS if mode == "legacy" else dict(COMMANDS, screen_share_enabled=False)
    for scope in ("starter", "restored"):
        poll.scope(1, scope)
        poll.observed(probe.COMMAND, CLIENT, 200, commands)
        if mode == "legacy":
            poll.observed(probe.SHARE, POLL, 404, DISABLED)
        now += 14
        poll.observed(probe.COMMAND, CLIENT, 200, commands)
        now += 4
        # The clock passed the old retry interval, but no live response yet.
        with pytest.raises(AssertionError, match="incomplete"):
            poll.wait(SimpleNamespace(wait_for_timeout=advance), prolonged=True)
        now = round(now)
        poll.observed(probe.COMMAND, CLIENT, 200, commands)
        poll.wait(None, prolonged=True)
    assert poll.records == [dict(session=1, workspace=s, command_ok=3, disabled_404=int(mode == "legacy"),
                                 continued_ms=50_000) for s in ("starter", "restored")]
    text = json.dumps(poll.records)
    assert "private class notice" not in text and "synthetic-client" not in text


@pytest.mark.parametrize("mode,path,sent,status,received", [
    ("legacy", probe.SHARE, POLL, 404, DISABLED),  # duplicate
    ("legacy", probe.SHARE, POLL, 404, {"error": {"code": "not_found"}}),
    ("legacy", probe.SHARE, POLL, 403, DISABLED),
    ("legacy", probe.SHARE, {**POLL, "action": "approve"}, 404, DISABLED),
    ("legacy", probe.COMMAND, CLIENT, 200, dict(COMMANDS, screen_share_enabled=False)),
    ("disabled", probe.COMMAND, CLIENT, 200, COMMANDS),
    ("disabled", probe.COMMAND, CLIENT, 200, dict(COMMANDS, screen_share_enabled=0)),
    ("disabled", probe.COMMAND, CLIENT, 200, dict(COMMANDS, screen_share_enabled=True)),
    ("disabled", probe.SHARE, POLL, 404, DISABLED),
    ("legacy", probe.COMMAND, {"client_session_id": "different-client"}, 200, COMMANDS),
    ("legacy", probe.COMMAND, CLIENT, 500, COMMANDS),
    ("legacy", probe.COMMAND, CLIENT, 401, {"error": {"code": "unauthorized"}}),
])
def test_unexpected_status_identity_or_hint_invalidates_observation(mode, path, sent, status, received):
    poll = probe.Polling(mode)
    poll.scope(1, "starter")
    if mode == "legacy":
        poll.observed(probe.COMMAND, CLIENT, 200, COMMANDS)
        poll.observed(probe.SHARE, POLL, 404, DISABLED)
    poll.observed(path, sent, status, received)
    with pytest.raises(AssertionError):
        poll.wait(None)
