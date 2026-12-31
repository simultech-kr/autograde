"""Recheck the receipt-bound web diagnostic, including a real cross-run substitution.

The first diagnostic and its raw-slot validator remain independently reproducible.
"""
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from practice import diagnose82 as first

PIN = "ce8672632c0ccd56885fa2db4686afaa9098cb43f1adb8f099cd87e9893c1f99"
GUEST = "68cb4e85258661e287c6b413e7ee4c5c58fcab361b4cf9e75566c7bf7a1cb8ad"
OLDER = "421b9ca18818a5d88b3a4cf7b9dd92201a558beb9f6d9bbe1956e23f2cef94ea"
EXTRA = ("historical.json", "substituted.json")


def historical(spec):
    folder = HERE.parents[3] / "docs/testing/assets/station80-arm/standard"
    first._require(first.vm.field.recheck(folder, spec, first.vm.TOOL_PIN) == "standard", first.INVALID)
    for name in first.FILES:
        raw = first._read(folder / name, first.vm.run.SLOT - 1)
        first._require(name != "receipt.json" or first.digest(raw) == OLDER, first.INVALID)
        yield "historical/rehearsal/" + name, raw


def validate(blobs, spec, pin):
    first._require(set(blobs) == {*first.SLOTS, *EXTRA}, first.INVALID)
    diagnosis, outputs = first.validate({k: blobs[k] for k in first.SLOTS}, spec, pin)
    receipt = first.digest(outputs["receipt.json"])
    row = json.loads(blobs["diagnosis.json"], object_pairs_hook=first._unique)
    first._require(row.get("receipt_sha256") == receipt != OLDER, first.INVALID)
    first._require(blobs["historical.json"] == blobs["verify.json"], first.INVALID)
    rejected = json.loads(blobs["substituted.json"], object_pairs_hook=first._unique)
    expected = dict(diagnosis, code="receipt", stage="recheck", ok=False, verified=False,
                    restored=False, scores=[], previous_best=None)
    first.exact(rejected, expected, "cross_run")
    return dict(diagnosis, receipt_sha256=receipt), outputs


def suite():
    # Retain the old pins, CLI and its full set of checks. This copy only adds a
    # second independent guest check and two expected reports on the same disk.
    spec = spec_from_file_location("_diagnose82_receipt", HERE / "diagnose82.py")
    checker = module_from_spec(spec)
    spec.loader.exec_module(checker)
    original_inputs = checker.inputs
    original_verify = checker.verify

    def inputs(media, profile, station, tool):
        yield from original_inputs(media, profile, station, tool)
        yield from historical(profile)
        name = "diagnose82_v2_guest.py"
        yield name, first.vm.arm.checked(HERE / name, GUEST, 16 << 10)

    def verify(*args, **kwargs):
        result = original_verify(*args, **kwargs)
        return dict(result, historical_receipt_sha256=OLDER, historical_rechecked=True, substitution_rejected=True)

    checker.PIN = PIN
    checker.DRIVER = first.DRIVER.replace(b"diagnose82_guest.py", b"diagnose82_v2_guest.py")
    checker.SLOTS = first.SLOTS + EXTRA
    checker.inputs, checker.validate, checker.verify = inputs, validate, verify
    return checker


if __name__ == "__main__":
    os.umask(0o077)
    suite().main()
