"""Test pinned handoffs on two isolated Ubuntu 24.04 x86-64 containers.

Only a disposable APT container has network access. No host mounts, deployment
credentials, Docker socket or grading submissions reach the offline builds.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from inspect import getsource
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import sys
import tarfile
from tempfile import TemporaryDirectory, TemporaryFile
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_offline_amd64 as original
from scripts import build_publication_handoff as kit, ubuntu_release
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require


CPU = "amd64"
NODE = original.NODE
RUNTIME = kit.installer.RUNTIME.format(CPU)
LAUNCHER = kit.installer.NAME
x86 = original.x86


def driver(release=ubuntu_release.DEFAULT):
    profile = ubuntu_release.resolve(release)
    # Reuse the frozen exercise, including the loopback and Docker-socket
    # assertions and the two deliberate corruptions inside the private copy.
    source = getsource(original.exercise)
    _require(sha256(source.encode()).hexdigest() ==
             "87b01ff53dbb274bbc21e0ae659319b6cf78629d6d89fe408c10a09561f11d20", "Check the frozen QA exercise")
    source = source.replace("Autograde-Check-ubuntu-amd64.pyz", RUNTIME).replace("checker", "runtime")
    code = ("import json, os, platform, subprocess, sys\nfrom pathlib import Path\n"
            + source + "\nexercise(sys.argv[1])\n").encode()
    if profile.release != ubuntu_release.DEFAULT:
        code += _read(HERE / "publication_amd64_http.py", 16384)
    compile(code, "smoke.py", "exec", dont_inherit=True)
    return code


def expected(edition, release=ubuntu_release.DEFAULT):
    profile = ubuntu_release.resolve(release)
    digest = kit.installer.source.IMAGES[CPU]
    result = dict(ok=True, action="build-check", arch=CPU, edition=edition,
                  image=f"docker.io/library/autograde-kit-python-312-{digest[:16]}@sha256:{digest}",
                  installed=False, release=profile.release, offline=True, ready=True, temporary_removed=True)
    row = dict(launcher=result, corrupted_archive_rejected=True, corrupted_runtime_rejected=True,
               inputs_unchanged=True, scratch_empty=True, docker_socket_absent=True, loopback_only=True)
    if profile.release != ubuntu_release.DEFAULT:
        checks = dict.fromkeys(("api", "api_route", "web", "instructor_login", "student_bootstrap",
                                "next", "instructor_portal", "student_portal"), True)
        row.update(component_http=checks, servers_stopped=True, temporary_runtime_removed=True,
                   full_service_started=False, startup_denied="runner_image_runtime_unavailable",
                   synthetic_google_config=edition == "google")
    return row


def receipt(media, release=ubuntu_release.DEFAULT):
    profile = ubuntu_release.resolve(release)
    rows = {edition: kit.assemble(media, edition, CPU, release=release) for edition in kit.EDITIONS}
    return dict(editions={edition: expected(edition, release) for edition in kit.EDITIONS},
                handoff_sha256={key: row["sha256"] for key, row in rows.items()},
                archive_sha256=dict(profile.archives), runtime_sha256=kit.installer.PINS[CPU],
                installer_sha256=sha256(kit.installer.build(release=release)).hexdigest(),
                driver_sha256=sha256(driver(release)).hexdigest(), node_sha256=NODE,
                ubuntu_image=x86.BASE, ubuntu="24.04", node="v26.15.1", apt_network=True,
                install_network=False, production_approved=False, real_workstations=False,
                grading_tested=False, temporary_resources_removed=True, passed=True)


def verify(media, path, release=ubuntu_release.DEFAULT):
    _require(_read(path, 16 << 10) == x86.encode(receipt(media, release)), "Review the two handoffs and original record")
    print("Both Ubuntu AMD64 delivery records match. No new container started.")


def stage(folder, stream, media, node, edition, recorded, release=ubuntu_release.DEFAULT):
    """Send only release files from the actual handoff ZIP, pinned Node and the test driver."""
    profile = ubuntu_release.resolve(release)
    name = f"Autograde-Portal-{edition}.zip"
    pins = {name: recorded["archive_sha256"][edition], RUNTIME: recorded["runtime_sha256"],
            LAUNCHER: recorded["installer_sha256"]}
    with TemporaryFile(dir=folder) as delivery:
        item = kit.assemble(media, edition, CPU, delivery, release=release)
        delivery.seek(0)
        _require(item["sha256"] == recorded["handoff_sha256"][edition] == file_digest(delivery, "sha256").hexdigest(),
                 "The delivery ZIP changed during the trial")
        with ZipFile(delivery) as bundle, tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            members = {"START.html", profile.kit + ".zip", "SHA256SUMS", *pins}
            _require(set(bundle.namelist()) == members and len(bundle.namelist()) == len(members),
                     "Review the delivery contents")
            lines = []

            def add(filename, data, pin):
                _require(sha256(data).hexdigest() == pin, "Check a staged input")
                info = tarfile.TarInfo(filename)
                info.mode, info.size = 0o600, len(data)
                tar.addfile(info, BytesIO(data))
                lines.append(f"{pin}  {filename}\n")

            add("node.tgz", _read(node, 64 << 20), NODE)
            for filename, pin in pins.items():
                add(filename, bundle.read(filename), pin)
            add("smoke.py", driver(release), recorded["driver_sha256"])
            checks = "".join(lines).encode("ascii")
            add("INPUTS", checks, sha256(checks).hexdigest())
    stream.seek(0)


def run(media, node, output, release=ubuntu_release.DEFAULT):
    _require(output.parent.resolve(strict=True) == output.parent and not os.path.lexists(output)
             and not output.is_relative_to(media.resolve(strict=True)), "Use a new output file outside delivery media")
    _require(sha256(_read(node, 64 << 20)).hexdigest() == NODE, "Check Linux x64 Node v26.15.1")
    recorded = receipt(media, release)
    engine = x86.Engine(secrets.token_hex(16), CPU)
    _require(engine.docker("image", "inspect", "--platform", engine.platform,
                           "--format", "{{.Os}}/{{.Architecture}}", x86.BASE) == engine.platform, "Check Ubuntu image")
    packages = x86.APT.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    images, rows = [], {}
    try:
        print("Preparing disposable Ubuntu AMD64 prerequisites", flush=True)
        with engine.container(x86.BASE, "bash", "-ec", packages, online=True) as apt:
            engine.docker("start", "-a", apt)
            images.append(engine.commit(apt))
        for edition in kit.EDITIONS:
            with TemporaryDirectory(prefix="installer-", dir=output.parent) as space:
                with TemporaryFile(dir=space) as stream:
                    stage(space, stream, media, node, edition, recorded, release)
                    print(edition, "offline build-check started", flush=True)
                    with engine.container(images[0], "bash", "-ec", x86.SETUP, "offline", edition) as job:
                        row = json.loads(engine.docker("start", "-ai", job, stdin=stream))
                        _require(x86.encode(row) == x86.encode(expected(edition, release)), "Review the installer result")
                        rows[edition] = row
            _require(not os.path.lexists(space), "Temporary inputs remain")
            print(edition, "offline build-check passed", flush=True)
    finally:
        engine.clean(images)
    _require(recorded == receipt(media, release) and sha256(_read(node, 64 << 20)).hexdigest() == NODE,
             "Review original handoffs and Node")
    _write(output, x86.encode(dict(recorded, editions=rows)))
    verify(media, output, release)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=tuple(ubuntu_release.PROFILES), default=ubuntu_release.DEFAULT)
    parser.add_argument("--media", type=_cli_path, required=True)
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
        verify(args.media, args.verify, args.release)
    else:
        run(args.media, args.node, args.output, args.release)


if __name__ == "__main__":
    main()
