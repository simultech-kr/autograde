"""Compare npm manifest identities to the authenticated institution kit.

Read only package.json at package roots. The reported integrity string covers
the registry tarball, not the installed tree. No npm, JavaScript, installation
scripts or packages are executed. Untrusted names and version text stay local.
"""
from __future__ import annotations

from base64 import b64decode
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat


_MIB = 1 << 20
_NAME = re.compile(r"(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*")
_VERSION = re.compile(r"[0-9][a-zA-Z0-9.+-]{0,63}")


def _require(condition):
    if not condition:
        raise ValueError("Invalid npm component evidence")


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _json(raw, limit=_MIB):
    _require(isinstance(raw, bytes) and 0 < len(raw) <= limit)
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=lambda _: _require(False))
    _require(isinstance(data, dict))
    return data


def _expected(lock, project):
    source, root = _json(lock, 8 * _MIB), _json(project)
    packages = source["packages"]
    _require(source["lockfileVersion"] == 3 and isinstance(packages, dict) and 1 < len(packages) <= 4096)
    direct = {}
    for field in ("dependencies", "optionalDependencies", "devDependencies"):
        group = packages[""].get(field, {})
        _require(isinstance(group, dict) and group == root.get(field, {}))
        direct.update({"node_modules/" + name: version for name, version in group.items()})
    _require(direct and direct.keys() <= packages.keys())
    rows = {}
    for path in sorted(packages.keys() - {""}):
        package = packages[path]
        parts = path.removeprefix("node_modules/").split("/node_modules/")
        name = parts[-1]
        _require(path.startswith("node_modules/") and len(path) <= 512 and len(parts) <= 24
                 and all(_NAME.fullmatch(part) and part != "node_modules" for part in parts)
                 and (len(parts) == 1 or path.rsplit("/node_modules/", 1)[0] in packages)
                 and isinstance(package, dict) and package.get("name", name) == name)
        version, integrity = package["version"], package["integrity"]
        dev, optional = package.get("dev", False), package.get("optional", False)
        license_name = package.get("license", "")
        _require(_VERSION.fullmatch(version) and direct.get(path, version) == version
                 and package["resolved"] == f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"
                 and re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", integrity)
                 and len(b64decode(integrity[7:], validate=True)) == 64
                 and type(dev) is bool and type(optional) is bool
                 and re.fullmatch(r"[A-Za-z0-9().+ -]{0,256}", license_name))
        rows[path] = dict(path=path, name=name, version=version, status="optional_absent" if optional else "missing",
                          dev=dev, optional=optional, license=license_name, integrity=integrity, manifest_sha256=None)
    return rows


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def _child(parent, name, *, directory=True):
    # Keep ancestors pinned. Validate before opening so FIFOs, devices and
    # links cannot cause a read; re-check both the open file and its name.
    before = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if directory:
        _require(stat.S_ISDIR(before.st_mode))
    else:
        _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 < before.st_size <= _MIB)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_DIRECTORY if directory else 0)
    fd = os.open(name, flags, dir_fd=parent)
    try:
        _require(_stamp(before) == _stamp(os.fstat(fd)))
        yield fd
        _require(_stamp(before) == _stamp(os.fstat(fd))
                 == _stamp(os.stat(name, dir_fd=parent, follow_symlinks=False)))
    finally:
        os.close(fd)


@contextmanager
def _root(web):
    path = Path(web).absolute()
    _require(os.name == "posix" and path.anchor == "/" and ".." not in path.parts)
    # The caller supplies a trusted physical web root. Its parent directories
    # may be searchable without permission to list their contents.
    _require(all(stat.S_ISDIR(parent.lstat().st_mode) for parent in reversed(path.parents)))
    with _child(None, path) as root:
        yield root


def _manifests(web):
    remaining = 32 * _MIB
    entries = 8192
    found = {}

    def visit(directory, prefix, *, scope=False, depth=1):
        nonlocal remaining, entries
        _require(depth <= 24)
        with os.scandir(directory) as children:
            for entry in children:
                entries -= 1
                _require(entries >= 0)
                name = entry.name
                if name == ".bin" and not scope:
                    # npm command links are not packages and must not be followed.
                    _require(entry.is_dir(follow_symlinks=False))
                    continue
                if name in {".package-lock.json", ".DS_Store"}:
                    info = entry.stat(follow_symlinks=False)
                    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                    continue
                path = prefix + name
                _require(len(path) <= 1024 and path not in found)
                with _child(directory, name) as package:
                    if name.startswith("@") and not scope:
                        visit(package, path + "/", scope=True, depth=depth)
                        continue
                    with _child(package, "package.json", directory=False) as manifest:
                        size = os.fstat(manifest).st_size
                        remaining -= size
                        _require(remaining >= 0 and len(found) < 4096)
                        raw = os.read(manifest, size + 1)
                        _require(len(raw) == size)
                    metadata = _json(raw)
                    for key in ("name", "version"):
                        _require(isinstance(metadata[key], str) and 0 < len(metadata[key]) <= 256)
                    found[path] = metadata["name"], metadata["version"], sha256(raw).hexdigest()
                    try:
                        os.stat("node_modules", dir_fd=package, follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    with _child(package, "node_modules") as nested:
                        visit(nested, path + "/node_modules/", depth=depth + 1)

    with _root(web) as root, _child(root, "node_modules") as modules:
        visit(modules, "node_modules/")
    return found


def inspect(web: Path, lock: bytes, project: bytes) -> list[dict]:
    """Return one row per locked path and anonymous rows for extra packages."""
    try:
        expected = _expected(lock, project)
        installed = _manifests(web)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError):
        raise ValueError("웹 설치 파일과 패키지 목록을 안전하게 확인할 수 없습니다.") from None
    rows = list(expected.values())
    serial = 0
    for path, (name, version, digest) in sorted(installed.items()):
        row = expected.get(path)
        if row is None:
            serial += 1
            while f"node_modules/unexpected-{serial:04d}" in expected:
                serial += 1
            label = f"unexpected-{serial:04d}"
            rows.append(dict(path=f"node_modules/{label}", name=label, version="", status="unexpected",
                             dev=False, optional=False, license="", integrity="", manifest_sha256=digest))
        else:
            row["manifest_sha256"] = digest
            row["status"] = "present" if (name, version) == (row["name"], row["version"]) else "mismatch"
    return rows
