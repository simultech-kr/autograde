"""Version-isolated test inputs for the .39 comparison page. No trial data is published."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest

from scripts import field_briefing as viewer, ubuntu_arm_field


fresh = runpy.run_path(str(Path(__file__).with_name("test_publication_field_briefing.py")))["fresh"]


def sample(edition="standard", workers=4, *, target=39, arch="arm64", minute=0, longest=30):
    row = fresh(arch, edition, workers)
    row["kit_sha256"] = viewer.servers(target)[edition]
    row["started_utc"] = (datetime(2026, 1, 2, tzinfo=timezone.utc) + timedelta(minutes=minute)).isoformat()
    row["runs"][0]["web_capacity"]["final_visible_seconds"] = {"p95": 5, "max": longest}
    return row


def view(rows, prior):
    return viewer.render(rows, target=39, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES, baseline=prior)


@pytest.mark.parametrize("pins,digest", [
    (None, "9e3e7853e1051ed8070762623f213ba76096e57911640924a39b4a333ce32981"),
    (ubuntu_arm_field.BUNDLES, "b736bda33eadc98a4888d6d121bb3a63c0c324fc9ad630822cdf4f419e9b2fb6"),
])
def test_local_intake_stays_independent_and_38_remains_reproducible(pins, digest):
    assert sha256(viewer.render(target=38, ubuntu_arm_bundles=pins)).hexdigest() == digest
    html = viewer.render(target=39, ubuntu_arm_bundles=pins)
    assert b'R10.49.39' in html and b'R10.49.38' not in html
    assert b'id="examples">[]' in html and b'id="trialChoice"' not in html
    assert all(pin.encode() in html for pin in viewer.servers(39).values())
    assert all(pin.encode() not in html for pin in viewer.servers(38).values())


def test_comparison_uses_only_matched_reference_maxima_and_never_credits_old_receipts():
    first, second = sample(longest=32), sample(minute=1, longest=21)
    google = sample("google", longest=24)
    old = [sample(target=38, minute=1, longest=22), sample(target=38, longest=33),
           sample("google", target=38, longest=29), sample(workers=8, target=38)]
    html = view([second, first, google], old)
    config = json.loads(html.split(b'id="config">')[1].split(b'</script>')[0])
    rows = json.loads(html.split(b'id="examples">')[1].split(b'</script>')[0])
    assert rows == [first, google, second]
    assert config["baseline"] == {"standard-4": [[2, 33], [2, 22]], "google-4": [[2, 29]]}
    assert config["servers"] == viewer.servers(39)
    assert all(pin.encode() not in html for pin in viewer.servers(38).values())
    assert b"@@" not in html and b'id="trialChoice"' in html


@pytest.mark.parametrize("problem", [
    "earlier", "missing", "duplicate", "changed_tool", "prior_as_current", "stale_edition",
    "new_as_old", "duplicate_reference", "python", "ubuntu", "cpu", "worker", "unknown_field",
])
def test_no_cross_version_or_unmatched_comparisons(problem):
    rows = [sample()]
    old = [sample(target=38)]
    if problem == "earlier":
        with pytest.raises(ValueError):
            viewer.render(old, target=38, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES, baseline=old)
        return
    if problem == "missing":
        rows.clear()
    if problem == "duplicate":
        rows.append(dict(rows[0], started_utc=rows[0]["started_utc"].replace("+00:00", "Z")))
    if problem == "changed_tool":
        rows[0]["runner_sha256"] = viewer.ubuntu.RUNNER
    if problem == "prior_as_current":
        rows = old
    if problem == "stale_edition":
        rows.append(sample("google"))
    if problem == "new_as_old":
        old = rows
    if problem == "duplicate_reference":
        old.append(sample(target=38))
    if problem == "python":
        old[0]["python"] = "3.12.7"
    if problem == "ubuntu":
        old[0]["os"] = "Ubuntu 24.04.5 LTS"
    if problem == "cpu":
        old = [sample(arch="amd64", target=38)]
    if problem == "worker":
        old = [sample(workers=8, target=38)]
    if problem == "unknown_field":
        old[0]["student"] = "PRIVATE"
    with pytest.raises(ValueError):
        view(rows, old)
