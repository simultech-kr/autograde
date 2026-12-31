"""Inspect Linux ARM64 libvips and SWC on both .49 field media, without loading either binary.

All source files and notice text are candidates from a pinned comparison archive.
Matching a manifest or an embedded path does not establish what was linked.
"""
from collections import Counter
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
import tarfile
from zipfile import ZipFile

from scripts import build_portal_inventory as inventory
from scripts import institution_node_lineage as node
from scripts.institution_packages import digest, require
from scripts.portal_inventory import medium as field


VIPS = "@img/sharp-libvips-linux-arm64"
SWC = "@next/swc-linux-arm64-gnu"
# These are Linux x64 reference records, never ARM64 binary identifiers.
COMPARISONS = {
    VIPS: ("@img/sharp-libvips-linux-x64", "web/node/sharp-libvips-linux-x64.json"),
    SWC: ("@next/swc-linux-x64-gnu", "web/node/swc-linux-x64-gnu.json"),
}
TARGETS = {"standard/ubuntu-arm64", "google/ubuntu-arm64"}


def _archives(media, folder):
    version = media["release"]
    require(version in field.MEDIA and media["field_sha256"] == field.MEDIA[version][1],
            "Ubuntu 점검 묶음의 판과 지문을 확인하세요.")
    candidates = [r for r in media["packages"] if r["name"] in COMPARISONS]
    rows = {r["name"]: r for r in candidates}
    require(len(candidates) == len(rows) == 2 and rows.keys() == COMPARISONS.keys(),
            "ARM64 구성요소 두 개를 확인하세요.")
    seen, packages = set(), {}
    source = field.packages(folder) if version == "R10.49.49" else field.packages(folder, version)
    for target, path, raw in source:
        if target not in TARGETS:
            continue
        record = media["archives"][target]
        require(target not in seen and record["path"] == path and record["sha256"] == digest(raw),
                "ARM64 의존성 파일이 다릅니다.")
        with ZipFile(BytesIO(raw)) as archive:
            manifest = json.loads(archive.read("dependencies.json"))["files"]
            for name, row in rows.items():
                member = row["member"]
                data = archive.read(member)
                require(row["kind"] == "npm" and not row["included_notices"]
                        and len(row["targets"]) == 2 and set(row["targets"]) == TARGETS
                        and member.startswith(f"npm/{name}/") and row["sha256"] == digest(data)
                        and manifest[member] == "sha512:" + sha512(data).hexdigest()
                        and packages.setdefault(name, data) == data, "두 판의 ARM64 npm 원본을 대조하세요.")
        seen.add(target)
        if seen == TARGETS:
            break
    require(seen == TARGETS, "표준판과 Google 연동판의 ARM64 묶음이 모두 필요합니다.")
    return rows, packages


def _contents(row, data):
    files = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r|gz") as bundle:
        for entry in bundle:
            path = entry.name.removeprefix("package/")
            require(entry.isfile() and entry.name.startswith("package/") and path not in files
                    and not field.TEXT.fullmatch(path.rsplit("/", 1)[-1]),
                    "ARM64 패키지의 고지와 파일 목록을 다시 확인하세요.")
            files[path] = bundle.extractfile(entry).read()
    manifest = json.loads(files["package.json"])
    require((manifest["name"], manifest["version"], manifest["license"]) ==
            (row["name"], row["version"], row["declared"]) and manifest["os"] == ["linux"]
            and manifest["cpu"] == ["arm64"] and manifest["libc"] == ["glibc"],
            "ARM64 패키지의 이름, 버전, 라이선스 선언과 플랫폼을 확인하세요.")
    require(len(row["native_files"]) == 1, "ARM64 실행 파일 목록을 확인하세요.")
    name, = row["native_files"]
    require(name in files and row["native_files"][name] == digest(files[name])
            and files[name][:6] == b"\x7fELF\x02\x01" and files[name][16:20] == b"\x03\x00\xb7\x00",
            "Linux ARM64 공유 라이브러리의 지문과 ELF 머리글을 확인하세요.")
    return files, name


def _check_notices(archive, paths):
    for path in paths:
        require(digest(archive.read(path)) == Path(path).stem, "비교 고지문의 원본 지문이 다릅니다.")


