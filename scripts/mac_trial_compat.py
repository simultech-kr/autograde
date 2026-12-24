"""Audit local Mach-O deployment targets without loading or executing package code."""
from __future__ import annotations

from io import BytesIO
import mmap
from pathlib import Path
import re
import stat
from struct import unpack_from
from zipfile import BadZipFile, ZipFile

_ARM64 = 0x0100000C
# File magic -> (byte order, 64-bit header). Fat tables and their images
# choose byte order independently.
_THIN = {
    b"\xcf\xfa\xed\xfe": ("<", True), b"\xfe\xed\xfa\xcf": (">", True),
    b"\xce\xfa\xed\xfe": ("<", False), b"\xfe\xed\xfa\xce": (">", False),
}
_FAT = {
    b"\xca\xfe\xba\xbe": (">", False), b"\xbe\xba\xfe\xca": ("<", False),
    b"\xca\xfe\xba\xbf": (">", True), b"\xbf\xba\xfe\xca": ("<", True),
}


def _thin(data, offset, size, expected_cpu=None):
    order, wide = _THIN.get(data[offset:offset + 4], (None, False))
    header = 32 if wide else 28
    if not order or size < header:
        raise ValueError("Invalid Mach-O slice header")
    cpu, _, _, count, length = unpack_from(order + "5I", data, offset + 4)
    if expected_cpu is not None and cpu != expected_cpu:
        raise ValueError("Mach-O CPU type does not match fat table")
    if cpu != _ARM64:
        return None
    if not wide or length > size - header or count > length // 8:
        raise ValueError("Invalid arm64 Mach-O load command table")

    cursor = offset + header
    end = cursor + length
    target = None
    for _ in range(count):
        if end - cursor < 8:
            raise ValueError("Truncated Mach-O load command")
        kind, width = unpack_from(order + "2I", data, cursor)
        if width < 8 or width % 8 or width > end - cursor:
            raise ValueError("Invalid Mach-O load command length")
        if kind in (0x24, 0x32):  # LC_VERSION_MIN_MACOSX or LC_BUILD_VERSION
            if target is not None:
                raise ValueError("Ambiguous macOS deployment target")
            if kind == 0x24 and width == 16:
                target, = unpack_from(order + "I", data, cursor + 8)
            elif kind == 0x32 and width >= 24:
                platform, target, _, tools = unpack_from(order + "4I", data, cursor + 8)
                if platform != 1 or width != 24 + 8 * tools:
                    raise ValueError("Invalid macOS build version")
            else:
                raise ValueError("Invalid Mach-O version command")
        elif kind in (0x25, 0x2F, 0x30):
            raise ValueError("Non-macOS deployment target")
        cursor += width
    if cursor != end or target is None or target < 1 << 16:
        raise ValueError("Missing or invalid macOS deployment target")
    return target


def _targets(data, magic):
    if magic in _THIN:
        yield _thin(data, 0, len(data))
        return

    order, wide = _FAT[magic]
    if len(data) < 8:
        raise ValueError("Truncated Mach-O fat header")
    count, = unpack_from(order + "I", data, 4)
    width = 32 if wide else 20
    # Bound work and reject offsets into the table or into other images.
    table_end = 8 + count * width
    if not 0 < count <= 32 or table_end > len(data):
        raise ValueError("Invalid Mach-O fat table")
    spans = []
    for i in range(count):
        cpu, _, start, size, align = unpack_from(order + ("IIQQI" if wide else "5I"), data, 8 + width * i)
        if (start < table_end or size < 4 or start + size > len(data)
                or align > 63 or start % (1 << align)):
            raise ValueError("Invalid Mach-O slice range")
        spans.append((start, start + size, cpu))
    for start, end, cpu in sorted(spans):
        if start < table_end:
            raise ValueError("Overlapping Mach-O slices")
        table_end = end
        yield _thin(data, start, end - start, cpu)


