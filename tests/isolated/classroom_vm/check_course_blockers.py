"""Real installer preflight failures on a disposable, unprivileged Ubuntu x86-64 container."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_course_x86 as trial
from scripts import ubuntu_course_preflight as pre
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

# Only in a new private, networkless container. The listening socket has no client.
PROGRAM = b"""
import json, os, socket, subprocess, sys
from pathlib import Path
assert os.getuid() == os.geteuid() == 1000 and Path.cwd() == Path.home()
net = Path("/sys/class/net")
assert {p.name for p in net.iterdir() if p.is_dir() and int((p / "flags").read_text(), 16) & 1} == {"lo"}
assert len(Path("/proc/net/route").read_text().splitlines()) == 1
assert all(row.split()[-1] == "lo" for row in Path("/proc/net/ipv6_route").read_text().splitlines())
assert not os.path.lexists("/var/run/docker.sock")
archive, = Path("delivery").glob("*.zip")
cmd = [sys.executable, "-ISB", "ubuntu_course_preflight.py", "--archive", archive, "--json"]
def probe():
    result = subprocess.run(cmd, capture_output=True, timeout=60)
    assert result.returncode == 1 and not result.stderr
    return json.loads(result.stdout)
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 18082))
    sock.listen(1)
    original = probe()
alias = Path("other.zip")
alias.hardlink_to(archive)
linked = probe()
alias.unlink()
with archive.open("r+b") as f:
    f.seek(-1, 2)
    byte = f.read(1)
    f.seek(-1, 2)
    f.write(bytes([byte[0] ^ 1]))
changed = probe()
print(json.dumps([original,linked,changed]))
"""

ISSUE = "Ubuntu preflight did not distinguish a blocked host from a changed ZIP."


def exercise(media, work, output):
    runner = trial.runner
    runner.check_profile()
    before = runner.profile.trusted(work)
    engine = runner.profile.engine
    host = engine.Engine(engine.stamp(work), "amd64")
    files = _read(trial.ROOT / "scripts/ubuntu_course_preflight.py", 32768)
    row = trial.catalog(media)["standard"]
    _require(not output.exists() and output.parent.resolve(strict=True) == output.parent
             and not output.is_relative_to(media) and not output.is_relative_to(work), ISSUE)
    with host.container(engine.image(work, host), "bash", "-ec",
                        'umask 077; tar -xf - --no-same-owner; python3.12 -ISB check.py') as item:
        with BytesIO() as buffer:
            built = trial.kits.assemble(media, "standard", "amd64", buffer, release=trial.COURSE)
            _require(built == row and sha256(buffer.getbuffer()).hexdigest() == row["sha256"], ISSUE)
            buffer.seek(0)
            with subprocess.Popen([*host.command, "start", "-ai", item], env=host.env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
                with tarfile.open(fileobj=child.stdin, mode="w|") as bundle:
                    for name, body in (("delivery/" + row["name"], buffer),
                                       ("ubuntu_course_preflight.py", BytesIO(files)), ("check.py", BytesIO(PROGRAM))):
                        entry = tarfile.TarInfo(name)
                        entry.mode, entry.size = 0o600, body.getbuffer().nbytes
                        bundle.addfile(entry, body)
                try:
                    result, _ = child.communicate(timeout=210)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    raise
            _require(child.returncode == 0 and 0 < len(result) <= 32768, ISSUE)
            reports = json.loads(result)
    _require(len(reports) == 3 and before == runner.profile.trusted(work), ISSUE)
    observations = []
    for index, report in enumerate(reports):
        states = {record["id"]: record["status"] for record in report["checks"]}
        failures = ["node", "npm", "docker", "port_18082"] if index == 0 else ["archive", "node", "npm", "docker"]
        _require(len(states) == len(report["checks"]) == 16 and report["release"] == pre.RELEASE
                 and report["schema"] == "autograde.ubuntu-course-preflight.v1" and report["arch"] == "amd64"
                 and report["ok"] is False and report["production_approved"] is False
                 and report["publisher_verified"] is False and report["grading_verified"] is False
                 and report["archive_matched"] is (index == 0)
                 and report["edition"] == ("standard" if index == 0 else None)
                 and [name for name, status in states.items() if status != "pass"] == failures, ISSUE)
        observations.append(failures)
    data = dict(passed=True, production_approved=False, release=trial.COURSE, ubuntu="24.04", arch="amd64",
                isolated_container=True, network="none", host_docker_socket=False, temporary_container_removed=True,
                archive_sha256=row["sha256"], tool_sha256=sha256(files).hexdigest(),
                original=observations[0], hardlink=observations[1], one_byte_changed=observations[2])
    _write(output, (json.dumps(data, indent=2, sort_keys=True)+"\n").encode())
    print("Ubuntu preflight · no Docker socket · occupied port · hard link · changed byte verified")


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    for arg in ("media", "work", "output"):
        cli.add_argument("--"+arg, type=_cli_path, required=True)
    exercise(**vars(cli.parse_args()))
