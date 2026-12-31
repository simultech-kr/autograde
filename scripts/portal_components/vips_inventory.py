"""Inventory sharp-libvips declarations in the six reviewed history portal bundles.

Only static, hash-pinned inputs are read. The declaration table is neither an
inventory of libraries loaded at runtime nor confirmation of redistribution rights.
"""
from base64 import b64encode
from hashlib import sha256, sha512
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from scripts import delivery_wheels, history_components, institution_node_lineage as node, portal_origins
from scripts.portal_components import supplemental_sources as upstream
from scripts.portal_followup import arm_node
from scripts.qa_files import _require

base = history_components.base
ERROR = "운영 이력판의 libvips 원본, 기종별 구성 버전과 고지문을 확인하세요."


def _tarball(media, profile, package):
    # _bundle verifies the source medium and an independent pin for this ZIP.
    raw, pin = base.dependency_sources._bundle(media, profile["edition"], profile["target"])
    member = package["member"]
    _require(pin == profile["bundle_sha256"] and package["sha256"] in profile["dependencies"], ERROR)
    with ZipFile(BytesIO(raw)) as archive:
        _require(archive.namelist().count(member) == 1, ERROR)
        data = delivery_wheels._read(archive, archive.getinfo(member), 32 << 20)
    _require(sha256(data).hexdigest() == package["sha256"]
             and "sha512-" + b64encode(sha512(data).digest()).decode() == package["integrity"], ERROR)
    return data


def _inspect(target, package, files, spec, notice):
    manifest = json.loads(files["package.json"], object_pairs_hook=portal_origins._unique)
    os_name, cpu, libc = base.dependency_sources.TARGETS[target]
    _require(manifest["name"] == package["name"] and manifest["version"] == package["version"]
             and manifest["license"] == package["declared"]
             and manifest["os"] == [os_name] and manifest["cpu"] == [cpu]
             and manifest.get("libc") == ([libc] if libc else None), ERROR)
    # Verify the complete Licensing section and every version before mapping
    # npm keys to library names. libnsgif has a declaration but no version.
    portal_origins._vips(spec, notice, files["versions.json"], files["README.md"])
    facts = node._vips(files, spec, target, package["sha256"])
    _require(manifest["exports"]["./binary"] == "./" + facts["native"]
             and package["notices"] == [
                 dict(kind="supplement", path="package/README.md", sha256=facts["readme_sha256"]),
                 dict(kind="supplement", path="package/versions.json", sha256=facts["versions_sha256"])], ERROR)
    archive_url = arm_node.NPM + package["name"] + "/-/" + package["member"].rsplit("/", 1)[-1]
    return dict(package=package["name"], version=package["version"], sha256=package["sha256"],
                declared=package["declared"], archive_url=archive_url,
                native=facts["native"], native_sha256=facts["native_sha256"],
                readme_sha256=facts["readme_sha256"], versions_sha256=facts["versions_sha256"],
                components=[dict(name=row["name"], version=row["version"], declaration=row["declaration"])
                            for row in facts["libraries"]])


def collect(media: Path, inv: dict) -> dict:
    """Return one record per target after verifying both editions against the same upstream sources."""
    _require(sha256(base.encode(inv)).hexdigest() == history_components.INVENTORY, ERROR)
    # The saved publication records bind each tarball's complete identity,
    # SHA-256, SRI and notice. Only the upstream build specification is shared.
    references, texts = upstream.collect(media, inv)
    inputs = arm_node._inputs("vips")
    spec_url, spec_pin = inputs["versions.txt"]
    notice_url, notice_pin = inputs["notice.txt"]
    _require((spec_url, spec_pin) == node.LOCKS["versions.properties.txt"] and notice_pin in texts, ERROR)
    spec = upstream._pinned(media / upstream.ARM / "vips/versions.txt", spec_pin)
    by_name = {row["name"]: row for row in inv["packages"].values() if row["name"].startswith("@img/sharp-libvips-")}
    result = {}
    for target, platform in upstream._TARGETS.items():
        package = by_name["@img/sharp-libvips-" + platform]
        sources = references[package["sha256"]]["sources"]
        _require(any(s["url"] == notice_url and s["sha256"] == notice_pin for s in sources), ERROR)
        standard = _tarball(media, inv["profiles"]["standard-" + target], package)
        _require(standard == _tarball(media, inv["profiles"]["google-" + target], package), ERROR)
        record = _inspect(target, package, node._tar(standard), spec, texts[notice_pin])
        result[target] = dict(record, notice_url=notice_url, notice_sha256=notice_pin,
                              source_url=spec_url, source_sha256=spec_pin)
    return result