def inspect_macho(data: bytes) -> str | None:
    """Read the highest macOS minimum across arm64 slices, ignoring the build SDK."""
    magic = data[:4]
    if magic not in _THIN and magic not in _FAT:
        return None
    # Java bytecode shares CAFEBABE, followed by minor/major version, not a
    # small architecture count. Recognize standard and preview class files.
    if magic == b"\xca\xfe\xba\xbe" and len(data) >= 8:
        minor, major = unpack_from(">HH", data, 4)
        if 45 <= major <= 255 and (minor in (0, 65535) or major == 45 and minor <= 3):
            return None
    version = max((v for v in _targets(data, magic) if v is not None), default=None)
    if version is None:
        raise ValueError("No arm64 Mach-O image")
    major, minor, patch = version >> 16, version >> 8 & 255, version & 255
    return f"{major}.{minor}" + (f".{patch}" if patch else "")


def _version(value):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,4}\.[0-9]{1,3}(?:\.[0-9]{1,3})?", value):
        raise ValueError("Invalid macOS target")
    major, minor, patch, *_ = [int(part) for part in value.split(".")] + [0]
    if major > 65535 or minor > 255 or patch > 255:
        raise ValueError("Invalid macOS target")
    return major, minor, patch


def audit_member(name: str, data: bytes, minimum: str = "15.0") -> str | None:
    """Apply the same deployment check to one extracted archive member."""
    limit = _version(minimum)
    basename = Path(str(name).replace("\\", "/")).name
    try:
        target = inspect_macho(data)
    except ValueError as exc:
        raise ValueError(f"{basename}: {exc}") from None
    if target is not None and _version(target) > limit:
        raise ValueError(f"{basename} requires macOS {target}, above the {minimum} target")
    return target


def audit_tree(root: Path, minimum: str = "15.0") -> dict[str, str]:
    """Check unpacked regular files without following symlinks or entering archives."""
    _version(minimum)
    result = {}

    def visit(path):
        try:
            mode = path.lstat().st_mode
            if stat.S_ISDIR(mode):
                for child in sorted(path.iterdir()):
                    visit(child)
                return
            if not stat.S_ISREG(mode):
                if path == root:
                    raise ValueError("Expected a regular file or directory")
                return
            # Skip large archives and map only candidate binaries. Mapping also
            # permits random access to fat image headers without reading the code.
            with path.open("rb") as stream:
                magic = stream.read(4)
                if magic not in _THIN and magic not in _FAT:
                    return
                with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as image:
                    target = audit_member(path.name, image, minimum)
            if target is not None:
                result[path.relative_to(root).as_posix() if path != root else path.name] = target
        except (OSError, OverflowError):
            raise ValueError(f"Cannot inspect {path.name}") from None

    visit(root)
    return result


def audit_payload(archive: ZipFile, index, minimum="15.0"):
    """Inspect the verified installer's raw files and its installable wheel members.

    The bundled Linux grading image is not executed by macOS. Wheel contents
    are examined without extracting them or running a single entry point.
    """
    images = {}
    expanded = 0
    for name in index:
        if not name.startswith("wheels/"):
            with archive.open(name) as stream:
                magic = stream.read(4)
                if magic not in _THIN and magic not in _FAT:
                    continue
                version = audit_member(name, magic + stream.read(), minimum)
            if version:
                images[name] = version
            continue
        if not name.endswith(".whl"):
            raise ValueError("Unexpected package in wheels")
        try:
            with ZipFile(BytesIO(archive.read(name))) as wheel:
                for member in wheel.infolist():
                    expanded += member.file_size
                    if expanded > 512 << 20 or member.file_size > 192 << 20:
                        raise ValueError("Wheel inspection size exceeded")
                    version = audit_member(member.filename, wheel.read(member), minimum)
                    if version:
                        images[name + "!" + member.filename] = version
        except BadZipFile:
            raise ValueError(f"Invalid wheel {Path(name).name}") from None
    return images
