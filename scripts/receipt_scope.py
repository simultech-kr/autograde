"""Relate an original transfer inventory to the four pinned installation references.

A reference is not an observation of an institution's live server. In particular,
an owner in a package tree is not proof of use by the running application.
"""
from __future__ import annotations

from collections import Counter
import csv
from io import BytesIO, StringIO
from operator import itemgetter

from scripts import institution_inventory as inventory, institution_semver_inventory as semver
from scripts import classroom_operations as ops, school_comparison as inspection
from scripts.build_receipt_comparison import RELEASE, SERVERS
from scripts import portal_review_reference as portal
from scripts.classroom_maintenance import PORTAL
from scripts.classroom_coaching_policy import COACHING
from scripts.institution_packages import digest, require

TEST_ONLY = frozenset({"pytest", "pluggy", "pygments", "packaging", "iniconfig"})
LABELS = {"reference": "설치 기준", "test": "시험 전용", "optional": "선택 제외", "replaced": "교체 적용"}
LAB = "release/Autograde-Python-Lab.zip"


def _pins(version):
    if version == portal.COACHING_RELEASE:
        return COACHING, portal.COACHING_INDEX, portal.COACHING_TOOL
    if version == portal.RELEASE:
        return PORTAL, portal.INDEX, portal.TOOL
    require(version == RELEASE, "설치 기준을 등록한 버전을 확인하세요.")
    return SERVERS, ops.RECEIPT_INDEX, ops.RECEIPT_TOOL


def review_index(report, index):
    servers, _, _ = _pins(report.get("release"))
    expected = [dict(group=r["group"], name=r["name"], origin=r["origin"], version=r["version"],
                     evidence=r["evidence"], targets=r["targets"], issues=r["issues"],
                     status="pending", review_required=True) for r in report["components"] if r["issues"]]
    key = itemgetter("evidence")

    require(index["release"] == report["release"] and index["kits"] == servers
            and all(index[k] is False for k in ("signed", "production_approved", "license_review_complete"))
            and len(expected) == 36 and sorted(index["components"], key=key) == sorted(expected, key=key),
            "현재 운영판의 검토 대기 목록과 구성 명세가 다릅니다.")


def classify(row, python, web, modules):
    group = row["group"]
    name, origin = row["name"], row["origin"]
    if group in ("python", "server"):
        if group == "python" and name in TEST_ONLY:
            require(row["note"].endswith("설치 시험 전용") and name not in python,
                    "시험 전용 패키지가 설치 기준과 겹칩니다.")
            return "test"
        require(python[name] > 0, "설치 기준에 해당 Python 패키지가 없습니다.")
    elif group == "npm":
        owner = origin.removeprefix("node_modules/")
        require(owner in modules, "웹 패키지 소유자를 확인하세요.")
        if owner in inspection.OPTIONAL:
            return "optional"
    elif group == "npm-nested":
        if origin == semver.EMBEDDED + "/package.json":
            require((name, row["version"]) == ("semver", "7.3.2")
                    and all(web[semver.EMBEDDED + "/" + key][2] == pin
                            for key, pin in semver.rebuild.UPDATED.items()),
                    "내장 semver의 교체 결과가 다릅니다.")
            return "replaced"
        require(web[origin][2] == row["evidence"], "웹 내장 구성의 근거가 설치 기준과 다릅니다.")
    else:
        require(group == "browser" and "notices/" + row["evidence"] + ".txt" in row["notices"],
                "브라우저 실습 원문을 확인하세요.")
    return "reference"


