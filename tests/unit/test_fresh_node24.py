"""Node 24 is an isolated comparison with the existing R10.49.62 CPU and release gates."""
from hashlib import sha256
import inspect
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Ubuntu VM checks require POSIX", allow_module_level=True)

from test_fresh_amd64 import simulated

ROOT = Path(__file__).resolve().parents[2]
_saved = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import fresh_node24 as trial
    import fresh_x86_profile as baseline
    import fresh_amd64 as serial
    import receipt_amd64
finally:
    sys.path[:] = _saved


def test_runtime_is_private_and_receipt_gates_identical():
    trial.check_profile()
    assert baseline.transport is not trial.transport
    assert baseline.transport.run.boot_x86 is baseline.boot
    assert trial.transport.run.boot_x86 is trial.boot
    for old in (baseline.engine, serial.transport.run.x86_host, receipt_amd64.run.x86_host):
        assert old.NODE["amd64"] == "1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd"
    assert trial.profile.engine.NODE["amd64"] == trial.NODE_PIN
    assert baseline.init() == trial.profile.init()
    assert baseline.driver() == trial.profile.driver()
    assert baseline.assemble() == trial.profile.assemble()
    assert trial.transport.PINS == baseline.transport.PINS == {"standard": trial.LIST_PIN}
    original = inspect.getsource(receipt_amd64.collect)
    assert original.count("v26.15.1") == 1
    expected = original.replace("def collect(", "def collect_node24(").replace("v26.15.1", "v24.18.0")
    assert inspect.getsource(trial.collect_node24) == expected


def test_original_tar_has_not_changed():
    medium = os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    if not medium:
        pytest.skip("Use the issued classroom media")
    data = BytesIO()
    with tarfile.open(fileobj=data, mode="w", format=tarfile.USTAR_FORMAT) as target:
        listing = trial.transport.manifest(Path(medium), "standard", target)
    assert listing == baseline.transport.manifest(Path(medium), "standard")
    assert len(trial.host.base._sums(listing, trial.LIST_PIN)) == 97
    assert len(data.getbuffer()) == trial.TAR_SIZE
    assert sha256(data.getbuffer()).hexdigest() == trial.TAR_PIN


def test_fails_before_vm_when_node_or_vm_inputs_changed(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    archive = root / "node-v24.18.0-linux-x64.tar.gz"
    archive.write_bytes(b"wrong")
    monkeypatch.setattr(trial.profile, "boot", lambda *_: pytest.fail("No boot allowed"))
    with pytest.raises(ValueError):
        trial.boot(root, root, archive)
    monkeypatch.setattr(trial, "NODE_SIZE", archive.stat().st_size)
    with pytest.raises(ValueError):
        trial.boot(root, root, archive)
    monkeypatch.setattr(trial, "NODE_PIN", sha256(archive.read_bytes()).hexdigest())
    (root / "input.tar").write_bytes(b"other")
    with pytest.raises(ValueError):
        trial.boot(root, root, archive)
    monkeypatch.setattr(trial, "TAR_SIZE", 5)
    with pytest.raises(ValueError):
        trial.boot(root, root, archive)


@pytest.mark.parametrize("marker", ["v26.15.1", "v24.18.1", "v24.18.0\nv26.15.1", "v24.18.0\nv24.18.0", ""])
def test_runtime_witness_must_be_unique_and_exact(simulated, monkeypatch, marker):
    home, listing, _, boot = simulated
    monkeypatch.setitem(trial.PINS, "standard", sha256(listing).hexdigest())
    with boot():
        log = home / "guest.log"
        text = log.read_text().replace(serial.SERIAL, trial.profile.MARK).replace("v26.15.1", marker)
        log.write_text(text)
        with pytest.raises(ValueError):
            trial.collect(home, listing, "standard")


@pytest.mark.parametrize("retry", [False, True])
def test_full_receipt_and_first_start_policy(simulated, monkeypatch, retry):
    home, listing, _, boot = simulated
    monkeypatch.setitem(trial.PINS, "standard", sha256(listing).hexdigest())
    with boot():
        log = home / "guest.log"
        text = log.read_text().replace(serial.SERIAL, trial.profile.MARK).replace("v26.15.1", "v24.18.0")
        if retry:
            trace = ("Service failure restored StartupFailure\nQA observed stopped\n"
                     "QA retry restored stopped ports-free\nQA started restored")
            text = text.replace("QA started restored", trace)
        log.write_text(text)
        files = trial.collect(home, listing, "standard")
        meta = json.loads(files["verified.json"])
        assert meta["node"] == "24.18.0" and meta["bundled_npm"] == "11.16.0"
        assert meta["node_archive_sha256"] == trial.NODE_PIN
        assert meta["vcpu"] == 2 and meta["cpu_model"] == "Nehalem-v1"
        assert meta["malformed_reports_rejected"] == 44 and meta["production_approved"] is False
        assert meta["completed"] and meta["ok"] is not retry and meta["restored_start_retried"] is retry
        for name, body in files.items():
            (home / name).write_bytes(body)
        if retry:
            with pytest.raises(trial.profile.base.RestoredStartRetried):
                trial.transport.confirm(home, listing, "standard")
        else:
            trial.transport.confirm(home, listing, "standard")
            (home / "verified.json").write_bytes(b"{}")
            with pytest.raises(ValueError):
                trial.transport.confirm(home, listing, "standard")
