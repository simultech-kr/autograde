"""Transport and resource checks for the offline experiment. Unit fixtures never leave tmp_path."""
from base64 import b64encode
from gzip import compress
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

if os.name != "posix":
    pytest.skip("Virtual machine staging requires Unix file descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import worker_count62 as trial
finally:
    sys.path[:] = original


def trace(index):
    start = index * 300000
    return dict(cpu_count=8, memory_total_kib=8000000, interval_ms=1000,
                rows=[[start + i * 1000, start + i * 800, i * 400, i * 8, 6900000 - i,
                       i % 9, 0, i * 2000, i * 50, i] for i in range(241)])


def disk(path, fault=None, count=4):
    listing = b"0" * 64 + b"  file.pyz\n"
    lines = ["Linux 6.8.0 aarch64", 'PRETTY_NAME="Ubuntu 24.04.5 LTS"', "file.pyz: OK", "v26.15.1",
             "Python 3.12.3", "linux/arm64", "OFFLINE ARM64 8CPU"]
    raw = bytearray(4 << 20)
    raw[:10] = b"1800000000"

    def add(slot, key, data):
        blob = b64encode(compress(data, mtime=0))
        assert 0 < len(blob) < 128 << 10
        offset = slot * (128 << 10)
        raw[offset:offset + len(blob)] = blob
        lines.extend([f"{sha256(data).hexdigest()}  {key}", f"{sha256(blob).hexdigest()}  {key}.gz.b64"])

    # Exercise the reader with the *shape* of a real 40-seat receipt. The
    # timestamps and the 8-worker variants below are synthetic test values.
    seed = ROOT / "docs/testing/assets/station80-arm/google-load/receipt.json"
    for i, n in enumerate((4, 8, 8, 4)[:count], 1):
        name = f"{i:02d}-w{n}"
        capacity = json.loads(seed.read_bytes())
        capacity["workers"] = capacity["metrics"]["workers"] = n
        result = dict(schema="autograde.worker-study.v1", workers=n, grading_limit=n,
                      synthetic=True, production_approved=False, capacity=capacity, scratch_removed=True)
        data = trace(i)
        if i == 2:
            if fault == "limit":
                result["grading_limit"] = 4
            elif fault == "approval":
                result["production_approved"] = True
            elif fault == "results":
                capacity["metrics"]["portal_results"] -= 1
            elif fault == "overlap":
                data = trace(1)
            elif fault == "duration":
                data["rows"] = data["rows"][:2]
        lines.extend([f"START {name}", '{"ok":true,"code":"measured"}'])
        add(i * 2 - 1, name + ".json", trial.encode(result))
        content = trial.encode(data)
        if i == 2 and fault == "duplicate":
            content = b'{"cpu_count":8,' + content[1:]
        if i == 2 and fault == "oversize":
            content = b"x" * (trial.MAX + 1)
        add(i * 2, name + ".trace.json", content)
        lines.append(f"END {name}")
    if count == 4:
        lines.extend(["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "VZ OK", "STOP"])
    else:
        lines.append("START 03-w8")
    (path / "staged.sha256").write_bytes(listing)
    (path / "guest.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (path / "report.raw").write_bytes(raw)
    return path, listing


def test_pinned_guest_child_and_script_use_one_approved_grader_install():
    shell = (trial.HERE / "worker_count62.sh").read_bytes()
    assert sha256(shell).hexdigest() == trial.DRIVER
    assert sha256((ROOT / "tests/isolated/worker_count62_child.py").read_bytes()).hexdigest() == trial.CHILD
    assert b"for name in 01-w4 02-w8 03-w8 04-w4" in shell
    assert b'AUTOGRADE_OFFLINE_WORKER_STUDY=1' in shell
    assert shell.count(b"--allow-install-grader") == 1 and b'"01-w4"' in shell
    subprocess.run(["bash", "-n"], input=shell, check=True)
    compile(shell.split(b"<<'PY'\n")[1].split(b"\nPY\n")[0], "sampling.py", "exec")


@pytest.mark.skipif("AUTOGRADE_SOURCE_TEST_KITS" not in os.environ, reason="Use issued media")
def test_only_pinned_google_station_and_drivers_are_transferred(tmp_path):
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    checker = media / "Autograde-Station-R10.49.62/arm64"
    home = tmp_path.resolve() / "private"
    listing = trial.stage(media, checker, home)
    assert listing == trial.stage(media, checker)
    expected = {trial.vm.TOOL: trial.vm.TOOL_PIN,
                "Autograde-Classroom-R10.49.62-google-ubuntu-arm64.zip": trial.review.CLASSROOM,
                "worker_count62_child.py": trial.CHILD, "fast_update_trial": trial.DRIVER}
    assert listing == trial.vm.run.sums(expected)
    with tarfile.open(home / "input.tar") as archive:
        assert archive.getnames() == [*expected, "SHA256SUMS"]
        for key, pin in expected.items():
            assert sha256(archive.extractfile(key).read()).hexdigest() == pin
        assert archive.extractfile("SHA256SUMS").read() == listing
    with pytest.raises(FileExistsError):
        trial.stage(media, checker, home)


def test_samples_cover_the_whole_child_and_exclude_idle_and_io_ticks():
    data = trace(1)
    row = trial.resources(data, 1, 4)
    assert row["cpu_busy_pct"] == 49 and row["cpu_iowait_pct"] == 1
    assert row["duration_ms"] == 240000 and row["memory_available_min_kib"] == 6900000 - 240
    assert row["cpu_pressure_some_us"] == 480000
    for sample in data["rows"]:
        sample[7:] = [None] * 3
    assert trial.resources(data, 1, 4)["memory_pressure_some_us"] is None


@pytest.mark.parametrize("index,value", [
    (0, 300000), (1, 0), (2, -1), (3, False), (4, 0), (5, 0.1), (6, 1), (7, None), (8, 0), (9, "2")
])
def test_reject_wrong_sample_intervals_missing_pressure_and_oom(index, value):
    data = trace(1)
    data["rows"][2][index] = value
    with pytest.raises(ValueError):
        trial.resources(data, 1, 4)


@pytest.mark.parametrize("fault", ["limit", "approval", "results", "overlap", "duration", "duplicate", "oversize"])
def test_corrupt_reports_do_not_authorize_publication_or_cleanup(tmp_path, fault):
    home = tmp_path.resolve()
    args = disk(home, fault)
    before = (home / "report.raw").read_bytes()
    with pytest.raises(ValueError):
        trial.verify(*args, publish=True)
    assert not (home / "observations").exists() and (home / "report.raw").read_bytes() == before


def test_midpoint_accepts_only_the_closed_prefix_without_writing_reports(tmp_path):
    home = tmp_path.resolve()
    args = disk(home, count=2)
    assert set(trial.collect(*args, progress=2)) == {
        "01-w4.json", "01-w4.resources.json", "02-w8.json", "02-w8.resources.json"}
    with pytest.raises(ValueError, match="Waiting"):
        trial.collect(*args, progress=3)
    with pytest.raises(ValueError):
        trial.verify(*args, publish=True)
    assert not (home / "observations").exists()


@pytest.mark.parametrize("old,new", [
    ("ARM64 8CPU", "ARM64 4CPU"), ("END 03-w8", "END 02-w8"),
    ('"measured"', '"error"'), ("VZ OK", "HALT"), ("\n0\n", "\n1\n"),
])
def test_host_checks_machine_run_order_and_shutdown_before_publication(tmp_path, old, new):
    home = tmp_path.resolve()
    args = disk(home)
    path = home / "guest.log"
    raw = path.read_text()
    assert old in raw
    path.write_text(raw.replace(old, new))
    with pytest.raises(ValueError):
        trial.verify(*args, publish=True)
    assert not (home / "observations").exists()


def test_verified_results_are_nonproduction_and_tampering_cannot_be_repaired_silently(tmp_path):
    home = tmp_path.resolve()
    args = disk(home)
    outcome = trial.verify(*args, publish=True)
    assert trial.verify(*args) == outcome
    assert outcome["measurements_verified"] and outcome["virtual_machine"]
    assert not outcome["production_approved"] and not outcome["field_acceptance"]
    assert len(outcome["observations"]) == 8
    source = home / "observations/02-w8.resources.json"
    changed = source.read_bytes() + b" "
    source.write_bytes(changed)
    with pytest.raises(ValueError):
        trial.verify(*args)
    assert source.read_bytes() == changed


@pytest.mark.parametrize("changed", [True, False])
def test_private_reproduction_discards_only_a_verified_unchanged_base(tmp_path, monkeypatch, changed):
    root = tmp_path.resolve()
    media, checker, home = (root / name for name in ("media", "checker", "study"))
    media.mkdir()
    checker.mkdir()
    node = root / "node.tgz"
    node.write_bytes(b"only in this test")
    result = dict(measurements_verified=True, field_acceptance=False, production_approved=False)

    def prepare(command, arch, base, option, archive):
        assert (command, arch, option, archive) == ("practice/prepare.py", "arm64", "--node", node)
        boot = base / "autograde-classroom.abcdef"
        boot.mkdir(parents=True)
        for filename in trial.vm.plan.BASE_FILES:
            path = base / filename
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(str(boot).encode() if filename == "path" else b"fixture")
        for filename in trial.vm.run.ASSETS:
            (boot / filename).write_bytes(b"fixture")

    def boot(guest, source, tool, base):
        assert guest == home / "guest" and source == media and tool == checker
        guest.mkdir()
        (guest / "report.raw").write_bytes(b"retained")
        if changed:
            (base / "changed").write_bytes(b"preserve")
        return result, 9

    monkeypatch.setattr(trial.vm.plan, "_command", prepare)
    monkeypatch.setattr(trial, "stage", lambda *args: b"pinned")
    monkeypatch.setattr(trial, "run_guest", boot)
    monkeypatch.setattr(trial, "recheck", lambda *args: result)
    if changed:
        with pytest.raises(ValueError):
            trial.fresh_guest(home, media, checker, node)
        assert list(home.glob("work-*/base/changed")) and not (home / "summary.json").exists()
    else:
        assert trial.fresh_guest(home, media, checker, node) == result
        assert not list(home.glob("work-*"))
        final = json.loads((home / "summary.json").read_bytes())
        assert final["passed"] and final["scratch_removed"]
        assert final["temporary_file_bytes"] == final["base_bytes"] + 9
        assert not final["field_acceptance"] and not final["production_approved"]
    assert node.read_bytes() == b"only in this test"
    assert (home / "guest/report.raw").read_bytes() == b"retained"
