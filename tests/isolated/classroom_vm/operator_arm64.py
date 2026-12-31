"""Offline Ubuntu operator trial. Boot, evidence recovery and release are separate operations."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]

import first_class as arm
from scripts.build_operator_rehearsal import PIN as CHECKER_PIN
from scripts.delivery_signature.verify import _regular, _unique
from scripts.portal_installer.rehearsal import PINS, rehearsal_report, validate
from scripts.qa_files import _read, _require

EDITIONS = ("standard", "google")
FILES = ("summary.json", "verified.json", "RESULT.html")
SLOT = 1 << 20
DRIVER = rb"""#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME"
ed=guest
step=preflight
trap 'printf "FAIL %s %s line=%d rc=%d\n" "$ed" "$step" "$LINENO" "$?"' ERR
[[ "$(id -u)" == 1000 && -b /dev/vdb && -b /dev/vdc && "$(uname -m)" == aarch64 ]]
[[ "$(ls /sys/class/net)" == lo && "$(dpkg --print-architecture)" == arm64 ]]
grep -qx 'VERSION_ID="24.04"' /etc/os-release
images=$(docker image ls -aq)
containers=$(docker ps -aq)
[[ -z "$images" && -z "$containers" && ! -e standard && ! -e google ]]
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
node --version
python3.12 --version
echo 'OFFLINE empty-engine arm64'
if python3.12 -ISB checker.pyz --archive Autograde-Portal-standard.zip --check; then
    echo "Unexpected success without a grader"
    exit 1
fi
images=$(docker image ls -aq)
[[ -z "$images" ]]
echo "EMPTY-STORE preserved"
offset=1
for ed in standard google; do
    echo "START $ed"
    step=run
    archive="$HOME/Autograde-Portal-$ed.zip"
    args=()
    if [[ "$ed" == standard ]]; then
        args=(--install-grader)
    else
        python3.12 -ISB checker.pyz --archive "$archive" --check
        echo "PROBE existing"
    fi
    python3.12 -ISB checker.pyz --archive "$archive" --run --output "$HOME/$ed" "${args[@]}"
    step=verify
    python3.12 -ISB checker.pyz --archive "$archive" --verify-report "$HOME/$ed"
    echo "VERIFIED $ed"
    step=cleanup
    containers=$(docker ps -aq)
    leftover=$(find /tmp \( -name 'ag-setup-*' -o -name 'ag-class-*' \) -print -quit)
    [[ -z "$containers" && -z "$leftover" ]]
    echo "CLEAN $ed"
    step=transfer
    for name in summary.json verified.json RESULT.html; do
        [[ -f "$ed/$name" && -s "$ed/$name" && ! -L "$ed/$name" ]]
        sha256sum "$ed/$name"
    done
    test "$(stat -c %s "$ed/summary.json")" -lt 1048576
    dd if="$ed/summary.json" of=/dev/vdb seek="$offset" bs=1M conv=notrunc status=none
    sync
    offset=2
