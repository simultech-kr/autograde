"""The .62 checker must exercise the selected Classroom ZIP, never an updater or a prior server."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


if os.name != "posix":
    pytest.skip("The isolated station uses POSIX file descriptors", allow_module_level=True)

from scripts import build_classroom62 as room
from scripts import station62_drivers as drivers
from scripts import station62_validate as validator


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/testing/assets"


def fixture(cpu="arm64", edition="standard", students=20):
    # Simulated report shapes only. Do not present prior timings as .62 measurements.
    old = "standard" if students == 20 else "google"
    data = json.loads((ASSETS / "ubuntu-field72" / (old + "-load/receipt.json")).read_bytes())
    target = f"ubuntu-{cpu}"
    name = room.filename(target, edition)
    pin = room.base.delivery._select(room.DELIVERY.read_bytes(), name, "institution")["sha256"]
    sums = dict(reversed(line.split("  ")) for line in (ASSETS / "compact62/SHA256SUMS").read_text().splitlines())
    compact = sums[f"Autograde-Compact-{edition}-{target}.zip"]
    slots = dict(wheel=room.release.WHEEL, setup=room.release.SETUP_PIN, kits={edition: compact})
    spec = dict(release=room.VERSION, cpu=cpu, servers={name: dict(edition=edition, sha256=pin)}, capacity=slots)
    data.update(release=room.VERSION, edition=edition, target=target, server_sha256=pin, compact_sha256=compact,
                setup_sha256=room.release.SETUP_PIN, client_wheel_sha256=room.release.WHEEL)
    return data, spec


@pytest.mark.parametrize("cpu", ["amd64", "arm64"])
@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("students", [20, 40])
def test_waves_and_pins_are_bound_to_issued_classroom(cpu, edition, students):
    report, spec = fixture(cpu, edition, students)
    before = deepcopy(report)
    validator.validate(report, spec, edition, students)
    assert report == before
    with pytest.raises(ValueError):
        validator.validate(report, spec, edition, 60 - students)
    with pytest.raises(ValueError):
        validator.validate(report, dict(spec, release="R10.49.61"), edition, students)
    with pytest.raises(ValueError):
        validator.validate(report, dict(spec, cpu="arm64" if cpu == "amd64" else "amd64"), edition, students)


@pytest.mark.parametrize("path,value", [
    ("release", "R10.49.61"), ("target", "ubuntu-amd64"), ("edition", "google"),
    ("server_sha256", "a" * 64), ("compact_sha256", "a" * 64), ("client_wheel_sha256", "b" * 64),
    ("setup_sha256", None), ("update_sha256", "0" * 64), ("physical_seats", True),
    ("external_google_account_tested", True), ("production_approved", True), ("clean_stop", False),
    ("students", True), ("students", 40), ("workers", 1), ("elapsed_seconds", float("nan")),
    ("metrics.previous_verified", 19), ("metrics.portal_results", 39), ("metrics.web_submissions", 20),
    ("metrics.cross_student_denials", 0), ("restore.other_student_denied", 0),
    ("refresh.published_after_minute", 40), ("refresh.timer_checks", 71), ("refresh.samples", 20),
    ("waves.final.submissions", 19), ("waves.first.queue_peak", 21), ("portal_reads.requests", 1),
])
def test_incomplete_or_misleading_load_receipt_is_rejected(path, value):
    report, spec = fixture()
    parts = path.split(".")
    node = report
    for key in parts[:-1]:
        node = node[key]
    node[parts[-1]] = value
    with pytest.raises(ValueError):
        validator.validate(report, spec, "standard", 20)


def test_same_timer_as_native_probe_and_private_exercise_entry():
    from scripts.build_station61 import capacity_drivers
    baseline = capacity_drivers()
    packaged = drivers.capacity_drivers()
    assert baseline.keys() == packaged.keys()
    for name in ("portal_active_results.py", "check_portal_latency.py"):
        path = "tests/isolated/" + name
        assert packaged[path] == baseline[path]
    probe = packaged["tests/isolated/refresh_capacity.py"]
    assert b"from scripts.portal_update import receipt_install as spec" in probe
    assert b"def main(" not in probe and b"capacity.set_up_modules()" in probe
    client = packaged["tests/isolated/check_capacity_release.py"]
    assert b"from scripts.station62_trial import inputs" in client
    assert b"Autograde-Server-" not in client and b"Autograde-Classroom-" in client
    assert b'if __name__ != "__main__"' not in client
    assert b'if target in ("ubuntu-arm64", "ubuntu-amd64")' in client


def test_driver_rejects_changes_to_frozen_probe(monkeypatch):
    from scripts import build_station61
    files = build_station61.capacity_drivers()
    files["tests/isolated/refresh_capacity.py"] += b"\n"
    monkeypatch.setattr(build_station61, "capacity_drivers", lambda: files)
    with pytest.raises(ValueError):
        drivers.capacity_drivers()


@pytest.mark.parametrize("edition,cpu", [("standard", "amd64"), ("google", "arm64")])
def test_isolated_client_imports_only_after_checking_real_compact(tmp_path, edition, cpu):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Specify the private original media to check the release wheel")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    stage = tmp_path.resolve()
    for name, body in drivers.capacity_drivers().items():
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    target = f"ubuntu-{cpu}"
    files = room.assemble(media, target, edition)
    key = f"server/Autograde-Compact-{edition}-{target}.zip"
    compact = stage / key
    compact.parent.mkdir()
    compact.write_bytes(files[key])
    del files
    inventory = ASSETS / "compact62/SHA256SUMS"
    sums = stage / inventory.relative_to(ROOT)
    sums.parent.mkdir(parents=True)
    sums.write_bytes(inventory.read_bytes())
    assert sha256(sums.read_bytes()).hexdigest() == room.release.SUMS_PIN
    # No setup or server processes are allowed in this test. Trigger only the wheel loader.
    script = """
