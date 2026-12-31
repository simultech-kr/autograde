"""Check the shipping preflight in clean Ubuntu VMs, with and without the system bus."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import first_x86_payload as x86
from scripts import build_first_class_intake as kit
from scripts.delivery_signature.verify import _unique
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require

ERROR = "설치 전 진단에서 시스템 D-Bus 경계와 실행 계정을 확인하세요."
DISK = x86.amd.boot.SIZE
CASE = r'''
import json, os, subprocess, tarfile
from pathlib import Path
from hashlib import sha256
assert QA_ONLY and os.getuid() == 0 and os.uname().machine == "x86_64"
with tarfile.open("/dev/vdc", "r|") as t:
    assert t.next().name == "controller.py"
    item = t.next()
    assert item.name == "ubuntu_course_preflight.py" and item.isreg() and 0 < item.size <= 32768
    probe = t.extractfile(item).read()
    assert sha256(probe).hexdigest() == PIN and t.next() is None
path = Path("/opt/ubuntu_course_preflight.py")
with path.open("xb") as f:
    f.write(probe)
path.chmod(0o644)
command = ["/usr/sbin/runuser", "-u", "ubuntu", "--", "/usr/bin/env", "-i", "HOME=/home/ubuntu",
           "USER=ubuntu", "LANG=C.UTF-8", "PATH=/opt/node/bin:/usr/bin:/bin:/usr/sbin:/sbin",
           "/usr/bin/python3.12", "-ISB", str(path), "--json"]
def inspect():
    result = subprocess.run(command, cwd="/home/ubuntu", timeout=120, capture_output=True, stdin=subprocess.DEVNULL)
    assert not result.stderr and value.strip() not in result.stdout
    assert sha256(value.strip()).hexdigest().encode() not in result.stdout
    return result.returncode, json.loads(result.stdout)


# Only the one-shot VM fixture has an empty ID initialized with a private umask.
import stat
with open("/etc/machine-id", "rb", opener=lambda n, f: os.open(n, f | os.O_NOFOLLOW)) as fd:
    info = os.fstat(fd.fileno())
    assert stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink == 1
    assert stat.S_IMODE(info.st_mode) == 0o600
    value = fd.read(34)
    assert len(value) == 33 and value[-1:] == bytes([10]) and int(value[:32], 16)
    denied, first = inspect()
    assert denied == 1 and first["ok"] is False
    errors = [r["id"] for r in first["checks"] if r["status"] == "blocked"]
    assert "machine_id" in errors
    os.fchmod(fd.fileno(), 0o444)
code, report = inspect()
record = dict(probe=PIN, code=code, socket=Path("/run/dbus/system_bus_socket").is_socket(),
              boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(), report=report, initial=sorted(errors))
data = json.dumps(record, sort_keys=True, ensure_ascii=False).encode()
assert len(data) < 16384
with open("/dev/vdb", "r+b", buffering=0) as f:
    f.seek(8192)
    assert f.write(data) == len(data)
    os.fsync(f.fileno())
print("[preflight] " + sha256(data).hexdigest(), flush=True)
'''


def run_guest(work, folder, builder, node, probe, bus):
    folder.mkdir(mode=0o700)
    controller = (f'PIN = "{sha256(probe).hexdigest()}"\n' + CASE).encode()
    x86.amd.boot.package({"controller.py": controller, kit.PROBE: probe}, folder)
    seed = folder / "seed"
    seed.mkdir(mode=0o700)
    disk = seed / "report.raw"
    (folder / "report.raw").rename(disk)
    for name, data in builder.items():
        x86._write(folder / name, data)
    paths = [folder / name for name in builder] + [folder / "input.tar", disk]
    payload = x86.amd.boot.vm.checked(node, x86.runtime.NODE_PIN, x86.runtime.NODE_SIZE)
    x86._write(folder / "node.tgz", payload)
    paths.append(folder / "node.tgz")

    def pins():
        return [sha256(_read(p, 128 << 20)).hexdigest() for p in paths]

    before = pins()
    launch = x86.system if bus else x86.runtime.profile.engine.system
    print(folder.name, flush=True)
    launch(work, folder, paths)
    raw = _read(folder / "report.raw", DISK)
    console = _read(folder / "guest.log", 2 << 20)
    data = raw[8192:].rstrip(b"\0")
    _require(pins() == before and raw == _read(disk, DISK)[:8192] + data.ljust(DISK - 8192, b"\0")
             and console.splitlines().count(b"[preflight] " + sha256(data).hexdigest().encode()) == 1
             and b"Power down" in console and b"Traceback" not in console, ERROR)
    return json.loads(data, object_pairs_hook=_unique)


def validate(item, pin, bus):
    report = item["report"]
    statuses = {row["id"]: row["status"] for row in report["checks"]}
    required = set("os cpu account python system_bus machine_id git nginx openssl node npm docker port_18080 port_18081 "
                   "port_18082 space temporary".split())
    _require(set(statuses) == required and len(statuses) == len(report["checks"]) and report["ok"] is bus
             and item["initial"] == (["machine_id"] if bus else ["machine_id", "system_bus"])
             and item["socket"] is bus and item["probe"] == pin and type(item["code"]) is int
             and item["code"] == int(not bus) and report["arch"] == "amd64" and report["release"] == kit.FIRST_CLASS
             and report["edition"] is None and all(report[key] is False for key in
             ("production_approved", "archive_matched", "publisher_verified", "grading_verified")), ERROR)
    for row in report["checks"]:
        if row["id"] == "system_bus" and not bus:
            _require(row["status"] == "blocked" and "D-Bus" in row["action"], ERROR)
        elif row["id"] in ("space", "temporary"):
            _require(row["status"] in ("pass", "warning"), ERROR)
        else:
            _require(row["status"] == "pass" and not row["action"], ERROR)
    return dict(system_bus=bus, blocked_before_fix=item["initial"], machine_id=statuses["machine_id"],
                status=statuses["system_bus"], account=statuses["account"],
                exit=item["code"], checks=len(statuses),
                warnings=sorted(key for key, status in statuses.items() if status == "warning"))


def replay(output, pin, catalog):
    """Validate compact evidence without bringing up the builder again."""
    _require(output.resolve(strict=True) == output
             and set(os.listdir(output)) == {"summary.json", "verified.json"}, ERROR)
    raw = _read(output / "verified.json", 8192)
    record = json.loads(raw, object_pairs_hook=_unique)
    size = record["temporary_file_bytes"]
    _require(type(size) is int and 2 * x86.runtime.NODE_SIZE < size < 2 * x86.runtime.NODE_SIZE + (6 << 20), ERROR)
    cases = []
    for index, bus in enumerate((False, True)):
        warnings = record["cases"][index]["warnings"]
        _require(warnings in ([], ["space"], ["temporary"], ["space", "temporary"]), ERROR)
        cases.append(dict(system_bus=bus, status="pass" if bus else "blocked",
                          blocked_before_fix=["machine_id"] if bus else ["machine_id", "system_bus"],
                          machine_id="pass", account="pass", exit=int(not bus), checks=17, warnings=warnings))
    expected = dict(passed=True, production_approved=False, probe_sha256=pin, kit=catalog,
                    architecture="amd64", cases=cases, temporary_file_bytes=size)
    summary = x86.move.encode(dict(expected, scratch_removed=True))
    _require(raw == x86.move.encode(expected) and _read(output / "summary.json", 8192) == summary, ERROR)
    print(summary.decode(), end="")


def run(media, output, work, node):
    _require(media.resolve(strict=True) == media and output.resolve() == output
             and work.resolve(strict=True) == work and node.resolve(strict=True) == node
             and all(not d.is_relative_to(output) and not output.is_relative_to(d) for d in (work, media, node)), ERROR)
    digest = kit.publish(media, media / kit.FOLDER, verify=True)
    probe = _read(media / kit.FOLDER / kit.PROBE, 32768)
    pin = sha256(probe).hexdigest()
    if (output / "summary.json").is_file() and not any(output.glob("pending-*.json")):
        return replay(output, pin, digest["sha256sums"])
    builder = x86.machine()
    builder["assemble"] = x86.amd.change(builder["assemble"], b"-m 4864", b"-m 1280")
    x86.runtime.check_runtime(node)
    key = sha256(x86.move.encode([x86.move.hashes(builder), x86.runtime.NODE_PIN, x86.BUS, CASE, str(work), pin])).hexdigest()
    with stable_run.attempt(output, media, retry_key=key) as (scratch, proof):
        if scratch is not None:
            identity = x86.runtime.profile.trusted(work)
            rows = []
            for bus in (False, True):
                row = run_guest(work, scratch / ("ready" if bus else "minimal"), builder, node, probe, bus)
                validate(row, pin, bus)
                rows.append(row)
            _require(kit.publish(media, media / kit.FOLDER, verify=True) == digest
                     and x86.runtime.profile.trusted(work) == identity and rows[0]["boot"] != rows[1]["boot"], ERROR)
            proof.update(passed=True, production_approved=False, probe_sha256=pin, kit=digest["sha256sums"],
                         architecture="amd64", cases=[validate(row, pin, bool(i)) for i, row in enumerate(rows)],
                         temporary_file_bytes=sum(f.stat().st_size for f in scratch.rglob("*") if f.is_file()))
    replay(output, pin, digest["sha256sums"])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("media", "output", "work", "node"):
        cli.add_argument("--" + arg, type=_cli_path, required=True)
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, ERROR)
    os.umask(0o077)
    run(**vars(cli.parse_args()))
