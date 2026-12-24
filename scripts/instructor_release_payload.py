"""Read-only, offline review of the exact Mac instructor R10.16 trial.

The independent release pins below are intentional. Never derive trusted hashes
from the inspected ZIP or from an adjacent checksums file. Comparing Apple's
resource list to the file bytes is not a Developer ID or notarization check.
"""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import plistlib
import stat
import zipfile
import zlib

ARCHIVE = "Autograde-Class-Mac-arm64.zip"
SIZE = 647_315_685
SHA256 = "dbccb53cc5a21bacb2f80dad5a10b37506df547bddb40d3253392883bbc6c022"
CONTENTS = "Autograde Class.app/Contents/"
RESOURCES = CONTENTS + "Resources/"
LAUNCHER = CONTENTS + "MacOS/AutogradeClass"
INFO = CONTENTS + "Info.plist"
SEAL = CONTENTS + "_CodeSignature/CodeResources"
DIRECTORIES = {"Autograde Class.app/", CONTENTS, RESOURCES, CONTENTS + "MacOS/", CONTENTS + "_CodeSignature/"}

# R10.12 teacher media, the individual student handouts and the unpacked page
# from Autograde-Python-Lab.zip. The binary IDE is the R10.14 input.
TEACHER = "0327931ecc0fc81c2e00888dbfcb5c139667905496a0bbdc505df4c71b809990"
IDE = "180b023866c7393dc9c0144e45bd7604453223de8c527c4b204e5b44f5825096"
STUDENT = {
    "01-studio": "437b02ab212d197f202e51aae428bab14061e0fd4ab35be83095339437cea9c0",
    "02-signal": "ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e",
    "03-route": "80976cef81749936ca6a33de1ebd07a80fba4a49b5ff8c79f693823ca5512446",
    "04-votes": "b649ae14424d6c99c582e550503dd381f44afc879b3dbc77e1c7e244f3f52b65",
}
LAB = "977834131912361fe2cb2753da340e841537bf7e932b58db28d1634c15bfa49c"
GUIDE = "09ca2dcc021796a386290843c42bc1d5b0e388d3d13ec15c77f87a4af19e9ccf"
_FILES = {
    INFO: (1_035, "7d55187ee189bceefba0e34d773af68c7e0c146fff3689418f8834efeafd6534"),
    SEAL: (5_786, "b69138b2a76bdf88ff16480fb94bfba1210508dfe6a2bdb2345c66b964ce434f"),
    LAUNCHER: (737_744, "226296c5bd4b4358a0e1245f7164b5708b0dabb10c77888e7cb7e3f457e75adc"),
    RESOURCES + "Teacher.zip": (57_684_491, TEACHER),
    RESOURCES + "IDE.zip": (615_951_023, IDE),
    RESOURCES + "Lab.html": (18_264_063, LAB),
    RESOURCES + "START.html": (187_933, GUIDE),
    RESOURCES + "Class.icns": (122_050, "2d4e231e11a4cfc6bf5d84a84a9d802c3d5251391c7680568b09715d955d4e14"),
    RESOURCES + "Classroom.py": (15_213, "95b6fb91cb3c1371bc282268d0ae130467734542e0d77123d9504c358891fa3b"),
    RESOURCES + "Library.py": (14_004, "298b9fb02ad027f3a4300429a49df91e24b64a586e2041e957f57a6cd2acfd2a"),
    RESOURCES + "01-studio.html": (310, "48a98873f01bae2ccd4f2437e74468e90ab640222b9e088b2217e86c741e206b"),
    RESOURCES + "02-signal.html": (310, "12b0ee2dd7562f550dab8362222ba6bf4fda4288b3dea73252fa68d987ff66a6"),
    RESOURCES + "03-route.html": (308, "eb9d694d3f93ea43dad9494a958b9a300cfd49bf28e0882dd8973f00f0382523"),
    RESOURCES + "04-votes.html": (308, "fec29ef788323e5a9f8b6dd08ca0b473803b90ce5e81ced4f08b4e6042b920f1"),
    RESOURCES + "Autograde-Python-01-studio.zip": (6_849_975, STUDENT["01-studio"]),
    RESOURCES + "Autograde-Python-02-signal.zip": (6_849_913, STUDENT["02-signal"]),
    RESOURCES + "Autograde-Python-03-route.zip": (6_849_871, STUDENT["03-route"]),
    RESOURCES + "Autograde-Python-04-votes.zip": (6_850_020, STUDENT["04-votes"]),
}
_BUNDLE = {
    "CFBundleIdentifier": "info.cbchoi.autograde.class",
    "CFBundleExecutable": "AutogradeClass",
    "CFBundlePackageType": "APPL",
    "CFBundleShortVersionString": "10.16.0",
    "CFBundleVersion": "1016",
    "LSMinimumSystemVersion": "13.0",
}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _digest(stream, size):
    digest = sha256()
    remaining = size
    while remaining:
        block = stream.read(min(1 << 20, remaining))
        _require(block, "Truncated Mac instructor payload")
        digest.update(block)
        remaining -= len(block)
    _require(not stream.read(1), "Oversized Mac instructor payload")
    return digest.hexdigest()


