"""Replay synthetic receipts only. Never create a guest or start a service."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import pytest

if os.name != "posix":
    pytest.skip("Ubuntu trial host requires POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import field_engine as host
finally:
    sys.path[:] = original


def example():
    engine = dict(systemd=255, docker="29.1.3", cpu="arm64", operator_uid=1000, docker_group=False,
                  private_mount=True, mount_type="tmpfs", mount_bytes=1536 << 20, socket_mode="0660",
                  default_socket_preserved=True, service_start_rejected=True, orphan_containers=0,
                  runtime_removed=True, network_interfaces=["lo"], statuses=["needs_grader", "installed", "passed", "ready"],
                  run_host="unix:///run/autograde-grader/docker.sock")
    reports = {}
    for edition in ("standard", "google"):
        raw = (ROOT / "docs/testing/assets/seat116/arm64" / edition / "summary.json").read_bytes()
        reports[edition] = dict(json.loads(raw), engine_sha256=host.ENGINE)
    hashes = {ed: host.digests(host.report_files(ed, row)) for ed, row in reports.items()}
    return dict(engine=engine, reports=reports, files=hashes, inputs=dict(host.PINS))


def events(data):
    return ["isolated", "refused", "started", "needs_grader", "installed", "passed", "ready", "run-confirmed",
            "standard trial", "standard verified", "google trial", "google verified", "stopped",
            "receipt " + sha256(data).hexdigest()]


def test_only_the_expected_builder_inputs_are_accepted():
    assert sha256(host.build.bundle()).hexdigest() == host.ENGINE
    assert host.GUEST == sha256((host.HERE / "field_engine_guest.py").read_bytes()).hexdigest()
    template = host.sources()
    assert b"truncate -s 16G root.img" in template["assemble"]
    assert b"iproute2 systemd " in template["prepare.sh"]
    assert b"TimeoutStartSec=1300" in template["engine-unit83.service"]
    compile(template["engine-unit83.py"], "field_engine_guest", "exec")
    assert host.ENGINE.encode() in template["engine-unit83.py"]


@pytest.mark.parametrize("name", [b"/root.img", b"/Image", b"/input.tar", b"/boot", b"/report.raw", b"/other"])
def test_busy_trial_never_retires_images(monkeypatch, tmp_path, name):
    monkeypatch.setattr(host.verified_builds, "_open_names", lambda p: {b"", b"/node.tgz", name})
    with pytest.raises(host.verified_builds.StillOpen):
        host.idle_images(tmp_path)


def test_only_directory_and_already_unlinked_input_can_remain(monkeypatch, tmp_path):
    monkeypatch.setattr(host.verified_builds, "_open_names", lambda p: {b"", b"/node.tgz"})
    host.idle_images(tmp_path)
    (tmp_path / "node.tgz").write_text("retained")
    with pytest.raises(host.verified_builds.StillOpen):
        host.idle_images(tmp_path)


@pytest.mark.parametrize("key,invalid", [
    ("cpu", "amd64"), ("docker", "28.0.0"), ("mount_bytes", True), ("mount_type", "ext4"),
    ("socket_mode", "0666"), ("private_mount", 1), ("operator_uid", 0),
    ("docker_group", True), ("default_socket_preserved", False), ("service_start_rejected", False),
    ("orphan_containers", 1), ("runtime_removed", False), ("run_host", "unix:///var/run/docker.sock"),
    ("network_interfaces", ["lo", "extra"]), ("statuses", ["ready"]), ("extra", 1),
])
def test_rejects_invalid_lifecycle_even_with_matching_hash(key, invalid):
    row = example()
    row["engine"][key] = invalid
    data = host.compact(row)
    with pytest.raises(ValueError):
        host.checked_record(data, events(data))


@pytest.mark.parametrize("kind", ["events", "receipt", "file", "worker", "checker", "source", "end", "spare"])
def test_rejects_changed_delivery_or_lost_shutdown_evidence(kind, tmp_path):
    base = tmp_path.resolve()
    row = example()
    if kind == "worker":
        row["reports"]["google"]["trial"]["worker_count"] = 4
    if kind == "file":
        row["files"]["google"]["RESULT.html"] = row["files"]["standard"]["RESULT.html"]
    if kind == "source":
        row["inputs"][host.build.TOOL] = "a" * 64
    if kind == "checker":
        row["reports"]["standard"]["kit_sha256"] = "b" * 64
    data = host.compact(row)
    entries = events(data)
    if kind == "receipt":
        entries[-1] = "receipt " + "d" * 64
    if kind == "events":
        entries.remove("stopped")
    console = ["[FIELD] " + label for label in entries] + ["VZ OK", "HALT" if kind == "end" else "STOP"]
    log = base / "guest.log"
    log.write_text("\n".join(console))
    disk = base / "report.raw"
    disk.write_bytes((host.HEADER.ljust(512, b"\0") + data).ljust(host.SIZE, b"\0"))
    if kind == "spare":
        with disk.open("ab") as stream:
            stream.write(b"\0")
    with pytest.raises(ValueError):
        host.collect(disk, log, base / "reports")
    assert not (base / "reports").exists()


def test_collect_and_replay_include_both_reports_and_exclude_raw_log(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    data = host.compact(example())
    console = ["ignored"] + ["[FIELD] " + e for e in events(data)] + ["VZ OK", "STOP"]
    log, disk, out = base / "guest.log", base / "report.raw", base / "reports"
    log.write_text("\r\n".join(console))
    disk.write_bytes((host.HEADER.ljust(512, b"\0") + data).ljust(host.SIZE, b"\0"))
    record = host.collect(disk, log, out)
    assert record == host.verify(out) and not record["physical_hardware_verified"]
    assert not record["production_approved"] and "ignored" not in str(record)
    monkeypatch.setattr(host.verified_builds, "_open_names", lambda path: set())
    fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY)
    try:
        identity = host.arm._image_identity(fd, "report.raw")
        with pytest.raises(ValueError):
            host.release_report(base, fd, out, record, (0, 1, 2, 3))
        assert disk.exists()
        with disk.open("r+b") as writer:
            writer.write(b"X")
        with pytest.raises(ValueError):
            host.release_report(base, fd, out, record, host.arm._image_identity(fd, "report.raw"))
        assert disk.exists()
        disk.write_bytes((host.HEADER.ljust(512, b"\0") + data).ljust(host.SIZE, b"\0"))
        identity = host.arm._image_identity(fd, "report.raw")
        assert host.release_report(base, fd, out, record, identity) == host.SIZE
        assert not disk.exists() and record == host.verify(out)
    finally:
        os.close(fd)
    (out / "google" / "RESULT.html").write_bytes((out / "standard" / "RESULT.html").read_bytes())
    with pytest.raises(host.build.app.engine.Failure):
        host.verify(out)
