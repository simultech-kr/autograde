"""Read-only link between the six school installers and a reproduced @next/env JS bundle.

The npm tarball has no direct notice. These two supplemental notices come from
the upstream libraries, never from a declaration, a template or the local IDE.
"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tarfile

from scripts import deadlines_match as review
from scripts.qa_files import _read, _require


PROOF = Path(__file__).resolve().parents[2] / "docs/testing/assets/grade214/env"
RECEIPT = "30aa426aa369754240dbe2e7aa95d8abac5241ad04ba6d91aa6ab01f7b5ebb99"
PACKAGE = "5f4bef2762c82df93bcebb536a261db6b93011de61077c10553110b955f6bab0"
DIST = "c3100f65b6072118fb1bc458c8cdcb9c5dc9d7c6f07128a91e7baa61423ec2c4"
LIBRARIES = {"dotenv": "16.3.1", "dotenv-expand": "10.0.0"}
ERROR = "학교 설치판의 @next/env 배포 파일, 재현 기록과 내장 라이브러리의 고지 원문을 확인하세요."


def _bundle(media, inventory):
    """Match the npm tarball in every edition, including its SHA-512 integrity value."""
    _require(sha256(review.base.encode(inventory)).hexdigest() == review.INVENTORY, ERROR)
    package = inventory["packages"][PACKAGE]
    profiles = inventory["profiles"]
    _require(package["name"] == "@next/env" and package["version"] == "16.4.6"
             and not package["notices"] and len(profiles) == 6, ERROR)
    samples = set()
    for profile in profiles.values():
        _require(PACKAGE in profile["missing_direct_notice"], ERROR)
        raw = review.vips_inventory._tarball(media, profile, package)
        _require(sha256(raw).hexdigest() == PACKAGE, ERROR)
        samples.add(raw)
    _require(len(samples) == 1, ERROR)
    files = {}
    with tarfile.open(fileobj=BytesIO(samples.pop()), mode="r|gz") as archive:
        for item in archive:
            _require(item.isfile() and not item.issparse() and 0 < item.size < 16384
                     and item.name not in files, ERROR)
            files[item.name] = archive.extractfile(item).read()
    _require(files.keys() == {"package/package.json", "package/README.md", "package/dist/index.js",
                              "package/dist/index.d.ts"}, ERROR)
    dist = files["package/dist/index.js"]
    manifest = json.loads(files["package/package.json"])
    _require(sha256(dist).hexdigest() == DIST and manifest["name"] == package["name"]
             and manifest["version"] == package["version"] and manifest["license"] == "MIT"
             and manifest["devDependencies"] == {"@vercel/ncc": "0.38.4", **LIBRARIES}, ERROR)
    return dist, manifest


def collect(media: Path, inventory: dict) -> tuple[dict, dict[str, bytes]]:
    """Check the original binaries and retained proof offline. Never launch Node here."""
    dist, _ = _bundle(media, inventory)
    data = _read(PROOF / "rebuild.json", 32 << 10)
    _require(sha256(data).hexdigest() == RECEIPT, ERROR)
    report = json.loads(data)
    _require(report["sha256"] == PACKAGE and report["dist_sha256"] == report["rebuilt_sha256"] == DIST
             and report["bytes"] == len(dist) and report["exact_rebuild"] is True
             and report["release"] == review.VERSION and report["inventory_sha256"] == review.INVENTORY
             and report["profiles"] == sorted(inventory["profiles"])
             and report["production_approved"] is report["license_review_complete"]
             is report["redistribution_approved"] is False, ERROR)
    texts = {}
    for item in report["libraries"]:
        source, = item["sources"]
        notice, = source["notices"]
        filename = item["name"] + "-" + LIBRARIES[item["name"]] + "-LICENSE.txt"
        raw = _read(PROOF / filename, 4096)
        _require(item["version"] == LIBRARIES[item["name"]] and notice["path"] == "package/LICENSE"
                 and sha256(raw).hexdigest() == notice["sha256"], ERROR)
        texts[notice["sha256"]] = raw
    _require(len(texts) == len(report["libraries"]) == len(LIBRARIES), ERROR)
    return dict(report, report_sha256=RECEIPT), texts
