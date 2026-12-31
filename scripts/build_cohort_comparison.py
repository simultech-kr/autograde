"""Build the independent R10.49.24 or .25 comparison tool from release inputs.

Use the prior review *list* to identify unresolved components only. Neither an
installation report nor a review decision is an input to this builder.
"""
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

from scripts import build_school_comparison as core
from scripts.build_school_comparison import SOURCE, WEB, PYTHON, LAB, digest, encode, require
from scripts.prepare_python_readiness_update import BULK, COHORT


VERSION = "R10.49.24"
BULK_VERSION = "R10.49.25"
COHORT_INDEX_PIN = "f73bea65679d8aa4878785dd0839d708d954846fb239c409d3c282ee2577f331"
BULK_CHANGED = frozenset({"autograde/instructor_web.py", "autograde/python_faculty_studio.py"})
BULK_ADDED = frozenset("autograde/workshops/faculty/bulk_cases." + suffix for suffix in ("css", "html", "js"))
TARGETS = ("macos-arm64", "ubuntu-amd64")
INDEX = "review-targets.json"
CHANGED = frozenset("autograde/" + name + ".py" for name in (
    "assignment_admin", "backup_integrity", "batch_guidance", "course_admin", "course_reset",
    "guidance_followup", "instructor_batch_guidance", "instructor_guidance_followup",
    "instructor_web", "platform_http", "restore_students",
))
ENTRY = """import school_comparison as app
app.BOUNDARY += (" R10.49.23은 이전 검토 대상 목록의 출처입니다. "
                 "이번 판의 자체 서버 1건(변경 모듈 11개)과 외부 구성요소 31건 모두 검토가 필요합니다. "
                 "report.json의 report_sha256은 이 도구에 포함된 review-targets.json의 지문입니다.")
raise SystemExit(app.main())
"""
BULK_ENTRY = """import school_comparison as app
app.BOUNDARY += (" R10.49.24는 이전 검토 대상 목록의 출처입니다. "
                 "이번 판의 자체 서버 1건(모듈 2개 수정, 편집기 파일 3개 추가)과 외부 구성요소 31건 모두 검토가 필요합니다. "
                 "report.json의 report_sha256은 이 도구에 포함된 review-targets.json의 지문입니다.")
raise SystemExit(app.main())
"""


def read_kits(folder, *, bulk=False):
    kits = {}
    version = BULK_VERSION if bulk else VERSION
    for edition, pin in (BULK if bulk else COHORT).items():
        raw = core.offline.local(folder / (edition + ".tar.gz"), 16 << 20)
        require(digest(raw) == pin, f"{version} {edition} 설치 원본을 확인하세요.")
        kits[edition] = raw
    return kits


def changed_modules(edition, previous, current, *, bulk=False):
    return check_modules(edition, previous, current, BULK_CHANGED if bulk else CHANGED,
                         BULK_ADDED if bulk else frozenset())


def check_modules(edition, previous, current, changed, added):
    # Reuse the unresolved third-party list only when both application kits
    # select identical components. Check the lab and bundled Next.js patch too.
    require(core.opening._locks(previous, edition) == core.opening._locks(current, edition),
            "의존성이 달라졌습니다. 새 구성 목록을 검토하세요.")
    old, before, previous_vendor = core.source_files(previous)
    new, wheel, vendor = core.source_files(current)
    require(previous_vendor == vendor and old[LAB] == new[LAB], "실습 또는 웹 구성요소가 다릅니다.")
    with ZipFile(BytesIO(before)) as first, ZipFile(BytesIO(wheel)) as last:
        prior, members = set(first.namelist()), set(last.namelist())
        require(len(prior) == len(first.namelist()) and len(members) == len(last.namelist())
                and prior.isdisjoint(added) and members == prior | added,
                "기관 서버 패키지 파일 목록이 변경됐습니다.")
        changes = {key for key in prior if not key.endswith(".dist-info/RECORD")
                   and first.read(key) != last.read(key)}
        require(changes == changed, "변경한 서버 모듈 목록을 확인하세요.")
        pins = {key: digest(last.read(key)) for key in sorted(changes | added)}
        require(all("src/" + key in new and new["src/" + key][2] == pin for key, pin in pins.items()),
                "서버 원본과 설치 모듈이 일치하지 않습니다.")
    return digest(wheel), pins


