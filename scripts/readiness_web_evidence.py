"""Bind previously verified web inputs to the five open web rows in the selected kit.

No network access, package execution or change to the original inventory. Historical
notices, parent references and hashes of matching code remain supporting material.
"""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from . import institution_next_lineage as lineage
from . import institution_next_sources as upstream
from . import institution_small_lineage as small
from .institution_inventory import encode
from .institution_packages import digest, require

REPORT_SHA256 = "8af247006024893fca23ee4089aa8c913498f507e8ba5708d75fb924fae55dcf"
DELIVERY_REPORT_SHA256 = "911b8a13598cfd1691ac76a7dd9d6f381c2927e097d067339e952ae974b66c6d"
OPERATIONS_REPORT_SHA256 = "e8c3d984c51454cac853ff289b72a83b2f751117a9634c3b36a594a5370b5531"
MARKERS = ("client-only", "server-only")
SELECTED = (("npm", "client-only"), *(("npm-nested", name) for name in (*MARKERS, "@next/font", "unistore")))


def report_pin(version, readiness_pin):
    from scripts import portal_review_reference
    if version == portal_review_reference.RELEASE:
        return portal_review_reference.REPORT
    if version == "R10.49.22":
        return readiness_pin
    if version == "R10.49.23" and DELIVERY_REPORT_SHA256:
        return DELIVERY_REPORT_SHA256
    if version == "R10.49.28":
        return OPERATIONS_REPORT_SHA256
    raise ValueError("검토할 설치 구성 명세를 확인하세요.")


def _trace(previous):
    # The pinned archive contains hashes, build receipts and texts only. Select
    # the four compiled trees and do not copy an earlier release assessment.
    raw = lineage._read(previous / "sources" / upstream.NAME, upstream.PIN, 1 << 20)
    with ZipFile(BytesIO(raw)) as archive:
        origins = json.loads(archive.read("origins.json"))
        tree = json.loads(archive.read("tree.json"))
        build = archive.read("next-16.4.6.fontbuild.json")
    compiled = {name: {k[len(name)+1:]: v for k, v in tree.items() if k.startswith(name + "/")}
                for group, name in SELECTED if group == "npm-nested"}
    return origins, compiled, build


def _support(previous):
    origins, compiled, build = _trace(previous)
    source = previous / "evidence" / "next"
    marker = json.loads(lineage._read(source / "marker-origin.json", lineage.MARKERS))
    files = lineage._markers(marker)
    records = {}
    for item in marker["rows"]:
        name = item["name"]
        require(files[name] == compiled[name] and
                item["npm_sha256"] == origins["records"][name]["sources"][0]["sha256"],
                "마커 패키지의 npm 원본과 내장본을 확인하세요.")
        records[name] = dict(npm_sha256=item["npm_sha256"], marker=item, rfc=marker["rfc"],
                             original_commit=marker["commit"], next_commit=marker["next_16.4.6"])

    trace = json.loads(lineage._read(source / "evidence.json", lineage.TRACE))
    inputs = json.loads(lineage._read(source / "input-origins.json", lineage.ORIGINS))
    require(digest(build) == trace["fontkit"]["receipt_sha256"], "글꼴 빌드 기록을 확인하세요.")
    texts = {}
    outputs = lineage._font(source, texts, trace, inputs, json.loads(build))
    require(outputs == compiled["@next/font"], "글꼴 출력의 파일 지문이 다릅니다.")
    names = {key: "web/font/" + key.replace("@", "-") for key in texts}
    require(len(set(names.values())) == len(texts), "글꼴 검토 파일명이 중복됩니다.")
    attachments = {"@next/font": {names[key]: value for key, value in texts.items()}}
    records["@next/font"] = dict(fontkit=trace["fontkit"], origins=inputs, attachments=names,
                                fontkit_source=origins["records"]["fontkit"]["sources"][0])

    folder = previous / "evidence" / "small"
    declaration = "unistore-3.4.1.txt"
    history = "unistore-historical-license.txt"
    attachments["unistore"] = {
        "web/unistore/declaration-3.4.1.txt": lineage._read(folder / declaration, origins["hashes"][declaration]),
        "web/unistore/historical-only-3.0.3.txt": lineage._read(folder / history, small.PINS[history]),
    }
    change = lineage._read(folder / "history.json", digest(small._history_bytes()))
    records["unistore"] = dict(history=json.loads(change), historical_notice_only=True)
    for name, record in records.items():
        record.update(sources=origins["records"][name]["sources"], compiled_files=compiled[name],
                      parent_sha256=lineage.NEXT_SHA256, source_archive_sha256=upstream.PIN,
                      review_required=True)
    return records, attachments


def _description(group, name):
    if name in MARKERS:
        where = "독립 설치본" if group == "npm" else "Next.js 내장본"
        return (f"{name} {where}의 파일 3개가 npm 0.0.1 및 Next.js 반입 시점과 16.4.6의 지문과 일치합니다.",
                "패키지에 MIT 선언만 있습니다. 해당 배포본의 저작권 표시와 원문을 공급자에게 확인하세요.")
    if name == "@next/font":
        return ("글꼴 출력 57개가 빌드 기록과 일치합니다. fontkit 입력 패키지 12개와 소스 40개, "
                "그중 8개 패키지의 고지 9개와 brotli 헤더 7개를 대조했습니다.",
                "fontkit과 dfa의 고지 원문, brotli와 @swc/helpers의 적용 범위를 확인하세요. "
                "SWC 저장소 원문은 참고 자료입니다.")
    return ("unistore 3.4.1 README의 저작자와 MIT 링크를 확인했습니다. 3.0.3의 고지 파일은 3.4.1 이전에 삭제됐습니다.",
            "과거 고지는 이력 대조용입니다. 3.4.1에 적용할 원문을 저작자에게 확인하세요.")


def collect(previous: Path, report: dict) -> tuple[list[dict], dict[str, bytes]]:
    """Return one pending entry per installation location and shared supporting files."""
    require(digest(encode(report)) == report_pin(report.get("release"), REPORT_SHA256),
            "설치 구성 명세를 확인하세요.")
    records, attachments = _support(previous)
    selected = {(r["group"], r["name"]): r for r in report["components"]
                if (r["group"], r["name"]) in SELECTED}
    require(selected.keys() == set(SELECTED), "웹 검토 대상 5건을 확인하세요.")
    rows, files = [], {}
    for group, name in SELECTED:
        row = selected[group, name]
        source = records[name]
        expected = source["npm_sha256"] if group == "npm" else source["compiled_files"]["package.json"]
        require(row["evidence"] == expected and not row["notices"] and row["declared"] == "MIT"
                and (group == "npm" or row["parent_sha256"] == lineage.NEXT_SHA256),
                "웹 구성 항목과 보충 근거의 지문 또는 고지 상태가 일치하지 않습니다.")
        key = "web/" + ("font-build" if name == "@next/font" else name) + ".json"
        extra = attachments.get(name, {})
        files[key] = encode(source)
        files.update(extra)
        summary, remaining = _description(group, name)
        rows.append(dict(group=group, name=name, version=row["version"], evidence=row["evidence"],
                         summary=summary, remaining=remaining, review_required=True, files=[key, *sorted(extra)]))
    return rows, files
