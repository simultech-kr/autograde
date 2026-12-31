"""Read-only payload identity check for reviewed Mac classrooms.

The original pin covers *all* bytes. The second pin covers the same tree and
each Mach-O slice up to the signature, independent of the signature's size.
The RECORD helper validates the four updated rows. The signer's own checks
validate the signatures and the stapled ticket.
No file in the app is imported or run by this module.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from struct import pack_into, unpack_from
from typing import NamedTuple

APP = "Autograde Python.app"
LAUNCHER = "Contents/MacOS/AutogradePython"
NODE = "Contents/Resources/Engine/Python/packages/playwright/driver/node"
SEAL = "Contents/_CodeSignature/CodeResources"
TICKET = "Contents/CodeResources"

# A later release must not pass a rehearsal using an earlier classroom's
# success trace. Keep the protocol on the same record as the immutable pins.
SECTION_STAGES_19 = ("ENGINE", "FILES", "PORTAL", "BROWSER", "CHECKCOPY", "CHECKPUBLISH",
                     "CHECKRETRY", "CHECKRESULTS", "CLEAN", "PASSED")
SECTION_STAGES_110 = ("ENGINE", "FILES", "PORTAL", "BROWSER", "CHECKCOPY", "CHECKPUBLISH",
                      "CHECKRESTORE", "CHECKRETRY", "CHECKRESULTS", "CLEAN", "PASSED")
WORKBOOK_STAGES_111 = ("ENGINE", "FILES", "PORTAL", "BROWSER", "PREVIEW", "CHECKDRAFT",
                       "CHECKGRADE", "CHECKRESULTS", "CLEAN", "PASSED")


class Release(NamedTuple):
    version: str
    build: str
    server: str
    size: int
    files: int
    directories: int  # Includes the application directory in the ZIP.
    archive: str
    original: str
    payload: str
    section_stages: tuple[str, ...] | None
    workbook_stages: tuple[str, ...] | None = None
    quiz_classroom: bool = False

    def info(self):
        return dict(version=self.version, build_number=self.build, server=self.server, source_sha256=self.archive)


# Each tuple binds a complete ZIP and its extracted tree to a single signed
# payload. Never select a release by an unverified filename or version string.
RELEASES = (
    Release("1.8.0", "9", "R10.49.39", 179_702_706, 7827, 1116,
            "547ac6134eaeeda4cbaac123bc0f22245c62e7856d99cb6765d7432b9d6d87f3",
            "92396c92ad983b0d8b9684b7dc42b5561a4b28c60a4dbbd0caa365b82b140718",
            "c45a7a933ba0ca563e9ebb5ca0eb95ee933bfd6e57c814e18d0c45c373164307", None),
    Release("1.9.0", "10", "R10.49.40", 179_745_335, 7836, 1116,
            "8a7322f3224e0d83d45aaee25011f1472c11fa39d69c28b5da1c4bbdb248c0ef",
            "a6497ea80e3513939b7f42d8f390b62a9c24e04f13c9613dd87e0dd7cf7b357b",
            "84c4955dc9142a1aa1ea22012f28e94bc920dce0fca56d7eb1c3c4390bc7b43e", SECTION_STAGES_19),
    Release("1.10.0", "11", "R10.49.41", 180_247_480, 7837, 1116,
            "26bf0ceb3073612e994f5b749e25f66d098a81e8de07edcdf72b47e59211f7d3",
            "20224c6d5f2ef60f44ea247dba1341afcfcac574b4751086d7cb02d992a898fc",
            "35042851ce2eed9520a90150a1805e0864b4e1e391dacd47016e891d96cfd500", SECTION_STAGES_110),
    Release("1.11.0", "12", "R10.49.43", 187_800_892, 7842, 1116,
            "4c141a10fe00382f19f51c7b96c6f9ce9ce875bb53a1ef927c7819f35c2f5cfe",
            "0388a319e2fc564f76f93a889e60c6cc493fe495cd344e6ebd1a7f0933808314",
            "6aea87c8b08bd8aaecff33a582e724f39a97e126543fb1b03603d7fe90b4f3bb", SECTION_STAGES_110, WORKBOOK_STAGES_111),
    Release("1.12.0", "13", "R10.49.44", 187_914_614, 7847, 1116,
            "b82e84827c6f7998649067bdcc0d15b3f7d2411f47d2b5cb23fad303aa7bab5b",
            "7ccd193049f39135c5f393c4fbb4c3062d9a270e58d867f92c62d0a5ce389d84",
            "3c93a3eb955328c7b39d69184c4938a386bc5b58fd79926abe336ef34f3aa769",
            SECTION_STAGES_110, WORKBOOK_STAGES_111, quiz_classroom=True),
    Release("1.13.0", "14", "R10.49.44", 166_777_533, 2875, 456,
            "71d8643950d0f72bdde9f928e255a5dd07abbf9f443426552d434df3f27b7580",
            "4b6225443bba16d2c2f0c1e4fbdb65e1a31587b2927137704052078a1284b583",
            "e7b55d8235e91fb1273f9e2288d71c8f5614f1041d13ce83d04c42a8dd7895d0",
            SECTION_STAGES_110, WORKBOOK_STAGES_111, quiz_classroom=True),
)
_TARGETS = "04d0b4eafd16930e99e64d679ca46e6c5b5b48133395817480c74e40d62ba541"
_MH64 = b"\xcf\xfa\xed\xfe"
_FAT = b"\xca\xfe\xba\xbe"
_ARM64, _INTEL = 0x0100000C, 0x01000007


def _require(ok, label):
    if not ok:
        raise ValueError(f"검토한 Mac 앱 원본과 대조할 수 없습니다 · {label}")


def _pin(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _slice(image, cpu):
    """Normalize only the fields updated by codesign for these 73 images."""
    size = len(image)
    _require(size >= 32 and image[:4] == _MH64, "Mach-O")
    actual, _, _, ncmds, length = unpack_from("<5I", image, 4)
    end = 32 + length
    _require(actual == cpu and 0 < ncmds <= 512 and end <= min(size, 1 << 16), "CPU")
    header = bytearray(image[:end])
    cursor, link, signature = 32, None, None
    for _ in range(ncmds):
        _require(cursor + 8 <= end, "load command")
        kind, width = unpack_from("<II", header, cursor)
        _require(8 <= width <= end - cursor and width % 8 == 0, "load command size")
        if kind == 0x19 and header[cursor + 8:cursor + 24] == b"__LINKEDIT" + bytes(6):
            _require(width == 72 and link is None, "__LINKEDIT")
            link = cursor
        if kind == 0x1D:
            _require(width == 16 and signature is None, "LC_CODE_SIGNATURE")
            signature = cursor
        cursor += width
    _require(cursor == end and link is not None, "Mach-O header")
    vm_size, offset, file_size = unpack_from("<QQQ", header, link + 32)
    _require(offset >= end and offset + file_size == size, "__LINKEDIT range")
    # Only the upstream CPython interpreter reserves one extra page. Its
    # original bytes are pinned independently; Apple's new signatures round
    # to 16 KiB even on the Intel slice of the universal greenlet wheel.
    page = 4096 if signature is None else 16384
    if vm_size != (file_size + page - 1) // page * page:
        _require(sha256(image).hexdigest() ==
                 "60b92ea380b84edf9c1d5ab1a7c97fbe1e2e65ff39fb4345a8389ca21c1b0350", "VM size")
    pack_into("<Q", header, link + 32, 0)
    pack_into("<Q", header, link + 48, 0)
    if signature is None:
        # Only the original Intel slice lacks the load command. Re-signing
        # consumes 16 existing zero header bytes and adds 8 bytes of alignment.
        _require(cpu == _INTEL and size == 116648 and image[end:end + 16] == bytes(16), "Intel header")
        start = size
    else:
        start, span = unpack_from("<II", header, signature + 8)
        _require(start >= offset and 0 < span <= 4 << 20 and start + span == size, "signature range")
        if cpu == _INTEL:
            _require(signature + 16 == end and start == 116656, "Intel signature")
            pack_into("<II", header, 16, ncmds - 1, length - 16)
            header[signature:end] = bytes(16)
        else:
            pack_into("<I", header, signature + 12, 0)
    digest = sha256(header)
    digest.update(image[end:start])
    if signature is None:
        digest.update(bytes(8))
    return digest.hexdigest()


def _native(data):
    image = memoryview(data)
    if image[:4] == _MH64:
        return _slice(image, _ARM64)
    # The reviewed universal wheel contains exactly these two architectures.
    _require(len(image) >= 48 and image[:8] == _FAT + b"\0\0\0\x02", "fat Mach-O")
    hashes, end = [], 48
    for index, expected in enumerate((_INTEL, _ARM64)):
        cpu, subtype, start, size, align = unpack_from(">5I", image, 8 + index * 20)
        _require(cpu == expected and align in ((13, 14) if index == 0 else (14,)), "fat CPU")
        page = 1 << align
        _require(start == (end + page - 1) // page * page and start + size <= len(image)
                 and size >= 32 and not any(image[end:start]), "fat range")
        _require(unpack_from("<I", image, start + 8)[0] == subtype, "fat subtype")
        end = start + size
        hashes.append(_slice(image[start:end], cpu))
    _require(end == len(image), "fat trailer")
    return _pin(hashes)


def _fingerprints(files, records):
    """Use the same encoding for ZIP review and private filesystem copies."""
    original, payload, native = {}, {}, []
    for name, mode, data in files:
        _require(name not in original and not mode & 0o7022, "path or mode")
        key = (stat.S_IFMT(mode), mode & 0o111)
        raw = sha256(data).hexdigest()
        normalized = raw
        if data[:4] in (_MH64, _FAT):
            native.append(name)
            normalized = _native(data)
        elif name == SEAL or name in records:
            _require(0 < len(data) <= 8 << 20, "CodeResources / RECORD")
            normalized = None
        original[name], payload[name] = (key, raw), (key, normalized)
    return _pin(original), _pin(payload), sorted(native)


def _files(app, stapled):
    def fail(exc):
        raise ValueError("Mac 앱의 폴더를 읽을 수 없습니다.") from exc

    sizes = {(r.files, r.directories - 1) for r in RELEASES}
    max_files, max_dirs = map(max, zip(*sizes))
    count = dirs = total = tickets = 0
    for folder, children, files, fd in os.fwalk(app, onerror=fail, follow_symlinks=False):
        root = Path(folder).relative_to(app)
        _require(len(root.parts) < 64, "directory depth")
        for child in children:
            info = os.stat(child, dir_fd=fd, follow_symlinks=False)
            dirs += 1
            _require(dirs <= max_dirs and stat.S_ISDIR(info.st_mode), "directory")
            yield (root / child).as_posix(), info.st_mode, b""
        for child in files:
            name = (root / child).as_posix()
            info = os.stat(child, dir_fd=fd, follow_symlinks=False)
            total += info.st_size
            _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "file link")
            _require(info.st_size <= 160 << 20 and total <= 512 << 20, "file size")
            if name == TICKET and stapled:
                _require(0 < info.st_size <= 1 << 20 and not info.st_mode & 0o7133, "ticket")
                tickets += 1
                continue
            count += 1
            _require(count <= max_files, "file count")
            handle = os.open(child, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(handle, "rb") as stream:
                opened = os.fstat(handle)
                _require(os.path.samestat(opened, info) and opened.st_nlink == 1
                         and opened.st_mode == info.st_mode, "file changed")
                data = stream.read(info.st_size + 1)
                _require(len(data) == info.st_size and os.fstat(handle).st_ctime_ns == info.st_ctime_ns,
                         "file changed")
            yield name, info.st_mode, data
    _require((count, dirs) in sizes, "file count")
    _require(tickets == int(stapled), "ticket")


def identify(app: Path, *, original: bool = False, stapled: bool = False) -> tuple[Release, list[str]]:
    """Check a private staging directory before signing or signature validation."""
    if __package__:
        from . import bicycle_mac_records as records
    else:
        import bicycle_mac_records as records
    _require(not (original and stapled), "ticket")
    mode = app.lstat().st_mode
    _require(app.name == APP and stat.S_ISDIR(mode) and not mode & 0o7022, "app")
    exact, preserved, targets = _fingerprints(_files(app, stapled), records.RECORDS)
    _require(_pin(targets) == _TARGETS, "Mach-O files")
    releases = [r for r in RELEASES if r.payload == preserved]
    _require(len(releases) == 1, "payload")
    release, = releases
    if original:
        _require(exact == release.original, "original")
    records.verify(app)
    return release, targets


def audit(app: Path, *, original: bool = False, stapled: bool = False) -> list[str]:
    return identify(app, original=original, stapled=stapled)[1]
