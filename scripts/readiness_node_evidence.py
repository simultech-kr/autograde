"""Recheck the native npm binaries shipped in the four R10.49.22 transfers.

Read only pinned local inputs. The archived lock texts, library declarations and
Rust path matches support review, not a complete list of linked dependencies.
"""
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from . import institution_node_lineage as lineage
from . import prepare_offline_classroom as packs
from .institution_inventory import encode
from .institution_packages import EDITIONS, MIB, SYSTEMS, digest, require
from .maintenance_notices import PACKS
from .readiness_web_evidence import REPORT_SHA256, report_pin


def _pair(offline, target, receipt, items):
    edition, system = target.split("/")
    baseline = "R10.49.18-" + edition
    pin = PACKS[f"{baseline}/{system}"]
    require(receipt.get("dependency_baseline") == baseline and receipt.get("target") == system
            and receipt.get("sha256") == pin, "네이티브 npm 설치판, 기종과 ZIP 지문을 확인하세요.")
    raw = packs.local(offline / (target + ".zip"), 112 * MIB)
    require(digest(raw) == pin, "네이티브 npm 의존성 ZIP 지문이 다릅니다.")
    samples = {}
    with ZipFile(BytesIO(raw)) as archive:
        for item in items:
            name = item["name"]
            prefix = f"npm/{name}/"
            expected = prefix + name.split("/")[-1] + "-" + item["version"] + ".tgz"
            members = [m for m in archive.infolist() if m.filename.startswith(prefix)]
            require(len(members) == 1 and members[0].filename == expected and 0 < members[0].file_size <= 40 * MIB,
                    "네이티브 npm 패키지의 경로, 수량과 크기를 확인하세요.")
            package = archive.read(members[0])
            require(digest(package) == item["evidence"] and
                    "sha512-" + b64encode(sha512(package).digest()).decode("ascii") == item["integrity"],
                    "네이티브 npm 압축 파일과 잠금 파일 지문이 다릅니다.")
            samples[name] = package
    return samples


def _inspect(item, system, raw, inputs, lock):
    swc, sharp, count = lineage.PLATFORMS[system]
    files = lineage._tar(raw)
    manifest = json.loads(files["package.json"])
    platform, cpu = sharp.split("-")
    require(all(manifest.get(key) == item[key] for key in ("name", "version"))
            and manifest.get("license") == item["declared"]
            and manifest.get("os") == [platform] and manifest.get("cpu") == [cpu],
            "네이티브 npm 패키지 명세와 설치 대상이 다릅니다.")
    if item["name"] == "@img/sharp-libvips-" + sharp:
        detail = lineage._vips(files, inputs["versions.properties.txt"], system, item["evidence"])
    else:
        native = "next-swc." + swc + ".node"
        require(manifest.get("main") == native and native in files, "SWC 실행 파일의 경로가 다릅니다.")
        keys = lineage._swc(files[native], lock, count)
        detail = dict(evidence=item["evidence"], platform=system, native=native, native_sha256=digest(files[native]),
                      files=["Cargo.lock.txt"], source=lineage.LOCKS["Cargo.lock.txt"][0],
                      crates=keys, crate_records={key: lock[key] for key in keys},
                      summary=f"SWC 바이너리에서 찾은 Rust 패키지 {count}개의 경로가 Cargo.lock과 일치합니다.",
                      remaining="경로가 남지 않은 코드가 있을 수 있습니다. 실제 빌드 내역과 소스 제공 및 고지 범위를 확인하세요.")
    detail["manifest_sha256"] = digest(files["package.json"])
    return detail


def collect(previous: Path, offline: Path, report: dict) -> tuple[list[dict], dict[str, bytes]]:
    """Bind the four pending npm entries to both editions and their original lock texts."""
    require(digest(encode(report)) == report_pin(report.get("release"), REPORT_SHA256),
            "설치 구성 명세를 확인하세요.")
    inputs = {key: packs.local(previous / "evidence" / "node" / key, MIB) for key in lineage.LOCKS}
    require(all(digest(raw) == lineage.LOCKS[key][1] for key, raw in inputs.items()),
            "네이티브 npm 빌드 원본 파일의 지문이 다릅니다.")
    lock = lineage._crate_records(inputs["Cargo.lock.txt"])
    transfers = report["transfers"]
    require(set(transfers) == {f"{edition}/{system}" for edition in EDITIONS for system in SYSTEMS},
            "네이티브 npm 의존성 ZIP 네 개를 확인하세요.")
    items = [r for r in report["components"] if r["group"] == "npm"
             and r["name"].startswith(("@img/sharp-libvips-", "@next/swc-"))]
    require(len(items) == 4, "네이티브 npm 검토 대상 4건을 확인하세요.")
    output = {"node/" + key: value for key, value in inputs.items()}
    rows, crates = [], set()
    for system in SYSTEMS:
        swc, sharp, _ = lineage.PLATFORMS[system]
        names = {"@img/sharp-libvips-" + sharp, "@next/swc-" + swc}
        targets = sorted(f"{edition}/{system}" for edition in EDITIONS)
        group = [item for item in items if item.get("targets") == targets]
        require(len(group) == 2 and {r["name"] for r in group} == names,
                "네이티브 npm 패키지의 설치 범위를 확인하세요.")
        # Both editions must independently match. Parse identical tarballs only once.
        originals = (_pair(offline, target, transfers[target], group) for target in targets)
        samples = next(originals)
        require(all(other == samples for other in originals), "두 판의 네이티브 npm 패키지가 다릅니다.")
        for item in group:
            name = item["name"]
            detail = _inspect(item, system, samples.pop(name), inputs, lock)
            crates.update(detail.get("crates", []))
            key = "node/" + name.split("/")[-1] + ".json"
            source, = detail["files"]
            detail.update(group="npm", name=name, version=item["version"], integrity=item["integrity"],
                          release=report["release"], targets=targets, review_required=True,
                          bundles={t + ".zip": transfers[t]["sha256"] for t in targets},
                          files=["node/" + source], source_sha256=lineage.LOCKS[source][1])
            output[key] = encode(detail)
            rows.append(dict(group="npm", name=name, version=item["version"], evidence=item["evidence"],
                             summary=detail["summary"], remaining=detail["remaining"], review_required=True,
                             files=[key, *detail["files"]]))
    require(len(crates) == 265, "두 기종의 SWC 대조 범위가 다릅니다.")
    return rows, output
