"""Check both offline builds and one simulated worker signal with Python 3.12 -ISB.

Supply --media and --assist. For a run add --work BUILDER --node NODE_TGZ
and optionally --output NEW.json. Use --verify NEW.json for a Docker-free replay.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_course_x86 as trial
from install_assist_guest import NPM
from scripts.build_course_install_assist import build, NAME
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

ERROR = "Review Ubuntu amd64 build-check inputs and results."
START = """umask 077
tar -xf - --no-same-owner
sha256sum --strict --status -c SHA256SUMS
mkdir node
tar -xzf node.tgz --no-same-owner --strip-components=1 -C node
export PATH="$PWD/node/bin:$PATH"
python3.12 -ISB check.py"""
GUEST = r'''
import json, os, platform, shlex, shutil, subprocess, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

assert os.getuid() == os.geteuid() == 1000 and Path.cwd() == Path.home()
assert platform.machine() == "x86_64" and platform.freedesktop_os_release()["VERSION_ID"] == "24.04"
assert {p.name for p in Path("/sys/class/net").iterdir() if p.is_dir() and int((p/"flags").read_text(),16)&1} == {"lo"}
assert len(Path("/proc/net/route").read_text().splitlines()) == 1
assert all(row.split()[-1] == "lo" for row in Path("/proc/net/ipv6_route").read_text().splitlines())
assert not os.path.lexists("/var/run/docker.sock")
assert subprocess.check_output(["node", "--version"]).strip() == b"v24.18.0"
assert subprocess.check_output(["node", "-p", "process.arch"]).strip() == b"x64"
assert subprocess.check_output(["npm", "--version"]).strip() == b"11.16.0"
events = []

def probe(edition, folder, failure):
    with TemporaryDirectory() as tmp:
        env = dict(os.environ, TMPDIR=tmp)
        if failure:
            fixture = Path(tmp)/"bin"
            fixture.mkdir(mode=0o700)
            wrapper = fixture/"npm"
            wrapper.write_text(Path("wrapper").read_text().replace("@NPM@", shlex.quote(shutil.which("npm"))))
            wrapper.chmod(0o700)
            env["PATH"] = str(fixture) + os.pathsep + env["PATH"]
        job = subprocess.run([sys.executable, "-ISB", "Autograde-Install-Assist.pyz", "build-check",
                              "--kit", folder, "--json"], env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=1200)
        assert not job.stderr and b"QA_PRIVATE_MOCK" not in job.stdout and len(job.stdout) < 4096
        reply = json.loads(job.stdout)
        assert reply["ok"] is (not failure) and job.returncode == int(failure), (edition, reply.get("code"))
        assert reply["schema"] == "autograde.install-assist.v1" and reply["action"] == "build-check"
        assert reply["production_approved"] is False and reply["release"] == RELEASE
        assert reply["message"] and ("SIGSEGV" in reply["message"]) is failure
        assert sorted(os.listdir(tmp)) == (["bin"] if failure else [])
        events.append([edition, reply["stage"], reply["code"]])

for edition in ("standard", "google"):
    archive, = Path.cwd().glob("Autograde-Classroom-*-"+edition+"-amd64.zip")
    with TemporaryDirectory() as kit, ZipFile(archive) as z:
        z.extractall(kit)
        subprocess.run(["sha256sum", "--strict", "--status", "-c", "SHA256SUMS"], cwd=kit, check=True)
        if edition == "standard":
            probe(edition, kit, True)
        probe(edition, kit, False)
        subprocess.run(["sha256sum", "--strict", "--status", "-c", "SHA256SUMS"], cwd=kit, check=True)
subprocess.run(["sha256sum", "--strict", "--status", "-c", "SHA256SUMS"], check=True)
print(json.dumps(events))
'''


def feed(pipe, media, rows, files, pins):
    with tarfile.open(mode="w|", fileobj=pipe) as tar:
        def add(name, stream):
            part = tarfile.TarInfo(name)
            part.mode, part.size = 0o600, stream.getbuffer().nbytes
            stream.seek(0)
            tar.addfile(part, stream)

        for edition, row in rows.items():
            with BytesIO() as stream:
                actual = trial.kits.assemble(media, edition, "amd64", stream, release=trial.COURSE)
                _require(actual == row and sha256(stream.getbuffer()).hexdigest() == row["sha256"], ERROR)
                add(row["name"], stream)
        for name, data in files.items():
            add(name, BytesIO(data))
        add("SHA256SUMS", BytesIO("".join(f"{pin}  {name}\n" for name, pin in pins.items()).encode()))


def exercise(media, assist, work=None, node=None, output=None, verify=None):
    runner = trial.runner
    runner.check_profile()
    rows = trial.catalog(media)
    files = {NAME: _read(assist, 4 << 20), "wrapper": NPM.encode(),
             "check.py": (f"RELEASE = {trial.COURSE!r}\n" + GUEST).encode()}
    _require(files[NAME] == build(media), ERROR)
    pins = {row["name"]: row["sha256"] for row in rows.values()}
    pins.update({name: sha256(data).hexdigest() for name, data in files.items()})
    pins["node.tgz"] = runner.NODE_PIN
    events = [["standard", "web_build", "web_signal"], ["standard", "build-check", "built"],
              ["google", "build-check", "built"]]
    report = dict(passed=True, release=trial.COURSE, production_approved=False, ubuntu="24.04", arch="amd64",
                  emulated=True, node="24.18.0", npm="11.16.0", isolated_container=True, network="none",
                  host_mounts=False, host_docker_socket=False, temporary_container_removed=True,
                  installed=False, grading_verified=False, synthetic_signal="SIGSEGV", diagnostic_canary_absent=True,
                  events=events, inputs_sha256=pins, start_sha256=sha256(START.encode()).hexdigest())
    record = (json.dumps(report, indent=2, sort_keys=True)+"\n").encode()
    if verify:
        _require(_read(verify, 8192) == record, ERROR)
        return record
    if output:
        _require(not os.path.lexists(output) and output.parent.resolve(strict=True) == output.parent
                 and not output.is_relative_to(media) and not output.is_relative_to(work), ERROR)
    runner.check_runtime(node)
    files["node.tgz"] = _read(node, runner.NODE_SIZE)
    _require(sha256(files["node.tgz"]).hexdigest() == runner.NODE_PIN, ERROR)
    identity = runner.profile.trusted(work)
    engine = runner.profile.engine
    host = engine.Engine(engine.stamp(work), "amd64")
    with host.container(engine.image(work, host), "bash", "-ec", START) as item:
        with subprocess.Popen([*host.command, "start", "-ai", item], env=host.env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                feed(child.stdin, media, rows, files, pins)
                raw, _ = child.communicate(timeout=3700)
            except BaseException:
                child.kill()
                child.wait()
                raise
        _require(child.returncode == 0 and 0 < len(raw) < 4096 and json.loads(raw) == events, ERROR)
    _require(identity == runner.profile.trusted(work) and files[NAME] == _read(assist, 4 << 20), ERROR)
    if output:
        _write(output, record)
    return record


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    for arg in ("media", "assist", "work", "node", "output", "verify"):
        cli.add_argument("--"+arg, type=_cli_path, required=arg in ("media", "assist"))
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0
            and ((args.verify and not (args.node or args.work or args.output))
                 or (not args.verify and args.node and args.work))):
        cli.error("Use python3.12 -ISB with --verify PATH or both --node and --work.")
    os.umask(0o077)
    sys.stdout.buffer.write(exercise(**vars(args)))
