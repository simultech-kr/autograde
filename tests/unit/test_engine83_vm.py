"""Offline dedicated grading engine harness. No VM, service, mount or Docker call runs here."""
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
    from practice import engine83 as study
    from scripts import build_engine83 as build
finally:
    sys.path[:] = original


def storage(index):
    name = study.ROUNDS[index - 1]
    ram = name.endswith("ram")
    return dict(index=index, name=name, capacity_bytes=study.base_vm.CAP if ram else None,
                data_fs="tmpfs" if ram else "ext4", data_device="0:57" if ram else "254:0", disk_device="254:0",
                image_sha256=study.vm.fresh.build.image_for(study.vm.TARGET).split(":")[-1],
                image_config_and_layer_bytes=45093782, snapshots=4, image_verified=True, service_database_on_disk=True,
                root_read_only_overlay=True, case_tmpfs=True, request_read_only_on_disk=True,
                container_metadata_observed=298, snapshotter="overlayfs", docker_version="29.1.3",
                vda_written_bytes=410730496, vda_write_ms=8132, docker_root_bytes=267109312,
                tmpfs_free_bytes=1342177280 if ram else None)


def guest(home, *, count=4, fault=None):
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
    lines.append("station.pyz: OK")
    lines.extend(["ENGINE 00-disk", "DETACHED nested", "CLOSED 00-disk", "ENGINE 00-ram", "PRODUCT empty needs_grader",
                   "PRODUCT prepare installed", "PRODUCT ready ready", "PRODUCT probe passed",
                   "PRODUCT stopped unavailable", "DETACHED direct retry", "CLOSED 00-ram"])
    for index, name in enumerate(study.ROUNDS[:count], start=1):
        lines.append("ENGINE " + name)
        if name.endswith("ram"):
            lines.extend(["PRODUCT empty needs_grader", "PRODUCT prepare installed", "PRODUCT ready ready"])
        lines.extend(["v26.15.1", "Python 3.12.3", "linux/arm64",
                      "OFFLINE ARM64 8CPU", "START " + name, "MOUNTS " + name,
                      '{"ok":true,"code":"measured"}', "LIFECYCLES 40 200 200 4"])
        times = {phase: [[12345, 6789, i+1] for i in range(n)]
                 for phase, n in (("setup", 40), ("first", 200), ("final", 200), ("follow_up", 4))}
        trial = json.loads(example.read_bytes())
        proof = storage(index)
        base = index * 300000
        trace = dict(cpu_count=8, memory_total_kib=8000000, interval_ms=1000,
                     rows=[[base + i * 1000, base + i * 800, i * 300, i * 7, 6200000 - i,
                            i % 8, 0, i * 2000, i * 50, i] for i in range(241)])
        if index == 2:
            if fault == "limit":
                trial["grading_limit"] = 4
            elif fault == "results":
                trial["capacity"]["metrics"]["portal_results"] = 79
            elif fault == "oom":
                trace["rows"][110][6] = 1
            elif fault == "fingerprint":
                proof["image_sha256"] = "a" * 64
            elif fault == "version":
                proof["docker_version"] = "29.2.3"
            elif fault == "incomplete":
                del proof["snapshots"]
            elif fault == "claim":
                proof["production_approved"] = True
            elif fault == "events":
                times["final"].pop()
            elif fault == "private":
                times["identifier"] = ["invalid"]
        put(3 * index - 2, name + ".json", study.worker.encode(trial))
        put(3 * index - 1, name + ".trace.json", study.worker.encode(trace))
        put(3 * index, name + ".durations.json", study.worker.encode(times))
        lines.append("END " + name)
        if name.endswith("ram"):
            lines.append("PRODUCT stopped unavailable")
        lines.extend(["DETACHED direct", "MEASURE " + json.dumps(proof), "CLOSED " + name])
    if count == 4:
        lines.extend(["DEFAULT CONNECTIONS 0", "FINISHED", "[VM] trial result 0", "VZ OK", "STOP"])
    else:
        lines.append("ENGINE " + study.ROUNDS[count])
    (home / "staged.sha256").write_bytes(listing)
    (home / "guest.log").write_text("\n".join(lines) + "\n")
    (home / "report.raw").write_bytes(raw)
    return home, listing


def test_only_custom_private_guest_bootstraps_storage():
    before = (study.HERE.parent / "ag-init").read_bytes()
    sources = study.boot_sources()
    init = sources["ag-init"]
    assert (study.HERE.parent / "ag-init").read_bytes() == before
    assert b"dockerd -H" not in init and b"sed -i" not in sources["assemble"]
    assert b"autograde-engine" in init and b"DEFAULT CONNECTIONS 0" in init
    assert init.index(b"storage.empty_guest()") < init.index(b"/usr/sbin/groupadd")
    assert b"storage.empty_guest()" in init and b"not any(CLIENT.iterdir())" in init
    assert b"cfg.cpuCount=8" in sources["boot.swift"]
    assert b"cfg.memorySize=8*1024*1024*1024" in sources["boot.swift"]
    assert b"init=/usr/sbin/ag-init" in init and b"os.getppid() == 1" in init
    assert b"DockerRootDir" in init and b"image content changed" in init
    shell = study.driver((study.HERE / "worker_count62.sh").read_bytes())
    assert b"--workers 8" in shell and b"--workers 4" not in shell
    assert shell.count(b"--allow-install-grader") == 1
    assert b"02-ram) slot=4" in shell and b"04-disk) slot=10" in shell
    assert b"unix:///run/autograde-grader/docker.sock" in shell
    assert b"DOCKER_CONTEXT" in shell and b"DOCKER_CONFIG" in shell
    assert b"unix:///run/autograde-grader/docker.sock" in study.collector()
    assert b"/var/lib/docker overlayfs" not in study.collector()
    for raw in (init, shell):
        subprocess.run(["bash", "-n"], input=raw, check=True)


