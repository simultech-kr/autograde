"""Resolve the offline portal's pinned CPython wheels without installing any code.

The caller verifies the original server archive. The requirements file describes
what the installer places on disk. Edges come only from active Requires-Dist
records, never from the order or comments of that lock file.
"""
from collections import deque
from dataclasses import dataclass
from email.parser import BytesHeaderParser
from hashlib import sha256
from io import BytesIO
import re
from zipfile import BadZipFile, ZipFile

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import compatible_tags, cpython_tags, mac_platforms, parse_tag
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

SERVER_WHEEL = "school_autograde-0.1.0-py3-none-any.whl"


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _target(profile):
    edition, _, platform = profile.partition("/")
    _require(edition in ("standard", "google") and platform in (
        "macos-arm64", "ubuntu-amd64", "ubuntu-arm64"), "Unknown portal profile")
    apple = platform == "macos-arm64"
    machine = "arm64" if apple else "aarch64" if platform.endswith("arm64") else "x86_64"
    # Do not inherit marker values or wheel tags from the computer running QA.
    env = dict(implementation_name="cpython", implementation_version="3.12.0",
               platform_python_implementation="CPython", python_version="3.12", python_full_version="3.12.0",
               os_name="posix", platform_system="Darwin" if apple else "Linux",
               platform_machine=machine, sys_platform="darwin" if apple else "linux",
               platform_release="", platform_version="")
    if apple:
        platforms = list(mac_platforms((11, 0), "arm64"))
    else:
        # Ubuntu 24.04, glibc 2.39. The two native packages use manylinux wheels.
        platforms = [f"manylinux_2_{minor}_{machine}" for minor in range(39, 16, -1)]
        platforms.append(f"manylinux2014_{machine}")
    tags = set(cpython_tags((3, 12), ["cp312"], platforms))
    tags.update(compatible_tags((3, 12), "cp312", platforms))
    return env, tags, ({"server", "google"} if edition == "google" else {"server"})


def _applies(requirement, env, extras=()):
    if requirement.marker is None:
        return True
    # A profile does not select a kernel build or a particular patch of Python.
    marker = str(requirement.marker)
    _require(not re.search(r"\b(?:platform_version|platform_release)\b", marker),
             "Unknown target kernel version for wheel marker")
    contexts = ("", *sorted(extras))
    return any(requirement.marker.evaluate({**env, "extra": extra}) for extra in contexts)


def _lock(raw, env, excluded):
    _require(0 < len(raw) <= 1 << 20, "Invalid server requirements size")
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\\\n", " ")
    lock = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        before, _, after = line.partition(" --hash=")
        fields = ("--hash=" + after).split()
        _require(all(re.fullmatch(r"--hash=sha256:[0-9a-f]{64}", item) for item in fields),
                 "Expected SHA-256 hashes in server requirements")
        item = Requirement(before.strip())
        pins = list(item.specifier)
        _require(not item.url and not item.extras and len(pins) == 1 and pins[0].operator == "=="
                 and "*" not in pins[0].version, "Expected one exact version per lock entry")
        name = canonicalize_name(item.name)
        if not _applies(item, env):
            excluded.append(dict(source="server-requirements.txt", requirement=before.strip(),
                                 reason="inactive-lock-marker"))
            continue
        _require(name not in lock, "Duplicate active lock entry")
        lock[name] = Version(pins[0].version), {field.split(":")[1] for field in fields}
    return lock


@dataclass
class _Wheel:
    ref: str
    version: Version
    provides: set
    requires: list


def _headers(archive, ending):
    matches = [i for i in archive.infolist() if i.filename.endswith(".dist-info/" + ending)]
    _require(len(matches) == 1 and "/" not in matches[0].filename.rsplit("/", 1)[0]
             and 0 < matches[0].file_size <= 1 << 20, "Expected one bounded wheel metadata file")
    raw = archive.read(matches[0])
    headers = BytesHeaderParser().parsebytes(raw)
    _require(not headers.defects, "Malformed wheel headers")
    return matches[0].filename.split("/")[0], headers


def _one(headers, name, default=None):
    values = headers.get_all(name, [] if default is None else [default])
    _require(len(values) == 1, "Missing or duplicate wheel header: " + name)
    return str(values[0])


