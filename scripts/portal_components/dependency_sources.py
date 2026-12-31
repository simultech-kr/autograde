"""Match pinned offline package bytes to the selected portal installer, without installation.

The caller verifies the installer and supplies its files and inventory. Prior media provide
only package bytes. A matching package is not evidence of installation or redistribution rights.
"""
from base64 import b64encode
from hashlib import file_digest, sha256, sha512
from io import BytesIO
from pathlib import Path
import tarfile
from zipfile import ZipFile

from scripts import delivery_wheels as wheels, maintenance_notices, ubuntu_room
from scripts import portal_notices_npm as npm, portal_notices_python as python
from scripts.delivery_signature.verify import _regular, _require
from scripts.installation_review import web
from scripts.portal_components import readiness_inventory as current
from scripts.portal_inventory import medium
from scripts.qa_files import _read

TARGETS = {
    "macos-arm64": ("darwin", "arm64", None),
    "ubuntu-arm64": ("linux", "arm64", "glibc"),
    "ubuntu-amd64": ("linux", "x64", "glibc"),
}
_FIELD = "R10.49.50"
_ERROR = "설치판과 대상 장비에 맞는 원본 의존성 묶음과 잠금 목록을 확인하세요."


def _bundle(media, edition, target):
    # Same independent pins as medium.packages, without reading five unrelated sub-ZIPs.
    if target == "macos-arm64":
        key = f"{edition}/{target}"
        expected = maintenance_notices.PACKS["R10.49.18-" + key]
        raw = _read(media / medium.ORIGIN / (key + ".zip"), 120 << 20)
    else:
        expected = ubuntu_room.BUNDLES[target.removeprefix("ubuntu-")][edition]
        folder = "Autograde-Ubuntu-Field-" + _FIELD
        length, pin = medium.MEDIA[_FIELD]
        with _regular(media / folder / (folder + ".zip")) as (stream, size):
            _require(size == length and file_digest(stream, "sha256").hexdigest() == pin, _ERROR)
            stream.seek(0)
            with ZipFile(stream) as field:
                member = field.getinfo(f"{folder}/offline/{edition}/{target}.zip")
                raw = wheels._read(field, member, 120 << 20)
    _require(sha256(raw).hexdigest() == expected, _ERROR)
    return raw, expected


def _locks(files, inv, target):
    _require(current._python(files[current.REQUIREMENTS]) == inv["python"]
             and current._web(files) == inv["web"], _ERROR)
    required = python._requirements(files[current.REQUIREMENTS])
    pending = web._expected(files[current.LOCK], files["source/web/package.json"])
    for package in inv["web"]["packages"]:
        allowed = all(key not in package or value in package[key]
                      for key, value in zip(("os", "cpu", "libc"), TARGETS[target], strict=True))
        if not allowed:
            _require(package["optional"], _ERROR)
            del pending[package["path"]]
    return required, pending


def _notice(texts, path, kind, raw):
    pin = sha256(raw).hexdigest()
    texts[pin] = raw
    return dict(path=path, kind=kind, sha256=pin)


def _wheel(member, data, pin, required, qa, texts):
    filename = member.removeprefix("wheels/")
    match = wheels.WHEEL.fullmatch("server/offline/" + filename)
    _require(match and member.startswith("wheels/"), _ERROR)
    name = wheels._canonical(match[2])
    if name in qa:
        _require(qa.pop(name) == pin, _ERROR)
        return None
    lock = required.pop(name, None)
    _require(lock and match[3] == lock[0] and pin in lock[1], _ERROR)
    with ZipFile(BytesIO(data)) as archive:
        originals = {}
        info = wheels._inspect(archive, match, originals)
        # _inspect returns normalized output names. Keep archive paths for citations.
        prefix = f"{match[2]}-{match[3]}.dist-info/"
        paths = sorted(p for p in archive.namelist() if not p.endswith("/") and (
            p.startswith(prefix + "licenses/") or p.startswith(prefix) and wheels.NOTICE.fullmatch(p[len(prefix):])))
        notices = [_notice(texts, path, "direct", originals[export])
                   for path, export in zip(paths, info["notices"], strict=True)]
    return dict(ecosystem="pypi", name=name, version=info["version"], path=filename, member=member,
                declared=info["declared"], sha256=pin, notices=notices)


def _manifest_pin(data):
    # The registry SRI is checked before parsing. _texts subsequently validates the entire
    # archive, this same manifest's identity, and its license against the current lockfile.
    with npm._LimitedGzip(fileobj=BytesIO(data), mode="rb") as stream, tarfile.open(fileobj=stream, mode="r|") as tar:
        for member in tar:
            if member.name.partition("/")[2] == "package.json":
                _require(member.isfile() and not member.issparse() and 0 < member.size <= 1 << 20, _ERROR)
                return sha256(tar.extractfile(member).read()).hexdigest()
    raise ValueError(_ERROR)


def _npm(member, data, digest, pending, texts):
    path = "node_modules/" + member[4:].rsplit("/", 1)[0]
    row = pending.pop(path, None)
    _require(row and member.endswith(".tgz")
             and "sha512-" + b64encode(digest).decode() == row["integrity"], _ERROR)
    sources = npm._texts(data, dict(row, manifest_sha256=_manifest_pin(data)))
    kinds = {"notices": "direct", "supplements": "supplement", "nested": "nested"}
    notices = [_notice(texts, p, kinds[group], raw) for p, (group, raw) in sorted(sources.items())]
    return dict(ecosystem="npm", name=row["name"], version=row["version"], path=path, member=member,
                declared=row["license"], dev=row["dev"], optional=row["optional"], integrity=row["integrity"],
                sha256=sha256(data).hexdigest(), notices=notices)


def collect(media: Path, edition: str, target: str, files: dict[str, bytes], inv: dict):
    """Return matching package rows, deduplicated original texts, and the dependency ZIP SHA-256."""
    _require(edition in ("standard", "google") and target in TARGETS and inv["edition"] == edition
             and inv["zip_sha256"] == current.release.INSTALLERS[edition, 2], _ERROR)
    required, pending = _locks(files, inv, target)
    qa = medium.QA.copy()
    raw, pin = _bundle(media, edition, target)
    rows, texts = [], {}
    with ZipFile(BytesIO(raw)) as archive:
        profile = web._json(wheels._read(archive, archive.getinfo("dependencies.json"), 1 << 20))
        manifest = profile["files"]
        _require(profile["schema"] == "autograde.python.offline-dependencies.v1"
                 and profile["target"] == target and profile["python"] == "3.12"
                 and profile["release"] == "R10.49.18-" + edition
                 and sorted(archive.namelist()) == sorted([*manifest, "dependencies.json"]), _ERROR)
        for member, checksum in sorted(manifest.items()):
            data = wheels._read(archive, archive.getinfo(member), 80 << 20)
            if member.startswith("npm/"):
                digest = sha512(data).digest()
                _require(checksum == "sha512:" + digest.hex(), _ERROR)
                row = _npm(member, data, digest, pending, texts)
            else:
                digest = sha256(data).hexdigest()
                _require(checksum == "sha256:" + digest, _ERROR)
                row = _wheel(member, data, digest, required, qa, texts)
            if row is not None:
                rows.append(row)
    _require(not required and not pending and not qa, _ERROR)
    return rows, texts, pin
