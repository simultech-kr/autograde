"""Rewrite native code in pinned Mac trial wheels without extracting or running it."""
from __future__ import annotations

from base64 import urlsafe_b64encode
from collections.abc import Callable
import csv
import hashlib
from io import BytesIO, StringIO
import stat
import unicodedata
from zipfile import BadZipFile, ZipFile

if __package__:
    from .mac_trial_compat import inspect_macho
else:
    from mac_trial_compat import inspect_macho


def _read(data):
    files = {}
    native = []
    names = set()
    directories = set()
    expanded = 0
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            for item in entries:
                name = item.filename
                parts = name.removesuffix("/").split("/")
                if (name != item.orig_filename or any(part in ("", ".", "..") for part in parts)
                        or any(ch in name for ch in "\\:!") or not name.isprintable()):
                    raise ValueError("Unsafe wheel member path")
                # Reject aliases on the default case-insensitive macOS filesystem.
                key = unicodedata.normalize("NFD", name.removesuffix("/")).casefold()
                if key in names:
                    raise ValueError("Duplicate wheel member")
                names.add(key)
                expected = stat.S_IFDIR if item.is_dir() else stat.S_IFREG
                if stat.S_IFMT(item.external_attr >> 16) not in (0, expected) or item.flag_bits & 1:
                    raise ValueError("Unsupported wheel member type")
                expanded += item.file_size
                if expanded > 512 << 20 or item.file_size > 192 << 20:
                    raise ValueError("Wheel inspection size exceeded")
                if item.is_dir():
                    if item.file_size:
                        raise ValueError("Nonempty wheel directory entry")
                    directories.add(key)
                    continue
                raw = archive.read(item)
                files[name] = raw
                if inspect_macho(raw) is not None:
                    native.append(name)
            for key in names:
                parent = key.rpartition("/")[0]
                while parent:
                    if parent in names and parent not in directories:
                        raise ValueError("Wheel file used as directory")
                    parent = parent.rpartition("/")[0]
            return entries, archive.comment, files, native
    except (BadZipFile, NotImplementedError, EOFError) as exc:
        raise ValueError("Invalid wheel archive") from exc


def _digest(algorithm, raw):
    if algorithm not in ("sha256", "sha384", "sha512"):
        raise ValueError("Unsupported wheel RECORD hash")
    encoded = urlsafe_b64encode(hashlib.new(algorithm, raw).digest()).rstrip(b"=")
    return algorithm + "=" + encoded.decode("ascii")


def _records(files, native):
    candidates = [name for name in files if name.count("/") == 1 and name.endswith(".dist-info/RECORD")]
    if len(candidates) != 1:
        raise ValueError("Expected exactly one wheel RECORD")
    record = candidates[0]
    signatures = {name for name in files if name.casefold().endswith((".dist-info/record.jws", ".dist-info/record.p7s"))}
    if signatures and native:
        raise ValueError("Cannot rewrite a signed native wheel")

    # Keep the original line endings, quoting and order for all untouched rows.
    rows = {}
    try:
        for line in StringIO(files[record].decode("utf-8"), newline=""):
            name, digest, size = next(csv.reader([line], strict=True))
            if name not in files or name in rows:
                raise ValueError
            algorithm = digest.partition("=")[0]
            if name == record:
                if digest or size:
                    raise ValueError
            elif size != str(len(files[name])) or digest != _digest(algorithm, files[name]):
                raise ValueError
            rows[name] = (line, algorithm)
    except (ValueError, csv.Error, StopIteration) as exc:
        raise ValueError("Invalid wheel RECORD row or file digest") from exc
    if rows.keys() != files.keys() - signatures:
        raise ValueError("Incomplete wheel RECORD")
    return record, rows


def verify_wheel(data: bytes) -> None:
    """Verify archive paths and file coverage, hashes and sizes independently of signing."""
    _, _, files, native = _read(data)
    _records(files, native)


def rewrite_wheel(name: str, data: bytes, transform: Callable[[str, bytes], bytes]) -> bytes:
    """Apply transform only to verified Mach-O members and reseal their RECORD entries."""
    filename = name.removeprefix("wheels/")
    if not filename.endswith(".whl") or not filename.isprintable() or any(ch in filename for ch in "/\\:!"):
        raise ValueError("Invalid wheel name")
    entries, comment, files, native = _read(data)
    if not native:
        return data
    record, rows = _records(files, native)
    changed = False
    for path in native:
        updated = transform(f"wheels/{filename}!{path}", files[path])
        if not isinstance(updated, bytes) or inspect_macho(updated) is None:
            raise ValueError("Expected Mach-O bytes from wheel transform")
        if updated == files[path]:
            continue
        files[path] = updated
        original, algorithm = rows[path]
        ending = original[len(original.rstrip("\r\n")):]
        row = StringIO(newline="")
        csv.writer(row, lineterminator=ending).writerow((path, _digest(algorithm, updated), len(updated)))
        rows[path] = (row.getvalue(), algorithm)
        changed = True
    if not changed:
        return data
    files[record] = "".join(line for line, _ in rows.values()).encode("utf-8")
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.comment = comment
        for item in entries:
            archive.writestr(item, files.pop(item.filename, b""))
    result = output.getvalue()
    verify_wheel(result)
    return result
