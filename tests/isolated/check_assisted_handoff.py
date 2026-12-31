"""Rehearse signed intake from both offline guide command blocks, without an institution key."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory, TemporaryFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from prepare_installed_ubuntu50 import APT, BASE, Engine
from scripts import build_assisted_delivery as publisher
from scripts.assisted_delivery import intake
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

SUMS = "7cb1de9606099bc9b86343baf8fc42642197a0ecebe91878e92d3e59238f8cfb"
SETUP = r"""
umask 077
test "$(id -u)" = 1000
test "$(wc -l </proc/net/route)" = 1
tar --no-same-owner --no-same-permissions -xf -
sha256sum --quiet -c INPUTS
exec /usr/bin/python3.12 -ISB trial.py "$1"
"""


def issue(media, desk, work):
    result = publisher.publish(media, desk, verify=True)
    _require(result["sha256sums"] == SUMS, "Review this delivery guide before testing its commands.")
    handout = work / "desk"
    handout.mkdir(mode=0o700)
    for name, payload in publisher.handout(media).items():
        _write(handout / name, payload)
    publisher.compare(handout, publisher.handout(media))
    key = work / "temporary"
    signature = work / "test.sig"
    public = key.with_suffix(".pub")

    def ssh(*args, data=b""):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=work, input=data, capture_output=True,
                              check=True, timeout=20, env={"PATH": "/usr/bin:/bin", "HOME": str(work),
                              "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"}).stdout

    ssh("-q", "-t", "ed25519", "-N", "", "-C", "internal-rehearsal", "-f", key)
    try:
        pin = ssh("-lf", public, "-E", "sha256").decode().split()[1]
        _write(signature, ssh("-Y", "sign", "-f", key, "-n", "autograde-evaluation-v1@simultech-kr",
                              "-O", "hashalg=sha512", data=(handout / "delivery.json").read_bytes()))
    finally:
        key.unlink()
    _write(work / "test.pin", pin.encode("ascii"))
    _write(work / "test.sums", SUMS.encode("ascii"))
    _write(work / "trial.py", _read(HERE / "assisted_intake_guest.py", 16384))
    for edition in intake.EDITIONS:
        order = work / ("incoming " + edition)
        response = publisher.issue(media, handout, expect=edition, fingerprint=pin, signature=signature,
                                   public_key=public, output=order)
        assert response["signature_verified"] and response["edition"] == edition
    signature.unlink()
    public.unlink()


def offline_guest(arch, work):
    engine = Engine(secrets.token_hex(16), arch)
    _require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                           "{{.Os}}/{{.Architecture}}", BASE) == engine.platform, "Missing local Ubuntu base.")
    packages = APT.replace("python3.12-venv git libatomic1", "python3.12 openssh-client").replace(
        "dpkg-query -W python3.12 python3.12-venv", "dpkg-query -W python3.12 openssh-client")
    if arch == "amd64":
        packages = packages.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    images = []
    try:
        # The blank container is the only one with a package network.
        with engine.container(BASE, "bash", "-ec", packages, online=True) as apt:
            engine.docker("start", "-a", apt)
            images.append(engine.commit(apt))
        with TemporaryFile() as stream:
            expected = {"test.pin", "test.sums", "trial.py"}
            expected.update("desk/" + name for name in ("START.html", "Update-Intake.pyz", "delivery.json", "SHA256SUMS"))
            for edition in intake.EDITIONS:
                expected.update("incoming " + edition + "/" + name for name in (
                    "delivery.json.sig", "publisher.pub", intake.server(edition), intake.ARCHIVE))
            assert {p.relative_to(work).as_posix() for p in work.rglob("*") if p.is_file()} == expected
            sums = "".join(f"{sha256(_read(work / name, 16 << 20)).hexdigest()}  {name}\n" for name in sorted(expected))
            _write(work / "INPUTS", sums.encode())
            with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as archive:
                for name in sorted(expected | {"INPUTS"}):
                    archive.add(work / name, arcname=name, recursive=False)
            stream.seek(0)
            with engine.container(images[0], "bash", "-ec", SETUP, "trial", arch) as guest:
                report = json.loads(engine.docker("start", "-ai", guest, stdin=stream))
    finally:
        engine.clean(images)
    return dict(report, ubuntu_image=BASE, preparation_network=True, intake_network=False, host_mounts=False,
                temporary_image_removed=True)


def rehearse(media, desk, arch):
    with TemporaryDirectory(prefix="ag-intake-") as directory:
        work = Path(directory).resolve()
        issue(media, desk, work)
        if arch == "macos":
            report = json.loads(subprocess.check_output([sys.executable, "-ISB", "trial.py", arch], cwd=work, timeout=210))
        else:
            report = offline_guest(arch, work)
        assert report["arch"] == arch and report["desk_sha256"] == SUMS
        assert report["editions"].keys() == set(intake.EDITIONS) and not report["installed"]
        for edition, observation in report["editions"].items():
            assert observation["server_sha256"] == publisher.INSTALLERS[edition, 2]
            assert observation["updater_sha256"] == publisher.maintenance.kit.PIN
    assert not os.path.lexists(directory)
    return dict(report, temporary_removed=True, publisher_verified=False, passed=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("media", "desk"):
        parser.add_argument("--" + flag, type=_cli_path, required=True)
    parser.add_argument("--arch", choices=("arm64", "amd64", "macos"), required=True)
    args = parser.parse_args()
    intake.environment()
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(rehearse(**vars(args)), sort_keys=True, indent=2))
