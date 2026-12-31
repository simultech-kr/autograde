"""The supplemental diagnostic must neither relax nor replace the original Ubuntu evidence."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu evidence requires private POSIX paths", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import readiness62_arm64 as check
finally:
    sys.path[:] = saved


def observation(edition):
    row = check.expected(edition)
    row["elapsed_seconds"] = 448.6
    for item in row["readiness"]["observations"]:
        item["elapsed_ms"] = 22005 if item["code"] == "stable" else 159
    return row


def test_original_pin_and_both_time_gates_are_independent():
    original = check.fresh
    listing = (ROOT / "docs/testing/assets/fresh79-arm/staged.sha256").read_bytes()
    assert sha256(listing).hexdigest() == original.INPUT_PIN
    guest = "tests/isolated/readiness62_arm64_guest.py"
    data = (check.HERE / Path(guest).name).read_bytes()
    assert sha256(data).hexdigest() == check.GUEST
    compile(data, guest, "exec")
    old = original._driver()
    shell = old.replace(b"exercise=tests/isolated/fresh_arm64_guest.py", b"exercise=" + guest.encode())
    assert shell != old
    extra = listing.replace(sha256(old).hexdigest().encode(), sha256(shell).hexdigest().encode())
    extra += f"{check.GUEST}  {guest}\n{check.TOOL}  media/Autograde-Ready-R10.49.62.pyz\n".encode()
    assert sha256(extra).hexdigest() == check.LISTING
    runner = check.transport(None)
    assert runner.INPUT_PIN == check.LISTING != original.INPUT_PIN
    assert original.MODE == "fresh-final" and "readiness" not in original.expected("standard")
    assert set(original.ALTERATIONS).isdisjoint(check.CHANGES)


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_two_starts_and_negative_cases(edition):
    runner = check.transport(None)
    sample = observation(edition)
    actual = sample["readiness"]["observations"]
    assert [item["code"] for item in actual] == ["stopped", "https", "stable"] * 2
    assert [item["completed"] for item in actual] == [0, 0, 3] * 2
    assert [item["passed_routes"] for item in actual] == [0, 8, 16] * 2
    assert sample["detached"]["original_unreadable_during_recovery"]
    unchanged = deepcopy(sample)
    assert runner.refusals(edition, sample) == len(check.fresh.ALTERATIONS) + len(check.CHANGES)
    assert sample == unchanged
    for i in (2, 5):
        sample = deepcopy(unchanged)
        sample["readiness"]["observations"][i]["elapsed_ms"] = 19999
        with pytest.raises(ValueError):
            runner.refusals(edition, sample)
    sample = deepcopy(unchanged)
    sample["readiness"]["pid"] = 123
    with pytest.raises(ValueError):
        runner.refusals(edition, sample)


def test_raw_slots_require_both_receipts_and_recheck_never_republishes(tmp_path):
    runner = check.transport(None)
    home = tmp_path.resolve() / check.MODE
    home.mkdir(mode=0o700)
    listing = b"a" * 64 + b"  test.pyz\n"
    runner.INPUT_PIN = sha256(listing).hexdigest()
    (home / "staged.sha256").write_bytes(listing)
    lines = ['PRETTY_NAME="Ubuntu 24.04.5 LTS"', 'test.pyz: OK', 'v26.15.1', 'Python 3.12.3', 'Linux 6.8 aarch64']
    slots = bytearray(check.fresh.arm.run.DISK_SIZE)
    slots[:10] = b"1234567890"
    for offset, edition in enumerate(("standard", "google"), 1):
        raw = json.dumps(observation(edition), sort_keys=True).encode()
        start = offset << 20
        slots[start:start + len(raw)] = raw
        lines += ["START " + edition, sha256(raw).hexdigest() + "  " + edition + ".json", "CLEAN " + edition]
    lines += ["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "VZ OK", "STOP"]
    (home / "guest.log").write_text("\n".join(lines) + "\n")
    (home / "report.raw").write_bytes(slots)
    runner.verify(home, listing, create=True)
    assert runner.confirmed(home, listing)["mode"] == check.MODE
    (home / "standard.json").write_bytes(b"changed")
    with pytest.raises(ValueError):
        runner.confirmed(home, listing)
    assert (home / "standard.json").read_bytes() == b"changed"
