"""Offline Ubuntu 24.04 login update trial. --verify reads a portable record without booting."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]
import first_class as arm
import ide_rehearsal as plan
from check_relocation import release_disks
from login_update_proof import validate
from scripts import build_login_update as kit
from scripts.build_operator_rehearsal import PIN as CHECKER
from scripts.delivery_signature.verify import _regular, _unique
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run, verified_builds
from scripts.portal_update.login_release import COMMITS, INSTALLERS
from scripts.qa_files import _cli_path, _read, _require

OFFSET = 1 << 20
CODES = (HERE / "login_update_guest.py", HERE / "login_update_overlap.py",
         *(HERE.parent / (name + ".py") for name in (
             "check_login_upgrade", "check_progress_upgrade", "mixed_class", "relocation_class", "restore_class")),
         *(ROOT / "scripts/portal_update" / (name + ".py") for name in ("progress_release", "login_release")))
DRIVER = rb"""#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME"
trap 'printf "AG-FAIL line=%d rc=%d\n" "$LINENO" "$?"' ERR
[[ "$(id -u)" == 1000 && -b /dev/vdb && -b /dev/vdc && "$(uname -m)" == aarch64 ]]
[[ "$(ls /sys/class/net)" == lo && "$(dpkg --print-architecture)" == arm64 ]]
grep -qx 'VERSION_ID="24.04"' /etc/os-release
images=$(docker image ls -aq)
containers=$(docker ps -aq)
[[ -z "$images" && -z "$containers" ]]
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
node --version
echo 'AG-START @EDITION@'
python3.12 -ISB login_update_guest.py @EDITION@
containers=$(docker ps -aq)
[[ -z "$containers" ]]
sync
echo FINISHED
"""


def manifest(media, edition, tar=None, *, retry=False):
    """Stage only reviewed offline packages and the current classroom test client."""
    _require(edition in ("standard", "google"), "Unknown edition")
    commits, installers, updater, code, driver = COMMITS, INSTALLERS, kit, CODES, DRIVER
    if retry:
        from scripts import build_retry_update as updater
        from scripts.portal_update.retry_release import COMMITS as commits, INSTALLERS as installers
        code = (HERE / "retry_update_guest.py", HERE.parent / "check_retry_update.py", *CODES[2:],
                ROOT / "scripts/portal_update/retry_release.py")
        driver = DRIVER.replace(b"login_update_guest.py", b"retry_update_guest.py")
    folders = {i: media / ("Autograde-Portal-Python-" + commit[:12]) for i, commit in commits.items()}
    name = f"Autograde-Portal-{edition}.zip"
    archive = media / "Autograde-Ubuntu-Check-58b007f9d7f6" / "Autograde-Check.pyz"
    inputs = {
        "old.zip": (folders[1] / name, installers[edition, 1], 34 << 20),
        "new.zip": (folders[2] / name, installers[edition, 2], 34 << 20),
        "update.pyz": (media / (folders[2].name + "-Update") / updater.NAME, updater.PIN, 1 << 20),
        "checker.pyz": (archive, CHECKER, 160 << 20),
    }

    def add(filename, stream, size):
        if tar is not None:
            info = tarfile.TarInfo(filename)
            info.mode, info.size = 0o600, size
            tar.addfile(info, stream)

    pins = {}
    for filename, (path, pin, limit) in inputs.items():
        with _regular(path) as (stream, size):
            _require(0 < size <= limit and file_digest(stream, "sha256").hexdigest() == pin,
                     f"Review the original {edition} {filename}")
            pins[filename] = pin
            stream.seek(0)
            add(filename, stream, size)
    sources = {p.name: _read(p, 1 << 20) for p in code}
    sources["fast_update_trial"] = driver.replace(b"@EDITION@", edition.encode("ascii"))
    for filename, data in sources.items():
        pins[filename] = sha256(data).hexdigest()
        add(filename, BytesIO(data), len(data))
    listing = arm.run.sums(pins)
    add("SHA256SUMS", BytesIO(listing), len(listing))
    return pins


def _raw(result):
    return json.dumps(result, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def transcript(lines, pins, report):
    _require(lines and lines[-1] == "STOP" and lines.count("VZ OK") == 1
             and any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and not any(s.startswith(("HALT", "AG-FAIL ", "AG-ERROR ", "AG-TRACE ")) for s in lines),
             "Check isolated guest boot, run or shutdown")
    end = ["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine"]
    keys = [f"{name}: OK" for name in pins] + [
        "linux/arm64", "v26.15.1", "AG-START " + report["operator_zip"], "AG-CACHE verified",
        "AG-REPORT " + sha256(_raw(report)).hexdigest(), *end]
    wanted = [s for s in lines if s in keys or s.endswith(": OK") or
              s.startswith(("AG-START ", "AG-REPORT ", "[VM] trial result "))]
    _require(wanted == keys and "\n".join(end) in "\n".join(lines), "Wrong files, release or exit status")


def _check_report(result, edition, retry):
    if retry:
        from retry_update_proof import validate as validate_retry
        validate_retry(result, edition)
    else:
        validate(result, edition)


def recover(home, pins, edition, *, retry=False):
    lines = _read(home / "guest.log", 512 << 10).decode().splitlines()
    _require(not any(s.startswith(("AG-FAIL ", "AG-ERROR ")) for s in lines),
             "Ubuntu 시험을 중단했습니다. guest.log의 오류 유형과 단계를 확인하세요.")
    disk = _read(home / "report.raw", arm.run.DISK_SIZE)
    raw = disk[OFFSET:].rstrip(b"\0")
    _require(len(disk) == arm.run.DISK_SIZE and re.fullmatch(rb"[0-9]{10}", disk[:10])
             and not any(disk[10:OFFSET]) and 0 < len(raw) < 65536, "Unexpected report disk")
    result = json.loads(raw, object_pairs_hook=_unique)
    _check_report(result, edition, retry)
    _require(raw == _raw(result), "Changed guest result")
    transcript(lines, pins, result)
    return result


def receipt(pins, result):
    return dict(inputs_sha256=sha256(arm.run.sums(pins)).hexdigest(),
                report_sha256=sha256(_raw(result)).hexdigest(), guest_result=result)


def encode(record):
    return (json.dumps(record, sort_keys=True, allow_nan=False, indent=2) + "\n").encode()


def verify(media, edition, path, *, retry=False):
    data = _read(path, 96 << 10)
    record = json.loads(data, object_pairs_hook=_unique)
    _require(type(record) is dict, "Missing trial record")
    result = record.get("guest_result")
    _check_report(result, edition, retry)
    inputs = manifest(media, edition, retry=True) if retry else manifest(media, edition)
    _require(encode(receipt(inputs, result)) == data,
             "Changed media, scripts or evidence. Check the trial inputs.")
    return result


def boot(base, home, media, edition, pins, *, retry=False):
    arm.run.x86_host.private(base)
    home.mkdir(mode=0o700)
    with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as tar:
        _require(manifest(media, edition, tar, retry=retry) == pins, "Inputs changed while staging")
    fd = os.open(home, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        staged = {"input.tar": arm._image_identity(fd, "input.tar")}

        def remember():
            staged.update({name: arm._image_identity(fd, name) for name in arm.run.ASSETS})

        print(f"Offline Ubuntu 24.04 ARM64 · {edition} · {home}/guest.log", flush=True)
        arm.run.boot_arm(base, home, on_staged=remember)
        result = recover(home, pins, edition, retry=retry)
        _require(staged == {name: arm._image_identity(fd, name) for name in staged}
                 and os.path.samestat(home.lstat(), os.fstat(fd)), "Guest files changed during trial")
        return result, staged
    finally:
        os.close(fd)


def exercise(base, media, edition, pins, out, before, *, retry=False):
    """Finish verification and remove a clone before admitting the next edition."""
    path = out / "update.json"
    with qa_run.attempt(out / "vm", media, preserve_busy=True) as (work, log):
        home = work / "guest"
        result, staged = boot(base, home, media, edition, pins, retry=retry)
        _write(path, encode(receipt(pins, result)))
        _require(verify(media, edition, path, retry=retry) == result == recover(home, pins, edition, retry=retry)
                 and plan.inventory(base.parent) == before, "Check originals and guest receipt")
        verified_builds.wait_idle(home)
        fd = os.open(home, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            arm._release_clone(home, fd, staged)
        finally:
            os.close(fd)
        clones = sum(v[2] for v in staged.values())
        log.update(passed=True, production_approved=False, temporary_file_bytes=clones,
                   receipt_sha256=sha256(_read(path, 96 << 10)).hexdigest())
    _require(plan.inventory(base.parent) == before and verify(media, edition, path, retry=retry) == result
             and json.loads(_read(out / "vm/summary.json", 4096), object_pairs_hook=_unique)
             == dict(log, scratch_removed=True), "Original media, base or cleanup record changed")
    return result, clones


def run(media, edition, node, out, *, retry=False):
    _require(sys.platform == "darwin" and os.uname().machine == "arm64"
             and node.resolve(strict=True) == node, "Use Apple Silicon with the Linux ARM64 Node archive")
    editions = ("standard", "google") if edition == "both" else (edition,)
    options = {"retry": True} if retry else {}
    inputs = {ed: manifest(media, ed, **options) for ed in editions}
    with qa_run.attempt(out, media, preserve_busy=True) as (scratch, summary):
        base = scratch / "base"
        plan._command("practice/prepare.py", "arm64", base, "--node", node)
        before, size = plan.inventory(scratch)
        results, paths, clones = {}, {}, 0
        for ed in editions:
            folder = out
            if len(editions) > 1:
                folder = out / ed
                folder.mkdir(mode=0o700)
            results[ed], count = exercise(base, media, ed, inputs[ed], folder, (before, size), **options)
            paths[ed] = folder / "update.json"
            clones += count
        # A previous edition's record may have been replaced during a later boot.
        # Bind the final cleanup to the values recovered from the actual guests.
        expected = {ed: encode(receipt(inputs[ed], results[ed])) for ed in editions}
        _require(len({v["guest"]["boot_id"] for v in results.values()}) == len(results)
                 and all(manifest(media, ed, **options) == inputs[ed] and
                         _read(paths[ed], 96 << 10) == expected[ed]
                         for ed in editions)
                 and plan.inventory(scratch) == (before, size), "Recheck editions and original VM")
        links = {ed: sha256(raw).hexdigest() for ed, raw in expected.items()}
        disks = release_disks(base, before)
        summary.update(passed=True, production_approved=False, synthetic=True, disks_removed=True,
                       temporary_file_bytes=clones + disks, preparation_bytes=size - disks,
                       receipts=links)
    return results


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--edition", required=True, choices=("standard", "google", "both"))
    parser.add_argument("--node", type=_cli_path)
    parser.add_argument("--retry", action="store_true",
                        help="d833beb51633 → 08ca712571a0, batch grading recovery and rollback")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if (not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
            or sys.version_info[:2] != (3, 12) or os.getuid() != os.geteuid() or os.getuid() == 0
            or bool(args.node) != bool(args.output)):
        parser.error("Run python3.12 -ISB as a regular user. Supply --node only for new trials.")
    os.umask(0o077)
    if args.verify and args.edition == "both":
        parser.error("Verify one portable JSON file per edition.")
    results = ({args.edition: verify(args.media, args.edition, args.verify, retry=args.retry)} if args.verify else
               run(args.media, args.edition, args.node, args.output, retry=args.retry))
    key = "recovery" if args.retry else "overlap"
    print(json.dumps(dict(verified=True, edition=args.edition, read_only=bool(args.verify),
                          production_approved=False,
                          **{key: {ed: item[key] for ed, item in results.items()}}), sort_keys=True))


if __name__ == "__main__":
    main()
