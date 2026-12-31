"""Exercise the station transfer protocol on a synthetic disk, without booting a guest."""
from base64 import b64encode
from gzip import compress
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("VM evidence uses POSIX file descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
paths = sys.path[:]
sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(Path(__file__).resolve().parent)]
try:
    from practice import station61 as vm
    from test_station61_validate import sample, spec
finally:
    sys.path[:] = paths


PIN = sha256(b"synthetic checker").hexdigest()
SLOT = 128 << 10


def disk(home, *, fault=None):
    """Model station61.sh independently of the host slot reader and console parser."""
    selected = spec("arm64")
    selected["receipts"] = {ed: vm.build.expected(ed, "arm64") for ed in ("standard", "google")}
    inputs = {"checker.pyz": PIN, **{key: value["sha256"] for key, value in selected["servers"].items()},
              "fast_update_trial": sha256((vm.HERE / "station61.sh").read_bytes()).hexdigest()}
    listing = vm.run.sums(inputs)
    lines = ["Linux 6.8.0 aarch64", 'PRETTY_NAME="Ubuntu 24.04.5 LTS"', *(key + ": OK" for key in inputs),
             "v26.15.1", "Python 3.12.3", "linux/arm64", "OFFLINE arm64"]
    raw = bytearray(4 << 20)
    raw[:10] = b"1800000000"
    offset = 1

    def checksum(name, blob):
        lines.append(sha256(blob).hexdigest() + "  " + name)

    def transfer(name, blob):
        nonlocal offset
        checksum(name, blob)
        assert 0 < len(blob) < SLOT and offset < 32
        raw[offset * SLOT:offset * SLOT + len(blob)] = blob
        offset += 1

    for edition, n in (("standard", 20), ("google", 40)):
        def status(action, code, ok=True):
            row = dict(code=code, cpu="arm64", edition=edition if ok else None, ok=ok,
                       external_google_account_tested=False, message=vm.field.HINTS[code],
                       physical_hardware_verified=False, production_approved=False, signed=False, release="R10.49.61")
            if fault == "hardware" and action == "check":
                row["physical_hardware_verified"] = True
            text = json.dumps(row, sort_keys=True, ensure_ascii=False)
            lines.append(text)
            transfer(f"{edition}-{action}.json", (text + "\n").encode())

        lines.append("START " + edition)
        status("verified", "verified")
        status("check", "needs_grader" if n == 20 else "ready", n == 40)
        lines.append("PREFLIGHT " + edition)
        status("passed", "passed")
        trial = json.loads((ROOT / f"docs/testing/assets/ubuntu-dr71/{edition}.json").read_bytes())
        reports = vm.field.outputs(trial, selected, PIN)
        for name in ("receipt.json", "verified.json", "RESULT.html", "summary.json"):
            transfer(edition + "/" + name, reports[name])
        status("recheck", "rechecked")
        status("reuse", "output", False)
        status("altered", "receipt", False)
        lines.append(f"CAPACITY {edition} {n}")
        status("capacity", "capacity_passed")
        status("load-check", "rechecked")
        folder = edition + "-load"
        wave = sample(edition, n)
        if n == 40:
            # Deliberately exceed a slot without changing the queue or any of the scores.
            for part in wave["waves"].values():
                part["timeline"] = [row for row in part["timeline"] for _ in range(3)]
        reports = vm.field.outputs(wave, selected, PIN)
        receipt = reports["receipt.json"]
        if fault == "oversize":
            receipt = b" " * (vm.field.REPORT_LIMIT + 1)
        packed = compress(receipt, mtime=0)
        assert packed.endswith(b"\0")  # Binary transport would lose the last bytes of the gzip trailer.
        transfer(folder + ".json.gz.b64", b64encode(packed) if fault != "base64" else b"???")
        checksum(folder + "/receipt.json", receipt)
        transfer(folder + "/RESULT.html", reports["RESULT.html"] + (b"X" if fault == "page" else b""))
        transfer(folder + "/summary.json", reports["summary.json"])
        checksum(folder + "/verified.json", reports["verified.json"])
        lines.append("CLEAN " + edition)
    assert offset == 31
    lines.extend(("FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "VZ OK", "STOP"))
    (home / "staged.sha256").write_bytes(listing)
    (home / "report.raw").write_bytes(raw)
    (home / "guest.log").write_text("\n".join(lines) + "\n", encoding="utf8")
    return home, selected, PIN, listing


def test_guest_round_trip_restores_large_receipt_and_revalidates_all_reports(tmp_path):
    home = tmp_path.resolve()
    inputs = disk(home)
    vm.verify(*inputs, publish=True)
    assert (home / "google-load/receipt.json").stat().st_size > SLOT
    vm.verify(*inputs, publish=False)
    for name in ("standard", "standard-load", "google", "google-load"):
        report = home / name / "verified.json"
        original = report.read_bytes()
        report.write_bytes(original + b" ")
        with pytest.raises(vm.field.Stop, match="receipt"):
            vm.verify(*inputs, publish=False)
        assert report.read_bytes() == original + b" "
        report.write_bytes(original)


@pytest.mark.parametrize("old,new", [
    ('"code": "verified"', '"code": "passed"'), ("\n0\n", "\n1\n"),
    ("[VM] trial result 0", "[VM] trial result 1"), ("CLEAN google", "CLEAN standard"),
    ("CAPACITY standard 20", "CAPACITY standard 40"), ("VZ OK", "HALT"),
    ("  google-load/verified.json", "  missing"), ("  standard-load/receipt.json", "  other"),
])
def test_rejects_conflicting_console_and_incomplete_shutdown_before_publication(tmp_path, old, new):
    home = tmp_path.resolve()
    inputs = disk(home)
    log = home / "guest.log"
    text = log.read_text(encoding="utf8")
    assert old in text
    log.write_text(text.replace(old, new, 1), encoding="utf8")
    with pytest.raises(ValueError):
        vm.verify(*inputs, publish=True)
    assert not any(p.is_dir() for p in home.iterdir())


@pytest.mark.parametrize("fault", ["hardware", "oversize", "base64", "page"])
def test_guest_rejects_bad_content_even_when_guest_checksums_match(tmp_path, fault):
    inputs = disk(tmp_path.resolve(), fault=fault)
    with pytest.raises(ValueError):
        vm.check(*inputs)


@pytest.mark.parametrize("offset", [10, 13 * SLOT, 31 * SLOT, -1])
def test_guest_rejects_modified_slots_and_nonempty_padding(tmp_path, offset):
    home = tmp_path.resolve()
    inputs = disk(home)
    raw = home / "report.raw"
    data = bytearray(raw.read_bytes())
    data[offset] = ord("!")
    raw.write_bytes(data)
    with pytest.raises(ValueError):
        vm.check(*inputs)