@pytest.mark.skipif("AUTOGRADE_SOURCE_TEST_KITS" not in os.environ, reason="Use issued media")
def test_pinned_payload_contains_only_issued_tool_google_and_two_drivers(tmp_path):
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    tool = media / "Autograde-Station-R10.49.62/arm64"
    home = tmp_path.resolve() / "trial"
    product = tmp_path.resolve() / study.LOADER
    product.write_bytes(build.bundle())
    manifest = study.stage(media, tool, product, home)
    assert manifest == study.stage(media, tool, product)
    entries = {name: pin for pin, name in (line.split("  ") for line in manifest.decode().splitlines())}
    assert list(entries)[0] == "daemon.json"
    assert entries == {
        "daemon.json": study.CONFIG,
        study.LOADER: study.TOOL,
        study.vm.TOOL: study.vm.TOOL_PIN,
        "Autograde-Classroom-R10.49.62-google-ubuntu-arm64.zip": study.review.CLASSROOM,
        "lifecycle82_child.py": "b420822a9768430c1b09a3f0eabb509197c37f79614b5a2230ef1d00b2583dd7",
        "lifecycle82_guest.py": "c6d154c1801adfa59c218a085dedd177c5ad4f664bc1a7e3aa5c2b852a73e16c",
        "fast_update_trial": "0f0ef1c5b0c7cd04438b80fe733e9db7ee0450e90b8870853bb4d3a03fb1244e",
    }
    with tarfile.open(home / "input.tar") as archive:
        assert archive.getnames() == [*entries, "SHA256SUMS"]
        for name, pin in entries.items():
            assert sha256(archive.extractfile(name).read()).hexdigest() == pin
        assert archive.extractfile("SHA256SUMS").read() == manifest
    with pytest.raises(FileExistsError):
        study.stage(media, tool, product, home)
    product.write_bytes(b"unrecognized tool")
    with pytest.raises(ValueError):
        study.stage(media, tool, product)


@pytest.mark.parametrize("fault", ["events", "private", "limit", "results", "oom", "fingerprint", "version", "incomplete", "claim"])
def test_publish_rejects_inconsistent_runs_and_keeps_evidence(tmp_path, fault):
    home = tmp_path.resolve()
    args = guest(home, fault=fault)
    raw = (home / "report.raw").read_bytes()
    with pytest.raises(ValueError):
        study.verify(*args, publish=True)
    assert not (home / "observations").exists() and (home / "report.raw").read_bytes() == raw


@pytest.mark.parametrize("old,new", [
    ("DETACHED direct", "DETACHED forced"),
    ("PRODUCT probe passed", "PRODUCT probe failed"),
    ("DEFAULT CONNECTIONS 0", "DEFAULT CONNECTIONS 1"),
    ("PRODUCT stopped unavailable", "PRODUCT stopped ready"),
    ("PRODUCT prepare installed", "PRODUCT prepare present"),
    ("PRODUCT empty needs_grader", "PRODUCT empty ready"),
    ("MOUNTS 02-ram", "MOUNTS 04-disk"), ("LIFECYCLES 40 200 200 4", "LIFECYCLES 40 199 200 4"),
    ("END 02-ram", "END 03-ram"), ("CLOSED 01-disk", "OPEN"),
    ('"measured"', '"failed"'), ("VZ OK", "HALT"), ("trial result 0", "trial result 1"),
])
def test_incomplete_shutdown_and_misordered_results_are_not_accepted(tmp_path, old, new):
    home = tmp_path.resolve()
    args = guest(home)
    path = home / "guest.log"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))
    with pytest.raises(ValueError):
        study.verify(*args, publish=True)
    assert not (home / "observations").exists()


def test_midpoint_is_visible_without_marking_run_complete(tmp_path):
    home = tmp_path.resolve()
    args = guest(home, count=2)
    reports = study.collect(*args, progress=2)
    assert len(reports) == 8 and "02-ram.storage.json" in reports
    with pytest.raises(ValueError):
        study.verify(*args, publish=True)
    assert not (home / "observations").exists()


def test_verified_observations_recheck_and_tampering_is_preserved(tmp_path):
    home = tmp_path.resolve()
    args = guest(home)
    result = study.verify(*args, publish=True)
    assert result == study.verify(*args)
    assert len(result["observations"]) == 17 and result["measurements_verified"]
    assert result["virtual_machine"] and not result["field_acceptance"] and not result["production_approved"]
    docs = home / "observations"
    report = study.summarize(docs)
    assert set(report["median_of_two"]) == {"ext4", "tmpfs"}
    assert result["ordinary_unmounts"]["00-disk"] == "nested"
    assert result["ordinary_unmounts"]["00-ram"] == "direct retry"
    assert result["preliminary_checks"] == ["disk", "ram", "ram_probe"]
    assert result["default_socket_connections"] == 0 and result["failed_closed_after_shutdown"] == 2
    assert not result["systemd_tested"] and not result["reboot_tested"]
    assert all(row["case_counts"]["students"] == 400 for row in report["measurements"])
    assert not report["production_approved"] and not report["field_acceptance"]
    proof = docs / "03-ram.storage.json"
    data = json.loads(proof.read_bytes())
    data["data_device"] = data["disk_device"]
    proof.write_bytes(study.worker.encode(data))
    with pytest.raises(ValueError):
        study.summarize(docs)
    with pytest.raises(ValueError):
        study.verify(*args)
    assert proof.read_bytes() == study.worker.encode(data)
