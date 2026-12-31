"""Bind installed dependency files to the supplier's independently pinned wheels.

This complements python_env.inspect: a local RECORD alone cannot attest to the
original file bytes. Never open paths supplied by RECORD or import installed code.
"""
from __future__ import annotations

import csv
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
import zlib

from scripts.installation_review import python_env


_MIB = 1 << 20
_GENERATED = {"INSTALLER", "RECORD", "REQUESTED", "direct_url.json"}
_ERROR = "Python 의존성 원본과 설치 파일의 대조를 완료할 수 없습니다."


def _check(condition):
    if not condition:
        raise ValueError(_ERROR)


def _fingerprint(files, dist):
    # Paths and lengths are part of the digest. File hashes follow RECORD's
    # URL-safe SHA-256 convention, but are computed from observed bytes.
    selected = {name: value for name, value in files.items()
                if not (name.rpartition("/")[0] == dist and name.rpartition("/")[2] in _GENERATED)}
    _check(dist + "/METADATA" in selected)
    return sha256(json.dumps(selected, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def wheel_digest(raw: bytes) -> str:
    """Compute the comparison digest for one authenticated supplier wheel."""
    _check(isinstance(raw, bytes) and 0 < len(raw) <= 32 * _MIB)
    try:
        with ZipFile(io.BytesIO(raw)) as wheel:
            entries = wheel.infolist()
            _check(0 < len(entries) <= 12000 and sum(x.file_size for x in entries) <= 128 * _MIB)
            metadata, = [x for x in entries if x.filename.endswith(".dist-info/METADATA")]
            dist = metadata.filename.partition("/")[0]
            _check(python_env._DIST.fullmatch(dist) and metadata.file_size <= _MIB)
            data = dist.removesuffix(".dist-info") + ".data"
            files, seen = {}, set()
            for member in entries:
                name = member.filename.removesuffix("/")
                parts = name.split("/")
                _check(member.orig_filename == member.filename and len(name) <= 768
                       and name not in seen and "\\" not in name
                       and all(part not in ("", ".", "..") for part in parts)
                       and not member.flag_bits & 1 and member.compress_type in (ZIP_STORED, ZIP_DEFLATED)
                       and member.file_size <= 32 * _MIB)
                seen.add(name)
                mode = stat.S_IFMT(member.external_attr >> 16)
                if member.is_dir():
                    _check(not member.file_size and mode in (0, stat.S_IFDIR))
                    continue
                _check(mode in (0, stat.S_IFREG))
                if parts[0].endswith(".data"):
                    # In these releases only dill places scripts outside site-packages.
                    _check(parts[0] == data and len(parts) >= 3 and parts[1] == "scripts")
                    continue
                if name.endswith(".pyc"):
                    continue
                files[name] = python_env._digest(wheel.read(member))
            _check(dist + "/RECORD" in files)
            return _fingerprint(files, dist)
    except (BadZipFile, EOFError, RuntimeError, zlib.error, ValueError, OSError) as exc:
        raise ValueError(_ERROR) from exc


def _snapshot(venv):
    path = Path(venv).absolute()
    _check(path.anchor == "/" and ".." not in path.parts and path.resolve(strict=True) == path)
    before = python_env._stamp(path.lstat())
    root = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        _check(python_env._stamp(os.fstat(root)) == before)
        with python_env._folder(root, ("lib",)) as lib:
            with python_env._folder(lib, ("python3.12",)) as python:
                with python_env._folder(python, ("site-packages",)) as site:
                    snapshot = python_env._inventory(site, 12)
        _check(python_env._stamp(os.fstat(root)) == before == python_env._stamp(path.lstat()))
        return snapshot
    finally:
        os.close(root)


def verify(venv: Path, rows: list[dict], pins: dict[str, str]) -> None:
    """Mark mismatches in rows returned by python_env.inspect, preserving all other verdicts."""
    pending = [row for row in rows if row["status"] == "present" and not row["first_party"]]
    if not pending:
        return
    try:
        files, distributions, headers = _snapshot(venv)
        mismatches, seen = [], set()
        for row in pending:
            name = row["name"]
            dist, version = distributions[name]
            raw = headers[dist + "/METADATA"]
            _check(version == row["version"] and sha256(raw).hexdigest() == row["manifest_sha256"])
            covered = set()
            matched = python_env._record_matches(dist, files, headers, covered)
            _check(not seen.intersection(covered))
            seen.update(covered)
            if not matched or _fingerprint({key: files[key] for key in covered}, dist) != pins.get(name):
                mismatches.append(row)
        for row in mismatches:
            row["status"] = "mismatch"
    except (OSError, ValueError, RuntimeError, csv.Error, KeyError) as exc:
        raise ValueError(_ERROR) from exc
