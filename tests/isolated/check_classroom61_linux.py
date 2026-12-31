"""Check all four Ubuntu classroom archives on isolated Debian, without installing.

This is a portability, file-integrity and wrong-host test only. It does not
claim to exercise Ubuntu installation, a native CPU, or a nested Docker engine.
"""
from argparse import ArgumentParser
from hashlib import sha256
from inspect import getsource
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import build_classroom61, build_classroom62
from scripts.delivery_signature.verify import _regular
from scripts.maintenance.qa_run import attempt
from scripts.qa_files import _cli_path, _read, _require


def guest():
    """Only this function and the two byte streams are sent to the guest."""
    from hashlib import file_digest, sha256
    import json
    import os
    from pathlib import Path
    import platform
    import shutil
    import subprocess
    import sys
    from zipfile import ZIP_STORED, ZipFile

    os.umask(0o077)
    os.chdir("/tmp")
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    assert sys.version_info[:2] == (3, 12) and os.geteuid() == os.getuid() == 10001
    assert platform.freedesktop_os_release()["ID"] == "debian"
    assert os.statvfs("/").f_flag & os.ST_RDONLY and not Path("/var/run/docker.sock").exists()
    assert {p.parent.name for p in Path("/sys/class/net").glob("*/flags") if int(p.read_text(), 0) & 1} == {"lo"}
    spec = json.loads(sys.argv[1])
    assert spec["release"] in ("R10.49.61", "R10.49.62")
    target, edition = spec["target"], spec["edition"]
    cpu = target.split("-")[1]
    grader = f"grader/Autograde-Python-Grader-linux-{cpu}.pyz"
    expected = {"START.html", "check.py", "SHA256SUMS", "classroom/START.html", grader,
                "seats/PAIR.html", "seats/START.html", "seats/SHA256SUMS",
                "seats/Autograde-Seats-R10.49.61.pyz", f"server/Autograde-Compact-{edition}-{target}.zip",
                "server/Autograde-Setup.pyz", "server/Autograde-Operate.pyz", "server/NOTICES.txt",
                "server/OPERATE.html", "server/OPERATE.md", "server/README.md", "server/SHA256SUMS",
                "server/START.html", "server/review.json"}

    def receive(path, size, expected_pin):
        digest = sha256()
        with path.open("xb") as out:
            while size:
                block = sys.stdin.buffer.read(min(size, 1 << 20))
                assert block and out.write(block) == len(block)
                digest.update(block)
                size -= len(block)
        assert digest.hexdigest() == expected_pin

    archive, other = Path("kit.zip"), Path("other.pyz")
    receive(archive, spec["bytes"], spec["sha256"])
    receive(other, spec["other_bytes"], spec["other_pin"])
    assert not sys.stdin.buffer.read(1)
    root = Path("/tmp/교실 점검")
    root.mkdir(mode=0o700)
    with ZipFile(archive) as source:
        assert source.namelist() == sorted(expected) and not source.comment
        for info in source.infolist():
            assert info.compress_type == ZIP_STORED and info.external_attr == 0o100600 << 16
            assert 0 < info.file_size == info.compress_size <= 150 << 20
            dest = root / info.filename
            dest.parent.mkdir(mode=0o700, exist_ok=True)
            with source.open(info) as content, dest.open("xb") as out:
                shutil.copyfileobj(content, out, 1 << 20)
    archive.unlink()

    def verify():
        assert {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == expected
        pins = {}
        for name in sorted(expected):
            path = root / name
            assert not path.is_symlink() and path.stat().st_mode & 0o777 == 0o600
            with path.open("rb") as stream:
                pins[name] = file_digest(stream, "sha256").hexdigest()
        assert pins[grader] == spec["grader_pin"] != spec["other_pin"]
        for prefix in ("", "seats/", "server/"):
            listing = prefix + "SHA256SUMS"
            data = "".join(f"{pin}  {name[len(prefix):]}\n" for name, pin in pins.items()
                           if name.startswith(prefix) and name != listing)
            assert (root / listing).read_bytes() == data.encode()

    verify()
    # The normal runs use the exact documented command. Negative runs attach
    # a witness which aborts with a distinct exit code on any child launch.
    witness = """
import os, runpy, sys
def observe(event, args):
    if event in ('subprocess.Popen','os.posix_spawn','os.exec','os.system'):
        os._exit(91)
sys.addaudithook(observe)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
    empty = Path("/tmp/empty")
    empty.mkdir()
    env = dict(HOME=str(empty), TMPDIR="/tmp", PATH=str(empty), LANG="C.UTF-8", DOCKER_HOST="disabled")

    def run(expected_code, *, mode="--verify-only", guarded=False):
        cmd = [sys.executable, "-ISB"]
        if guarded:
            cmd += ["-c", witness]
        child = subprocess.run([*cmd, "check.py", mode, "--json"], cwd=root, env=env, timeout=45,
                               stdin=subprocess.DEVNULL, capture_output=True)
        if expected_code == "witness":
            assert child.returncode == 91 and not child.stdout and not child.stderr
            return
        assert child.returncode == int(expected_code != "verified") and not child.stderr
        assert 0 < len(child.stdout) <= 4096
        data = json.loads(child.stdout)
        assert data["code"] == expected_code and data["production_approved"] is False
        if expected_code == "verified":
            assert data == dict(ok=True, code="verified", release=spec["release"], target=target, edition=edition,
                                runner_image=spec["image"], production_approved=False)
        else:
            assert data["ok"] is False

    run("verified")
    run("target", mode="--check")
    run("witness", guarded=True)
    pair = root / "seats/PAIR.html"
    saved = pair.rename("saved-pair")
    run("files", guarded=True)
    saved.rename(pair)
    setup = root / "server/Autograde-Setup.pyz"
    data = setup.read_bytes()
    setup.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    run("files", guarded=True)
    setup.write_bytes(data)
    saved = (root / grader).rename("saved-grader")
    other.rename(root / grader)
    run("files", guarded=True)
    (root / grader).rename(other)
    saved.rename(root / grader)
    verify()
    run("verified")
    print(json.dumps(dict(verified=True, files=len(expected), checksums=3, private_file_modes=True,
                          archive_sha256=spec["sha256"], grader_sha256=spec["grader_pin"],
                          wrong_host_rejected=True,
                          witness_triggered_on_valid=True, missing_pair_rejected=True, setup_damage_rejected=True,
                          other_cpu_grader_rejected=True, rejected_before_child=True, restored_and_verified=True,
                          guest_os="debian", guest_cpu=platform.machine(), python=platform.python_version())))


def local_engine(image):
    _require(re.fullmatch(r"sha256:[0-9a-f]{64}", image), "Select the local Debian Python 3.12 image by ID")
    endpoint = os.environ.get("DOCKER_HOST") if not os.environ.get("DOCKER_CONTEXT") else None
    if not endpoint:
        endpoint = subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            timeout=10, text=True).strip()
    _require(endpoint.startswith("unix:///") and endpoint.isprintable() and not any(c in endpoint for c in "?#")
             and not os.environ.get("DOCKER_TLS_VERIFY") and stat.S_ISSOCK(Path(endpoint[7:]).stat().st_mode),
             "Use a local Unix Docker socket")
    engine = ["docker", "--host", endpoint]
    actual = subprocess.check_output([*engine, "image", "inspect", image, "--format", "{{.Id}} {{.Os}}"],
                                     timeout=15, text=True).strip()
    _require(actual == image + " linux", "Linux image identity differs")
    return engine


def exercise(engine, image, media, archive, row, target, edition, kit=build_classroom61):
    cpu = target.split("-")[1]
    other_cpu = {"arm64": "amd64", "amd64": "arm64"}[cpu]
    other = kit.common.grader(media, other_cpu)
    spec = dict(release=kit.VERSION, target=target, edition=edition, image=kit.image_for(target), bytes=row["bytes"],
                sha256=row["sha256"], other_bytes=len(other), other_pin=kit.GRADERS[other_cpu],
                grader_pin=kit.GRADERS[cpu])
    # Stream the verified bytes to stdin. The guest has no access to any host
    # path or Docker socket. Keep only a single host archive on disk at a time.
    with _regular(archive) as (stream, size):
        _require(size == row["bytes"] and 0 < size <= 200 << 20, "Unexpected archive size")
        packet = bytearray(size + len(other))
        payload = memoryview(packet)[:size]
        _require(stream.readinto(payload) == size and sha256(payload).hexdigest() == row["sha256"],
                 "Archive changed before Linux verification")
        packet[size:] = other
        del other
    cmd = [*engine, "run", "--rm", "-i", "--network=none", "--read-only", "--pull=never",
           "--user=10001:10001", "--cap-drop=ALL", "--security-opt=no-new-privileges",
           "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=768m", "--memory=1g", "--pids-limit=48",
           "--entrypoint", "python3.12", image, "-ISB", "-c", getsource(guest) + "\nguest()", json.dumps(spec)]
    result = subprocess.run(cmd, input=packet, capture_output=True, timeout=240)
    # Keep failure diagnostics useful without copying the guest environment or archive contents.
    lines = re.findall(rb'File "<string>", line (\d{1,4})', result.stderr)
    context = "guest line " + lines[-1].decode("ascii") if lines else "container execution"
    _require(result.returncode == 0 and not result.stderr and 0 < len(result.stdout) <= 4096,
             f"Linux preflight failed for {target} {edition} ({context}, exit {result.returncode})")
    data = json.loads(result.stdout)
    _require(data["verified"] is True and data["restored_and_verified"] is True
             and data["rejected_before_child"] is True and data["archive_sha256"] == row["sha256"]
             and data["grader_sha256"] == kit.GRADERS[cpu], "Incomplete preflight")
    return data


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--release", type=int, choices=(61, 62), default=61)
    parser.add_argument("--output", required=True, type=_cli_path)
    parser.add_argument("--image", required=True, help="Image ID of a local python:3.12-slim-bookworm")
    args = parser.parse_args()
    kit = {61: build_classroom61, 62: build_classroom62}[args.release]
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
             and os.name == "posix" and os.getuid() == os.geteuid() != 0, "Use Python 3.12 -IB as a regular user")
    engine = local_engine(args.image)
    rows, total = [], 0
    with attempt(args.output, args.media) as (work, report):
        for target in ("ubuntu-amd64", "ubuntu-arm64"):
            for edition in ("standard", "google"):
                folder = work / f"{target}-{edition}"
                with attempt(folder, args.media) as (scratch, case):
                    output = scratch / "kit"
                    row = kit.build(args.media, output, target, edition)
                    _require(row["production_approved"] is row["signed"] is False and row["verified"] is True,
                             "Only a verified internal archive can enter the trial")
                    tests = exercise(engine, args.image, args.media, output / row["archive"], row, target, edition, kit)
                    _require(kit.build(args.media, output, target, edition, check=True) == dict(row, checked=True),
                             "Changed source after Linux verification")
                    size = sum(p.stat().st_size for p in output.iterdir())
                    case.update(passed=True, production_approved=False, archive=row["archive"], bytes=row["bytes"],
                                sha256=row["sha256"], target=target, edition=edition, checks=tests,
                                temporary_file_bytes=size)
                summary = json.loads(_read(folder / "summary.json", 8192))
                _require(summary == dict(case, scratch_removed=True), "Missing case evidence")
                rows.append(summary)
                total += size
                print(f"{edition} {target} · archive and negative cases verified, scratch removed", flush=True)
        report.update(passed=True, production_approved=False, signed=False, release=kit.VERSION, image=args.image,
                      local_container=True, external_network=False, installed=False, native_ubuntu_tested=False,
                      archives=rows, temporary_file_bytes=total)
    print("Linux offline classroom media preflight passed for four Ubuntu archives")


if __name__ == "__main__":
    os.umask(0o077)
    main()
