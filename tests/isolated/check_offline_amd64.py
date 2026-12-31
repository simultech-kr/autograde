"""Run the shipped Ubuntu build-check CLI on isolated x86-64 containers.

Only the disposable APT fixture has network access. The launcher receives the
same files as the institution, never the host checkout, Docker socket or secrets.
"""
from argparse import ArgumentParser
from hashlib import sha256
from inspect import getsource
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import sys
import tarfile
from tempfile import TemporaryFile


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_field_amd64 as x86
from scripts import build_retry_field as kit
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require


INSTALLER = "Autograde-Install.pyz"
CHECKER = kit.app.PACKAGE.format("amd64")
NODE = x86.NODE["amd64"]
LIMIT = 4 << 20


def exercise(edition):
    """Executed by smoke.py inside Engine's fresh non-root container only."""
    root = Path.cwd()
    assert os.getuid() == 1000 and platform.machine() == "x86_64"
    info = platform.freedesktop_os_release()
    assert info["ID"] == "ubuntu" and info["VERSION_ID"] == "24.04"
    # Docker Desktop exposes dormant tunnel interfaces and bonding_masters
    # even in a --network=none namespace. Check IFF_UP and routing instead.
    net = Path("/sys/class/net")
    assert {p.name for p in net.iterdir() if p.is_dir() and int((p / "flags").read_text(), 16) & 1} == {"lo"}
    assert len(Path("/proc/net/route").read_text().splitlines()) == 1
    assert all(row.split()[-1] == "lo" for row in Path("/proc/net/ipv6_route").read_text().splitlines())
    assert not os.path.lexists("/var/run/docker.sock")
    archive = root / f"Autograde-Portal-{edition}.zip"
    checker = root / "Autograde-Check-ubuntu-amd64.pyz"
    installer = root / "Autograde-Install.pyz"
    command = [sys.executable, "-ISB", installer, "build-check", "--archive", archive, "--checker", checker]
    scratch = root / "tmp"
    scratch.mkdir(mode=0o700)
    os.environ["TMPDIR"] = str(scratch)
    before = set(root.iterdir())

    def invoke():
        proc = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=720)
        assert set(root.iterdir()) == before and not list(scratch.iterdir())
        return proc

    # Change one byte in a private copy without changing name or size.
    for path in (archive, checker):
        with path.open("r+b", buffering=0) as stream:
            first = stream.read(1)
            stream.seek(0)
            stream.write(bytes([first[0] ^ 1]))
            try:
                failure = invoke()
                assert failure.returncode in (1, 2) and failure.stdout + failure.stderr
                assert b"Traceback" not in failure.stdout + failure.stderr
            finally:
                stream.seek(0)
                stream.write(first)
    result = invoke()
    if result.returncode:
        print("build-check failed", edition, result.returncode, file=sys.stderr)
        # All inputs are synthetic, but never incorporate subprocess logs into receipts.
        print((result.stderr or result.stdout).decode(errors="replace")[-600:], file=sys.stderr)
        raise SystemExit(1)
    subprocess.run(["sha256sum", "--quiet", "-c", "INPUTS"], check=True)
    row = dict(launcher=json.loads(result.stdout), corrupted_archive_rejected=True,
               corrupted_checker_rejected=True, inputs_unchanged=True, scratch_empty=True,
               docker_socket_absent=True, loopback_only=True)
    (root / "result.json").write_text(json.dumps(row))


def launcher(path):
    from scripts import build_ubuntu_install
    data = _read(path, LIMIT)
    _require(data == build_ubuntu_install.build(), "Installer differs from the reviewed launcher")
    return data


def stage(stream, media, delivery, node, installer, edition):
    _require(edition in kit.app.PINS, "Unknown edition")
    name = f"Autograde-Portal-{edition}.zip"
    driver = ("import json, os, platform, subprocess, sys\nfrom pathlib import Path\n"
              + getsource(exercise) + "\nexercise(sys.argv[1])\n").encode()
    files = {
        "node.tgz": (node, NODE, 64 << 20),
        CHECKER: (delivery / CHECKER, kit.PINS["amd64"], kit.app.LIMIT),
        name: (media / kit.FOLDER / name, kit.app.PINS[edition], 34 << 20),
    }
    lines = []
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        def add(filename, data):
            info = tarfile.TarInfo(filename)
            info.mode, info.size = 0o600, len(data)
            tar.addfile(info, BytesIO(data))
            lines.append(f"{sha256(data).hexdigest()}  {filename}\n")

        for filename, (path, pin, limit) in files.items():
            data = _read(path, limit)
            _require(sha256(data).hexdigest() == pin, f"Unexpected {filename}")
            add(filename, data)
            del data
        add(INSTALLER, installer)
        add("smoke.py", driver)
        add("INPUTS", "".join(lines).encode("ascii"))
    size = stream.tell()
    stream.seek(0)
    return size