def _inspect(raw, env, accepted, refs, filename=None):
    digest = sha256(raw).hexdigest()
    ref = refs.get(digest)
    _require(isinstance(ref, str) and ref, "Wheel digest absent from this profile's inventory")
    try:
        with ZipFile(BytesIO(raw)) as archive:
            folder, headers = _headers(archive, "METADATA")
            other, wheel = _headers(archive, "WHEEL")
    except BadZipFile as exc:
        raise ValueError("Invalid wheel archive") from exc
    name = canonicalize_name(_one(headers, "Name"), validate=True)
    version = Version(_one(headers, "Version"))
    dist, _, ver = folder.removesuffix(".dist-info").partition("-")
    _require(folder == other and name == canonicalize_name(dist) and version == Version(ver)
             and _one(wheel, "Wheel-Version") == "1.0", "Wheel metadata identity mismatch")
    tags = {tag for value in wheel.get_all("Tag", []) for tag in parse_tag(value)}
    _require(tags & accepted, "Wheel incompatible with target platform")
    if filename is not None:
        declared, release, _, claimed = parse_wheel_filename(filename)
        _require((name, version, tags) == (declared, release, claimed), "Wheel filename and metadata disagree")
    python = SpecifierSet(_one(headers, "Requires-Python", ""))
    _require(python.contains(env["python_full_version"]), "Incompatible Requires-Python")
    provides = {canonicalize_name(e, validate=True) for e in headers.get_all("Provides-Extra", [])}
    requires = [(v, Requirement(v)) for v in headers.get_all("Requires-Dist", [])]
    _require(not any(r.url for _, r in requires), "A direct URL is outside the offline wheel profile")
    return name, _Wheel(ref, version, provides, requires)


def resolve(profile: str, requirements: bytes, server: bytes, wheels: dict[str, bytes],
            refs: dict[str, str]) -> dict:
    """Check a single pinned server BOM against the actual installation inputs."""
    env, tags, extras = _target(profile)
    excluded = []
    lock = _lock(requirements, env, excluded)
    root, app = _inspect(server, env, tags, refs, SERVER_WHEEL)
    _require(root == "school-autograde" and root not in lock, "Unexpected portal wheel")
    packages = {root: app}
    for path, raw in sorted(wheels.items()):
        _require(re.fullmatch(r"wheels/[A-Za-z0-9_.+-]+\.whl", path), "Unexpected wheel archive path")
        name, package = _inspect(raw, env, tags, refs, path.removeprefix("wheels/"))
        _require(name not in packages and name in lock, "Duplicate or unlocked wheel")
        version, hashes = lock[name]
        _require(version == package.version and sha256(raw).hexdigest() in hashes,
                 "Wheel does not match the pinned version and hash")
        packages[name] = package
    _require(len(packages) == len(lock) + 1, "An active lock entry has no wheel")
    edges = {p.ref: set() for p in packages.values()}
    _require(len(edges) == len(packages), "Ambiguous wheel BOM reference")

    # An already reached package may acquire extras via a later requirement.
    # Repeat only for newly requested extras, including in cyclic graphs.
    active = {root: extras}
    queue = deque([root])
    while queue:
        name = queue.popleft()
        package = packages[name]
        _require(active[name] <= package.provides, "Requested extra is not provided by its wheel")
        for _, dep in package.requires:
            if not _applies(dep, env, active[name]):
                continue
            key = canonicalize_name(dep.name)
            _require(key in packages and dep.specifier.contains(packages[key].version),
                     "Missing or incompatible active wheel dependency")
            if key != name:
                edges[package.ref].add(packages[key].ref)
            requested = {canonicalize_name(e) for e in dep.extras}
            if key not in active or requested - active[key]:
                active.setdefault(key, set()).update(requested)
                queue.append(key)
    _require(active.keys() == packages.keys(), "Installed wheel unreachable from selected portal extras")
    inactive_lock = len(excluded)
    for name, package in packages.items():
        for text, dep in package.requires:
            if not _applies(dep, env, active[name]):
                excluded.append(dict(source=package.ref, requirement=text, reason="inactive-metadata-marker"))
    return dict(root=app.ref, edges={k: sorted(v) for k, v in sorted(edges.items())},
                excluded=sorted(excluded, key=lambda row: (row["source"], row["requirement"])),
                counts=dict(active_wheels=len(lock), edges=sum(map(len, edges.values())),
                            inactive_requirements=inactive_lock, inactive_markers=len(excluded) - inactive_lock))
