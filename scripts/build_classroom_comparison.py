"""Build or reproduce the independent R10.49.27 Mac and Ubuntu verifier."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_cohort_comparison as base
from scripts.build_school_comparison import digest, offline, require, write_tool
from scripts.check_classroom_runtime_sources import RELEASE, SERVERS

BULK_INDEX = "7fe80d97fbe2f178e79b556f1cb94b9a2ce08d00606068ad379dd8441545b9ee"
TOOL = "Autograde-Compare.pyz"
CHANGED = frozenset("autograde/" + name + ".py" for name in (
    "assignment_admin", "assignment_case_review", "instructor_assignment_catalog",
    "instructor_assignment_handoff", "instructor_assignment_style", "instructor_browser",
    "instructor_draft_browser", "instructor_import_browser", "instructor_python_readiness",
    "instructor_web", "python_faculty", "python_faculty_studio", "python_lab_sharing",
    "student_portal_data",
)) | {"autograde/workshops/faculty/bulk_cases.js"}
ADDED = frozenset({"autograde/workshops/faculty/score_notice.js", "autograde/assignment_import_help.py"})
ENTRY = """import school_comparison as app
app.BOUNDARY += (" R10.49.25는 이전 검토 대상 목록의 출처입니다. "
                 "이번 판의 자체 서버 1건(설치 파일 15개 수정, 2개 추가)과 외부 구성요소 31건 모두 검토가 필요합니다. "
                 "report.json의 report_sha256은 이 도구에 포함된 review-targets.json의 지문입니다.")
raise SystemExit(app.main())
"""


def contents(previous, previous_index, results, dependencies):
    raw = offline.local(previous_index, 128 << 10)
    require(digest(raw) == BULK_INDEX, "R10.49.25 검토 목록을 확인하세요.")
    prior = json.loads(raw)
    require(prior["release"] == base.BULK_VERSION and prior["kits"] == base.BULK,
            "이전 검토 목록과 설치본이 다릅니다.")
    old = base.read_kits(previous, bulk=True)
    kits = {}
    servers = []
    for edition, pin in SERVERS.items():
        raw = offline.local(results / (edition + ".tar.gz"), 16 << 20)
        require(digest(raw) == pin, f"{RELEASE} {edition} 설치 원본을 확인하세요.")
        kits[edition] = raw
        servers.append(base.check_modules(edition, old[edition], raw, CHANGED, ADDED))
    require(len(servers) == 2 and servers[0] == servers[1], "두 판의 서버가 서로 다릅니다.")
    index = base.pending_targets(prior, *servers[0], RELEASE, SERVERS,
                                 dict(release=base.BULK_VERSION, sha256=BULK_INDEX))
    return base.comparison_files(index, kits, dependencies, ENTRY)


def build(previous, previous_index, results, dependencies, output, *, check=False):
    directory = output.absolute()
    require(directory.resolve(strict=True) == directory, "실제 출력 폴더 경로를 지정하세요.")
    tool, index = directory / TOOL, directory / base.INDEX
    if not check:
        require(not any(path.exists() or path.is_symlink() for path in (tool, index)),
                "검증 도구와 목록을 새 경로에 만드세요.")
    files = contents(previous, previous_index, results, dependencies)
    payload = files[base.INDEX]
    if check:
        require(offline.local(index, 128 << 10) == payload, "검토 대상 목록이 다릅니다.")
        return write_tool(files, tool, check=True)
    pin = write_tool(files, tool)
    with index.open("xb") as stream:
        stream.write(payload)
    return pin


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("previous", "previous-index", "results", "offline", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="rebuild in memory and verify both files")
    args = parser.parse_args()
    os.umask(0o077)
    print(build(args.previous, args.previous_index, args.results, args.offline, args.output, check=args.check))
