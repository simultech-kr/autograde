"""Execute solely inside the disposable non-root offline amd64 Ubuntu trial."""
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def sums(folder):
    subprocess.run(["sha256sum", "--strict", "--status", "-c", "SHA256SUMS"], cwd=folder, check=True)


def probe(kit, edition, failure):
    env = dict(os.environ)
    if failure:
        fixture = Path.cwd() / "fake"
        fixture.mkdir(mode=0o700)
        wrapper = fixture / "npm"
        wrapper.write_text(Path("wrapper").read_text().replace("@NPM@", shlex.quote(shutil.which("npm"))))
        wrapper.chmod(0o700)
        env["PATH"] = str(fixture) + os.pathsep + env["PATH"]
    previous = set(Path("/tmp").iterdir())
    job = subprocess.run([sys.executable, "-ISB", "Autograde-Build-Check.pyz", "--kit", kit, "--expect",
                          edition + "-amd64", "--json"], env=env, stdin=subprocess.DEVNULL,
                         capture_output=True, timeout=1200)
    assert set(Path("/tmp").iterdir()) == previous
    assert not job.stderr and b"QA_PRIVATE_MOCK" not in job.stdout and len(job.stdout) < 4096
    reply = json.loads(job.stdout)
    assert job.stdout == (json.dumps(reply, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
    assert reply["ok"] is (not failure) and job.returncode == int(failure), (
        reply["code"] if reply.get("code") in ("input", "node_runtime", "path", "receipt", "cleanup",
                                                "web_signal", "web_build_failed", "timeout") else "other")
    sums(kit)
    return reply


def main(edition, inject):
    assert os.getuid() == os.geteuid() == 1000 and Path.cwd() == Path.home()
    assert platform.machine() == "x86_64" and platform.freedesktop_os_release()["VERSION_ID"] == "24.04"
    assert {p.name for p in Path("/sys/class/net").iterdir() if p.is_dir() and int((p/"flags").read_text(),16)&1} == {"lo"}
    assert len(Path("/proc/net/route").read_text().splitlines()) == 1
    assert all(row.split()[-1] == "lo" for row in Path("/proc/net/ipv6_route").read_text().splitlines())
    assert not os.path.lexists("/var/run/docker.sock")
    assert subprocess.check_output(["node", "-p", "process.arch"]).strip() == b"x64"
    events = []
    with TemporaryDirectory() as folder, ZipFile("classroom.zip") as archive:
        assert len(archive.namelist()) == 6 and all(Path(p).name == p for p in archive.namelist())
        archive.extractall(folder)
        sums(folder)
        if inject:
            events.append(probe(folder, edition, True))
        events.append(probe(folder, edition, False))
    assert not os.path.lexists(folder)
    sums(".")
    print(json.dumps(events))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] == "yes")
