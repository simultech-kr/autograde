"""Keep the offline comparison tied to the full .54 classroom result contract."""
from hashlib import sha256
import json
from pathlib import Path

import pytest

from scripts import check_portal_classroom as station, station_one_guide as guide

REFERENCE = Path(__file__).resolve().parents[2] / "docs/testing/assets/x86-room54"


@pytest.mark.parametrize("edition,cpu", guide.PROFILES)
def test_result_fingerprints_cover_every_static_assertion(edition, cpu):
    x86 = cpu == "amd64"
    fixture = "ubuntu-amd64-emulated.json" if x86 else "ubuntu-arm64-field.json"
    record = json.loads((REFERENCE / fixture).read_bytes())["trials"][edition]["trial"]
    station.fit.linux_install(record, edition, "ubuntu-" + cpu, tcg=x86)
    # The .54 station schema excludes the field harness's simulation marker.
    if x86:
        assert record.pop("tcg") is True
    station.fit.linux_install(record, edition, "ubuntu-" + cpu)
    assert record["elapsed_seconds"] > 0
    canonical = dict(record, elapsed_seconds=0)
    raw = json.dumps(canonical, indent=2, sort_keys=True).encode() + b"\n"
    assert sha256(raw).hexdigest() == guide.RESULT_PINS[edition, cpu]
    assert len(set(guide.RESULT_PINS.values())) == 4
    for key in ("restored", "previous_best", "production_approved", "routes", "previous_ide_session_revoked"):
        missing = {k: v for k, v in record.items() if k != key}
        with pytest.raises(ValueError):
            station.fit.linux_install(missing, edition, "ubuntu-" + cpu)
