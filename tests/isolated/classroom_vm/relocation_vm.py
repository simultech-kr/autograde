"""Host-only, two-boot Ubuntu relocation rehearsal. Never expose the source VM disk to the target."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from uuid import UUID

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]

import first_class as arm
from scripts.build_operator_rehearsal import PIN as KIT_PIN
from scripts.delivery_signature.verify import _regular, _unique
from scripts.maintenance import verified_builds
from scripts.portal_update.progress_release import INSTALLERS
from scripts.qa_files import _read, _require

DISK_SIZE = 32 << 20
REPORT = 65536
TRANSFER = 1 << 20
CODES = (HERE / "relocation_guest.py", HERE.parent / "relocation_class.py",
         HERE.parent / "mixed_class.py", HERE.parent / "restore_class.py",
         ROOT / "scripts/portal_installer/relocation.py")
DRIVER = rb"""#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME"
trap 'printf "AG-FAIL line=%d rc=%d\n" "$LINENO" "$?"' ERR
[[ "$(id -u)" == 1000 && -b /dev/vdb && -b /dev/vdc && "$(uname -m)" == aarch64 ]]
[[ "$(ls /sys/class/net)" == lo && "$(dpkg --print-architecture)" == arm64 ]]
grep -qx 'VERSION_ID="24.04"' /etc/os-release
[[ "$(stat -c %s server.zip)" -gt 0 && ! -e /tmp/ag-setup-relocation ]]
images=$(docker image ls -aq)
containers=$(docker ps -aq)
[[ -z "$images" && -z "$containers" ]]
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
node --version
echo 'AG-START @PHASE@ @EDITION@'
python3.12 -ISB relocation_guest.py @PHASE@ @EDITION@
containers=$(docker ps -aq)
[[ -z "$containers" ]]
sync
echo FINISHED
"""


def _scripts(phase, edition):
    _require(phase in ("source", "target") and edition in ("standard", "google"), "Unknown transfer")
    return {**{p.name: _read(p, 1 << 20) for p in CODES},
            "fast_update_trial": DRIVER.replace(b"@PHASE@", phase.encode()).replace(b"@EDITION@", edition.encode())}


def _pins(phase, edition, transfer=None):
    pins = {"checker.pyz": KIT_PIN, "server.zip": INSTALLERS[edition, 2]}
    pins.update({name: sha256(data).hexdigest() for name, data in _scripts(phase, edition).items()})
    if phase == "target":
        pins["transfer.tar.gz"] = transfer
    return pins


def manifest(media, kit, edition, source=None, tar=None):
    """Verify originals and, if requested, stream only reviewed inputs into a new TAR."""
    def add(name, stream, size):
        if tar is not None:
            info = tarfile.TarInfo(name)
            info.mode, info.size = 0o600, size
            tar.addfile(info, stream)

    phase = "source" if source is None else "target"
    scripts = _scripts(phase, edition)
    transfer = None
    if source is not None:
        result, transfer = _recover(source)
        _require(result["phase"] == "source" and result["edition"] == edition, "Wrong transfer source")
    pins = _pins(phase, edition, sha256(transfer).hexdigest() if transfer is not None else None)
    for name, path, limit in (("checker.pyz", kit, 160 << 20),
                              ("server.zip", media / f"Autograde-Portal-{edition}.zip", 34 << 20)):
        with _regular(path) as (stream, size):
            _require(0 < size <= limit and file_digest(stream, "sha256").hexdigest() == pins[name],
                     f"Check original {name}")
            stream.seek(0)
            add(name, stream, size)
    for name, data in scripts.items():
        _require(sha256(data).hexdigest() == pins[name], "Changed guest code")
        add(name, BytesIO(data), len(data))
    if transfer is not None:
        add("transfer.tar.gz", BytesIO(transfer), len(transfer))
    listing = arm.run.sums(pins)
    add("SHA256SUMS", BytesIO(listing), len(listing))
    return listing


def _identity(fd, name):
    item = arm._image_identity(fd, name)
    if name == "report.raw":
        _require(item[2] == DISK_SIZE, "Unexpected relocation disk size")
        return (*item[:3], None)  # the guest writes the payload after staging
    return item


def _stamps(fd):
    return {name: _identity(fd, name) for name in (*arm.run.ASSETS, "input.tar", "report.raw")}


def boot(base, home, media, kit, edition, source=None):
    """Boot a blank clone. Leave all artifacts for the caller to validate across both guests."""
    arm.run.x86_host.private(base)
    _require(home.is_absolute() and home.parent.resolve(strict=True) == home.parent
             and all(not home.is_relative_to(p.resolve(strict=True)) for p in (base, media, kit.parent))
             and (source is None or not home.is_relative_to(source.resolve(strict=True))),
             "Choose a fresh private VM directory outside the base, originals and source")
    home.mkdir(mode=0o700)
    with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as tar:
        listing = manifest(media, kit, edition, source, tar)
    with (home / "staged.sha256").open("xb") as stream:
        stream.write(listing)
    fd = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        identity = _identity(fd, "input.tar")

        def remember():
            staged = _stamps(fd)
            _require(identity == staged["input.tar"], "Changed transfer inputs")
            if source is not None:
                _require(not os.path.samefile(source / "root.img", home / "root.img"), "Expected a new root")
            with (home / "staged.json").open("x", encoding="ascii") as stream:
                json.dump(staged, stream, sort_keys=True)

        print(f"Booting offline {edition} relocation guest. See {home}/guest.log", flush=True)
        arm.run.boot_arm(base, home, on_staged=remember, report_size=DISK_SIZE)
        _require(manifest(media, kit, edition, source) == listing == _read(home / "staged.sha256", 4096),
                 "Original or staged inputs changed")
        result = recover(home)
        if source is not None:
            previous = recover(source)
            _require(result["boot_id"] != previous["boot_id"]
                     and result["transfer_bytes"] == previous["transfer_bytes"]
                     and result["transfer_sha256"] == previous["transfer_sha256"],
                     "Expected an independent second boot with the same transfer")
        return result
    finally:
        os.close(fd)


def _transcript(home, pins, result, report_hash):
    lines = _read(home / "guest.log", 512 << 10).decode().splitlines()
    _require(lines and lines[-1] == "STOP" and lines.count("VZ OK") == 1
             and any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and not any(s.startswith(("HALT", "AG-FAIL ")) for s in lines),
             "Check offline Ubuntu ARM64 boot, driver and shutdown")
    start = f"AG-START {result['phase']} {result['edition']}"
    end = ["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine"]
    markers = [f"{name}: OK" for name in pins] + ["linux/arm64", "v26.15.1", start, "AG-REPORT " + report_hash] + end
    prefixes = ("AG-START ", "AG-REPORT ", "[VM] trial result ")
    _require(markers == [s for s in lines if s in markers or s.startswith(prefixes) or s.endswith(": OK")]
             and "\n".join(end) in "\n".join(lines), "Check guest result, receipt and final container count")


def _check_guest(home):
    """A failed class can exit cleanly without writing a report disk."""
    log = _read(home / "guest.log", 512 << 10).splitlines()
    if b"AG-ERROR DemoHTTPError" in log and any(
            re.fullmatch(rb"AG-TRACE institution_capacity\.py [0-9]+ _login", line) for line in log):
        raise ValueError("모의 학생 로그인 중 HTTP 응답 오류가 발생했습니다. "
                         "제출 전 로그인 단계와 시험 장비의 부하를 확인하세요.")
    _require(not any(line.startswith((b"AG-FAIL ", b"AG-ERROR ", b"AG-INSPECTION ")) for line in log),
             "이전 시험이 중단됐습니다. guest.log에서 실패 단계와 점검 코드를 확인하세요.")


def _recover(home):
    arm.run.x86_host.private(home)
    fd = os.open(home, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        actual = _stamps(fd)
        stored = _read(home / "staged.json", 4096)
        _require(stored == json.dumps(actual, sort_keys=True).encode("ascii"), "VM files changed after staging")
    finally:
        os.close(fd)
    _check_guest(home)
    disk = _read(home / "report.raw", DISK_SIZE)
    size = int.from_bytes(disk[REPORT:REPORT+4], "big")
    _require(len(disk) == DISK_SIZE and re.fullmatch(rb"[0-9]{10}", disk[:10])
             and 0 < size <= REPORT - 4 and not any(disk[10:REPORT]) and not any(disk[REPORT+4+size:TRANSFER]),
             "Malformed relocation report disk")
    raw = disk[REPORT+4:REPORT+4+size]
    result = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _require(type(result) is dict and result.get("passed") is True and result.get("synthetic") is True
             and result.get("production_approved") is False and result.get("phase") in ("source", "target")
             and result.get("edition") in ("standard", "google") and type(result.get("boot_id")) is str
             and str(UUID(result["boot_id"])) == result["boot_id"] and type(result.get("transfer_bytes")) is int
             and 0 < result["transfer_bytes"] <= DISK_SIZE - TRANSFER and type(result.get("transfer_sha256")) is str
             and re.fullmatch("[a-f0-9]{64}", result["transfer_sha256"]), "Incomplete relocation receipt")
    pins = _pins(result["phase"], result["edition"], result["transfer_sha256"])
    _require(_read(home / "staged.sha256", 4096) == arm.run.sums(pins), "Unexpected input manifest")
    _transcript(home, pins, result, sha256(raw).hexdigest())
    length = result["transfer_bytes"] if result["phase"] == "source" else 0
    blob = disk[TRANSFER:TRANSFER+length]
    _require((not length or sha256(blob).hexdigest() == result["transfer_sha256"])
             and not any(disk[TRANSFER+length:]), "Wrong or trailing transfer bytes")
    return result, blob


def recover(home):
    """Read the verified non-secret result without publishing any transfer bytes."""
    return _recover(home)[0]


def cleanup(home):
    """Call only after the caller validated both guests and the original media."""
    recover(home)
    stored = json.loads(_read(home / "staged.json", 4096), object_pairs_hook=_unique)
    staged = {key: tuple(value) for key, value in stored.items()}
    verified_builds.wait_idle(home)
    fd = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        _require(_stamps(fd) == staged, "Replaced VM artifacts")
        disk = staged.pop("report.raw")
        arm._release_clone(home, fd, staged)
        _require(os.path.samestat(os.fstat(fd), home.lstat()) and _identity(fd, "report.raw") == disk,
                 "Replaced transfer disk")
        os.unlink("report.raw", dir_fd=fd)
        return disk[2] + sum(item[2] for item in staged.values())
    finally:
        os.close(fd)