def _vips(row, files, prior, archive):
    properties = "web/node/versions.properties.txt"
    gif = "web/previous/web/libnsgif.json"
    spec = archive.read(properties)
    observation = node._vips(files, spec, "ubuntu-arm64", row["sha256"])
    require(digest(spec) == prior["source_sha256"] and observation["versions_sha256"] == prior["versions_sha256"]
            and observation["libraries"] == prior["libraries"]
            and json.loads(archive.read(gif))["binary_version_confirmed"] is False,
            "ARM64 libvips 구성품 버전과 고지 선언을 확인하세요.")
    return dict(
        summary="ARM64 libvips 8.18.7의 버전 28개가 제작 명세와 일치합니다. README에 나온 29개 라이브러리의 "
                "선언은 x64 비교 기록과 같고 libnsgif의 독립 버전은 미확인입니다.",
        remaining="ARM64 빌드에 실제로 포함한 라이브러리와 변경 내역, 함께 제공할 고지문 및 소스 범위를 확인하세요.",
        sources=[properties, gif], libraries=observation["libraries"],
        versions_sha256=observation["versions_sha256"], readme_sha256=observation["readme_sha256"],
        build_spec_sha256=digest(spec), libnsgif_binary_version_confirmed=False)


def _swc(data, prior, archive):
    lock = "web/node/Cargo.lock.txt"
    receipts = "web/rust/index.json"
    supplement = "web/rust/review.json"
    manifest = archive.read(lock)
    inventory_raw = archive.read(receipts)
    records = json.loads(inventory_raw)
    review = json.loads(archive.read(supplement))
    require(digest(manifest) == prior["source_sha256"] and digest(inventory_raw) == review["receipt_sha256"],
            "Cargo.lock과 소스 대조 기록을 확인하세요.")
    cargo = node._crate_records(manifest)
    keys = node._swc(data, cargo, 259)
    counts, texts, unresolved = Counter(), set(), []
    for key in keys:
        record = records[key]
        require(cargo[key] == prior["crate_records"][key]
                and all(record[k] == value for k, value in cargo[key].items()),
                "SWC 후보와 Cargo.lock의 이름, 버전, 지문을 확인하세요.")
        paths = record["files"] + record["references"]
        if record["files"]:
            counts["package"] += 1
        else:
            extra = review["rows"][key]
            require(extra["crate_sha256"] == record["checksum"] and extra["license"] == record["license"],
                    "추가 근거와 Rust 구성 후보의 지문 및 선언이 다릅니다.")
            paths += list(extra["references"].values())
            counts[extra["kind"]] += 1
            if extra["kind"] == "unresolved":
                unresolved.append(key)
        texts.update("web/rust/" + p for p in paths)
    _check_notices(archive, sorted(texts))
    candidates = len(keys) - counts["package"] - len(unresolved)
    return dict(
        summary=f"ARM64 SWC의 Rust 경로에서 찾은 후보 {len(keys)}개가 Cargo.lock과 일치합니다. "
                f"패키지 고지 {counts['package']}건, 비교 자료 {candidates}건, 미확인 {len(unresolved)}건입니다.",
        remaining="실제 링크 목록과 고지 적용 범위를 대조하세요. " + ", ".join(unresolved) + "의 원문이 필요합니다.",
        sources=[lock, receipts, supplement], cargo_sha256=digest(manifest), rust_candidates=keys,
        registry_paths=data.count(b"registry/src/"), notice_counts=dict(counts), unresolved=unresolved,
        notice_candidates=sorted(texts), linked_set_confirmed=False)


def collect(media: dict, reference: bytes, folder: Path) -> dict[str, dict]:
    """Return JSON facts keyed by ARM64 tarball hash. Paths are relative to the .32 ZIP."""
    require((len(reference), digest(reference)) == inventory.INPUTS[inventory.REFERENCE][2:],
            "비교용 검토 ZIP을 확인하세요.")
    rows, packages = _archives(media, folder)
    results = {}
    with ZipFile(BytesIO(reference)) as archive:
        index = json.loads(archive.read("web/index.json"))["items"]
        for name, (peer, path) in COMPARISONS.items():
            row = rows[name]
            files, native = _contents(row, packages[name])
            prior = json.loads(archive.read(path))
            candidate, = (r for r in index if r["name"] == peer)
            require(prior["name"] == peer and prior["version"] == row["version"] == candidate["version"]
                    and candidate["declared"] == row["declared"] and candidate["evidence"] == prior["evidence"]
                    and prior["native_sha256"] != row["native_files"][native], "x64 비교 기준이 다릅니다.")
            _check_notices(archive, candidate["notices"])
            result = (_vips(row, files, prior, archive) if name == VIPS else
                      _swc(files[native], prior, archive))
            result["sources"] += [path, "web/index.json"]
            result.update(native=native, native_sha256=row["native_files"][native],
                          package_json_sha256=digest(files["package.json"]), comparison_package=peer,
                          candidate_notice_paths=candidate["notices"], review_required=True,
                          license_review_complete=False, redistribution_approved=False)
            results[row["sha256"]] = result
    return results