def review_targets(previous, wheel, modules, *, bulk=False):
    origin = (dict(release=VERSION, sha256=COHORT_INDEX_PIN) if bulk else
              dict(release="R10.49.23", sha256=core.evidence.web.DELIVERY_REPORT_SHA256))
    return pending_targets(previous, wheel, modules, BULK_VERSION if bulk else VERSION,
                           BULK if bulk else COHORT, origin)


def pending_targets(previous, wheel, modules, version, kits, origin):
    """Keep open review questions, discarding the prior server's evidence ID."""
    components = []
    for item in previous["components"]:
        if not item["issues"]:
            continue
        row = {k: item[k] for k in ("group", "name", "version", "targets", "origin", "issues", "evidence")}
        if row["group"] == "server":
            require(row["name"] == "school-autograde" and row["evidence"] != wheel, "서버 원본을 확인하세요.")
            row["evidence"] = wheel
        components.append(dict(row, review_required=True, status="pending"))
    require(len(components) == len({r["evidence"] for r in components}) == 36
            and sum(r["group"] == "server" for r in components) == 1, "추가 검토 대상 목록이 다릅니다.")
    return dict(schema="autograde.review-targets.v1", release=version,
                kits=kits, target_list_source=origin,
                changed_server_modules=modules, server_wheel_sha256=wheel, components=components,
                production_approved=False, license_review_complete=False, signed=False)


def contents(previous, results, offline, *, bulk_index=None):
    bulk = bulk_index is not None
    kits = read_kits(results, bulk=bulk)
    if bulk:
        raw_index = core.offline.local(bulk_index, 128 << 10)
        require(digest(raw_index) == COHORT_INDEX_PIN, "검증한 R10.49.24 검토 목록을 선택하세요.")
        report = json.loads(raw_index)
        require(report["release"] == VERSION and report["kits"] == COHORT, "이전 판의 원본을 확인하세요.")
        old = read_kits(previous)
    else:
        report, old, _ = core.evidence._read_pair(previous, delivery=True)
    servers = [changed_modules(edition, old[edition], raw, bulk=bulk) for edition, raw in sorted(kits.items())]
    require(len(servers) == 2 and servers[0] == servers[1], "두 판의 서버가 서로 다릅니다.")
    index = review_targets(report, *servers[0], bulk=bulk)
    return comparison_files(index, kits, offline, BULK_ENTRY if bulk else ENTRY)


def comparison_files(index, kits, offline, entry):
    files = {"__main__.py": entry.encode(), INDEX: encode(index),
             "school_comparison.py": (core.ROOT / "school_comparison.py").read_bytes()}
    identifiers = set()
    for edition, raw in sorted(kits.items()):
        for target in TARGETS:
            scope = edition + "/" + target
            ref = core.dependencies(raw, edition, target, offline / (scope + ".zip"))
            roots = ref.pop("roots")
            rows = core.review_rows(index["components"], scope, roots)
            for row in rows:
                row["status"] = "pending"
                if row["group"] == "server":
                    row["wheel_sha256"] = index["server_wheel_sha256"]
                    row["changed_modules"] = index["changed_server_modules"]
            require(sum(row["group"] == "server" for row in rows) == 1, "자체 서버를 확인하세요.")
            identifiers.update(row["evidence"] for row in rows)
            for key, data in ((edition, roots[SOURCE]), (target, roots[WEB]), (scope + "-py", roots[PYTHON])):
                blob = encode(data)
                require(files.setdefault(key + ".json", blob) == blob, "설치 원본이 서로 다릅니다.")
            files[scope + ".json"] = encode(dict(ref, review=rows, release=index["release"], scope=scope,
                                                report_sha256=digest(files[INDEX])))
    require(identifiers == {r["evidence"] for r in index["components"]}, "검토 대상 연결을 확인하세요.")
    return files


def build(previous, results, offline, output, check=False, *, bulk_index=None):
    return core.write_tool(contents(previous, results, offline, bulk_index=bulk_index), output, check)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("previous", "results", "offline", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--bulk", type=Path, metavar="REVIEW_TARGETS",
                        help="Build .25 with the pinned .24 review-targets.json and --previous .24 kit folder")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    print(build(args.previous.absolute(), args.results.absolute(), args.offline.absolute(), args.output, args.check,
                bulk_index=args.bulk.absolute() if args.bulk else None))
