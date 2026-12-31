"""Ubuntu guest checkpoints must agree with the installed server's local observer."""
import base64
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

import pytest


ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests/isolated"), str(ROOT)]
try:
    import installed_linux_seat as linux
    import seat_polling as probe
    from scripts.ide import collect_windows_seat as delivery, prepare_windows_seat as prepare
finally:
    del sys.path[:2]


@pytest.mark.parametrize("mode", ["disabled", "legacy"])
@pytest.mark.parametrize("supported", [True, False])
def test_guest_waits_for_live_command_and_counts_restore_separately(monkeypatch, mode, supported):
    now = 100.0
    monkeypatch.setattr(probe, "time", SimpleNamespace(monotonic=lambda: now))
    polling = probe.Polling(mode, share_supported=supported)
    expect_404 = mode == "legacy" and supported
    outcomes = {"health 200": 1}
    commands = {"commands": [{"message": "synthetic notice"}]}
    if mode == "disabled":
        commands["screen_share_enabled"] = False

    def observe(path, status, body):
        sent = {"client_session_id": f"synthetic-client-{seat}"}
        if path == probe.SHARE:
            sent["action"] = "poll"
        polling.observed(path, sent, status, body)
        request = dict(path=path, method="POST", body=base64.b64encode(json.dumps(sent).encode()))
        reply = dict(status=status, body=base64.b64encode(json.dumps(body).encode()))
        label = linux._outcome(request, reply)
        outcomes[label] = outcomes.get(label, 0) + 1

    for seat, transition in [(0, "exit"), (1, "exit"), (2, "restore"), (2, "exit")]:
        if (seat, transition) != (2, "exit"):
            polling.scope(seat + 1, "starter")
        assert not linux._polling_ready(polling, seat, transition)
        observe(probe.COMMAND, 200, commands)
        if expect_404:
            assert not linux._polling_ready(polling, seat, transition)
            observe(probe.SHARE, 404, {"error": {"code": "screen_share_disabled"}})
        if seat == 0:
            now += 16
            observe(probe.COMMAND, 200, commands)
            now += 2
            assert not linux._polling_ready(polling, seat, transition)
            observe(probe.COMMAND, 200, commands)
        assert linux._polling_ready(polling, seat, transition)

    report = linux._polling_summary(polling, outcomes)
    assert report == {"mode": mode, "scopes": [
        dict(session=n, workspace=w, command_ok=3 if n == 1 else 1, disabled_404=int(expect_404),
             continued_ms=18_000 if n == 1 else 0)
        for n, w in [(1, "starter"), (2, "starter"), (3, "starter"), (3, "restored")]
    ]}
    assert "synthetic" not in json.dumps(report)
    for changed in ({"classroom-poll 200": 5}, {"screen-share disabled 404": 1}, {"screen-share 200": 1}):
        with pytest.raises(AssertionError):
            linux._polling_summary(polling, outcomes | changed)
    if not supported:
        observe(probe.SHARE, 404, {"error": {"code": "screen_share_disabled"}})
        with pytest.raises(AssertionError, match="unexpected share"):
            polling.ready()


def test_guest_cannot_skip_or_repeat_the_workspace_transition():
    polling = probe.Polling("disabled")
    polling.scope(3, "starter")
    polling.observed(probe.COMMAND, {"client_session_id": "synthetic-client"}, 200,
                     {"commands": [], "screen_share_enabled": False})
    with pytest.raises(AssertionError):
        linux._polling_ready(polling, 2, "exit")
    assert linux._polling_ready(polling, 2, "restore")
    with pytest.raises(AssertionError):
        linux._polling_ready(polling, 2, "restore")
    assert not linux._polling_ready(polling, 2, "exit")
    assert linux._polling_ready(None, 2, "exit")  # 0.5.40 has no polling assertions.


@pytest.mark.parametrize("problem", [
    None, "wrong-pin", "wrong-version", "renamed", "wrong-launcher",
    "wrong-manifest", "extra-file", "compressed", "link", "changed-after-check",
])
def test_wsl_zip_only_streams_verified_editor_from_one_complete_pair(tmp_path, monkeypatch, problem):
    seat = delivery.seat
    files = {name: name.encode() for name in delivery.PINS}
    pins = {name: sha256(data).hexdigest() for name, data in files.items()}
    monkeypatch.setattr(delivery, "PINS", pins)
    files["SHA256SUMS"] = delivery.sums(pins)
    archive = tmp_path / prepare.BUNDLE
    if problem == "renamed":
        archive = tmp_path / "other.zip"
    if problem == "wrong-launcher":
        files[seat.WINDOWS] = b"another institution"
    if problem == "wrong-manifest":
        files["SHA256SUMS"] += b"\n"
    if problem == "extra-file":
        files["unexpected"] = b"private"
    with ZipFile(archive, "x") as stream:
        for name, data in files.items():
            entry = ZipInfo(delivery.NAME + "/" + name)
            entry.external_attr = (0o120777 if problem == "link" else 0o100644) << 16
            entry.compress_type = ZIP_DEFLATED if problem == "compressed" else ZIP_STORED
            stream.writestr(entry, data)
    pin = sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(prepare, "EXPECTED", "a" * 64 if problem == "wrong-pin" else pin)
    args = SimpleNamespace(wsl_zip=archive, linux_sha256=pin)
    if problem not in (None, "changed-after-check"):
        with pytest.raises(ValueError):
            linux._inspect(args, "0.5.40" if problem == "wrong-version" else seat.VERSION)
        return
    kit, manifest, size = linux._inspect(args, seat.VERSION)
    assert manifest == sha256(files["SHA256SUMS"]).hexdigest()
    assert kit == dict(archiveSha256=pins[seat.LINUX], extensionVersion=seat.VERSION)
    pipe = BytesIO()
    member = delivery.NAME + "/" + seat.LINUX
    if problem == "changed-after-check":
        with ZipFile(archive, "w") as changed:
            changed.writestr(member, b"short")
        with pytest.raises(ValueError):
            linux.trial["stream_archive"](archive, size, kit["archiveSha256"], pipe, member=member)
        assert not pipe.getvalue()
        return
    linux.trial["stream_archive"](archive, size, kit["archiveSha256"], pipe, member=member)
    assert pipe.getvalue() == files[seat.LINUX]
