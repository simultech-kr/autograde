"""Prove that a valid historical Station report cannot replace this run's receipt."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diagnose82_guest as first


def compare(reports):
    old = first.HOME / "historical"
    original = old / "rehearsal/receipt.json"
    previous = sha256(original.read_bytes()).hexdigest()
    pin = sha256(reports["receipt.json"]).hexdigest()
    assert pin != previous
    assert json.loads(reports["diagnosis.json"], object_pairs_hook=first.unique)["receipt_sha256"] == pin
    for name in ("diagnosis.json", "INDEX.html"):
        with (old / name).open("xb") as out:
            out.write((first.OUTPUT / name).read_bytes())
    # Neither the original results nor the copy of the earlier report is edited.
    cases = (
        ("historical", "rechecked", 0, first.STATION, "--verify-result", old / "rehearsal"),
        ("substituted", "receipt", 1, first.TOOL, "--station", first.STATION, "--server", first.ZIP, "--recheck", old),
    )
    for name, code, status, *command in cases:
        attempt = subprocess.run([sys.executable, "-ISB", *command, "--json"], stdin=subprocess.DEVNULL,
                                 capture_output=True, timeout=180)
        assert not attempt.stderr and 0 < len(attempt.stdout) < first.SLOT
        row = json.loads(attempt.stdout, object_pairs_hook=first.unique)
        assert attempt.returncode == status and row.get("ok") is (status == 0) and row.get("code") == code
        if status:
            assert row["stage"] == "recheck" and row["verified"] is False and row["scores"] == []
        reports[name + ".json"] = attempt.stdout
    assert (first.OUTPUT / "rehearsal/receipt.json").read_bytes() == reports["receipt.json"]
    assert (old / "diagnosis.json").read_bytes() == reports["diagnosis.json"]
    assert not any(Path("/tmp").glob("ag-*"))
    first.execute("sha256sum", "-c", "SHA256SUMS")


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12)):
        raise SystemExit(1)
    os.umask(0o077)
    send = first.send

    def checked_send(reports):
        try:
            compare(reports)
        except Exception:
            print("FAIL substitution receipt", flush=True)
            raise SystemExit(1) from None
        send(reports)

    with patch.object(first, "send", checked_send):
        first.trial()
