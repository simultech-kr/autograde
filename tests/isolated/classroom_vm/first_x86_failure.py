"""Lossless private storage for a failed, source-only AMD64 synthetic rehearsal.

encode(work / "source", media, node) returns a private packet under 256 KiB.
read_restore(packet, media, node) returns all nine original files as bytes, keyed
by their fixed paths relative to source. Process one packet at a time. It keeps
the QA drivers, assembly, installer and log inside the private packet. Replay
needs the original operations ZIP, recovery tools, portal, AMD64 checker and
Node archive. It never rebuilds the installer or invokes the guest drivers.
Neither operation writes files, extracts the input archive or runs recovered code.
The caller owns locking, the failed-attempt ticket and any retirement decision.
"""
from base64 import b64decode, b64encode
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
import re
import stat
import tarfile
from zipfile import ZipFile
import zlib

from scripts import build_publication_install as installer
from scripts.delivery_signature.verify import _regular
from scripts.qa_files import _read, _require
from scripts.ubuntu_release import resolve

RELEASE = "7b9bba1fb0d4"
PROFILE = resolve(RELEASE)
VERSION = b"AG-AMD64-FAILED-1\n"
LIMIT = 256 << 10
EXPANDED = 1 << 20
DISK = 32 << 20
NODE_PIN = "783130984963db7ba9cbd01089eaf2c2efb055c7c1693c943174b967b3050cb8"
NODE_SIZE = 57_224_421
MARK = b"Autograde VM boot trial\n"
ERROR = "AMD64 시험이 실패한 시점의 입력과 빈 결과 디스크를 확인하세요."
MACHINE = {"ag-init", "assemble", "verify-guest.py", "classroom-test.service"}
PATHS = MACHINE | {"input.tar", "node.tgz", "guest.log", "seed/report.raw", "report.raw"}
TRANSFER = "Autograde-Transfer.pyz"
SETUP = f"Autograde-Restore-Setup-{RELEASE}.pyz"
RECOVERY = f"Autograde-Recovery-{RELEASE}.pyz"
PORTAL = "Autograde-Portal-standard.zip"
RUNTIME = "Autograde-Runtime-amd64.zip"
PINS = {
    TRANSFER: "a63bb5171e480efa43b78bee57c001e3ebd13b44c9a8bae5413f39093da90b26",
    SETUP: "9b788b7808a46b04a736add71741115a9bae06db5dce9d4c5dfc9fe5284c7911",
    RECOVERY: "abafa26bb6ad59569989af2fdb03f697d4447d2d03cdb114aac5e6b59566f6c4",
    PORTAL: PROFILE.archives["standard"], RUNTIME: installer.PINS["amd64"],
}
# The original boot.package uses this exact insertion order and USTAR format.
ORDER = ("controller.py", "autograde-portal@.service", "portal_boot.py", TRANSFER, SETUP, RECOVERY,
         PORTAL, installer.NAME, RUNTIME, "boot_candidate.py", "offline_install_guest.py",
         "first_class_lesson.py", "demo_python_class.py", "first_class_publications.py",
         "institution_capacity.py", "institution_capacity_export.py", "python_class_load.py",
         "seat_publications.py")
EMBEDDED = MACHINE | {"guest.log"} | (set(ORDER) - PINS.keys())


def _check(ok):
    _require(ok, ERROR)


def _pins(files):
    return {name: sha256(data).hexdigest() for name, data in files.items()}


def _media(media):
    # Read immutable releases independently of the current guest/test drivers.
    operations = _read(media / (PROFILE.kit + ".zip"), 1 << 20)
    _check(sha256(operations).hexdigest() == PROFILE.operations)
    with ZipFile(BytesIO(operations)) as archive:
        transfer = archive.read(PROFILE.kit + "/" + TRANSFER)
    recovery = media / ("Autograde-Ubuntu-Recovery-" + RELEASE)
    portal = media / ("Autograde-Portal-Review-" + RELEASE) / "candidate/portal"
    return {TRANSFER: transfer, SETUP: _read(recovery / SETUP, 1 << 20), RECOVERY: _read(recovery / RECOVERY, 1 << 20),
            PORTAL: _read(portal / PORTAL, 16 << 20), RUNTIME: installer.runtime(media, "amd64")}


def _node(node):
    raw = _read(node, NODE_SIZE)
    _check(len(raw) == NODE_SIZE and sha256(raw).hexdigest() == NODE_PIN)
    return raw


def _inventory(source):
    def inspect(path, directory):
        info = path.lstat()
        _check(info.st_uid == os.getuid() and info.st_dev == device and
               (stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700 if directory else
                stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1))
        return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    _check(source.is_absolute() and source.resolve(strict=True) == source and source.name == "source"
           and re.fullmatch(r"work-[0-9a-f]{16}", source.parent.name))
    device = source.parent.lstat().st_dev
    stamps = {p: inspect(p, True) for p in (source.parent, source, source / "seed")}
    _check(set(source.parent.iterdir()) == {source}
           and {p.name for p in source.iterdir()} == PATHS - {"seed/report.raw"} | {"seed"}
           and set((source / "seed").iterdir()) == {source / "seed/report.raw"})
    for name in PATHS:
        stamps[source / name] = inspect(source / name, False)
    return stamps