def expected(edition):
    _require(edition in kit.app.PINS, "Unexpected edition")
    result = dict(ok=True, action="build-check", arch="amd64", edition=edition,
                  image=kit.app.report.image("amd64"), installed=False, release=kit.RELEASE,
                  offline=True, ready=True, temporary_removed=True)
    return dict(launcher=result, corrupted_archive_rejected=True, corrupted_checker_rejected=True,
                inputs_unchanged=True, scratch_empty=True, docker_socket_absent=True, loopback_only=True)


def receipt(installer, sizes):
    _require(type(sizes) is dict and sizes.keys() == kit.app.PINS.keys()
             and all(type(n) is int and 0 < n < 300 << 20 and n % tarfile.RECORDSIZE == 0 for n in sizes.values()),
             "Review staging records for both editions")
    return dict(editions={ed: expected(ed) for ed in kit.app.PINS}, input_tar_bytes=sizes,
                archive_sha256=kit.app.PINS, checker_sha256=kit.PINS["amd64"],
                installer_sha256=sha256(installer).hexdigest(), node_sha256=NODE, ubuntu_image=x86.BASE,
                ubuntu="24.04", node="v26.15.1", apt_network=True, install_network=False,
                production_approved=False, real_workstations=False, grading_tested=False,
                temporary_resources_removed=True, passed=True)


def verify(path, installer):
    raw = _read(path, 16 << 10)
    result = json.loads(raw)
    _require(type(result) is dict and raw == x86.encode(receipt(installer, result.get("input_tar_bytes"))),
             "Review the build-check report and original inputs")


def run(media, delivery, node, installer, output):
    _require(output.parent.resolve(strict=True) == output.parent and not os.path.lexists(output)
             and all(not output.is_relative_to(p.resolve()) for p in (media, delivery)),
             "Use a new file outside installation and delivery folders")
    data = launcher(installer)
    _require(sha256(_read(node, 64 << 20)).hexdigest() == NODE, "Check the original Linux x64 Node archive")
    kit.check(media, delivery)
    engine = x86.Engine(secrets.token_hex(16), "amd64")
    _require(engine.docker("image", "inspect", "--platform", engine.platform,
                           "--format", "{{.Os}}/{{.Architecture}}", x86.BASE) == engine.platform, "Check Ubuntu image")
    packages = x86.APT.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    images, sizes, rows = [], {}, {}
    try:
        with engine.container(x86.BASE, "bash", "-ec", packages, online=True) as apt:
            engine.docker("start", "-a", apt)
            images.append(engine.commit(apt))
        for edition in kit.app.PINS:
            with TemporaryFile(dir=output.parent) as stream:
                sizes[edition] = stage(stream, media, delivery, node, data, edition)
                with engine.container(images[0], "bash", "-ec", x86.SETUP, "offline", edition) as job:
                    row = json.loads(engine.docker("start", "-ai", job, stdin=stream))
                    _require(x86.encode(row) == x86.encode(expected(edition)), f"Check {edition} launcher result")
                    rows[edition] = row
                print(edition, "offline CLI passed", flush=True)
    finally:
        engine.clean(images)
    kit.check(media, delivery)
    _require(launcher(installer) == data, "Installer changed during trial")
    _write(output, x86.encode(dict(receipt(data, sizes), editions=rows)))
    verify(output, data)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "delivery", "installer"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    parser.add_argument("--node", type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user")
    if bool(args.node) != bool(args.output):
        parser.error("Supply --node only with --output")
    os.umask(0o077)
    if args.verify:
        kit.check(args.media, args.delivery)
        verify(args.verify, launcher(args.installer))
        print("Both x86-64 CLI records checked without a new build.")
    else:
        run(args.media, args.delivery, args.node, args.installer, args.output)


if __name__ == "__main__":
    main()
