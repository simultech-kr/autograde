"""Saved Ubuntu component results never authorize a real installation."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu fixture uses POSIX descriptor operations", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
previous = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated"))
    import check_portal_components206 as probe
    import portal_components_guest206 as guest
finally:
    sys.path[:] = previous


@pytest.fixture
def replay(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    trial = json.loads((ROOT / "docs/testing/assets/grade206/components.json").read_bytes())
    driver = b"synthetic probe"
    trial["driver_sha256"] = sha256(driver).hexdigest()
    monkeypatch.setattr(probe, "observer", lambda media: driver)

    def forbidden(*args, **kwargs):
        pytest.fail("Verification cannot start a guest or rebuild a kit")

    monkeypatch.setattr(probe.packages, "Engine", forbidden)
    monkeypatch.setattr(probe.packages, "_stream", forbidden)
    order = probe.packages.order
    profiles = order.profiles()
    dest = root / order.intake.PORTAL
    dest.mkdir(parents=True)
    for edition in ("standard", "google"):
        body = edition.encode()
        (dest / order.intake.server(edition)).write_bytes(body)
        fingerprint = sha256(body).hexdigest()
        profiles[edition + "-" + probe.packages.TARGET]["installer_sha256"] = fingerprint
        trial["editions"][edition]["installer_sha256"] = fingerprint
    monkeypatch.setattr(order, "profiles", lambda: profiles)
    return root, root / "trial.json", trial


def test_saved_result_does_not_authorize_production(replay):
    root, file, row = replay
    file.write_text(json.dumps(row))
    assert probe.verify(root, file) == dict(records_verified=True, release="3405e7cc80d5",
        target="ubuntu-amd64", editions=["google", "standard"], live_test=False, production_approved=False)


@pytest.mark.parametrize(("key", "value"), [
    ("production_approved", True), ("physical_server", True), ("grading_tested", True),
    ("host_mounts", True), ("build_network", True), ("temporary_image_removed", False),
    ("full_service_started", True), ("real_google_checked", True), ("passed", 1),
    ("target", "ubuntu-arm64"), ("driver_sha256", "0" * 64), ("release", "old"),
    ("editions.google.https.api", False), ("editions.standard.http.student_portal", 1),
    ("editions.standard.portal_check.after.instructor", "tls"),
    ("editions.google.installer_sha256", "0" * 64), ("editions.standard.offline_sha256", "1" * 64),
    ("editions.standard.synthetic_google_config", True), ("editions.google.untrusted_tls_rejected", False),
    ("editions.standard.stopped.https.instructor", "ok"), ("editions.google.degraded.next", True),
    ("editions.standard.degraded.api", False), ("editions.google.recovered", False),
    ("editions.standard.requested_web_exits", [0, 0]), ("editions.google.requested_web_exits", [-11, -11]),
    ("editions.google.servers_stopped", False), ("editions.google", None), ("editions", {}),
])
def test_reject_incomplete_or_exaggerated_trial(replay, key, value):
    root, file, row = replay
    *path, field = key.split(".")
    obj = row
    for part in path:
        obj = obj[part]
    obj[field] = value
    file.write_text(json.dumps(row))
    with pytest.raises(ValueError):
        probe.verify(root, file)


def test_wrong_installer_and_duplicate_json_keys_fail(replay):
    root, file, row = replay
    raw = json.dumps(row)
    file.write_text('{"passed":false,' + raw[1:])
    with pytest.raises(ValueError):
        probe.verify(root, file)
    file.write_text(raw)
    intake = probe.packages.order.intake
    (root / intake.PORTAL / intake.server("google")).write_bytes(b"standard")
    with pytest.raises(ValueError):
        probe.verify(root, file)


@pytest.mark.parametrize(("name", "previous_code", "result", "ok"), [
    ("node", None, 143, True), ("node", 143, 143, False),
    ("node", None, -11, False), ("node", None, 137, False),
    ("nginx", None, 143, False), ("python", None, 0, True),
])
def test_only_requested_exits_count_as_stopped(monkeypatch, tmp_path, name, previous_code, result, ok):
    from unittest.mock import Mock
    process = Mock(returncode=result)
    process.poll.return_value = previous_code
    monkeypatch.setattr(guest.subprocess, "Popen", lambda *args, **kwargs: process)
    if ok:
        with guest.child([name], tmp_path):
            pass
    else:
        with pytest.raises(AssertionError):
            with guest.child([name], tmp_path):
                pass
    assert process.terminate.call_count == int(previous_code is None)
    process.wait.assert_called_once()
