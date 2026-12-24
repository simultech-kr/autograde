"""One offline student ZIP per lesson, sharing the compressed Python runtime."""
from __future__ import annotations

from io import BytesIO
from struct import pack
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
import zlib


_PAGE = "Autograde-Python-Lab.html"
# Match python_lab_browser's limits without importing the server into the builder.
_MAX_PAGE = 24 * 1024 * 1024
_MAX_ZIP = 8 * 1024 * 1024


def _deflate(data: bytes, flush: int) -> bytes:
    stream = zlib.compressobj(level=6, wbits=-zlib.MAX_WBITS)
    return stream.compress(data) + stream.flush(flush)


def _fragments(head: bytes, packed_size: int, size: int, crc: int) -> tuple[bytes, bytes]:
    # Single unencrypted ZIP32 entry, no extra fields or data descriptor.
    # Both headers use version 2.0 and the DOS epoch (1980-01-01 00:00).
    name = _PAGE.encode("ascii")
    fields = pack("<5H3I2H", 20, 0, ZIP_DEFLATED, 0, 33, crc, packed_size, size, len(name), 0)
    local = b"PK\x03\x04" + fields + name
    directory = (b"PK\x01\x02" + pack("<H", (3 << 8) | 20) + fields
                 + pack("<3H2I", 0, 0, 0, 0o100644 << 16, 0) + name)
    end = pack("<4s4H2IH", b"PK\x05\x06", 0, 0, 1, 1, len(directory), len(local) + packed_size, 0)
    return local + head, directory + end


def _verify(before: bytes, common: bytes, after: bytes, prefix: bytes, suffix: bytes) -> None:
    # Actually inflate and check the CRC for each lesson. Compare in chunks so
    # verification never needs a second full copy of the uncompressed runtime.
    try:
        with ZipFile(BytesIO(before + common + after)) as archive:
            if archive.namelist() != [_PAGE] or archive.getinfo(_PAGE).file_size != len(prefix) + len(suffix):
                raise ValueError("Unexpected student ZIP entry")
            with archive.open(_PAGE) as entry:
                for part in (prefix, suffix):
                    expected = memoryview(part)
                    for start in range(0, len(part), 256 * 1024):
                        block = expected[start:start + 256 * 1024]
                        if entry.read(len(block)) != block:
                            raise ValueError("Student ZIP contents differ from the supplied page")
    except (BadZipFile, zlib.error, EOFError) as exc:
        raise ValueError("Invalid student ZIP") from exc


def make_handouts(prefixes: dict[str, bytes], suffix: bytes) -> tuple[bytes, dict[str, tuple[bytes, bytes]]]:
    """Return shared bytes and per-lesson (before, after) for before + shared + after.

    Callers supply public student content only. Keys stay outside the ZIP.
    """
    if not prefixes or not isinstance(suffix, bytes) or not suffix:
        raise ValueError("Expected lessons and a nonempty shared runtime")
    for key, prefix in prefixes.items():
        if not isinstance(key, str) or not key or not isinstance(prefix, bytes) or not prefix:
            raise ValueError("Expected a lesson name and a nonempty byte prefix")
        if len(prefix) + len(suffix) > _MAX_PAGE:
            raise ValueError("Student page exceeds the size limit")

    # Z_FULL_FLUSH ends a non-final block on a byte boundary and resets the
    # sliding dictionary. A fresh raw stream can then supply the final blocks.
    common = _deflate(suffix, zlib.Z_FINISH)
    parts = {}
    for key, prefix in prefixes.items():
        head = _deflate(prefix, zlib.Z_FULL_FLUSH)
        crc = zlib.crc32(suffix, zlib.crc32(prefix))
        before, after = _fragments(head, len(head) + len(common), len(prefix) + len(suffix), crc)
        if len(before) + len(common) + len(after) > _MAX_ZIP:
            raise ValueError("Student ZIP exceeds the size limit")
        _verify(before, common, after, prefix, suffix)
        parts[key] = before, after
    return common, parts
