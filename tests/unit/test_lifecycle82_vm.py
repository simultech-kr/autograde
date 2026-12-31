"""Offline Docker lifecycle harness. No VM, service, mount or Docker call runs here."""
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
    pytest.skip("VM staging requires Unix file descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import lifecycle82 as study
    from practice import lifecycle82_guest as monitor
finally:
    sys.path[:] = original


def event(i, j):
    # Synthetic identities and extra fields must never enter released values.
    return dict(Type="container", Action=monitor.FIELDS[j], timeNano=1000000 + i * 100 + j * (2 + i % 4),
                Actor=dict(ID=f"{i:064x}", Attributes={"io.autograde.case": f"{i:032x}",
                           "io.autograde.managed": "true", "exitCode": "0", "unknown": "private-value"}))


BOUNDS = [1004000, 1023950, 1024000, 1043950, 1044000, 1044350]


def groups():
    cases = monitor.Phases()
    for start in range(0, 444, 5):
        for j in range(4):
            for i in range(start, min(444, start + 5)):
                cases.accept(event(i, j))
    report = cases.durations(BOUNDS)
    assert not cases.rows and not cases.cases
    return report


def test_mixed_execution_is_paired_only_in_memory_and_strips_private_fields():
    results = groups()
    assert set(results) == {"first", "final", "setup", "follow_up"}
    assert list(map(len, results.values())) == [40, 200, 200, 4]
    encoded = json.dumps(results)
    assert "private-value" not in encoded and '0' * 32 not in encoded
    assert all(sorted(rows) == rows for rows in results.values())
    summary = study.details(results)
    data = summary["students"]
    assert data["cases"] == 400
    assert data["phases"]["start_to_die"]["share_pct"] == 33.3333


def test_summary_uses_per_case_nearest_rank_and_ratio_of_sums():
    results = groups()
    results["first"] = [[1_000_000, 2_000_000, i * 1_000_000] for i in range(1, 201)]
    stats = study.details(results)["first"]["phases"]
    assert stats["die_to_destroy"]["p95_ms"] == 190
    assert stats["create_to_destroy"]["p50_ms"] == 103
    assert stats["create_to_destroy"]["mean_ms"] == 103.5
    assert stats["start_to_die"]["share_pct"] == round(200/103.5, 4)


@pytest.mark.parametrize("stages", [(0, 2), (1,), (0, 0), (0, 1, 1), (0, 1, 3), (0, 1, 2, 3, 3)])
def test_event_reordering_and_replay_are_fatal(stages):
    phases = monitor.Phases()
    with pytest.raises(ValueError):
        for index in stages:
            phases.accept(event(1, index))


@pytest.mark.parametrize("tamper", [
    lambda r: r["Actor"].update(ID="x"),
    lambda r: r["Actor"]["Attributes"].update({"io.autograde.managed": "false"}),
    lambda r: r["Actor"]["Attributes"].update({"io.autograde.case": "1" * 32}),
    lambda r: r["Actor"]["Attributes"].update(exitCode="2"),
    lambda r: r.update(timeNano=True),
    lambda r: r.update(timeNano=1),
    lambda r: r.update(Type="image"),
    lambda r: r.update(Action="restart"),
])
def test_malformed_or_failed_event_is_not_a_case(tamper):
    phases = monitor.Phases()
    phases.accept(event(1, 0))
    phases.accept(event(1, 1))
    bad = event(1, 2)
    tamper(bad)
    with pytest.raises(ValueError):
        phases.accept(bad)


@pytest.mark.parametrize("clock", [[1, 1, 1, 1], BOUNDS[:2], BOUNDS[::-1], [1000001, 2_000_000, 3_000_000, 4_000_000]])
def test_invalid_or_overlapping_intervals_block_release(clock):
    phases = monitor.Phases()
    for j in range(4):
        phases.accept(event(0, j))
    with pytest.raises(ValueError):
        phases.durations(clock)


def test_failure_never_echoes_untrusted_data():
    phases = monitor.Phases()
    phases.receive([b"private-value", json.dumps(event(1, 0))])
    assert phases.error == "invalid_event"
    with pytest.raises(ValueError, match="^invalid_event$"):
        phases.durations(BOUNDS)
    assert not phases.rows


def test_rejects_unpaired_removal_and_reused_case_label():
    phases = monitor.Phases()
    phases.accept(event(1, 0))
    with pytest.raises(ValueError, match="missing_event"):
        phases.durations(BOUNDS)
    alias = event(1, 0)
    alias["Actor"]["ID"] = "f" * 64
    with pytest.raises(ValueError, match="reused"):
        phases.accept(alias)


def test_guest_is_only_a_private_copy_and_does_not_override_docker_storage():
    before = (study.HERE.parent / "ag-init").read_bytes()
    sources = study.boot_sources()
    init = sources["ag-init"]
    assert (study.HERE.parent / "ag-init").read_bytes() == before
    assert b"--data-root" not in init and b"tail -4 /var/log/engine" not in init
    assert b"cfg.cpuCount=8" in sources["boot.swift"] and b"cfg.memorySize=8*1024*1024*1024" in sources["boot.swift"]
    shell = study.driver((study.HERE / "worker_count62.sh").read_bytes())
    assert b"--workers 8" in shell and b"--workers 4" not in shell and b"02-ram" not in shell
    assert shell.count(b"--allow-install-grader") == 1 and b"deliver durations.json" in shell
    for data in (init, shell):
        subprocess.run(["bash", "-n"], input=data, check=True)
    for function in (study.driver, study.qa_observer):
        with pytest.raises(ValueError):
            function(b"changed")


@pytest.mark.skipif("AUTOGRADE_SOURCE_TEST_KITS" not in os.environ, reason="Use issued media")
def test_pinned_payload_contains_only_issued_tool_google_and_dedicated_drivers(tmp_path):
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    tool = media / "Autograde-Station-R10.49.62/arm64"
    home = tmp_path.resolve() / "trial"
    manifest = study.stage(media, tool, home)
    assert manifest == study.stage(media, tool)
    entries = {name: pin for pin, name in (line.split("  ") for line in manifest.decode().splitlines())}
    assert entries == {
        study.vm.TOOL: study.vm.TOOL_PIN,
        "Autograde-Classroom-R10.49.62-google-ubuntu-arm64.zip": study.review.CLASSROOM,
        "lifecycle82_child.py": "b420822a9768430c1b09a3f0eabb509197c37f79614b5a2230ef1d00b2583dd7",
        "lifecycle82_guest.py": study.GUEST,
        "fast_update_trial": "5cf977b6f03315b224b28f7a8373a72c1a8a6db27f393c39797e1fd87b1808de",
    }
    with tarfile.open(home / "input.tar") as archive:
        assert archive.getnames() == [*entries, "SHA256SUMS"]
        for name, pin in entries.items():
            assert sha256(archive.extractfile(name).read()).hexdigest() == pin
        assert archive.extractfile("SHA256SUMS").read() == manifest
    with pytest.raises(FileExistsError):
        study.stage(media, tool, home)


def guest(home, *, fault=None):
    listing = b"0" * 64 + b"  station.pyz\n"
    lines = ["Linux 6.8.0 aarch64", 'PRETTY_NAME="Ubuntu 24.04.5 LTS"']
    raw = bytearray(4 << 20)
    raw[:10] = b"1800000000"

    def put(index, key, content):
        blob = b64encode(compress(content, mtime=0))
        assert 0 < len(blob) < 128 << 10
        start = index * (128 << 10)
        raw[start:start + len(blob)] = blob
        lines.extend([f"{sha256(content).hexdigest()}  {key}", f"{sha256(blob).hexdigest()}  {key}.gz.b64"])

    # These test values are never measurements for the new experiment.
    example = ROOT / "docs/testing/assets/worker-count80-arm/02-w8.json"
    trial = json.loads(example.read_bytes())
    trace = dict(cpu_count=8, memory_total_kib=8000000, interval_ms=1000,
                 rows=[[1000 + i * 1000, 123 + i * 800, i * 300, i * 7, 6200000 - i,
                        i % 8, 0, i * 2000, i * 50, i] for i in range(361)])
    details = groups()
    if fault == "count":
        details["first"].pop()
    if fault == "review":
        details["follow_up"].pop()
    if fault == "time":
        details["final"][-1][0] = True
    if fault == "score":
        trial["capacity"]["metrics"]["portal_results"] = 79
    if fault == "cpu":
        trace["cpu_count"] = 4
    if fault == "private":
        details["other"] = "not allowed"
    if fault == "oom":
        trace["rows"][37][6] = 1
    lines.extend(["station.pyz: OK", "v26.15.1", "Python 3.12.3", "linux/arm64", "OFFLINE ARM64 8CPU",
                  "START 01-disk", '{"ok":true,"code":"measured"}', "LIFECYCLES 40 200 200 4"])
    put(1, "01-disk.json", study.worker.encode(trial))
    put(2, "01-disk.trace.json", study.worker.encode(trace))
    lines.append("END 01-disk")
    put(3, "durations.json", study.worker.encode(details))
    lines.extend(["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "VZ OK", "STOP"])
    (home / "staged.sha256").write_bytes(listing)
    (home / "guest.log").write_text("\n".join(lines) + "\n")
    (home / "report.raw").write_bytes(raw)
    return home, listing


@pytest.mark.parametrize("fault", ["time", "count", "review", "score", "cpu", "private", "oom"])
def test_incomplete_run_is_preserved_without_publishing(tmp_path, fault):
    home = tmp_path.resolve()
    args = guest(home, fault=fault)
    raw = (home / "report.raw").read_bytes()
    with pytest.raises(ValueError):
        study.verify(*args, publish=True)
    assert not (home / "observations").exists()
    assert raw == (home / "report.raw").read_bytes()


@pytest.mark.parametrize("marker", ["VZ OK", "[VM] trial result 0", "LIFECYCLES 40 200 200 4", "01-disk.trace.json"])
def test_halt_and_evidence_are_required(tmp_path, marker):
    home = tmp_path.resolve()
    args = guest(home)
    path = home / "guest.log"
    path.write_text(path.read_text().replace(marker, "wrong", 1))
    with pytest.raises(ValueError):
        study.verify(*args, publish=True)
    assert not (home / "observations").exists()


def test_recheck_matches_raw_and_rejects_changed_report(tmp_path):
    home = tmp_path.resolve()
    args = guest(home)
    result = study.verify(*args, publish=True)
    assert result == study.verify(*args)
    assert len(result["observations"]) == 4 and result["measurements_verified"]
    assert result["virtual_machine"] and not result["field_acceptance"] and not result["production_approved"]
    path = home / "observations"
    assert study.summarize(path) == json.loads((path / "summary.json").read_bytes())
    altered = path / "durations.json"
    altered.write_text("{}")
    with pytest.raises(ValueError):
        study.verify(*args)
    assert altered.read_text() == "{}"


def test_after_wave_validation_is_not_counted_as_student_cases():
    values = groups()
    summary = study.details(values)
    assert summary["setup"]["cases"] == 40 and summary["follow_up"]["cases"] == 4
    assert summary["students"]["cases"] == 400
    values["first"].append(values["follow_up"].pop())
    with pytest.raises(ValueError):
        study.details(values)


def test_between_wave_outlier_and_cross_wave_removal_never_allowed():
    for stamp in (1023990, 1043949, 1044349, 1044400):
        cases = monitor.Phases()
        for j in range(4):
            entry = event(7, j)
            entry["timeNano"] = stamp + j * 2
            cases.accept(entry)
        with pytest.raises(ValueError, match="boundary"):
            cases.durations(BOUNDS)