def crosswalk(report, tool, cases):
    rows = report["components"]
    version = report.get("release", RELEASE)
    servers, index_pin, tool_pin = _pins(version)
    if version == portal.RELEASE:
        require(digest(tool) == tool_pin and digest(inventory.encode(report)) == portal.REPORT,
                "설치 기준과 검사 도구의 버전이 다릅니다.")
    if version == portal.COACHING_RELEASE:
        require(digest(tool) == tool_pin and digest(inventory.encode(report)) == portal.COACHING_REPORT,
                "오답 지도판의 설치 기준과 검사 도구를 확인하세요.")
    expected = {edition + "/" + arch for edition in servers for arch in ("macos-arm64", "ubuntu-amd64")}
    require(cases.keys() == report["transfers"].keys() == expected, "비교할 네 가지 설치 환경을 확인하세요.")
    uses, result = {}, {}
    for scope, transfer in report["transfers"].items():
        edition, arch = scope.split("/")
        ref = inspection.reference(BytesIO(tool), edition, arch)
        case = cases[scope]
        roots = ref["roots"]
        source, py, web = (roots[k] for k in (inspection.SOURCE, inspection.PYTHON, inspection.WEB))
        python = Counter(v[0] for v in py.values())
        modules = Counter(v[0] for v in web.values())
        counts = [len(source), len(py), len(web) - sum(modules[p] for p in inspection.OPTIONAL)]
        require(ref["kit"] == servers[edition] == case["kit"] == report["kits"][edition]["archive_sha256"]
                and ref["transfer"] == transfer["sha256"] and ref["release"] == version
                and ref["report_sha256"] == index_pin and counts == case["counts"]
                and source[LAB][2] == report["kits"][edition]["stock_zip_sha256"],
                "설치 기준, 의존성 또는 브라우저 실습 ZIP이 현재 명세와 다릅니다.")
        selected = {f"component-{i:04d}": row for i, row in enumerate(rows, 1) if scope in row["targets"]}
        pending = {r["evidence"] for r in selected.values() if r["issues"]}
        require(len(pending) == 32 and set(case["review"]) == pending == {x["evidence"] for x in ref["review"]},
                "환경별 확인 대상이 다릅니다.")
        require(set(python) == {r["name"] for r in selected.values() if r["group"] in ("python", "server")} - TEST_ONLY
                and set(modules) == {r["origin"].removeprefix("node_modules/") for r in selected.values()
                                     if r["group"] == "npm"}, "설치 기준에 명세 외 패키지가 있습니다.")
        refs = []
        for key, row in selected.items():
            use = classify(row, python, web, modules)
            require(uses.setdefault(key, use) == use, "환경마다 설치 구분이 달라집니다.")
            if use in {"reference", "replaced"}:
                refs.append(key)
        require(len(refs) == len(selected) - 7, "시험 및 선택 제외 항목을 확인하세요.")
        result[scope] = dict(file_counts=dict(source=counts[0], python=counts[1], web=counts[2]),
                             transfer_count=len(selected), reference_count=len(refs), review_count=len(pending),
                             reference_components=refs, kit_sha256=ref["kit"], transfer_sha256=ref["transfer"])
    require(len(uses) == len(rows) and Counter(uses.values()) == {
        "test": 5, "optional": 2, "replaced": 1, "reference": 253}, "설치 구성 분류 결과를 확인하세요.")
    return dict(schema="autograde.receipt-scope.v1", release=version, review_targets_sha256=index_pin,
                report_sha256=digest(inventory.encode(report)),
                comparison_tool_sha256=tool_pin, environments=result, usage=uses,
                replacement=dict(origin=semver.EMBEDDED, version="7.8.6", hashes=semver.rebuild.UPDATED),
                live_host_inspected=False, production_approved=False, license_review_complete=False)


def scope_csv(report, scopes):
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("구성 ID", "구분", "구성요소", "공급 버전", "설치 기준 버전", "용도", "적용 환경", "검토 필요", "공급 근거 SHA-256"))
    for index, row in enumerate(report["components"], 1):
        key = f"component-{index:04d}"
        use = scopes["usage"][key]
        version = {"reference": row["version"], "replaced": scopes["replacement"]["version"]}.get(use, "")
        writer.writerow(map(inventory._cell, (key, inventory.LABELS[row["group"]], row["name"], row["version"],
                                              version, LABELS[use], " / ".join(row["targets"]),
                                              "예" if row["issues"] else "", row["evidence"])))
    return output.getvalue().encode("utf-8-sig")
