"""Appended to the isolated boot controller. Never use on a host."""
from io import BytesIO

VAULT = HOME / "transfer"
DATA = ROOT / "data"
REF = VAULT / "reference"
HANDOVER = HOME / ".boot-lesson.json"
CLI = ROOT / "source/scripts/deploy/deploy.py"
PY = "/usr/bin/python3.12"
CHECKER = HOME / "Autograde-Transfer.pyz"


def control(action, *extra):
    command = (*USER, PY, "-ESB", CLI, action, "--profile", ROOT / "deployment.json", *extra)
    result = json.loads(run(*command, report=True).splitlines()[-1])
    assert result["ok"] is True
    return result["result"]


def check(phase, archive, pin, previous=None, *, expect=None):
    report = VAULT / (phase + ".json")
    args = [*USER, PY, "-ISB", CHECKER, phase, "--root", ROOT,
            "--archive", archive, "--sha256", pin, "--report", report]
    if previous:
        name, receipt = previous
        args += ["--previous", VAULT / (name + ".json"), "--previous-sha256", receipt]
    if phase == "target":
        args += ["--reference", REF]
    reply = json.loads(run(*args, deny=bool(expect), report=True))
    if expect:
        assert not reply["ok"] and reply["error"] == expect and not report.exists(), reply.get("error")
        mark("blocked-" + expect)
        return
    assert reply["ok"] is True and not reply["production_approved"] and not reply["running"]
    assert reply["phase"] == phase and reply["release"] == "6e6e9655ee88" and reply["edition"] == "standard"
    assert reply["counts"] == {"published": 1, "results": 1, "receipts": 1}, reply["counts"]
    assert report.stat().st_mode & 0o777 == 0o600 and report.stat().st_uid == 1000
    assert sha256(report.read_bytes()).hexdigest() == reply["report_sha256"]
    mark("checked-" + phase)
    return phase, reply["report_sha256"]


def stop():
    system("disable", "--now", UNIT)
    assert show("ActiveState") == "inactive" and show("Result") == "success" and show("MainPID") == "0"
    assert show("UnitFileState") == "disabled" and not control("status")["running"]
    assert not run("docker", "ps", "-aq")
    mark("stopped")


def backup():
    result = control("backup", "--destination", VAULT)
    archive = Path(result["archive"])
    pin = result["sha256"]
    assert result["backup"] == "completed" and archive.parent == VAULT
    assert sha256(archive.read_bytes()).hexdigest() == pin
    return archive, pin


def first():
    install()
    stop()
    archive, pin = backup()
    system("enable", UNIT)
    check("source", archive, pin, expect="service")
    system("disable", UNIT)
    check("source", archive, "0" * 64, expect="archive")
    _, proof = check("source", archive, pin)
    # The synthetic PIN does not appear in the public result or serial log.
    data = BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as t:
        for obj, name in ((archive, "archive.tar.gz"), (VAULT / "source.json", "source.json"),
                          (HANDOVER, "lesson.json"), (DATA, "reference")):
            t.add(obj, arcname=name)
    payload = data.getvalue()
    assert 0 < len(payload) < 31 << 20
    with DISK.open("r+b", buffering=0) as out:
        out.seek(1 << 20)
        assert out.write(payload) == len(payload)
        os.fsync(out.fileno())
    mark("sealed")
    return dict(length=len(payload), transfer=sha256(payload).hexdigest(), archive=pin, proof=proof)


