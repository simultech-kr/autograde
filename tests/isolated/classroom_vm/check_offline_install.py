"""Boot the operator's Ubuntu 24.04 ARM64 offline install, or recheck a portable receipt."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import os
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import check_field_trial as field
from scripts import build_ubuntu_install as tool
from scripts import build_retry_field as kit
from scripts.delivery_signature.verify import _regular
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

CHECKER = kit.app.PACKAGE.format("arm64")
DRIVER = b"""#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME"
trap 'printf "AG-FAIL line=%d rc=%d\\n" "$LINENO" "$?"' ERR
[[ $(dpkg --print-architecture) == arm64 && $(ls /sys/class/net) == lo ]]
grep -qx 'VERSION_ID="24.04"' /etc/os-release
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
node --version
echo 'AG-START both'
echo 'AG-CACHE verified'
python3.12 -ISB offline_install_guest.py
sync
echo FINISHED
"""


def expected():
    routes = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                            "student_bootstrap", "student_portal", "web"), True)
    rows = {ed: dict(edition=ed, archive_sha256=pin, release_id=kit.report._RELEASE[ed],
                     image=kit.report.image("arm64"), checks=routes, https=routes,
                     repeated_install=True, changed_profile_blocked=True, admin_created=True,
                     google_dependency=ed == "google", synthetic_google_config=ed == "google",
                     restarted=True, stopped=True, cache_removed=True, grade_tested=False)
            for ed, pin in kit.app.PINS.items()}
    return dict(operator_zip="both", ubuntu="24.04", arch="arm64", interfaces=["lo"], synthetic=True,
                actual_google_signin=False, production_approved=False, passed=True, editions=rows,
                installer_sha256=sha256(tool.build()).hexdigest(), checker_sha256=kit.PINS["arm64"])


def transport(installer):
    # Separate module instance: the original update reader and its frozen receipt
    # schema remain usable in the same process. Use its byte-level guest transport.
    channel = field._private_module("check_ubuntu_login_update")

    def manifest(media, edition, tar=None, *, retry=False):
        _require(not retry and edition == "both", "Expected one offline trial of both editions")
        inputs = {CHECKER: (media / f"Autograde-Ubuntu-Check-{kit.RELEASE}" / CHECKER, kit.PINS["arm64"]),
                  tool.NAME: (installer, sha256(tool.build()).hexdigest())}
        for key, digest in kit.app.PINS.items():
            name = f"Autograde-Portal-{key}.zip"
            inputs[name] = (media / kit.FOLDER / name, digest)
        pins = {}

        def add(name, stream, size):
            if tar is not None:
                f = tarfile.TarInfo(name)
                f.size, f.mode = size, 0o600
                tar.addfile(f, stream)

        for name, (path, pin) in inputs.items():
            with _regular(path) as (stream, size):
                _require(0 < size <= kit.app.LIMIT and file_digest(stream, "sha256").hexdigest() == pin,
                         f"Review {name}")
                pins[name] = pin
                stream.seek(0)
                add(name, stream, size)
        guest = "offline_install_guest.py"
        for name, data in ((guest, _read(HERE / guest, 65536)), ("fast_update_trial", DRIVER)):
            pins[name] = sha256(data).hexdigest()
            add(name, BytesIO(data), len(data))
        listing = channel.arm.run.sums(pins)
        add("SHA256SUMS", BytesIO(listing), len(listing))
        return pins

    def check(result, edition, retry):
        _require(edition == "both" and not retry and channel._raw(result) == channel._raw(expected()),
                 "Check each fresh installation and its actual service results")

    channel.manifest = manifest
    channel._check_report = check
    return channel


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--installer", required=True, type=_cli_path)
    parser.add_argument("--node", type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0
            and bool(args.node) == bool(args.output)):
        parser.error("Use python3.12 -ISB. Specify --node only when creating a new trial.")
    os.umask(0o077)
    channel = transport(args.installer)
    if args.verify:
        channel.verify(args.media, "both", args.verify)
    else:
        _require(sys.platform == "darwin" and os.uname().machine == "arm64", "Use an Apple Silicon QA host")
        pins = channel.manifest(args.media, "both")
        with qa_run.attempt(args.output, args.media, preserve_busy=True) as (scratch, record):
            base = scratch / "base"
            field.plan._command("practice/prepare.py", "arm64", base, "--node", args.node)
            before = field.plan.inventory(scratch)
            result, count = channel.exercise(base, args.media, "both", pins, args.output, before)
            path = args.output / "update.json"
            _require(result == channel.verify(args.media, "both", path)
                     and field.plan.inventory(scratch) == before, "Review saved installation evidence")
            disks = field.release_disks(base, before[0])
            record.update(passed=True, production_approved=False, temporary_file_bytes=count + disks,
                          receipt_sha256=sha256(_read(path, 96 << 10)).hexdigest(), synthetic=True)
    print("Both offline operator installation records verified.")


if __name__ == "__main__":
    main()
