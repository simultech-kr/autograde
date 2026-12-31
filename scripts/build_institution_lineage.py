"""Extend the selected immutable inventory with reproducible, offline source comparisons.

The inventory identifies what was delivered. References in the separate evidence
folder are not all distributed dependencies. Never import software from a kit.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re
import sys
from zipfile import BadZipFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import build_institution_review as base
from scripts import institution_feedback_release as delivery
from scripts import institution_evidence_pins as pins
from scripts import institution_inventory as inventory
from scripts import institution_next_lineage as markers
from scripts import institution_node_lineage as node
from scripts import institution_small_lineage as small
from scripts import institution_wheel_lineage as wheels
from scripts import institution_crypto_notices as crypto
from scripts.institution_inventory import encode
from scripts.institution_packages import digest, MIB, require
from scripts.prepare_offline_classroom import Stop, local

SCHEMA = "autograde.institution-evidence.v2"
MILO = "undici/lib/milo"
FLAGS = dict(production_approved=False, license_review_complete=False, publisher_verified=False)


def read_base(folder, *, release=pins.DEFAULT):
    contents = local(folder / "SHA256SUMS", 256 * 1024)
    require(digest(contents) == pins.manifest_pin(release), f"원본 {release} 구성 명세의 SHA256SUMS를 확인하세요.")
    files = {}
    for line in contents.decode("ascii").splitlines():
        pin, name = line.split("  ", 1)
        data = local(folder / name, 4 * MIB)
        require(digest(data) == pin, f"원본 구성 명세의 파일이 변경되었습니다. {name}")
        files[name] = data
    require(digest(files["report.json"]) == pins.report_pin(release), "검수한 명세와 일치하지 않습니다.")
    report = json.loads(files["report.json"])
    require(report["release"] == release and report["sha256sums"] == delivery.manifest_pin(release),
            "검토할 명세와 전달본의 버전이 다릅니다.")
    return report, files


def add_files(out, namespace, contents):
    for name, data in contents.items():
        path = "evidence/" + namespace + "/" + name
        require(re.fullmatch(r"(?:(?:notices|references)/)?[A-Za-z0-9_.@+-]+\.(?:json|txt)", name) and
                0 < len(data) <= 4 * MIB and b"\0" not in data and path not in out,
                "등록된 원문이나 JSON 근거 파일만 포함할 수 있습니다.")
        out[path] = data


def _specific(review, offline, sources, *, release):
    from scripts import institution_crate_notices as crates
    files, records = {}, {}
    native, inputs, packages = node.collect(review, offline, sources / "node", release=release)
    rust, documents = crates.collect(packages, sources / "crates")
    documents["index.json"] = local(sources / "crates/index.json", MIB)
    require(digest(documents["index.json"]) == crates.RECEIPT, "Rust 원본 검토 기록이 변경되었습니다.")
    require(set(rust) == set(packages), "대조한 Rust 원본이 누락되었습니다.")
    add_files(files, "crates", documents)
    matches = {"node": (native, inputs)}
    for group, collector in (("small", small), ("next", markers), ("wheel", wheels)):
        matches[group] = collector.collect(review, offline, sources / group, release=release)
    for group, (rows, docs) in matches.items():
        add_files(files, group, docs)
        for row in rows:
            key = row["evidence"]
            require(key not in records, "중복된 비교 근거입니다.")
            records[key] = dict(row, namespace=group)
    # Source checks extend (and do not replace) the wheel-only observations.
    supplements, notices = crypto.collect(review, offline, sources / "crypto", release=release)
    add_files(files, "crypto", notices)
    require(len({r["evidence"] for r in supplements}) == len(supplements) == 2,
            "두 암호화 라이브러리 배포본의 원본 검토 기록이 필요합니다.")
    for row in supplements:
        wheel = records[row["evidence"]]
        require(wheel["namespace"] == "wheel" and row["source_archive_hashes_verified"],
                "공급자 명세와 비교한 소스가 일치하지 않습니다.")
        receipt = json.loads(notices[row["receipt"]])
        openssl, = (c for c in receipt["components"] if c["ecosystem"] == "generic" and c["name"] == "openssl")
        require(openssl["version"] == wheel["openssl"]["version"] and
                {"alg": "SHA-256", "content": openssl["source_sha256"]} in wheel["openssl"]["hashes"],
                "OpenSSL 명세와 소스 배포본을 대조할 수 없습니다.")
        wheel["openssl"]["source_verified"] = True
        wheel.update(source_review=row, summary=wheel["summary"] + " " + row["summary"],
                     remaining=row["remaining"])
    require(len(records) == 16, "추가 파일 대조 대상이 누락되었습니다.")
    return records, files, rust


def _basis(row):
    name = row["name"]
    if row["group"] == "server":
        return ("자체 서버 wheel의 배포명, 버전과 SHA-256을 확인했습니다.",
                "판매 주체, 설치 기관과 계약 담당자가 소스 제공, 사용 기간, 업데이트 및 지원 범위를 결정하세요.")
    if row["group"] == "browser":
        return (row["note"], "비교에 사용한 소스 버전과 학생용 실행 파일의 관계를 확인하세요. "
                "상위 제품의 버전으로 개별 라이브러리 버전을 대신할 수 없습니다.")
    if name == "babel-packages":
        return (row["note"], "한 개의 버전으로 묶을 수 없습니다. 입력별 고지와 외부 참조를 확인하세요.")
    require(row["notice_sources"] and all(s["kind"] == "supplement" for s in row["notice_sources"]),
            "보충 근거를 확인하세요.")
    return row["note"], "배포된 코드와 별도 원문의 적용 범위 및 저작권 표시를 대조하세요."


def _link_declaration(row, record, files, texts):
    # Only the 1.1.3 README expressly links to this version of the original
    # text. A historical license or a repository parent is never substituted.
    require(record["role"] == "linked-reference" and row["version"] == "1.1.3"
            and not row["notices"] and record["reference"] == "cc0-1.0.txt",
            "배포된 README와 참조 원문을 확인하세요.")
    for key, label in (("declaration", "string-hash 1.1.3 README · 저작자 선언"), ("reference", "CC0 1.0 · 공식 참조문")):
        data = files["evidence/small/" + record[key]]
        name = inventory._text(data)
        require(texts.setdefault(name, data) == data and name not in row["notices"], "원문 대조에 실패했습니다.")
        row["notices"].append(name)
        row["notice_sources"].append(dict(origin=label, file=name, kind="supplement"))
    row["issues"] = ["배포본의 선언과 공식 참조문이 이 내장 코드에 적용되는지 확인하세요."]


def revise(report, original, records, files, *, release=pins.DEFAULT):
    report = deepcopy(report)
    require(report["release"] == release and all(report[k] is False for k in FLAGS),
            "기관 평가판의 범위가 다릅니다.")
    texts = {path: original[path] for path in report["originals"]}
    affected = [row for row in report["components"] if row["issues"]]
    require(len(affected) == len({r["evidence"] for r in affected}) == 36 and
            records.keys() <= {r["evidence"] for r in affected}, "다른 배포본의 파일입니다.")
    decisions = []
    for row in affected:
        name, key = row["name"], row["evidence"]
        row["proof"] = True
        if key in records:
            proof = dict(records[key])
            row["note"] = proof["summary"] + " " + proof["remaining"]
        else:
            summary, remaining = _basis(row)
            proof = dict(namespace="original", evidence=key, summary=summary, remaining=remaining)
        if name == MILO:
            require(proof["resolved_version"] == "0.9.0" and proof["comparison"]["package"] == node.MILO
                    and not row["version"] and len(row["issues"]) == 1 and row["notices"],
                    "내장 Milo의 버전을 정정할 근거가 없습니다.")
            row["version"], row["issues"] = proof["resolved_version"], []
        elif name == "string-hash":
            _link_declaration(row, proof, files, texts)
        if name == MILO:
            task = "버전 확인 완료"
        elif not row["notices"]:
            task = "원문·계약 확인"
        elif not row["version"]:
            task = "제작 이력 확인"
        elif row["group"] == "python" or name.startswith(("@img/sharp-libvips", "@next/swc-")):
            task = "네이티브 구성 확인"
        else:
            task = "보충 원문 검토"
        decisions.append(dict(proof, name=name, group=row["group"], version=row["version"],
                              targets=row["targets"], task=task, notices=row["notice_sources"], pending=bool(row["issues"])))
    report["originals"] = {k: digest(v) for k, v in sorted(texts.items())}
    rows = report["components"]
    summary = dict(issues=sum(bool(r["issues"]) for r in rows), originals=len(texts),
                   missing_text=sum(not r["notices"] for r in rows), missing_version=sum(not r["version"] for r in rows))
    require(summary == dict(issues=35, originals=296, missing_text=6, missing_version=8), "보강 전후 집계가 다릅니다.")
    report["summary"].update(summary)
    report["revision"] = dict(schema=SCHEMA, inventory=2, original_manifest=pins.manifest_pin(release),
                              original_report=pins.report_pin(release), decisions_sha256=digest(encode(decisions)))
    return report, texts, decisions



def build(review: Path, offline: Path, sources: Path, *, release=pins.DEFAULT):
    from scripts import institution_evidence_view as view, institution_crate_view as crate_view
    original, base_files = read_base(review, release=release)
    records, files, rust = _specific(review, offline, sources, release=release)
    report, texts, decisions = revise(original, base_files, records, files, release=release)
    # Keep runtime comparison, package-audience validation and original
    # dependency analysis identical to the selected distribution.
    for path, data in base_files.items():
        if path == "check-files.html" or path.startswith(("sources/", "babel/", "browser/")):
            files[path] = data
    platforms = {row["platform"]: row["crates"] for row in decisions if "crates" in row}
    files["rust.html"] = crate_view.page(rust, platforms)
    files["evidence/crates.json"] = encode({
        key: {k: r[k] for k in ("name", "version", "checksum")} for key, r in rust.items()})
    files["evidence/node/http-comparisons.json"] = encode([r for r in decisions if r.get("comparison")])
    for row in decisions:
        if row["namespace"] == "wheel":
            files[f"evidence/wheel/{row['evidence']}.json"] = encode(row)
    files["evidence.json"] = encode(decisions)
    files["evidence.csv"] = view.sheet(decisions)
    guide = Path(__file__).with_name("institution_evidence.md").read_bytes()
    require(guide.count(b"@RELEASE@") == 1, "기관 검토 안내의 버전 표시를 확인하세요.")
    files["README.md"] = guide.replace(b"@RELEASE@", release.encode("ascii"))
    report["revision"]["files"] = {path: digest(data) for path, data in sorted(files.items())
                                   if path.startswith("evidence/")}
    catalog = inventory.files(report, texts)
    del catalog["SHA256SUMS"]
    files.update(catalog)
    files.update(delivery.targets(report))
    files["evidence.html"] = view.page(decisions, files, release=release)
    files["SHA256SUMS"] = inventory.checksums(files)
    return files, dict(report["summary"], revision=2, release=report["release"], **FLAGS,
                       tasks=dict(Counter(item["task"] for item in decisions)),
                       crates=dict(total=len(rust), packaged=sum(bool(x["files"]) for x in rust.values()),
                                   reference=sum(bool(x["references"]) for x in rust.values())),
                       sha256sums=digest(files["SHA256SUMS"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", choices=pins.RELEASES, default=pins.DEFAULT)
    parser.add_argument("--review", required=True, type=Path, help="Original components folder of the selected release")
    parser.add_argument("--offline", required=True, type=Path, help="Four verified offline dependency ZIPs")
    parser.add_argument("--sources", required=True, type=Path, help="Reviewed evidence folder from revision 2")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="New review folder or .zip")
    action.add_argument("--check", type=Path, help="Compare an extracted review or .zip with an offline rebuild")
    args = parser.parse_args()
    try:
        files, info = build(args.review.absolute(), args.offline.absolute(), args.sources.absolute(),
                            release=args.release)
        if (args.output or args.check).suffix.lower() == ".zip":
            info["zip_sha256"] = base.bundle_archive(files, output=args.output, check=args.check)
        else:
            base.publish(files, output=args.output, check=args.check)
    except (OSError, BadZipFile, Stop, ValueError, KeyError) as exc:
        parser.error(f"기관 검토 자료 확인 실패 · {exc}")
    print(json.dumps(info, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()