def _drivers(source, materials):
    # Only these two small programs vary during diagnosis. Parse one ordinary
    # block at a time. Never let a PAX header, link or user path drive reads.
    _check(set(materials) == set(ORDER[1:]))
    drivers = {}
    with _regular(source / "input.tar") as (stream, size):
        _check(0 < size <= 200 << 20)
        for name in ORDER:
            try:
                entry = tarfile.TarInfo.frombuf(stream.read(512), "ascii", "strict")
            except tarfile.HeaderError:
                raise ValueError(ERROR) from None
            _check(entry.name == name and entry.type == tarfile.REGTYPE and entry.mode == 0o600)
            if name in ("controller.py", "boot_candidate.py"):
                _check(0 < entry.size <= 65536)
                drivers[name] = stream.read(entry.size)
                _check(len(drivers[name]) == entry.size)
            else:
                _check(entry.size == len(materials[name]))
                stream.seek(entry.size, os.SEEK_CUR)
            stream.seek(-entry.size % 512, os.SEEK_CUR)
    return drivers


def _archive(data):
    out = BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name in ORDER:
            info = tarfile.TarInfo(name)
            info.mode, info.size = 0o600, len(data[name])
            archive.addfile(info, BytesIO(data[name]))
    return out.getvalue()


def _encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def _unpack(packet):
    _check(type(packet) is bytes and len(packet) < LIMIT and packet.startswith(VERSION))
    offset = len(VERSION) + 32
    compressed = packet[offset:]
    _check(sha256(compressed).digest() == packet[len(VERSION):offset])
    try:
        reader = zlib.decompressobj()
        raw = reader.decompress(compressed, EXPANDED + 1)
        _check(len(raw) <= EXPANDED and reader.eof and not reader.unused_data and not reader.unconsumed_tail)
        record = json.loads(raw)
        _check(type(record) is dict and set(record) == {"embedded", "files"} and _encode(record) == raw
               and type(record["embedded"]) is dict and set(record["embedded"]) == EMBEDDED
               and type(record["files"]) is dict and set(record["files"]) == PATHS
               and all(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin) for pin in record["files"].values()))
        embedded = {key: b64decode(value, validate=True) for key, value in record["embedded"].items()}
        _check(all(0 < len(value) <= 128 << 10 and b64encode(value).decode() == record["embedded"][key]
                   for key, value in embedded.items()))
    except (TypeError, ValueError, RecursionError, zlib.error):
        raise ValueError(ERROR) from None
    _check(sha256(embedded[installer.NAME]).hexdigest() == PROFILE.installer)
    return embedded, record["files"]


def _restore(decoded, references, node):
    small, expected = decoded
    _check(_pins(references) == PINS)
    program = sha256(small["controller.py"]).hexdigest().encode()
    lines = small["guest.log"].splitlines()
    _check(lines and lines[0] == b"[TCG] disk prepared" and lines[-1].endswith(b"reboot: Power down")
           and [s for s in lines if s.startswith(b"[field]")] == [b"[field] program-" + program]
           and b"[boot] installing" in lines and not any(s.startswith((
               b"[report]", b"[recovery]", b"[boot] sealed", b"[boot] checked-source",
               b"[boot] backed-up", b"[boot] proof-", b"[boot] pending")) for s in lines))
    blank = (MARK + program + b"\n").ljust(DISK, b"\0")
    data = {key: small[key] for key in MACHINE | {"guest.log"}}
    data.update({"seed/report.raw": blank, "report.raw": blank, "node.tgz": _node(node),
                 "input.tar": _archive({**references, **small})})
    _check(_pins(data) == expected)
    return data


def encode(source, media, node):
    """Check all files and reproduce all nine digests before returning any packet."""
    import first_x86_payload as x86
    stamps = _inventory(source)
    materials = x86.materials(media, "standard")
    machine = x86.machine()
    _check(set(machine) == MACHINE)
    small = {**machine, "guest.log": _read(source / "guest.log", 65536),
             **{key: value for key, value in materials.items() if key not in PINS},
             **_drivers(source, materials)}
    _check(set(small) == EMBEDDED)
    files = {}
    for key in PATHS:
        with _regular(source / key) as (stream, size):
            _check(0 < size <= 200 << 20)
            files[key] = file_digest(stream, "sha256").hexdigest()
    compressed = zlib.compress(_encode(dict(files=files, embedded={
        key: b64encode(value).decode("ascii") for key, value in small.items()})), level=9)
    packet = VERSION + sha256(compressed).digest() + compressed
    _restore(_unpack(packet), {key: materials[key] for key in PINS}, node)
    _check(stamps == _inventory(source))
    return packet


def read_restore(record, media, node):
    """Return data only. The fixed key set never comes from a stored path."""
    # Reject invalid and oversized packets before opening large release archives.
    return _restore(_unpack(record), _media(media), node)
