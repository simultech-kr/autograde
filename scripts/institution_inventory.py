"""Turn verified teaching packages into an offline component and notice index.

A byte-identical input reused in two editions gets one row with two targets.
Distinct platform artifacts keep separate records. Names in third-party
archives never determine where a file gets written.
"""
from __future__ import annotations

import csv
from io import StringIO
import json
from pathlib import Path
import re

from .build_portal_delivery import _pack_preview
from .build_python_handoff import checksums
from .institution_packages import digest, require
from .mac_trial_inventory import _DECLARED, _properties, _purl

VENDOR_NOTE = "채점 이미지에 포함된 파일입니다."
LABELS = {"browser": "브라우저 실습", "server": "기관 서버", "python": "Python 패키지", "npm": "웹 패키지",
          "npm-nested": "웹 내부 구성", "grader-os": "채점기 운영체제", "grader-runtime": "채점 실행 환경",
          "grader-python": "채점기 Python", "grader-vendor": "채점기 내장 패키지"}


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def _text(raw):
    """Keep exact bytes, including historical Debian notices with non-UTF-8 text."""
    require(0 < len(raw) <= 4 << 20 and b"\0" not in raw and raw.strip(), "고지 자료의 형식이 올바르지 않습니다.")
    return f"notices/{digest(raw)}.txt"


class Index:
    def __init__(self, *, npm=None, nested=None):
        self.npm = npm or {}
        self.nested = nested or {}
        self.rows, self.texts = {}, {}
        self.used_npm, self.used_nested = set(), set()

    def _supplement(self, item):
        if item["group"] == "npm" and not item["notices"]:
            key = (item["name"], item["version"], item["integrity"])
            if key in self.npm:
                self.used_npm.add(key)
                if self.npm[key]:
                    item["note"] += " · npm 원본 밖에서 찾은 고지입니다. 적용 범위를 검토하세요."
                return self.npm[key]
        if item["group"] == "npm-nested" and item["origin"].startswith("next/dist/compiled/"):
            key = item["name"]
            if key in self.nested:
                data = self.nested[key]
                self.used_nested.add(key)
                if data["version"]:
                    require(item["version"] in ("", data["version"]), "Next.js 내부 버전 근거가 서로 다릅니다.")
                    item["version"] = data["version"]
                    item["note"] = "Next.js 내장 · 보충 근거 대조"
                if data["note"]:
                    item["note"] += " · " + data["note"]
                return data["texts"]
        return {}

    def add(self, scope, rows, texts):
        used = set()
        for raw in rows:
            item = dict(raw)
            group = item["group"]
            require(group in LABELS and re.fullmatch("[0-9a-f]{64}", item["evidence"]),
                    "구성요소의 검증 근거가 없습니다.")
            item["evidenceLabel"] = {
                "grader-vendor": "pip 보충 ZIP" if raw["notices"] else "채점 이미지 명세",
                "browser": "주 고지 원문", "npm": "잠금 파일과 대조한 npm 압축 파일",
                "npm-nested": "내부 파일", "server": "자체 설치 wheel", "python": "설치 wheel",
            }.get(group, "채점 이미지 명세")
            item.setdefault("origin", "")
            item.setdefault("declared", "")
            item.setdefault("note", VENDOR_NOTE if group.startswith("grader-") else "")
            extra = self._supplement(item)
            paths, origins = set(), []
            for source, material, keys in (("package", texts, item["notices"]), ("supplement", extra, extra)):
                for key in sorted(keys):
                    data = material[key]
                    if source == "package":
                        used.add(key)
                    file = _text(data)
                    require(self.texts.setdefault(file, data) == data, "같은 고지 검증값에 다른 원문이 있습니다.")
                    paths.add(file)
                    kind = "supplement" if group == "grader-vendor" else source
                    origins.append(dict(origin=key, file=file, kind=kind))
            item["notices"], item["notice_sources"] = sorted(paths), origins
            item["issues"] = []
            if not item["version"]:
                item["issues"].append("사용한 버전 또는 제작 근거를 확인하세요.")
            if not paths:
                item["issues"].append("자체 서버의 계약 및 사용 조건을 확인하세요." if group == "server"
                                      else "저작권 고지 및 적용되는 라이선스 원문을 확인하세요.")
            elif group in ("npm", "npm-nested") and extra:
                item["issues"].append("별도 원문의 적용 범위를 배포 전에 검토하세요.")
            if item["name"].startswith(("@img/sharp-libvips-", "@next/swc-")):
                item["issues"].append("네이티브 바이너리의 하위 구성과 소스 제공 범위를 별도로 확인하세요.")
            if group == "python" and item["name"] in ("cryptography", "cffi"):
                item["issues"].append("설치 wheel에 포함된 네이티브 라이브러리의 범위를 확인하세요.")
            key = (group, item["name"], item["version"], item["origin"], item["evidence"])
            entry, targets = self.rows.setdefault(key, (item, set()))
            require(entry == item and scope not in targets, "구성요소가 중복되거나 동일 근거의 내용이 다릅니다.")
            targets.add(scope)
        require(used == texts.keys(), "연결되지 않은 고지 원문이 있습니다.")

    def components(self):
        require(self.used_npm == self.npm.keys() and self.used_nested == self.nested.keys(),
                "다른 버전의 보충 원문이 섞였습니다.")
        return [dict(item, targets=sorted(scopes)) for _, (item, scopes) in sorted(self.rows.items())]


