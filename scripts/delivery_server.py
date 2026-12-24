"""Bind the two Python evaluation kits to the same app and record server locks.

Reads a caller-authenticated installation kit entirely in memory. Lock rows
describe possible installations, including other platforms and development
dependencies. They do not assert which packages an institution has installed.
"""
from __future__ import annotations

from base64 import b64decode
from hashlib import sha256
import io
import json
import re
import tarfile
import zipfile
import zlib

from delivery_wheels import MIB, _canonical, _members, _read, _require, _unique


KIT = "Autograde-Institution-Python"
MANIFEST = "source/.autograde-source-manifest.json"
REQUIREMENTS = "source/release/server-requirements.txt"
LOCK = "source/web/package-lock.json"
# The builder adds operator instructions and sample profiles after source export.
EXTRAS = {"RELEASE.json", "START-HERE.md", MANIFEST} | {
    f"source/config/deployment/institution-{os}.example.json" for os in ("ubuntu", "macos", "windows-wsl2")
} | {
    f"source/docs/operations/{topic}.md" for topic in ("deployment-installers", "asgi-portal",
                                                       "instructor-personal-auth", "isolated-instructor-authoring",
                                                       "institution-operations")
}
MARKER = (r"(?:platform_python_implementation|python_full_version|implementation_name) "
          r"(?:!=|==|>=|<=|<|>) '[A-Za-z0-9.]{1,32}'")
NPM_NAME = re.compile(r"(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*")


def _digest(data):
    return sha256(data).hexdigest()


def _json(data):
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    _require(isinstance(obj, dict), "Invalid server JSON")
    return obj


def _checksums(data):
    sums = {}
    for line in data.decode("ascii").splitlines():
        digest, separator, path = line.partition("  ")
        _require(separator and path and path not in sums and re.fullmatch("[0-9a-f]{64}", digest),
                 "Invalid or duplicate SHA256SUMS entry")
        sums[path] = digest
    return sums


def _unpack(institution):
    entries = _members(institution)
    filename = KIT + ".tar.gz"
    data = _read(institution, entries.get(filename), 16 * MIB)
    digest = _digest(data)
    sums = _checksums(_read(institution, entries.get("SHA256SUMS"), MIB))
    _require(sums.get(filename) == digest, "Server archive SHA-256 mismatch")

    decoder = zlib.decompressobj(31)
    plain = decoder.decompress(data, 32 * MIB)
    _require(decoder.eof and not decoder.unused_data, "Oversized or trailing gzip data")
    files, seen = {}, set()
    with tarfile.open(fileobj=io.BytesIO(plain), mode="r:") as archive:
        for item in archive:
            path = item.name.removeprefix(KIT + "/")
            _require(item.name != path and item.isfile() and item.sparse is None
                     and set(item.pax_headers) <= {"path"} and 0 <= item.size <= 8 * MIB
                     and len(path) <= 512 and len(files) < 4096 and path.lower() not in seen and
                     all(p not in (".", "..") and re.fullmatch(r"[A-Za-z0-9_.+-]+", p)
                         for p in path.split("/")), "Unsafe or duplicate installation member")
            seen.add(path.lower())
            files[path] = archive.extractfile(item).read()
        tail = plain[archive.offset:]
        _require(len(tail) >= 1024 and not any(tail), "Invalid installation TAR ending")
    expected = _checksums(files.pop("SHA256SUMS"))
    _require(expected == {key: _digest(value) for key, value in files.items()}, "Installation checksums differ")
    return digest, files, expected


def _release(files, sums, app):
    manifest = _json(files[MANIFEST])
    sources = {"source/" + path: digest for path, digest in manifest.items()}
    _require(not sources.keys() & EXTRAS and sources == {k: v for k, v in sums.items() if k not in EXTRAS}
             and all(k.startswith("source/") or k in EXTRAS for k in sums)
             and app in sources and sum(k.endswith(".whl") for k in sources) == 1,
             "Installation source manifest differs")
    release = _json(files["RELEASE.json"])
    _require(re.fullmatch("[0-9a-f]{40}", release["source_commit"])
             and type(release["modified"]) is bool and type(release["trial"]) is bool
             and (not release["modified"] or release["trial"]) and release["production_approved"] is False
             and type(release["source_files"]) is int and release == dict(
                 schema="autograde.python-installation.v1", source_commit=release["source_commit"],
                 modified=release["modified"], trial=release["trial"], production_approved=False,
                 source_files=len(manifest), manifest_sha256=sums[MANIFEST], wheel_sha256=sums[app],
                 requirements_sha256=sums[REQUIREMENTS]),
             "Inconsistent installation receipt")
    return release


def _payload(data):
    # ZIP compression and timestamps may differ. Include every file, even RECORD.
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = _members(archive)
        _require(files and sum(item.file_size for item in files.values()) <= 32 * MIB,
                 "Unexpected server wheel payload size")
        # Empty package markers are real members and must compare by name too.
        return {path: _digest(_read(archive, item, 8 * MIB) if item.file_size else archive.read(item))
                for path, item in files.items()}


