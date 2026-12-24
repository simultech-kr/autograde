"""Collect original notice text for installed web packages without running npm.

The caller authenticates both the institution lockfile and its successful
inspection report. Registry SHA-512 authenticates the tarball, while the
installed package.json hash binds it to the observed package. These checks
do not establish the provenance of every bundle or grant redistribution rights.
"""
from __future__ import annotations

from base64 import b64decode, b64encode
import gzip
from hashlib import sha256, sha512
import io
import json
from pathlib import Path
import re
import tarfile
import zlib

if __package__:
    from .delivery_signature.verify import _regular
    from .installation_review import web
else:
    from delivery_signature.verify import _regular
    from installation_review import web


_MIB = 1 << 20
_NOTICE = re.compile(r"(?:licen[cs]e|notice|copyright(?:notice)?|copying|third[-_ ]?party[-_ ]?notices?(?:text)?)"
                     r"(?:[-_][a-z0-9.+-]+)?(?:\.(?:txt|md|rst))?", re.I | re.ASCII)


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _installed(lockfile, inventory):
    _require(inventory["schema"] == "autograde.installation-review.v1" and inventory["passed"] is True
             and inventory["changed_sources"] == [] and isinstance(inventory["components"], list),
             "A matching successful installation inspection is required")
    # The inspector already compared package.json with the lockfile. Apply
    # the same lockfile v3 path, registry URL, version and SHA-512 constraints.
    root = web._json(lockfile, 8 * _MIB)["packages"][""]
    expected = web._expected(lockfile, json.dumps(root).encode())
    present = []
    for item in inventory["components"]:
        if item["ecosystem"] != "npm":
            continue
        row = expected.pop(item["path"], None)
        _require(row and item["first_party"] is False and
                 all(item[k] == row[k] for k in ("name", "version", "integrity", "license"))
                 and all(item[k] is row[k] for k in ("dev", "optional")), "npm inventory differs from lockfile")
        if item["status"] == "optional_absent":
            _require(row["optional"] and item["manifest_sha256"] is None, "Invalid absent npm component")
            continue
        _require(item["status"] == "present" and re.fullmatch("[a-f0-9]{64}", item["manifest_sha256"]),
                 "Invalid installed npm component")
        present.append(item)
    _require(not expected and present, "Incomplete npm inventory")
    return sorted(present, key=lambda row: row["path"])


def _tarball(cache, integrity):
    digest = b64decode(integrity[7:], validate=True)
    key = digest.hex()
    path = cache / "_cacache/content-v2/sha512" / key[:2] / key[2:4] / key[4:]
    with _regular(path) as (stream, size):
        _require(0 < size <= 80 * _MIB, "Unexpected npm cache entry size")
        data = stream.read(size + 1)
    _require(len(data) == size and "sha512-" + b64encode(sha512(data).digest()).decode("ascii") == integrity,
             "npm tarball SHA-512 mismatch")
    return data


class _LimitedGzip(gzip.GzipFile):
    """Limit the total uncompressed stream including tar padding and metadata."""
    def read(self, size=-1):
        _require(0 <= size <= 320 * _MIB - self.tell(), "Oversized npm archive")
        return super().read(size)


def _texts(data, component):
    # npm strips one archive directory. DefinitelyTyped archives have names
    # such as "node v24.19" rather than the usual "package".
    root = None
    seen = set()
    selected = {}
    manifest = None
    size = 0
    libvips = component["name"].startswith("@img/sharp-libvips-")
    with _LimitedGzip(fileobj=io.BytesIO(data), mode="rb") as stream, \
            tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            name = member.name
            parts = name.split("/")
            root = root or parts[0]
            _require(len(seen) < 25000 and len(name) <= 1024 and
                     re.fullmatch(r"[A-Za-z0-9@&+_.%/!#~$() =\[\]-]+", name) and
                     all(p and not p.endswith((".", " ")) for p in parts)
                     and parts[0] == root and name.casefold() not in seen
                     and member.type in (tarfile.DIRTYPE, tarfile.REGTYPE, tarfile.AREGTYPE)
                     and not member.issparse() and member.size >= 0,
                     "Invalid, linked or ambiguous npm tar member")
            seen.add(name.casefold())
            if member.isdir():
                _require(member.size == 0, "Unexpected npm directory payload")
                continue
            _require(len(parts) > 1, "Missing npm archive prefix")
            direct = len(parts) == 2
            is_manifest = direct and parts[-1] == "package.json"
            supplement = direct and libvips and parts[-1] in ("README.md", "versions.json")
            if not (is_manifest or supplement or _NOTICE.fullmatch(parts[-1])):
                continue
            size += member.size
            _require(0 < member.size <= _MIB and size <= 8 * _MIB and len(selected) < 1024,
                     "Unexpected npm evidence size")
            raw = archive.extractfile(member).read()
            _require(len(raw) == member.size and b"\0" not in raw and raw.decode("utf-8").strip(),
                     "Invalid npm notice or package metadata")
            if is_manifest:
                manifest = web._json(raw)
                _require(sha256(raw).hexdigest() == component["manifest_sha256"]
                         and (manifest["name"], manifest["version"]) == (component["name"], component["version"])
                         and manifest.get("license", "") == component["license"],
                         "npm tarball does not match installed package.json")
            else:
                group = "supplements" if supplement else "notices" if direct else "nested"
                selected[name] = group, raw
        # Force the gzip trailer check even when tar stops at its end markers.
        while stream.read(64 * 1024):
            pass
    _require(manifest is not None, "Missing root npm package.json")
    return selected


def collect(lockfile: bytes, inventory: dict, cache: Path) -> tuple[list[dict], dict[str, bytes]]:
    """Match every installed npm package. Never infer permission from a parent notice."""
    rows, files = [], {}
    size = 0
    try:
        for index, item in enumerate(_installed(lockfile, inventory), 1):
            data = _tarball(cache, item["integrity"])
            row = {k: item[k] for k in ("name", "version", "path", "license", "integrity",
                                        "manifest_sha256", "optional", "dev")}
            row.update(sha256=sha256(data).hexdigest(), notices=[], nested=[], supplements=[], origins={})
            evidence = _texts(data, item)
            for n, (origin, (group, raw)) in enumerate(sorted(evidence.items()), 1):
                # Neither npm names nor archive names are used as filesystem paths.
                path = f"notices/npm/{index:04d}/{n:04d}.txt"
                size += len(raw)
                _require(size <= 32 * _MIB and len(files) < 8192, "Too many npm notices")
                files[path] = raw
                row[group].append(path)
                row["origins"][path] = origin
            rows.append(row)
    except (KeyError, TypeError, AttributeError, OSError, EOFError, RecursionError,
            tarfile.TarError, zlib.error, UnicodeError):
        raise ValueError("Cannot verify npm inventory or cached archive") from None
    return rows, files
