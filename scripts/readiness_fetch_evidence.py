"""Inspect the fetch copy in all four R10.49.22 dependency ZIPs, offline.

The license file survived an undici update unchanged. A matching license hash
must never select an older source comparison or prove an independent version.
"""
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from . import build_institution_handoff as handoff
from . import institution_node_lineage as node
from . import prepare_offline_classroom as packs
from .institution_packages import EDITIONS, MIB, SYSTEMS, digest, require
from .maintenance_notices import PACKS

VERSION = "8.14.1"
PARENT = "9819815615cee4bb63cdab40ae6cc46b5956970c001ba6b27670338de42c1979"
ENTRY = "f56025b36c8835360197728c467bc744549bf91138e3e92858afd14b5d737d22"
DIRECTORY = "lib/web/fetch/"
TARBALL = f"npm/undici/undici-{VERSION}.tgz"


def _tarball(path, target, receipt):
    edition, system = target.split("/")
    baseline = "R10.49.18-" + edition
    pin = PACKS[f"{baseline}/{system}"]
    require(isinstance(receipt, dict) and receipt.get("target") == system
            and receipt.get("dependency_baseline") == baseline and receipt.get("sha256") == pin,
            "undici 의존성 ZIP의 판, 기종과 지문을 확인하세요.")
    data = packs.local(path, 112 * MIB)
    require(digest(data) == pin, "undici 의존성 ZIP 지문이 다릅니다.")
    with ZipFile(BytesIO(data)) as archive:
        members = [member for member in archive.infolist() if member.filename.startswith("npm/undici/")]
        require(len(members) == 1 and members[0].filename == TARBALL and 0 < members[0].file_size <= MIB,
                "undici 압축 파일의 이름, 수량과 크기를 확인하세요.")
        raw = archive.read(members[0])
    require(digest(raw) == PARENT, "undici 상위 패키지 지문이 다릅니다.")
    return raw


def collect(offline: Path, report: dict) -> dict:
    """Return only measured hashes and comparison details, never source bytes or paths."""
    require(handoff.matches_review_kit(report), "현재 설치 ZIP과 연결된 구성 명세가 필요합니다.")
    targets = sorted(f"{edition}/{system}" for edition in EDITIONS for system in SYSTEMS)
    transfers = report.get("transfers")
    require(isinstance(transfers, dict) and sorted(transfers) == targets,
            "두 판과 두 기종의 undici 의존성 목록을 확인하세요.")

    def component(group, name):
        rows = [item for item in report["components"] if item["group"] == group and item["name"] == name]
        require(len(rows) == 1 and rows[0].get("targets") == targets,
                f"{name}의 개수와 대상 기종을 확인하세요.")
        return rows[0]

    parent = component("npm", "undici")
    fetch = component("npm-nested", "undici/lib/web/fetch")
    require(parent.get("version") == VERSION and parent.get("evidence") == PARENT
            and fetch.get("version") == "" and fetch.get("origin") == "undici/lib/web/fetch/LICENSE",
            "undici 버전과 fetch 고지 경로가 다릅니다.")
    # Hash every outer ZIP and its own npm member. Parse the byte-identical
    # tarball once, without extracting or executing any package files.
    originals = (_tarball(offline / (target + ".zip"), target, transfers[target]) for target in targets)
    raw = next(originals)
    require(all(other == raw for other in originals), "네 의존성 ZIP의 undici 원본이 다릅니다.")
    require(parent.get("integrity") == "sha512-" + b64encode(sha512(raw).digest()).decode("ascii"),
            "undici 잠금 파일과 지문이 다릅니다.")
    files = node._tar(raw)
    manifest = json.loads(files["package.json"])
    require(manifest.get("name") == "undici" and manifest.get("version") == VERSION,
            "상위 패키지의 npm 명세를 확인하세요.")
    hashes = {key.removeprefix(DIRECTORY): digest(value)
              for key, value in sorted(files.items()) if key.startswith(DIRECTORY)}
    notice = hashes.pop("LICENSE", None)
    reference = node._source("undici-fetch")
    reference["digests"] = reference["digests"].copy()
    require(notice == fetch.get("evidence") == reference["digests"]["LICENSE"]
            and fetch.get("notices") == [f"notices/{notice}.txt"],
            "fetch 고지 파일과 대조 원문의 지문이 다릅니다.")
    require(len(hashes) == 11 and all(key.endswith(".js") and "/" not in key for key in hashes)
            and hashes.get("index.js") == ENTRY and ENTRY not in reference["digests"].values()
            and files[DIRECTORY + "index.js"].startswith(b"// https://github.com/Ethan-Arrowood/undici-fetch\n"),
            "fetch 코드의 수량, 파일 지문과 출처를 확인하세요.")
    return dict(
        summary=f"네 의존성 ZIP의 undici {VERSION}에 포함된 fetch JavaScript 파일 {len(hashes)}개가 모두 일치합니다. "
                f"고지문은 비교용 undici-fetch {reference['version']}의 원문과 같지만 index.js의 지문은 다릅니다.",
        remaining="비교용 버전을 설치 버전으로 사용하지 마세요. 내장 코드의 변경 이력과 고지 적용 범위를 확인하세요.",
        parent_sha256=PARENT, parent_version=VERSION, code_sha256=hashes["index.js"],
        code_file_count=len(hashes), code_files=hashes, notice_sha256=notice,
        comparison=reference, targets=targets, independent_version_confirmed=False,
    )
