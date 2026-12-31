"""Offline Docker storage study harness. No VM, service, mount or Docker call runs here."""
from base64 import b64encode
import errno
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
    from practice import storage81 as study
    from practice import storage81_guest as monitor
finally:
    sys.path[:] = original


def storage(index):
    name = study.NAMES[index - 1]
    ram = name.endswith("ram")
    return dict(index=index, name=name, capacity_bytes=study.CAP if ram else None,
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
    for index, name in enumerate(study.NAMES[:count], start=1):
        lines.extend(["ENGINE " + name, "station.pyz: OK", "v26.15.1", "Python 3.12.3", "linux/arm64",
                      "OFFLINE ARM64 8CPU", "START " + name, '{"ok":true,"code":"measured"}'])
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
        put(2 * index - 1, name + ".json", study.worker.encode(trial))
        put(2 * index, name + ".trace.json", study.worker.encode(trace))
        lines.extend(["END " + name, "MEASURE " + json.dumps(proof), "CLOSED " + name])
    if count == 4:
        lines.extend(["FINISHED", "[VM] trial result 0", "VZ OK", "STOP"])
    else:
        lines.append("ENGINE " + study.NAMES[count])
    (home / "staged.sha256").write_bytes(listing)
    (home / "guest.log").write_text("\n".join(lines) + "\n")
    (home / "report.raw").write_bytes(raw)
    return home, listing


@pytest.mark.parametrize("bad_input", [False, True])
def test_dead_process_mountinfo_never_counts_as_isolation_evidence(monkeypatch, bad_input):
    from types import SimpleNamespace

    class Exited:
        def read_text(self):
            raise OSError(errno.EINVAL, "namespace has exited")

    class Running:
        def read_text(self):
            return ("1 2 0:200 / / ro - overlay overlay rw\n"
                    "2 1 0:201 / /tmp rw - tmpfs tmpfs rw\n"
                    "3 1 254:0 /source /workspace/submission " + ("rw" if bad_input else "ro") +
                    " - ext4 /dev/vda rw\n")

    entries = [Exited()]
    monkeypatch.setattr(monitor, "Path", lambda _: SimpleNamespace(glob=lambda pattern: iter(entries)))
    monkeypatch.setattr(monitor, "DISK", SimpleNamespace(stat=lambda: SimpleNamespace(st_rdev=os.makedev(254, 0))))
    observed = {"case_mounts": False}
    monitor.observe_processes(observed)
    assert not observed["case_mounts"]
    entries.append(Running())
    monitor.observe_processes(observed)
    assert observed["case_mounts"] is not bad_input


def test_only_custom_private_guest_bootstraps_storage():
    before = (study.HERE.parent / "ag-init").read_bytes()
    sources = study.boot_sources()
    init = sources["ag-init"]
    assert (study.HERE.parent / "ag-init").read_bytes() == before
    assert b"--data-root" not in before and b"--data-root" in init
    assert b"cfg.cpuCount=8" in sources["boot.swift"]
    assert b"cfg.memorySize=8*1024*1024*1024" in sources["boot.swift"]
    assert b"init=/usr/sbin/ag-init" in init and b"os.getppid() == 1" in init
    assert b"DockerRootDir" in init and b"image content changed" in init
    shell = study.driver((study.HERE / "worker_count62.sh").read_bytes())
    assert b"--workers 8" in shell and b"--workers 4" not in shell
    assert shell.count(b"--allow-install-grader") == 1
    assert b"STORAGE81_ROUND" in shell and b"02-ram) slot=3" in shell
    for raw in (init, shell):
        subprocess.run(["bash", "-n"], input=raw, check=True)


@pytest.mark.skipif("AUTOGRADE_SOURCE_TEST_KITS" not in os.environ, reason="Use issued media")
def test_pinned_payload_contains_only_issued_tool_google_and_two_drivers(tmp_path):
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    tool = media / "Autograde-Station-R10.49.62/arm64"
    home = tmp_path.resolve() / "trial"
    manifest = study.stage(media, tool, home)
    assert manifest == study.stage(media, tool)
    entries = {name: pin for pin, name in (line.split("  ") for line in manifest.decode().splitlines())}
    assert entries == {
        study.vm.TOOL: study.vm.TOOL_PIN,
        "Autograde-Classroom-R10.49.62-google-ubuntu-arm64.zip": study.review.CLASSROOM,
        "worker_count62_child.py": study.worker.CHILD,
        "fast_update_trial": "61ab807a000a6d05cefe3883e0141c01ba8b9cb9da5e850dc3e273339c3c49fb",
    }
    with tarfile.open(home / "input.tar") as archive:
        assert archive.getnames() == [*entries, "SHA256SUMS"]
        for name, pin in entries.items():
            assert sha256(archive.extractfile(name).read()).hexdigest() == pin
        assert archive.extractfile("SHA256SUMS").read() == manifest
    with pytest.raises(FileExistsError):
        study.stage(media, tool, home)


@pytest.mark.parametrize("key,value,index", [
    ("data_device", "254:0", 2), ("disk_device", "0:5", 1), ("capacity_bytes", None, 2),
    ("capacity_bytes", study.CAP + 4096, 3), ("data_fs", "ext4", 2), ("data_fs", "tmpfs", 4),
    ("case_tmpfs", False, 1), ("root_read_only_overlay", 1, 2), ("service_database_on_disk", False, 3),
    ("request_read_only_on_disk", False, 4), ("container_metadata_observed", 0, 2),
    ("snapshots", None, 1), ("image_verified", False, 4), ("vda_written_bytes", -1, 2),
    ("tmpfs_free_bytes", 0, 3), ("tmpfs_free_bytes", study.CAP, 3),
    ("docker_root_bytes", study.CAP, 2), ("snapshotter", "other", 1),
    ("image_config_and_layer_bytes", 45093781, 2), ("snapshots", 3, 1),
])
def test_device_and_isolation_checks_reject_mismatch(key, value, index):
    row = storage(index)
    row[key] = value
    with pytest.raises(ValueError):
        study.validate_storage(row, index)


@pytest.mark.parametrize("fault", ["limit", "results", "oom", "fingerprint", "version", "incomplete", "claim"])
def test_publish_rejects_inconsistent_runs_and_keeps_evidence(tmp_path, fault):
    home = tmp_path.resolve()
    args = guest(home, fault=fault)
    raw = (home / "report.raw").read_bytes()
    with pytest.raises(ValueError):
        study.verify(*args, publish=True)
    assert not (home / "observations").exists() and (home / "report.raw").read_bytes() == raw


@pytest.mark.parametrize("old,new", [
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
    assert len(reports) == 6 and "02-ram.storage.json" in reports
    with pytest.raises(ValueError):
        study.verify(*args, publish=True)
    assert not (home / "observations").exists()


def test_verified_observations_recheck_and_tampering_is_preserved(tmp_path):
    home = tmp_path.resolve()
    args = guest(home)
    result = study.verify(*args, publish=True)
    assert result == study.verify(*args)
    assert len(result["observations"]) == 12 and result["measurements_verified"]
    assert result["virtual_machine"] and not result["field_acceptance"] and not result["production_approved"]
    docs = home / "observations"
    report = study.summarize(docs)
    assert set(report["median_of_two"]) == {"ext4", "tmpfs"}
    assert report["storage_study_only"] and not report["production_approved"] and not report["field_acceptance"]
    proof = docs / "03-ram.storage.json"
    data = json.loads(proof.read_bytes())
    data["data_device"] = data["disk_device"]
    proof.write_bytes(study.worker.encode(data))
    with pytest.raises(ValueError):
        study.summarize(docs)
    with pytest.raises(ValueError):
        study.verify(*args)
    assert proof.read_bytes() == study.worker.encode(data)