def _python(data, components):
    provided = {(_canonical(row["name"]), row["version"]): row["sha256"]
                for row in components if not row["first_party"]}
    rows, seen = [], set()
    # The installation builder exports pinned uv requirements with hash continuations.
    for line in data.decode("ascii").replace("\\\n", " ").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        requirement, *hashes = line.split("--hash=sha256:")
        target, _, marker = requirement.strip().partition(" ; ")
        name, _, version = target.partition("==")
        _require(re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,95}", name) and
                 re.fullmatch(r"[0-9][a-zA-Z0-9.!+_-]{0,63}", version) and
                 (not marker or all(re.fullmatch(MARKER, term) for term in marker.split(" and ")))
                 and hashes and all(re.fullmatch("[0-9a-f]{64}", h.strip()) for h in hashes),
                 "Unexpected server dependency pin")
        key = (_canonical(name), version)
        _require(key not in seen, "Ambiguous server dependency")
        seen.add(key)
        if key in provided:
            _require(provided[key] in {h.strip() for h in hashes}, "Presenter wheel missing from server hashes")
        rows.append(dict(name=name, version=version, marker=marker, matched_wheel=key in provided))
    _require(provided and provided.keys() <= seen, "Presenter dependency missing from server pins")
    return rows


def _web(lock, project):
    packages = lock["packages"]
    _require(lock["lockfileVersion"] == 3 and 1 < len(packages) <= 4096, "Unexpected npm lock")
    root = packages[""]
    direct = {}
    for field in ("dependencies", "devDependencies", "optionalDependencies"):
        group = root.get(field, {})
        _require(isinstance(group, dict) and group == project.get(field, {}), "Web manifest differs from lock")
        direct.update({"node_modules/" + name: version for name, version in group.items()})
    _require(direct and direct.keys() <= packages.keys(), "Missing direct web dependency")

    rows = []
    for path in sorted(packages.keys() - {""}):
        record = packages[path]
        parts = path.removeprefix("node_modules/").split("/node_modules/")
        name, version = parts[-1], record["version"]
        integrity, declared = record["integrity"], record.get("license", "")
        dev, optional = record.get("dev", False), record.get("optional", False)
        _require(path.startswith("node_modules/") and len(path) <= 512 and
                 all(NPM_NAME.fullmatch(part) for part in parts) and record.get("name", name) == name and
                 re.fullmatch(r"[0-9][a-zA-Z0-9.+-]{0,63}", version) and direct.get(path, version) == version
                 and re.fullmatch(r"[A-Za-z0-9().+ -]{0,256}", declared)
                 and type(dev) is bool and type(optional) is bool
                 and record["resolved"] == f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"
                 and integrity.startswith("sha512-") and len(integrity) == 95
                 and len(b64decode(integrity[7:], validate=True)) == 64, "Unexpected npm lock entry")
        rows.append(dict(name=name, version=version, declared=declared, dev=dev, optional=optional,
                         direct=path in direct, integrity=integrity, path=path))
    return rows


def inspect_server(institution: zipfile.ZipFile, offline: zipfile.ZipFile, wheels: dict) -> dict:
    """Check the server's source receipt and return a URL-free dependency inventory."""
    try:
        digest, files, sums = _unpack(institution)
        components = wheels["components"]
        entries = _members(offline)
        paths = {path for path in entries if path.lower().endswith(".whl")}
        _require(1 < len(paths) == len(components) <= 64 and paths == {row["path"] for row in components}
                 and sum(entries[p].file_size for p in paths) <= 64 * MIB,
                 "Presenter wheel set differs")
        own, = [row for row in components if row["first_party"]]
        _require(re.fullmatch(r"server/school_autograde-[0-9][a-zA-Z0-9_.+!]*-py3-none-any\.whl", own["path"]),
                 "Unexpected server wheel name")
        app = "source/release/" + own["path"].removeprefix("server/")
        release = _release(files, sums, app)
        for row in components:
            contents = _read(offline, entries[row["path"]], 32 * MIB)
            _require(_digest(contents) == row["sha256"], "Presenter wheel changed")
            if row is own:
                _require(_payload(contents) == _payload(files[app]), "Server wheel payloads differ")
        return dict(release=release, sha256=digest, app_payload_identical=True,
                    python=_python(files[REQUIREMENTS], components),
                    web=_web(_json(files[LOCK]), _json(files["source/web/package.json"])),
                    requirements_sha256=sums[REQUIREMENTS], web_lock_sha256=sums[LOCK])
    except (KeyError, TypeError, AttributeError, RecursionError, OSError, zlib.error,
            tarfile.TarError, zipfile.BadZipFile, RuntimeError) as exc:
        raise ValueError("Malformed server delivery") from exc