done
echo FINISHED
"""


def _pins(kit_pin):
    _require(re.fullmatch("[a-f0-9]{64}", kit_pin), "Invalid checker digest")
    return {"checker.pyz": kit_pin, **{f"Autograde-Portal-{ed}.zip": PINS[ed] for ed in EDITIONS},
            "fast_update_trial": sha256(DRIVER).hexdigest()}


def manifest(media: Path, kit: Path, tar=None) -> bytes:
    """Hash the original files without building another kit. Optionally stream them to the guest."""
    def add(name, stream, size):
        if tar is not None:
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = size, 0o600
            tar.addfile(entry, stream)

    with _regular(kit) as (source, size):
        _require(0 < size < 160 << 20, "Check the offline checker size")
        _require(file_digest(source, "sha256").hexdigest() == CHECKER_PIN, "Wrong operator checker")
        pins = _pins(CHECKER_PIN)
        source.seek(0)
        add("checker.pyz", source, size)
    for ed in EDITIONS:
        name = f"Autograde-Portal-{ed}.zip"
        with _regular(media / name) as (source, size):
            _require(0 < size <= 34 << 20 and file_digest(source, "sha256").hexdigest() == pins[name],
                     f"Wrong {ed} operator ZIP")
            source.seek(0)
            add(name, source, size)
    add("fast_update_trial", BytesIO(DRIVER), len(DRIVER))
    listing = arm.run.sums(pins)
    add("SHA256SUMS", BytesIO(listing), len(listing))
    return listing


def boot(base: Path, home: Path, media: Path, kit: Path) -> None:
    arm.run.x86_host.private(base)
    _require(home.is_absolute() and home.parent.resolve(strict=True) == home.parent
             and not home.is_relative_to(media.resolve(strict=True)) and not home.is_relative_to(base),
             "Choose a new private path separate from the originals and base")
    home.mkdir(mode=0o700)
    with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as tar:
        listing = manifest(media, kit, tar)
    with (home / "staged.sha256").open("xb") as stream:
        stream.write(listing)
    fd = os.open(home, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        staged = {"input.tar": arm._image_identity(fd, "input.tar")}

        def remember():
            staged.update({name: arm._image_identity(fd, name) for name in arm.run.ASSETS})
            with (home / "staged.json").open("x", encoding="ascii") as stream:
                json.dump(staged, stream, sort_keys=True)

        print(f"Starting offline Ubuntu ARM64 operator trial. See {home}/guest.log", flush=True)
        arm.run.boot_arm(base, home, on_staged=remember)
        _require(manifest(media, kit) == listing, "Trial inputs changed during boot")
        # A clean power-off is possible even if a command inside the guest failed.
        recover(home)
    finally:
        os.close(fd)


def _transcript(home):
    arm.run.x86_host.private(home)
    listing = _read(home / "staged.sha256", 4096)
    pins = _pins(CHECKER_PIN)
    _require(listing == arm.run.sums(pins), "Review staged operator trial inputs")
    lines = _read(home / "guest.log", 256 << 10).decode().splitlines()
    for line in lines:
        if re.fullmatch(r"FAIL (guest|standard|google) (preflight|run|verify|cleanup|transfer) line=\d+ rc=\d+", line):
            raise ValueError(f"Ubuntu operator trial {line}")
    _require(any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and "VZ OK" in lines and lines[-1] == "STOP" and not any(s.startswith("HALT") for s in lines),
             "Missing Ubuntu ARM64 startup or VZ shutdown")
    expected = [f"{name}: OK" for name in pins] + ["linux/arm64", "v26.15.1", "OFFLINE empty-engine arm64"]
    expected.append("EMPTY-STORE preserved")
    digests = {}
    for ed in EDITIONS:
        expected.append(f"START {ed}")
        if ed == "google":
            expected.append("PROBE existing")
        expected.extend([f"VERIFIED {ed}", f"CLEAN {ed}"])
        digests[ed] = {}
        for name in FILES:
            matches = [s for s in lines if s.endswith(f"  {ed}/{name}")]
            _require(len(matches) == 1 and re.fullmatch("[0-9a-f]{64}  " + re.escape(f"{ed}/{name}"), matches[0]),
                     f"Missing or repeated checksum for {ed}/{name}")
            digests[ed][name] = matches[0][:64]
            expected.append(matches[0])
    end = ["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine"]
    expected.extend(end)
    prefixes = ("START ", "VERIFIED ", "CLEAN ", "OFFLINE ", "[VM] trial result ", "FAIL ")
    _require(expected == [s for s in lines if s in expected or s.startswith(prefixes) or s.endswith(": OK")]
             and "\n".join(end) in "\n".join(lines), "Review trial sequence and final container count")
    return pins, digests


def hashes(home: Path) -> dict:
    """The caller can compare all three reproduced reports to the guest console."""
    return _transcript(home)[1]


def files(result: dict) -> dict[str, bytes]:
    """Reconstruct exactly what qa_run and the checker wrote in the disposable guest."""
    def encode(data):
        return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()

    return {
        "summary.json": encode(result),
        "verified.json": encode({k: v for k, v in result.items() if k != "scratch_removed"}),
        "RESULT.html": rehearsal_report.render(result),
    }


def recover(home: Path) -> dict:
    """Read the two summary slots. No guest access, report publication or cleanup."""
    pins, digests = _transcript(home)
    disk = _read(home / "report.raw", arm.run.DISK_SIZE)
    _require(len(disk) == arm.run.DISK_SIZE and re.fullmatch(rb"\d{10}", disk[:10])
             and not any(disk[10:SLOT]) and not any(disk[3 * SLOT:]), "Unrecognized trial result disk")
    results = {}
    for slot, ed in enumerate(EDITIONS, 1):
        raw = disk[slot * SLOT:(slot + 1) * SLOT].rstrip(b"\0")
        _require(0 < len(raw) <= 128 << 10 and sha256(raw).hexdigest() == digests[ed]["summary.json"],
                 f"{ed} summary differs from the VM console")
        result = json.loads(raw.decode(), object_pairs_hook=_unique)
        _require(type(result) is dict and type(result.get("trial")) is dict, f"Incomplete {ed} trial")
        validate(result, ed, pins["checker.pyz"])
        _require({k: sha256(v).hexdigest() for k, v in files(result).items()} == digests[ed],
                 f"Reproduced {ed} reports differ from the VM console")
        results[ed] = result
    return results


def cleanup(home: Path) -> int:
    """Call only after confirming reproduced reports and rechecking the original inputs."""
    recover(home)
    saved = json.loads(_read(home / "staged.json", 4096), object_pairs_hook=_unique)
    names = {*arm.run.ASSETS, "input.tar"}
    _require(type(saved) is dict and saved.keys() == names, "Review staged VM file identities")
    staged = {name: tuple(saved[name]) for name in names}
    fd = os.open(home, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        arm._release_clone(home, fd, staged)
        return sum(item[2] for item in staged.values())
    finally:
        os.close(fd)
