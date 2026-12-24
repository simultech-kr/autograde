"""Inventory the presenter's pinned offline kit without installing any packages.

The caller authenticates the outer ZIP. KIT-SHA256 binds the wheel set inside
that ZIP. Only distribution metadata and actual notice files leave this reader.
"""
from __future__ import annotations

from email.parser import BytesHeaderParser
from hashlib import sha256
import io
import json
import re
import stat
import zipfile


MIB = 1 << 20
MANIFEST = "server/KIT-SHA256.json"
WHEEL = re.compile(
    r"server/(offline/)?([A-Za-z0-9_.]+)-([0-9][A-Za-z0-9_.!+]*)"
    r"(?:-[0-9][A-Za-z0-9_.]*)?-[A-Za-z0-9_.]+-[A-Za-z0-9_.]+-[A-Za-z0-9_.]+\.whl"
)
NOTICE = re.compile(r"(?:licen[cs]e|copying|copyright|notice|authors)(?:[._-].+)?", re.I)


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _members(archive):
    files, seen = {}, set()
    _require(len(archive.infolist()) <= 4096, "Too many ZIP members")
    for item in archive.infolist():
        path = item.filename.removesuffix("/")
        kind = stat.S_IFMT(item.external_attr >> 16)
        _require(item.orig_filename == item.filename and len(path) <= 512
                 and all(p not in (".", "..") and re.fullmatch(r"[A-Za-z0-9_.!+-]+", p)
                         for p in path.split("/"))
                 and kind in (0, stat.S_IFDIR if item.is_dir() else stat.S_IFREG)
                 and not item.flag_bits & 1 and path.lower() not in seen,
                 "Unsafe or duplicate member in Python kit")
        seen.add(path.lower())
        if not item.is_dir():
            files[path] = item
    return files


def _read(archive, item, limit):
    _require(item is not None and 0 < item.file_size <= limit and
             item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
             "Missing, empty or oversized Python kit member")
    with archive.open(item) as stream:
        data = stream.read(limit + 1)
    _require(len(data) == item.file_size, "Incomplete Python kit member")
    return data


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs), "Duplicate key in kit manifest")
    return obj


def _canonical(name):
    return re.sub("[-_.]+", "-", name).lower()


def _inspect(wheel, match, notices):
    offline, distribution, version = match.groups()
    prefix = f"{distribution}-{version}.dist-info/"
    files = _members(wheel)
    _require(all(path.startswith(prefix) for path in files if ".dist-info/" in path.lower()),
             "Unexpected distribution metadata directory")
    data = _read(wheel, files.get(prefix + "METADATA"), MIB)
    metadata = BytesHeaderParser().parsebytes(data)
    _require(not metadata.defects and
             all(len(metadata.get_all(key, [])) == 1 for key in ("Name", "Version")) and
             all(len(metadata.get_all(key, [])) <= 1 for key in ("License", "License-Expression")),
             "Missing or ambiguous wheel metadata")
    name = str(metadata["Name"])
    package = _canonical(name)
    first_party = package == "school-autograde"
    _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", name) and
             package == _canonical(distribution) and metadata["Version"] == version and
             len(version) <= 64 and first_party == (offline is None),
             "Wheel name, location or version differs from METADATA")
    declared = str(metadata.get("License-Expression") or metadata.get("License", ""))
    _require(len(declared) <= 256 and declared.isprintable(), "Unsupported license declaration")

    # Current wheels store License-File under licenses/. Older wheels put it
    # directly beside METADATA and sometimes omit the header altogether.
    selected = {path for path in files if path.startswith(prefix + "licenses/") or
                (path.startswith(prefix) and NOTICE.fullmatch(path[len(prefix):]))}
    fields = metadata.get_all("License-File", [])
    _require(len(fields) <= 64, "Too many License-File fields")
    for field in fields:
        candidates = {prefix + str(field), prefix + "licenses/" + str(field)}.intersection(files)
        # A field must never promote unrelated private metadata into a notice.
        _require(len(candidates) == 1 and candidates <= selected, "Unexpected or missing License-File")
    _require(len(selected) <= 64 and sum(files[p].file_size for p in selected) <= 4 * MIB,
             "Too many or oversized notices")
    paths = []
    for index, path in enumerate(sorted(selected), 1):
        filename = path.split("/")[-1].removesuffix(".txt")
        _require(len(filename) <= 100, "Unexpected notice filename")
        output = f"notices/wheels/{package}-{version}/{index:02}-{filename}.txt"
        raw = _read(wheel, files[path], MIB)
        _require(raw.decode("utf-8").strip() and b"\x00" not in raw, "Invalid notice text")
        notices[output] = raw
        paths.append(output)
    return dict(name=name, version=version, declared=declared, first_party=first_party, notices=paths)


def inspect_wheels(offline: zipfile.ZipFile) -> tuple[dict, dict[str, bytes]]:
    """Return wheel facts and the corresponding unmodified notice bytes."""
    files = _members(offline)
    manifest = json.loads(_read(offline, files.get(MANIFEST), MIB), object_pairs_hook=_unique)
    _require(isinstance(manifest, dict), "Invalid kit manifest")
    paths = sorted(name for name in files if name.lower().endswith(".whl"))
    _require(1 < len(paths) <= 64 and
             set(paths) == {"server/" + key for key in manifest if key.lower().endswith(".whl")} and
             sum(files[p].file_size for p in paths) <= 64 * MIB,
             "Unexpected or incomplete wheel set")
    components, notices, seen = [], {}, set()
    for path in paths:
        match = WHEEL.fullmatch(path)
        _require(match and _canonical(match[2]) not in seen, "Invalid or duplicate kit wheel")
        seen.add(_canonical(match[2]))
        raw = _read(offline, files[path], 32 * MIB)
        digest = sha256(raw).hexdigest()
        _require(digest == manifest[path.removeprefix("server/")], "Wheel SHA-256 mismatch")
        with zipfile.ZipFile(io.BytesIO(raw)) as wheel:
            row = _inspect(wheel, match, notices)
        _require(sum(map(len, notices.values())) <= 8 * MIB, "Oversized kit notices")
        components.append(dict(row, path=path, sha256=digest))
    _require("school-autograde" in seen, "Missing server wheel")
    return {"components": components}, notices
