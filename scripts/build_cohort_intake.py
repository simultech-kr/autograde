"""Package the offline R10.49.24 or .25 comparison desk after four independent installation checks."""
from __future__ import annotations

import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_school_intake as desk
from scripts.build_cohort_comparison import BULK_ADDED, BULK_CHANGED, BULK_VERSION, COHORT_INDEX_PIN, INDEX, VERSION
from scripts.institution_packages import digest, require

PIN = "6bfc27cf733fc79d15e7d824a756e69a4d62210d411e241eeb2d9acc2d4b1b35"
BULK_PIN = "079194073461cc7983f1c53b9391ed2e21e39c846fad7e24433b73087ae3d55c"
PAGE = {
    "RELEASE": VERSION,
    "REVIEW": ("선택한 환경의 자체 서버 1건과 외부 구성요소 31건은 모두 검토 대기 중입니다. "
               "아래 네 가지 예시와 전체 목록에서 확인할 내용을 살펴보세요. "
               "네 환경을 통틀어 중복을 뺀 검토 대상은 36건입니다."),
    "FILES": '<a href="review-targets.json">검토 대상 원본</a>',
    "FOOTER": ("R10.49.23은 이전 검토 대상 목록의 출처입니다. 이번 판의 사용 조건과 고지 범위는 별도로 확인하세요. "
               "이 도구는 승인 여부를 기록하거나 수업 자료를 바꾸지 않습니다."),
}
NOTES = {
    "school-autograde": ("이번 배포판의 자체 서버에는 변경된 모듈 11개가 있습니다.",
                         "검토 대상 원본에서 변경 모듈과 파일 지문을 확인하고 계약상 설치와 사용 범위를 검토하세요."),
    "Stackframe": ("브라우저 Python 실습에 포함된 구성요소입니다.",
                   "실제 사용한 소스의 버전이나 제작 근거를 확보하세요."),
    "@next/font": ("웹 포털에 포함된 글꼴 관련 구성요소입니다.",
                   "해당 버전의 저작권 고지와 적용되는 라이선스 원문을 확인하세요."),
    "cffi": ("서버 장비별로 설치되는 Python 패키지 파일이 다릅니다.",
             "해당 장비의 wheel에 포함된 네이티브 라이브러리와 고지 범위를 확인하세요."),
}
BULK_PAGE = {
    **PAGE, "RELEASE": BULK_VERSION,
    "FOOTER": ("R10.49.24에서 미검토 항목을 이어받아 이번 판의 서버 파일과 대조했습니다. "
               "이 도구는 승인 여부를 기록하거나 수업 자료를 바꾸지 않습니다."),
}
BULK_NOTES = {
    **NOTES,
    "school-autograde": ("교수자용 편집기를 제공하는 서버 모듈 2개를 수정하고 파일 3개를 추가했습니다.",
                         "검토 대상 원본에서 서버와 편집기 파일의 지문을 확인하고 기관 설치와 사용 범위를 검토하세요."),
}


def review_rows(index, cases, *, bulk=False):
    notes = BULK_NOTES if bulk else NOTES
    if bulk:
        require(index["target_list_source"] == {"release": VERSION, "sha256": COHORT_INDEX_PIN}
                and set(index["changed_server_modules"]) == BULK_ADDED | BULK_CHANGED,
                "이전 검토 목록과 이번 편집기의 파일 구성을 확인하세요.")
    else:
        require(index["target_list_source"]["release"] == "R10.49.23" and len(index["changed_server_modules"]) == 11,
                "이전 검토 목록과 서버 모듈을 확인하세요.")
    require(index["schema"] == "autograde.review-targets.v1" and index["release"] == (BULK_VERSION if bulk else VERSION)
            and all(index[key] is False for key in ("signed", "production_approved", "license_review_complete")),
            "검토 목록의 버전과 미승인 상태를 확인하세요.")
    return pending_rows(index, cases, notes)


def pending_rows(index, cases, notes):
    """Require every unresolved component to point to its verified installed files."""
    rows = {}
    for item in index["components"]:
        key = item["evidence"]
        require(key not in rows and item["status"] == "pending" and item["review_required"] is True
                and item["issues"] and set(item["targets"]) <= cases.keys() and item["targets"],
                "미검토 항목과 설치 대상을 확인하세요.")
        row = {k: item[k] for k in ("name", "group", "version", "issues", "targets", "status", "review_required")}
        if row["name"] in notes:
            row["summary"], row["remaining"] = notes[row["name"]]
        rows[key] = row
    require(len(rows) == 36 and len(cases) == 4, "검토 대상과 대조 기록의 수를 확인하세요.")
    for scope, case in cases.items():
        scoped = {k: v for k, v in rows.items() if scope in v["targets"]}
        require(case["kit"] == index["kits"][scope.split("/")[0]] and len(case["review"]) == len(scoped) == 32
                and scoped.keys() == set(case["review"])
                and [k for k, row in scoped.items() if row["group"] == "server"] == [index["server_wheel_sha256"]]
                and sorted(v["name"] for v in scoped.values() if "summary" in v) == sorted(notes),
                "판별 설치 파일과 검토 대상이 일치하지 않습니다.")
    return rows


def collect(tested, *, bulk=False):
    pin, version, page = (BULK_PIN, BULK_VERSION, BULK_PAGE) if bulk else (PIN, VERSION, PAGE)
    pyz = desk.local(tested / desk.TOOL, 2 << 20)
    require(digest(pyz) == pin, "이번 판의 검증기 지문을 확인하세요.")
    with ZipFile(BytesIO(pyz)) as archive:
        raw = archive.read(INDEX)
    cases = desk.stage_reports(tested, pyz, pin=pin, release=version, portal_name="result.json",
                               review_digest=digest(raw))
    context = dict(tool=pin, release=version, cases=cases, rows=review_rows(json.loads(raw), cases, bulk=bulk),
                   production_approved=False, license_review_complete=False, signed=False, report_sha256=digest(raw))
    files = {desk.TOOL: pyz, INDEX: raw, "START.html": desk.render(context, page=page),
             "comparison.json": desk.encode(context)}
    files["SHA256SUMS"] = desk.checksums(files)
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--tested", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bulk", action="store_true", help="Require R10.49.25 installation evidence")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    print(desk.bundle(collect(args.tested.absolute(), bulk=args.bulk), args.output.absolute(), args.check))