def second_host():
    write_input()
    assert not ROOT.exists() and not SETTINGS.exists() and not HANDOVER.exists()
    response = run(*USER, PY, "-ISB", "boot_candidate.py", timeout=1050, report=True)
    assert json.loads(response)["installed"] and not any(DATA.iterdir())
    assert control("status")["restore_pending"]
    mark("pending")
    # Extract as the unprivileged guest account below its fresh private path.
    script = """import os,tarfile
from pathlib import Path
os.umask(0o077)
with tarfile.open('transfer.tar.gz', 'r:gz') as t:
    files = t.getmembers()
    assert len(files) <= 5000 and sum(m.size for m in files) < (64 << 20)
    assert len(set(m.name for m in files)) == len(files)
    for m in files:
        p = Path(m.name)
        assert m.isdir() or m.isreg()
        assert p.as_posix()==m.name and '..' not in p.parts and p.parts[0] in ('archive.tar.gz','source.json','lesson.json','reference')
    t.extractall('transfer', filter='data')
Path('transfer/lesson.json').rename('.boot-lesson.json')
"""
    run(*USER, PY, "-ISB", "-c", script, report=True)
    archive = VAULT / "archive.tar.gz"
    pin = PRIOR["archive"]
    previous = ("source", PRIOR["proof"])
    assert sha256(archive.read_bytes()).hexdigest() == pin
    check("target", archive, pin, ("source", "f" * 64), expect="report")
    from datetime import datetime
    marker = REF / ".operations/backup-status.json"
    original = marker.read_bytes()
    stamp = json.loads(original)
    # Check a future marker explicitly, then leave both OS clocks untouched.
    marker.write_text(json.dumps(dict(stamp, last_success_at="2999-12-31T23:59:59Z")))
    check("target", archive, pin, previous, expect="clock")
    marker.write_bytes(original)
    delay = datetime.fromisoformat(stamp["last_success_at"]).timestamp() - time.time()
    assert delay < 120
    if delay > 0:
        print("Waiting for the offline clock", round(delay), flush=True)
        time.sleep(delay + 1)
    extra = REF / "unexpected"
    run(*USER, "/usr/bin/touch", extra)
    check("target", archive, pin, previous, expect="copy")
    extra.unlink()
    receipt = check("target", archive, pin, previous)
    assert not any(DATA.iterdir()) and control("status")["restore_pending"]
    restored = control("restore", "--archive", archive, "--sha256", pin, "--compare-data-root", REF)
    assert restored["restored"] and not restored["started"]
    mark("restored")
    check("restored", archive, pin, receipt)
    configure("dedicated")
    system("enable", "--now", UNIT)
    health("dedicated")
    mark("ready")
    lesson("after")
    assert not HANDOVER.exists()
    stop()
    replacement, new_pin = backup()
    assert new_pin != pin and replacement != archive and sha256(archive.read_bytes()).hexdigest() == pin
    verify = json.loads(run(*USER, ROOT / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli",
                            "verify-backup", replacement, "--sha256", new_pin, report=True))
    assert verify["ok"] and verify["result"]["checks"]["submission_receipts"] == 2
    mark("backed-up")
    return dict(transfer=PINS["transfer.tar.gz"], checked_receipts=2)


def move():
    assert __debug__ and globals().get("QA_ONLY") and isinstance(PINS, dict)
    assert os.getuid() == 0 and os.getppid() == 1 and Path("/proc/1/comm").read_text().strip() == "systemd"
    assert "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
    assert 'VERSION_ID="24.04"' in Path("/etc/os-release").read_text()
    assert Path("/sys/class/block/vdc/ro").read_text().strip() == "1" and DISK.is_block_device()
    os.umask(0o077)
    VAULT.mkdir(mode=0o700)
    os.chown(VAULT, 1000, 1000)
    fields = second_host() if PRIOR else first()
    for name, path in (("boot", Path("/proc/sys/kernel/random/boot_id")), ("machine", Path("/etc/machine-id")),
                       ("cert", CERT)):
        fields[name] = sha256(path.read_bytes()).hexdigest()
    fields.update(score=100 if PRIOR else 60, docker=run("docker", "version", "--format", "{{.Server.Version}}"),
                  systemd=int(system("--version").split()[1]))
    raw = json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()
    assert len(raw) < 8192
    with DISK.open("r+b", buffering=0) as out:
        out.seek(8192)
        assert out.write(raw) == len(raw)
        os.fsync(out.fileno())
    os.sync()
    mark("proof-" + sha256(raw).hexdigest())


if __name__ == "__main__":
    move()
