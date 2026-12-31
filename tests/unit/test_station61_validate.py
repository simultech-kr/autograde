"""Strict site-capacity evidence checks. These fixtures never run a classroom."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import station61_validate as reader
from scripts.portal_update import ide_release as release


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/testing/assets"


def spec(cpu):
    pins = {name: digest for digest, name in
            (line.split("  ") for line in (ASSETS / "compact61/SHA256SUMS").read_text().splitlines())}
    checker = dict(release=release.VERSION, cpu=cpu, servers={},
                   capacity=dict(wheel=release.WHEEL, setup=release.SETUP_PIN, kits={}))
    for edition in ("standard", "google"):
        name = f"Autograde-Server-{release.VERSION}-{edition}-ubuntu-{cpu}.zip"
        checker["servers"][name] = dict(edition=edition, sha256=release.DELIVERIES[name])
        checker["capacity"]["kits"][edition] = pins[f"Autograde-Compact-{edition}-ubuntu-{cpu}.zip"]
    return checker


def sample(edition="standard", students=40, cpu="arm64"):
    # Preserve .61 ARM64 reports verbatim. Other sizes/targets are synthetic inputs
    # for the reader, not evidence of .61 performance on actual machines.
    source = "ubuntu-68/capacity40" if students == 40 else "ops-linux58/capacity"
    row = json.loads((ASSETS / source / (edition + ".json")).read_bytes())
    if students == 20:
        states = row["portal_reads"]["states"]
        row.update(release=release.VERSION, client_wheel_sha256=release.WHEEL, setup_sha256=release.SETUP_PIN,
                   refresh=dict(timer_checks=72, samples=40, pauses={"1": states["running"], "3": states["accepted"]},
                                pauses_after_minute={}, published_after_minute=0,
                                publication_to_visible_seconds={"p95": 1, "max": 2},
                                late_publication_to_visible_seconds=None))
    if students == 20 or cpu == "amd64":
        target = "ubuntu-" + cpu
        row.update(target=target, compact_sha256=spec(cpu)["capacity"]["kits"][edition],
                   server_sha256=release.DELIVERIES[f"Autograde-Server-{release.VERSION}-{edition}-{target}.zip"])
    return row


@pytest.mark.parametrize("edition", ("standard", "google"))
@pytest.mark.parametrize("students", (20, 40))
@pytest.mark.parametrize("cpu", ("arm64", "amd64"))
def test_both_editions_and_class_sizes_require_independent_selection(edition, students, cpu):
    row = sample(edition, students, cpu)
    expected = deepcopy(row)
    selected = spec(cpu)
    reader.validate(row, selected, edition, students)
    assert row == expected
    for other, ed, n in (
        (spec("amd64" if cpu == "arm64" else "arm64"), edition, students),
        (selected, "google" if edition == "standard" else "standard", students),
        (selected, edition, 60 - students),
        (selected, edition, float(students)),
    ):
        with pytest.raises(ValueError):
            reader.validate(row, other, ed, n)


@pytest.mark.parametrize("path,value", [
    ("server_sha256", "0" * 64), ("setup_sha256", "0" * 64), ("client_wheel_sha256", "0" * 64),
    ("compact_sha256", "0" * 64), ("release", "R10.49.60"), ("page_sha256", "0" * 64),
    ("target", "ubuntu-amd64"), ("physical_seats", True), ("native_hardware", True),
    ("external_google_account_tested", True), ("production_approved", True), ("clean_stop", 1),
    ("elapsed_seconds", float("nan")), ("elapsed_seconds", 0.5), ("students", 40.0),
    ("metrics.retries.web_busy", 1000), ("metrics.previous_verified", 39),
    ("metrics.verified_exports", 1), ("restore.verified_latest", 39), ("guidance.stale_denied", True),
    ("portal_reads.states.private", 1), ("portal_reads.requests", 1), ("metrics.latest_student", "private"),
    ("waves.final.running_peak", 3), ("waves.first.timeline.0.1", False),
    ("waves.final.timeline.1.0", float("inf")), ("waves.first.timeline.1.1", -1),
    ("waves.first.timeline.1.3", 1.0), ("waves.first.extra", {"name": "private"}),
    ("refresh.publication_to_visible_seconds.p95", float("-inf")), ("refresh.samples", 79),
    ("refresh.timer_checks", 71), ("refresh.pauses_after_minute.3", 10000),
    ("refresh.published_after_minute", 2), ("refresh.late_publication_to_visible_seconds", None),
    ("refresh.publication_to_visible_seconds.max", 200),
])
def test_nested_extra_fields_invalid_types_or_impossible_counts_rejected(path, value):
    row = sample()
    obj = row
    *keys, field = path.split(".")
    for key in keys:
        obj = obj[int(key) if type(obj) is list else key]
    obj[int(field) if type(obj) is list else field] = value
    with pytest.raises(ValueError, match=reader.INVALID):
        reader.validate(row, spec("arm64"), "standard", 40)


def test_missing_sections_and_wrong_timer_distribution_rejected():
    row = sample()
    for key in row:
        incomplete = row.copy()
        del incomplete[key]
        with pytest.raises(ValueError):
            reader.validate(incomplete, spec("arm64"), "standard", 40)
    pauses = row["refresh"]["pauses"]
    pauses["1"] += 1
    pauses["3"] -= 1
    with pytest.raises(ValueError):
        reader.validate(row, spec("arm64"), "standard", 40)


def test_checkout_free_checker_uses_reviewed_rules_only(tmp_path):
    general = (ROOT / "tests/isolated/capacity_report.py").read_bytes()
    guest = (ROOT / "tests/isolated/classroom_vm/first_class_verify.py").read_bytes()
    rules = reader.packed_rules(general, guest)
    assert sha256(rules).hexdigest() == reader.RULES
    with pytest.raises(ValueError):
        reader.packed_rules(general.replace(b"physical_seats", b"arbitrary"), guest)
    with pytest.raises(ValueError):
        reader.packed_rules(general, guest.replace(b"timer_checks", b"arbitrary"))
    program = tmp_path / "reader.pyz"
    with ZipFile(program, "x") as bundle:
        for name in ("scripts/__init__.py", "scripts/delivery_signature/__init__.py"):
            bundle.writestr(name, b"")
        for name in ("scripts/delivery_signature/verify.py", "scripts/station61_validate.py"):
            bundle.write(ROOT / name, name)
        bundle.writestr("scripts/station61_rules.py", rules)
        bundle.writestr("__main__.py", """
import json, sys
from scripts.station61_validate import validate
data, spec = json.load(sys.stdin)
validate(data, spec, 'standard', 40)
data["physical_seats"] = True
try:
    validate(data, spec, 'standard', 40)
except ValueError:
    print("verified")
""")
    output = subprocess.check_output([sys.executable, "-ISB", program], cwd=tmp_path,
                                     input=json.dumps([sample(), spec("arm64")]).encode(), timeout=10)
    assert output.strip() == b"verified"
