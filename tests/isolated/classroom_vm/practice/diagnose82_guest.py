"""Guest only. Run the issued .62 station and the separate diagnostic, never a real classroom."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

HOME = Path("/home/ubuntu")
STATION = HOME / "Autograde-Station-R10.49.62-ubuntu-arm64.pyz"
ZIP = HOME / "Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip"
TOOL = HOME / "Autograde-Diagnose-R10.49.62.pyz"
OUTPUT = HOME / "results/trial"
FILES = ("receipt.json", "verified.json", "RESULT.html", "summary.json")
SLOT = 128 << 10
SAFE = frozenset(("usage", "python", "target", "station", "paths", "media", "tools", "space", "qa", "ports",
                  "engine", "grader", "install", "restore", "trial", "receipt", "interrupted", "internal",
                  "server", "output", "cleanup", "needs_grader", "store", "timeout", "unknown",
                  "web_exit", "web_signal", "incomplete"))
STAGES = ("media", "verify_only", "preflight", "node", "rehearsal", "recheck", "diagnosis", "verified")


def unique(pairs):
    result = dict(pairs)
    assert len(result) == len(pairs)
    return result


def execute(*args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, check=True, capture_output=True, timeout=90).stdout.strip()


def send(payloads):
    # ag-init gives uid 1000 this one report disk. Never write to any existing slot.
    with open("/dev/vdb", "r+b", buffering=0) as disk:
        assert os.fstat(disk.fileno()).st_uid == 0
        assert disk.read(10).isdigit() and disk.seek(0, 2) == 4 << 20
        for index, (name, raw) in enumerate(payloads.items(), 1):
            assert 0 < len(raw) < SLOT and index < 32
            disk.seek(index * SLOT)
            assert disk.read(SLOT) == bytes(SLOT)
            disk.seek(index * SLOT)
            assert disk.write(raw) == len(raw)
            print(sha256(raw).hexdigest() + "  " + name, flush=True)
        os.fsync(disk.fileno())


def trial():
    phase = "environment"
    reports = {}

    def invoke(stage, expected, *args, failed=False):
        nonlocal phase
        phase = stage
        child = subprocess.run([sys.executable, "-ISB", *args, "--json"], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=2400 if stage == "diagnose" else 900)
        assert 0 < len(child.stdout) < SLOT
        row = json.loads(child.stdout, object_pairs_hook=unique)
        code = row.get("code")
        if child.returncode != int(failed) or row.get("ok") is not (not failed) or code != expected:
            location = row.get("stage")
            if stage in ("diagnose", "recheck") and location in STAGES:
                stage = location
            print("FAIL", stage, code if type(code) is str and code in SAFE else "unknown", flush=True)
            raise SystemExit(1)
        assert not child.stderr and row["production_approved"] is False
        reports[stage + ".json"] = child.stdout
        print("CHECK", stage, expected, flush=True)

    try:
        assert sys.platform == "linux" and os.uname().machine == "aarch64" and os.geteuid() == os.getuid() == 1000
        assert os.environ.get("AUTOGRADE_DIAGNOSE_VM") == "82" and Path.home() == Path.cwd() == HOME
        assert os.listdir("/sys/class/net") == ["lo"] and Path("/dev/vdb").is_block_device()
        assert Path("/dev/vdc").is_block_device() and os.environ.get("DOCKER_HOST") is None
        assert not execute("docker", "ps", "-aq") and not execute("docker", "image", "ls", "-q")
        assert execute("docker", "version", "--format", "{{.Server.Os}}/{{.Server.Arch}}") == b"linux/arm64"
        assert execute("node", "--version") == b"v26.15.1"
        print("OFFLINE arm64 linux/arm64 v26.15.1 Python", sys.version.split()[0], flush=True)
        invoke("original", "verified", STATION, "--server", ZIP, "--verify-only")
        invoke("missing", "needs_grader", STATION, "--server", ZIP, "--preflight", failed=True)
        phase = "extract"
        assert not execute("docker", "image", "ls", "-q") and not execute("docker", "ps", "-aq")
        kit = HOME / "classroom"
        kit.mkdir(mode=0o700)
        execute("unzip", "-q", ZIP, "-d", kit)
        for stage, code, command in (("grader", "verified", "--verify-only"), ("install", "installed", "--install-grader"),
                                     ("probe", "ready", "--check")):
            invoke(stage, code, kit / "check.py", command)
        invoke("ready", "ready", STATION, "--server", ZIP, "--preflight")
        phase = "output"
        OUTPUT.parent.mkdir(mode=0o700)
        invoke("diagnose", "passed", TOOL, "--station", STATION, "--server", ZIP, "--output", OUTPUT)
        phase = "diagnosis"
        record = OUTPUT / "diagnosis.json"
        assert {p.name for p in OUTPUT.iterdir()} == {"INDEX.html", "diagnosis.json", "rehearsal"}
        index = OUTPUT / "INDEX.html"
        assert index.resolve(strict=True) == index and index.is_file() and index.stat().st_nlink == 1
        assert 0 < index.stat().st_size < SLOT
        assert record.resolve(strict=True) == record and record.is_file() and record.stat().st_nlink == 1
        assert 0 < record.stat().st_size < SLOT
        reports["diagnosis.json"] = record.read_bytes()
        folder = OUTPUT / "rehearsal"
        invoke("verify", "rechecked", STATION, "--verify-result", folder)
        invoke("recheck", "passed", TOOL, "--station", STATION, "--server", ZIP, "--recheck", OUTPUT)
        phase = "files"
        assert {p.name for p in folder.iterdir()} == set(FILES)
        for name in FILES:
            path = folder / name
            assert path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
            reports[name] = path.read_bytes()
        phase = "clean"
        assert not execute("docker", "ps", "-aq") and execute("docker", "image", "ls", "-q")
        assert not any(Path("/tmp").glob("ag-*"))
        execute("sha256sum", "-c", "SHA256SUMS")
        phase = "transfer"
        send(reports)
        print("FINISHED", flush=True)
    except Exception:
        print("FAIL", phase, "invalid", flush=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12)):
        raise SystemExit(1)
    os.umask(0o077)
    trial()
