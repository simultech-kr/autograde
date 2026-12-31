"""Inspect native server wheels in the four opening-inventory transfers, offline."""
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from . import build_institution_handoff as handoff
from . import delivery_wheels as wheels
from . import institution_wheel_lineage as lineage
from . import prepare_offline_classroom as packs
from .institution_packages import EDITIONS, MIB, SYSTEMS, digest, require
from .maintenance_notices import PACKS

NAMES = {"cffi", "cryptography"}


def _read_pair(offline, target, receipt, items):
    edition, system = target.split("/")
    baseline = f"R10.49.18-{edition}"
    pin = PACKS[f"{baseline}/{system}"]
    require(isinstance(receipt, dict) and receipt.get("target") == system
            and receipt.get("dependency_baseline") == baseline and receipt.get("sha256") == pin,
            "서버 wheel의 설치 대상과 의존성 ZIP 지문을 확인하세요.")
    data = packs.local(offline / (target + ".zip"), 112 * MIB)
    require(digest(data) == pin, "서버 wheel의 의존성 ZIP이 검토 원본과 다릅니다.")
    payloads = {}
    with ZipFile(BytesIO(data)) as archive:
        for item in items:
            key = "wheels/" + item["origin"]
            require(archive.namelist().count(key) == 1, "서버 wheel 누락 또는 중복을 확인하세요.")
            wheel = wheels._read(archive, archive.getinfo(key), 16 * MIB)
            require(digest(wheel) == item.get("evidence"), "서버 wheel 지문이 구성 명세와 다릅니다.")
            payloads[item["name"]] = wheel
    return pin, payloads


def collect(offline: Path, report: dict) -> tuple[list[dict], dict[str, bytes]]:
    """Verify eight occurrences and produce one portable record per distinct wheel."""
    require(handoff.matches_review_kit(report), "현재 설치 ZIP과 연결된 구성 명세가 필요합니다.")
    transfers = report.get("transfers")
    require(isinstance(transfers, dict)
            and set(transfers) == {f"{edition}/{system}" for edition in EDITIONS for system in SYSTEMS},
            "두 판과 두 기종의 의존성 목록을 확인하세요.")
    items = [r for r in report["components"] if r["group"] == "python" and r["name"] in NAMES]
    require(len(items) == 4, "네 가지 서버 wheel을 확인하세요.")
    rows, files = [], {}
    for system in SYSTEMS:
        targets = sorted(f"{edition}/{system}" for edition in EDITIONS)
        group = [r for r in items if r.get("targets") == targets]
        require(len(group) == 2 and {r["name"] for r in group} == NAMES, "wheel 설치 범위를 확인하세요.")
        bundles, payloads = {}, {}
        for target in targets:
            pin, pair = _read_pair(offline, target, transfers[target], group)
            require(not payloads or pair == payloads, "두 판의 서버 wheel 원본이 다릅니다.")
            bundles[target + ".zip"] = pin
            payloads = pair
        for item in group:
            name = item["name"]
            extra = {}
            detail = lineage._row(item, system, payloads[name], bundles, extra)
            detail.update(group="python", name=name, version=item["version"],
                          origin=item["origin"], targets=targets)
            detail["files"] = ["native/" + key for key in detail["files"]]
            files.update({"native/" + key: data for key, data in extra.items()})
            path = f"native/{name}-{system}.json"
            document = dict(schema="autograde.readiness-native-wheel.v1", release=report["release"], **detail)
            files[path] = (json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()
            rows.append({**detail, "files": [path, *detail["files"]]})
    return rows, files
