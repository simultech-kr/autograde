"""Address a notice request to each shipped copy, without assigning a rights holder."""
from hashlib import sha256
import json
from pathlib import Path

from scripts import deadlines_components as school
from scripts.deadlines_match import markers as origin
from scripts.qa_files import _require

ERROR = "설치판과 Next.js 안에 포함된 두 패키지의 원본 및 고지 범위를 확인하세요."
QUESTION = (
    "client-only 0.0.1과 server-only 0.0.1에 적용되는 저작권 표시와 라이선스 전문, 원본 위치를 알려 주세요. "
    "독립 패키지 client-only와 Next.js에 포함된 client-only, server-only를 구분하여 "
    "각 문서가 적용되는 사본 ID와 배포 조건을 명시해 주세요."
)


def _copy(name, marker, package, embedded):
    folder = marker["embedded_path"] + "/" if embedded else "package/"
    record = dict(id=("embedded-" if embedded else "standalone-") + name,
                  name=name, version=marker["version"], declared=marker["declared"],
                  package=package["name"], package_version=package["version"],
                  package_sha256=package["sha256"], archive_path=folder,
                  npm_sha256=marker["sha256"], npm_url=marker["archive"],
                  files=dict(marker["files"]), release_notice_confirmed=False)
    # Same client-only files, different containers. A reply on one copy must
    # not silently apply to the other, or to a subsequent installation kit.
    scope = ["school-marker-v1", school.VERSION, school.INVENTORY, record]
    digest = sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return dict(record, scope_sha256=digest)


def collect(media: Path, inventory: dict) -> dict:
    """Read six pinned dependency ZIPs and the frozen npm originals. No requests are sent."""
    evidence = origin.collect(media, inventory)
    markers = evidence["markers"]
    _require(evidence["release"] == school.VERSION and evidence["inventory_sha256"] == school.INVENTORY
             and evidence["profiles"] == sorted(inventory["profiles"]) and len(evidence["profiles"]) == 6
             and set(markers) == {"client-only", "server-only"}
             and markers["client-only"]["standalone"] is True and markers["server-only"]["standalone"] is False
             and all(row["release_notice_confirmed"] is False and row["notice_files"] == []
                     and row["review_required"] is True for row in markers.values()), ERROR)
    client = markers["client-only"]
    owners = (client["sha256"], evidence["next_sha256"])
    standalone, parent = (inventory["packages"][pin] for pin in owners)
    _require(standalone["name"] == "client-only" and standalone["version"] == client["version"]
             and parent["name"] == "next" and (standalone["sha256"], parent["sha256"]) == owners
             and all(set(owners) <= set(p["dependencies"]) and client["sha256"] in p["missing_direct_notice"]
                     for p in inventory["profiles"].values()), ERROR)
    copies = [_copy("client-only", client, standalone, False)]
    copies.extend(_copy(name, markers[name], parent, True) for name in sorted(markers))
    return dict(release=school.VERSION, inventory_sha256=school.INVENTORY,
                profiles=evidence["profiles"], copies=copies, question=QUESTION,
                static_only=True, review_required=True, production_approved=False,
                redistribution_approved=False, license_review_complete=False)
