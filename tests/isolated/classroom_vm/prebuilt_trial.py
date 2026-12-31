"""Inside an isolated Ubuntu amd64 reviewer only. stdout is a binary handoff."""
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def sums(folder):
    subprocess.run(["sha256sum", "--strict", "--status", "-c", "SHA256SUMS"], cwd=folder, check=True)


def originals(folder):
    result = {}
    for path in folder.iterdir():
        assert not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1
        with path.open("rb") as stream:
            result[path.name] = file_digest(stream, "sha256").hexdigest()
    return result


def guard_npm(work, env):
    # The installer deliberately clears environment variables. Pass the audit
    # destination as a fixed path in the wrapper and log no command arguments.
    real = shutil.which("npm")
    assert real and os.path.isabs(real)
    log = work / "calls"
    wrapper = work / "npm"
    wrapper.write_text(f"""#!/bin/sh
set -eu
case "$1" in
  --version) ;;
  ci) echo ci >>{shlex.quote(str(log))} ;;
  *) echo denied >>{shlex.quote(str(log))}; exit 88 ;;
esac
exec {shlex.quote(real)} "$@"
""")
    wrapper.chmod(0o700)
    env["PATH"] = str(work) + os.pathsep + env["PATH"]
    return log


def invoke(action, env, kit, output, *, reject=None):
    cmd = [sys.executable, "-ISB", "tool.pyz", action, "--kit", kit]
    if action == "compile":
        cmd.extend(["--output", output])
    before = set(Path("/tmp").iterdir())
    with subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as proc:
        try:
            raw, errors = proc.communicate(timeout=1800)
        except BaseException:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise
    clean = set(Path("/tmp").iterdir()) == before
    assert not errors and 0 < len(raw) < 4096 and raw.endswith(b"\n") and raw.count(b"\n") == 1
    row = json.loads(raw)
    assert raw == (json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n").encode()
    assert row["production_approved"] is False
    if reject:
        assert proc.returncode == 1 and row["ok"] is False and row["stage"] == reject
    else:
        assert proc.returncode == 0 and row["ok"] is True, (
            row.get("stage") if row.get("stage") in ("input", "node", "package", "target", "compile",
                                                    "http", "output") else "unexpected")
    assert clean, "cleanup"
    return row, raw


def main(edition, action):
    assert __debug__ and edition in ("standard", "google") and action in ("compile", "check")
    assert os.getuid() == os.geteuid() != 0 and sys.version_info[:2] == (3, 12)
    assert platform.machine() == "x86_64" and platform.freedesktop_os_release()["VERSION_ID"] == "24.04"
    assert {p.name for p in Path("/sys/class/net").iterdir() if p.is_dir() and int((p / "flags").read_text(), 16) & 1} == {"lo"}
    assert len(Path("/proc/net/route").read_text().splitlines()) == 1
    assert all(line.split()[-1] == "lo" for line in Path("/proc/net/ipv6_route").read_text().splitlines())
    assert not os.path.lexists("/var/run/docker.sock")
    os.umask(0o077)
    sums(".")
    original = Path("SHA256SUMS").read_bytes()
    env = dict(os.environ)
    supplier = action == "compile"
    payload = b""
    with TemporaryDirectory(dir="/tmp") as tmp:
        work = Path(tmp)
        kit, output = work / "kit", work / "portal.bin"
        kit.mkdir(mode=0o700)
        with ZipFile("classroom.zip") as archive:
            names = archive.namelist()
            assert len(set(names)) == len(names) == 6 and "START.html" in names
            assert all(Path(n).name == n and n not in ("", ".", "..") for n in names)
            assert sum(i.file_size for i in archive.infolist()) < 220 << 20
            archive.extractall(kit)
        sums(kit)
        initial = originals(kit)
        if not supplier:
            calls = guard_npm(work, env)
            # Mutate only the private unpacked test copy, never the input ZIP.
            help_file = kit / "START.html"
            content = help_file.read_bytes()
            try:
                help_file.write_bytes(bytes([content[0] ^ 1]) + content[1:])
                invoke("check", env, kit, output, reject="input")
                assert not calls.exists()
            finally:
                help_file.write_bytes(content)
            assert originals(kit) == initial
        row, raw = invoke(action, env, kit, output)
        assert originals(kit) == initial
        if supplier:
            assert output.is_file() and not output.is_symlink() and 0 < output.stat().st_size <= 64 << 20
            payload = output.read_bytes()
            assert sha256(payload).hexdigest() == row["payload_sha256"]
        else:
            assert calls.read_text().splitlines() == ["ci"] and not output.exists()
            assert not os.path.lexists("/var/run/docker.sock")
            invoke("install", env, kit, output, reject="target")
            assert calls.read_text().splitlines() == ["ci"] and originals(kit) == initial
        assert re.fullmatch("[0-9a-f]{64}", row["payload_sha256"])
        expected = dict(ok=True, release="7b9bba1fb0d4", edition=edition, arch="amd64",
                        node="v26.15.1", npm="11.21.3", action=action, status="compiled" if supplier else "verified",
                        payload_sha256=row["payload_sha256"], temporary_removed=True, compiled_here=supplier,
                        production_approved=False, service_started=False, grading_verified=False,
                        http=dict(health=True, instructor=True, student=True, classroom=True, assets=True, headers=True))
        assert json.dumps(row, sort_keys=True) == json.dumps(expected, sort_keys=True)
        sums(kit)
    assert not os.path.lexists(tmp) and Path("SHA256SUMS").read_bytes() == original
    sums(".")
    sys.stdout.buffer.write(raw)
    sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit(2)
    main(*sys.argv[1:])