def _cell(value):
    # Spreadsheet applications can interpret scoped npm names beginning with @ as formulas.
    value = " ".join(str(value).splitlines())
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def issues_csv(rows):
    buffer = StringIO(newline="")
    out = csv.writer(buffer)
    out.writerow(("구분", "구성요소", "버전", "적용 환경", "확인 항목", "표기된 라이선스", "근거 SHA-256", "고지 원문", "확인 내용"))
    for row in rows:
        if row["issues"]:
            out.writerow(map(_cell, (LABELS[row["group"]], row["name"], row["version"], " / ".join(row["targets"]),
                                     " ".join(row["issues"]), row["declared"], row["evidence"],
                                     " ".join(row["notices"]), row["note"])))
    return buffer.getvalue().encode("utf-8-sig")


def sbom(report):
    """Declare only proved component identities. An archive or manifest digest
    is recorded as evidence, never used as a hash of an individual library."""
    parts = []
    root = dict(type="application", name="Autograde Python", version=report["release"],
                properties=_properties(sha256sums=report["sha256sums"]))
    for n, row in enumerate(report["components"], 1):
        group = row["group"]
        label, version = row["name"], row["version"]
        kind = {"server": "application", "grader-runtime": "container"}.get(group, "library")
        item = {"type": kind, "name": label, "bom-ref": f"component-{n:04d}",
                "properties": _properties(group=group, evidence_sha256=row["evidence"],
                                          targets=" | ".join(row["targets"]), origin=row["origin"] or None,
                                          notice_files=" | ".join(row["notices"]) or None,
                                          review_required=str(bool(row["issues"])).lower())}
        if version:
            item["version"] = version
        if row.get("proof"):
            item["properties"] += _properties(evidence_record="evidence.html#proof-" + row["evidence"])
        if version and group in {"npm", "python", "grader-os", "grader-vendor"}:
            ecosystem = {"grader-os": "grader", "grader-vendor": "grader-pip"}.get(group, group)
            item["purl"] = _purl(ecosystem, label, version, {}, "Debian 패키지")
        if row["declared"] in _DECLARED:
            item["licenses"] = [dict(expression=row["declared"], acknowledgement="declared")]
        parts.append(item)
    return {"$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
            "bomFormat": "CycloneDX", "specVersion": "1.6", "version": report.get("revision", {}).get("inventory", 1),
            "metadata": {"component": root, "properties": _properties(
                report_sha256=digest(encode(report)), production_approved="false", license_review_complete="false",
                scope="partial distribution and transfer package inventory, not installed host or transitive graph")},
            "components": parts, "compositions": [{"aggregate": "incomplete"}]}


def files(report, texts):
    name = ("institution_feedback_review.html" if report["release"] in ("R10.49.15", "R10.49.16", "R10.49.17")
            else "institution_review.html")
    template = Path(__file__).with_name(name).read_text(encoding="utf-8")
    if report.get("revision", {}).get("inventory") == 2:
        from .institution_evidence_view import inventory_template
        template = inventory_template(template)
    marker = "@REPORT_JSON@"
    require(template.count(marker) == 1, "검토 화면 템플릿을 확인하세요.")
    payload = encode(report)
    data = payload.decode().replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    page = template.replace(marker, data).encode()
    require(set(texts) == {path for r in report["components"] for path in r["notices"]}
            and all(_text(raw) == path for path, raw in texts.items()), "원문 목록과 검증값이 다릅니다.")
    originals = {**texts, "report.json": payload, "software.cdx.json": encode(sbom(report)),
                 "issues.csv": issues_csv(report["components"])}
    result = {**originals, "START.html": page,
              "notices.zip": _pack_preview({**originals, "SHA256SUMS": checksums(originals)})}
    result["SHA256SUMS"] = checksums(result)
    return result