def _contents(archive, directories, files, bundle):
    entries = archive.infolist()
    expected = directories | files.keys()
    _require(not archive.comment and len(entries) == len(expected)
             and {entry.filename for entry in entries} == expected, "Unexpected or duplicate Mac app member")
    members = {}
    for entry in sorted(entries, key=lambda item: item.filename):
        name = entry.filename
        # ditto --norsrc stores Unix timestamps (UX), and no other attributes.
        _require(entry.create_system == 3 and entry.orig_filename == name and not entry.comment
                 and len(entry.extra) == 12 and entry.extra[:4] == b"UX\x08\x00", "Unexpected ZIP metadata")
        mode = entry.external_attr >> 16
        if name in directories:
            _require(mode == stat.S_IFDIR | 0o700 and entry.file_size == entry.compress_size == 0
                     and entry.compress_type == zipfile.ZIP_STORED and not entry.flag_bits,
                     "Unexpected Mac app directory")
            continue
        permission = 0o700 if name == LAUNCHER else 0o600
        size, pin = files[name]
        _require(mode == stat.S_IFREG | permission and entry.file_size == size
                 and entry.compress_type == zipfile.ZIP_DEFLATED and entry.flag_bits == 8,
                 "Unexpected Mac app file attributes")
        with archive.open(entry) as stream:
            value = _digest(stream, size)
        _require(value == pin, "Unreviewed Mac app file: " + name)
        members[name] = {"sha256": value, "bytes": size, "mode": f"{permission:04o}"}

    # Parse only the two small independently pinned property lists.
    info = plistlib.loads(archive.read(INFO))
    _require(isinstance(info, dict) and all(info.get(k) == v for k, v in bundle.items()),
             "Wrong instructor application version")
    seal = plistlib.loads(archive.read(SEAL))
    expected_seal = {name.removeprefix(CONTENTS): {"hash2": bytes.fromhex(item["sha256"])}
                     for name, item in members.items() if name.startswith(RESOURCES)}
    _require(isinstance(seal, dict) and seal.get("files2") == expected_seal, "Mac resource seal mismatch")
    return members


def _identity(metadata):
    return (metadata.st_dev, metadata.st_ino, metadata.st_mode, metadata.st_size,
            metadata.st_mtime_ns, metadata.st_ctime_ns)


@contextmanager
def _verified_source(path, size, pin, label="Mac instructor ZIP"):
    """Authenticate the open descriptor before parsing and check for substitution afterwards."""
    path = Path(path)
    try:
        metadata = path.lstat()
        _require(stat.S_ISREG(metadata.st_mode) and metadata.st_size == size
                 and path.resolve(strict=True) == path.absolute(), f"Invalid {label} path or size")
        with path.open("rb") as source:
            before = _identity(metadata)
            _require(_identity(os.fstat(source.fileno())) == before and _digest(source, size) == pin,
                     f"{label} hash mismatch")
            source.seek(0)
            yield source
            _require(before == _identity(os.fstat(source.fileno())) == _identity(path.lstat()),
                     f"{label} changed during review")
    except (OSError, EOFError, RuntimeError, zipfile.BadZipFile, zlib.error, plistlib.InvalidFileException) as error:
        raise ValueError(f"Unreadable {label}") from error


def validate(path: Path) -> dict:
    """Return a JSON-safe inventory. Never extract or launch the inspected files."""
    with _verified_source(path, SIZE, SHA256) as source, zipfile.ZipFile(source) as archive:
        members = _contents(archive, DIRECTORIES, _FILES, _BUNDLE)
    return dict(schema="autograde.mac.payload.v1", release="R10.16", filename=ARCHIVE, sha256=SHA256, bytes=SIZE,
                bundle_id=_BUNDLE["CFBundleIdentifier"], version=_BUNDLE["CFBundleShortVersionString"],
                build=_BUNDLE["CFBundleVersion"], minimum_macos=_BUNDLE["LSMinimumSystemVersion"],
                teacher_release="R10.12", ide_release="R10.14", ide_version="0.5.36",
                members=members, directory_count=len(DIRECTORIES), approved_for_production=False)
