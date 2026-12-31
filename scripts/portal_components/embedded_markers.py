"""Trace two marker packages in the six portal profiles, without running JavaScript.

Reuse upstream files and their independent pins, never a past review decision.
The presence of a license declaration does not supply the missing notice text.
"""
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
import tarfile
from zipfile import ZipFile

from scripts import delivery_wheels, export_portal_components as base
from scripts.portal_components import dependency_sources as sources
from scripts.portal_followup import npm_origins as npm
from scripts.qa_files import _read, _require

INVENTORY = "b4f2019be3bb0c7efe4b8bfdf6340829b60ebf0e3acd0578a10dd400bbe261d2"
CACHE = base.ROOT / "build/sources53/npm-origins"
INPUTS = ("server-only.tgz", "taskfile.js", "pnpm-lock.yaml")
MARKERS = {"client-only": "error.js", "server-only": "empty.js"}
ERROR = "수업 준비 점검판의 6개 구성과 Next.js 내장 파일, npm 원본 지문을 확인하세요."


def _upstream():
    originals = {}
    for filename in INPUTS:
        raw = _read(CACHE / filename, 2 << 20)
        _require(npm.digest(raw) == npm.INPUTS[filename][1], ERROR)
        originals[filename] = raw
    return originals


def _archives(media, inventory):
    # The canonical inventory pins the six profiles, package identities, SRI,
    # paths, missing notices and the unapproved status together.
    _require(npm.digest(base.encode(inventory)) == INVENTORY, ERROR)
    packages = {row["name"]: row for row in inventory["packages"].values()
                if row["ecosystem"] == "npm" and row["name"] in ("next", "styled-jsx", *MARKERS)}
    _require(packages.keys() == {"next", "styled-jsx", "client-only"}, ERROR)
    result = {}
    for key, profile in sorted(inventory["profiles"].items()):
        raw, pin = sources._bundle(media, profile["edition"], profile["target"])
        _require(pin == profile["bundle_sha256"] and key == profile["edition"] + "-" + profile["target"], ERROR)
        with ZipFile(BytesIO(raw)) as archive:
            for name, row in packages.items():
                item = archive.getinfo(row["member"])
                data = delivery_wheels._read(archive, item, 64 << 20)
                _require(row["sha256"] in profile["dependencies"] and npm.digest(data) == row["sha256"]
                         and "sha512-" + b64encode(sha512(data).digest()).decode() == row["integrity"]
                         and result.setdefault(name, data) == data, ERROR)
        del raw
    return result


def _scan(raw, standalone=None):
    # Enumerate the entire relevant directories, including zero-length JS files.
    # A fourth file (even a new LICENSE) requires a new inventory and review.
    prefixes = {"package/": standalone} if standalone else {
        npm.WRAPPER + name + "/": name for name in MARKERS}
    expected = {prefix + path for prefix, name in prefixes.items()
                for path in ("index.js", "package.json", MARKERS[name])}
    if not standalone:
        expected.add("package/package.json")
        expected.update(folder + "create-compiler-aliases.js" for folder in npm.BUILD)
    found = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as archive:
        for item in archive:
            if not standalone and item.name not in expected and not item.name.startswith(tuple(prefixes)):
                continue
            _require(item.name in expected and item.name not in found and item.isfile()
                     and not item.issparse() and 0 <= item.size <= 1 << 20, ERROR)
            found[item.name] = archive.extractfile(item).read()
    _require(found.keys() == expected, ERROR)
    return found


def _marker(name, raw, dist, upstream):
    originals = _scan(raw, name)
    manifest = json.loads(originals["package/package.json"])
    _require((manifest["name"], manifest["version"], manifest["license"]) == (name, "0.0.1", "MIT"), ERROR)
    files = {key.removeprefix("package/"): npm.digest(body) for key, body in sorted(originals.items())}
    url = f"{npm.NPM}{name}/-/{name}-0.0.1.tgz"
    # Recheck the lock, copy rule, both compiler variants and byte equality
    # against the actual tarball, independently of the notice review.
    trace = npm._marker(upstream, dist, name, raw, dict(
        original_commit=npm.ADDED, npm_sha256=npm.digest(raw), compiled_files=files, marker={"npm_url": url}))
    return dict(version=manifest["version"], declared=manifest["license"], sha256=trace["sha256"],
                integrity=trace["lock_integrity"], archive=url, embedded_path=npm.WRAPPER + name,
                files=files, standalone=name == "client-only", alias_files=trace["alias_files"],
                notice_files=[], release_notice_confirmed=False, review_required=True)


def collect(media: Path, inventory: dict) -> dict:
    """Compare all six pinned dependency ZIPs and the offline upstream cache, read-only."""
    _require(media.is_absolute() and media.resolve(strict=True) == media, ERROR)
    packages = _archives(media, inventory)
    upstream = _upstream()
    dist = _scan(packages["next"])
    styled = npm.members(packages["styled-jsx"], {"package/package.json", "package/dist/index/index.js"})
    _require(json.loads(dist["package/package.json"])["dependencies"]["styled-jsx"] == "5.1.6"
             and json.loads(styled["package/package.json"])["dependencies"]["client-only"] == "0.0.1"
             and b"require('client-only')" in styled["package/dist/index/index.js"], ERROR)
    originals = {"client-only": packages["client-only"], "server-only": upstream["server-only.tgz"]}
    return dict(release=inventory["release"], inventory_sha256=INVENTORY, profiles=sorted(inventory["profiles"]),
                next_sha256=npm.digest(packages["next"]), styled_jsx_sha256=npm.digest(packages["styled-jsx"]),
                markers={name: _marker(name, raw, dist, upstream) for name, raw in originals.items()},
                upstream_commit=npm.ADDED, upstream_files={name: npm.digest(raw) for name, raw in upstream.items()},
                static_only=True, review_required=True, **base.FLAGS)