import sys
from pathlib import Path
root, stage = map(Path, sys.argv[1:3])
edition, target, name, digest = sys.argv[3:]
sys.path[:0] = [str(stage / 'tests/isolated'), str(root / 'tests/isolated'), str(root)]
import check_capacity_release as check
from scripts.portal_update import receipt_install as current
assert check.CLASSROOMS[name] == digest
assert check.ROOT == stage and 'autograde' not in sys.modules
compact = stage / ('server/Autograde-Compact-' + edition + '-' + target + '.zip')
sums = stage / 'docs/testing/assets/compact62/SHA256SUMS'
for path in (compact, sums):
    with path.open('r+b') as stream:
        first = stream.read(1)
        stream.seek(0)
        stream.write(bytes([first[0] ^ 1]))
    try:
        check.pin_client_package(stage, edition, stage, release=current, target=target)
        raise AssertionError('altered input accepted')
    except ValueError:
        assert 'autograde' not in sys.modules and not (stage / 'wheel').exists()
    with path.open('r+b') as stream:
        stream.write(first)
check.pin_client_package(stage, edition, stage, release=current, target=target)
assert Path(sys.modules['autograde'].__file__) == stage / 'wheel/autograde/__init__.py'
assert 'check_fast_classroom_upgrade' not in sys.modules
"""
    data, _ = fixture(cpu, edition)
    subprocess.run([sys.executable, "-IB", "-c", script, ROOT, stage, edition, target,
                    room.filename(target, edition), data["server_sha256"]], check=True, timeout=60)


@pytest.mark.parametrize("cpu,edition,students", [("amd64", "standard", 20), ("arm64", "google", 40)])
def test_packed_child_selects_fresh_installer_and_reader_before_any_live_class(tmp_path, cpu, edition, students):
    """Exercise the packaged import order on the build host. No guest or service is launched."""
    from scripts import build_station62, station62

    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Specify the private original media to check the Ubuntu program")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    work = tmp_path.resolve()
    spec, app, _ = build_station62.kit(media, cpu)
    package = work / spec["file"]
    package.write_bytes(app)
    for name in ("wheels", "media", "report"):
        (work / name).mkdir(mode=0o700)
    pin = station62._reader().program(package, spec, work)
    target = "ubuntu-" + cpu
    classroom = work / room.filename(target, edition)
    with classroom.open("xb") as stream:
        room.common.serialize(room.assemble(media, target, edition), stream)
    assert station62.server(classroom, spec, work) == edition
    # Use only the product's QA files. Stop at the installation boundary on
    # this non-target host. The isolated Ubuntu guest exercises the live waves.
    script = """
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
base = Path.cwd()
tree = base / 'tree'
sys.path[:0] = [str(tree), str(tree / 'tests/isolated')]
from scripts import station62_capacity as capacity
from scripts.portal_update import receipt_install
import check_capacity_release as client
edition, target, count = sys.argv[1:]
args = SimpleNamespace(media=base / 'media', target=target, edition=edition,
                       students=int(count), work=base / 'ag-setup-load')
capacity.station.media(args)
args.work.mkdir(mode=0o700)

class Checked(BaseException):
    pass

def check(target_arg, env):
    assert target_arg == target
    assert Path(sys.modules['autograde'].__file__) == args.work / 'wheel/autograde/__init__.py'
    original = client.install.source_fixture
    def stop(stage, kit, detected):
        assert detected == target and kit.kits == args.media / 'server'
        assert kit.release == 62 and kit.edition == edition
        assert kit.sha256 == receipt_install.SETUP_PIN
        assert kit.operations_sha256 == receipt_install.OPERATIONS_PIN
        _, manifest, _ = original(stage, kit, detected)
        assert manifest['wheel_sha256'] == receipt_install.WHEEL
        name = f'Autograde-Classroom-R10.49.62-{edition}-{target}.zip'
        assert client.CLASSROOMS[name] == capacity.station.CLASSROOMS[edition]['sha256']
        raise Checked
    client.install.host = lambda: target
    client.install.source_fixture = stop

with patch.object(capacity.station, 'engine', check):
    try:
        capacity.exercise(args, {})
    except Checked:
        pass
    else:
        raise AssertionError("Capacity client did not request the issued installer")
"""
    subprocess.run([sys.executable, "-IB", "-c", script, edition, target, str(students)],
                   cwd=work, check=True, timeout=60)
    report, _ = fixture(cpu, edition, students)
    folder = work / "report"
    for name, raw in station62.outputs(report, spec, pin).items():
        (folder / name).write_bytes(raw)
    command = [sys.executable, "-ISB", package, "--verify-result", folder, "--json"]
    assert json.loads(subprocess.check_output(command, timeout=30))["code"] == "rechecked"
    (folder / "receipt.json").write_text(json.dumps(dict(report, release="R10.49.61")))
    failed = subprocess.run(command, timeout=30, capture_output=True)
    assert failed.returncode and json.loads(failed.stdout)["code"] == "receipt"
