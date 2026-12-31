"""Exercise the AMD64 single-thread adapter without starting a VM or accepting emulated results as hardware."""
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX trial", allow_module_level=True)

from test_readiness_ubuntu import VM, _example

saved = sys.path[:]
try:
    sys.path.insert(0, str(VM))
    import check_readiness_serial as serial
finally:
    sys.path[:] = saved


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_only_tcg_scheduling_changes(edition):
    original = serial.baseline.amd64()
    current = serial.amd64()
    old = original.spec(edition)
    new = current.spec(edition)
    expected = old["assemble"].replace(b"thread=multi", b"thread=single")
    assert b"thread=single" in expected and b"-smp 2" in expected and b"-nic none" in expected
    assert new == dict(old, assemble=expected)
    assert serial.baseline.amd64().spec(edition) == old
    with pytest.raises(ValueError):
        serial.serial(dict(old, assemble=old["assemble"] + b"x"))
    work = Path("/synthetic")
    pins = {"old.zip": "b" * 64}
    key = current.retry_key(edition, work, pins, new)
    assert key == original.retry_key(edition, work, pins, old)
    assert key != current.retry_key(edition, work, {"old.zip": "a" * 64}, new)
    for name in new:
        with pytest.raises(ValueError):
            current.retry_key(edition, work, pins, {**new, name: b"x"})
    result = _example("amd64", edition)
    receipt = current.receipt(edition, pins, new, result, "f" * 64, 227 << 20)
    assert receipt["inputs"]["assemble"] == sha256(expected).hexdigest() == serial.SINGLE
    assert receipt["tcg_thread"] == "single" and receipt["vcpus"] == 2
    assert receipt["physical_server"] is receipt["production_approved"] is False
    with pytest.raises(ValueError):
        current.receipt(edition, pins, old, result, "f" * 64, 227 << 20)
    with pytest.raises(ValueError):
        current.receipt(edition, pins, new, dict(result, passed=False), "f" * 64, 227 << 20)


@pytest.mark.parametrize("work,node,verify", [
    (None, None, False), (None, "node", False), ("work", None, False), ("work", "node", True),
    (None, "node", True), ("work", None, True),
])
def test_verification_never_switches_to_live_execution(work, node, verify, monkeypatch):
    monkeypatch.setattr(serial, "amd64", lambda: pytest.fail("unexpected execution"))
    with pytest.raises(ValueError):
        serial.check("fake", "fake", work, node, verify=verify)
