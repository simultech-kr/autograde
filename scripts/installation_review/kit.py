"""Read only reviewed reference files and compare the installed source snapshot.

Neither the installer's mutable JSON files nor the installed package manager
choose the paths to inspect. The release pin comes from the inspection tool.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import stat
import tarfile
import zipfile

LEGACY_RELEASE = "R9.8"
LEGACY_SHA256 = "52c7f942840ec99a52ddd26fde82bc618a91c32fa8842ab4799bddcbec6c19fc"
PREVIOUS_RELEASE = "R10.4"
PREVIOUS_SHA256 = "bcf704bf59d4403dbd4478fd38ea4d1ca5a557db9ac965cb21ca7e29b3e4e1b4"
PRECHECK_RELEASE = "R10.8"
PRECHECK_SHA256 = "0b817534bff5c518949477f023ecf6ca88109e6e23fbdd98c49ccf7128785d44"
RELEASE = "R10.10"
KIT_SHA256 = "9921739bf5c122c980d89ecbe2c5a3d0e38c06368a0f0cc703f95a0bbc4464f4"
CASE_MODULES = ("src/autograde/instructor_case_batch.py", "src/autograde/instructor_case_table.py")
LAB = "release/Autograde-Python-Lab.zip"
LAB_SHA256 = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
PAGE = "Autograde-Python-Lab.html"
PAGE_SHA256 = "977834131912361fe2cb2753da340e841537bf7e932b58db28d1634c15bfa49c"
_PREFIX = "Autograde-Institution-Python/"
_MANIFEST = ".autograde-source-manifest.json"
_MIB = 1 << 20


def approved_archives():
    return ((RELEASE, KIT_SHA256), (PRECHECK_RELEASE, PRECHECK_SHA256),
            (PREVIOUS_RELEASE, PREVIOUS_SHA256), (LEGACY_RELEASE, LEGACY_SHA256))


@dataclass(frozen=True)
class Kit:
    release: str
    digest: str
    commit: str
    trial: bool
    manifest: dict
    pins: bytes
    wheel: bytes
    project: bytes
    lockfile: bytes


def _unique(pairs):
    value = dict(pairs)
    if len(pairs) != len(value):
        raise ValueError("duplicate key")
    return value


def _json(data):
    value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    if type(value) is not dict:
        raise ValueError("not a JSON object")
    return value


def regular_path(path):
    """Keep the original path until explicit checks on every ancestor."""
    path = Path(path).expanduser().absolute()
    if ".." in path.parts or any(p.is_symlink() for p in (*reversed(path.parents), path)):
        raise ValueError("linked or ambiguous path")
    return path


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _read(path: Path, maximum: int) -> bytes:
    before = regular_path(path).lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > maximum:
        raise ValueError("invalid file")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ValueError("file changed")
        data = stream.read(maximum + 1)
        if (len(data) != before.st_size or _stamp(os.fstat(stream.fileno())) != _stamp(before)
                or _stamp(path.lstat()) != _stamp(before)):
            raise ValueError("file changed during inspection")
        return data


def _check_lab(content: bytes) -> None:
    # Decode only the reviewed archive in memory. Never open the installed
    # ZIP as code or trust a path inside it to find another file.
    if sha256(content).hexdigest() != LAB_SHA256:
        raise ValueError("wrong Python lab")
    with zipfile.ZipFile(io.BytesIO(content)) as lab:
        page, = lab.infolist()
        if (page.filename != PAGE or page.file_size > 20 * _MIB
                or sha256(lab.read(page)).hexdigest() != PAGE_SHA256):
            raise ValueError("wrong Python lab page")


def read_kit(path: Path) -> Kit:
    data = _read(path, 16 * _MIB)
    archive_digest = sha256(data).hexdigest()
    release = next((name for name, digest in approved_archives() if archive_digest == digest), None)
    if release is None:
        raise ValueError("wrong release archive")
    # Only the pinned byte sequence reaches the decoder. Never extract or
    # import anything from the archive, including its own validation tools.
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        def read(name):
            member = tar.getmember(_PREFIX + name)
            if not member.isfile() or member.size > 8 * _MIB:
                raise ValueError("unexpected member")
            return tar.extractfile(member).read()

        receipt = _json(read("RELEASE.json"))
        raw_manifest = read("source/" + _MANIFEST)
        manifest = _json(raw_manifest)
        if (receipt["schema"] != "autograde.python-installation.v1"
                or receipt["manifest_sha256"] != sha256(raw_manifest).hexdigest()
                or receipt["source_files"] != len(manifest) or not manifest
                or receipt["production_approved"] is not False
                or not re.fullmatch(r"[a-f0-9]{40}", receipt["source_commit"])):
            raise ValueError("inconsistent release")
        for name, digest in manifest.items():
            if (not re.fullmatch(r"[0-9a-f]{64}", digest)
                    or any(not piece or piece in (".", "..") for piece in name.split("/"))):
                raise ValueError("invalid reference")
        wheel, = (name for name in manifest if name.startswith("release/") and name.endswith(".whl"))

        def source(name):
            content = read("source/" + name)
            if sha256(content).hexdigest() != manifest[name]:
                raise ValueError("wrong component")
            return content

        if release != LEGACY_RELEASE:
            _check_lab(source(LAB))
        package = source(wheel)
        if release == RELEASE:
            # Validate the editor in both copies. A source snapshot alone does
            # not tell us what gets installed in site-packages.
            with zipfile.ZipFile(io.BytesIO(package)) as server:
                for name in CASE_MODULES:
                    module = server.getinfo(name.removeprefix("src/"))
                    if module.file_size > _MIB or server.read(module) != source(name):
                        raise ValueError("inconsistent case editor")
        return Kit(release, archive_digest, receipt["source_commit"], receipt["trial"], manifest,
                   source("release/server-requirements.txt"),
                   package, source("web/package.json"), source("web/package-lock.json"))


def changes(source: Path, kit: Kit) -> list[str]:
    result = []
    # The installer sorts keys when it writes the installed copy. Match the
    # JSON values, but reject duplicate keys and never follow paths from it.
    try:
        if _json(_read(source / _MANIFEST, 2 * _MIB)) != kit.manifest:
            result.append(_MANIFEST)
    except (ValueError, RecursionError, FileNotFoundError, NotADirectoryError):
        result.append(_MANIFEST)
    for name, digest in sorted(kit.manifest.items()):
        try:
            match = sha256(_read(source / name, 8 * _MIB)).hexdigest() == digest
        except (ValueError, FileNotFoundError, NotADirectoryError):
            match = False
        if not match:
            result.append(name)
    # Detect remnants from a newer installation after rollback. Check only
    # known paths, never enumerate the school installation for extras.
    for name in (LAB, *CASE_MODULES):
        if name in kit.manifest:
            continue
        try:
            regular_path(source / name).lstat()
        except (FileNotFoundError, NotADirectoryError):
            pass
        except ValueError:
            result.append(name)
        else:
            result.append(name)
    return result
