"""Build the R10.49.29–32 offline installation comparator and its open review list.

Always derive the installed files from the two new archives and the four exact
dependency bundles. The prior index supplies unresolved questions only.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import NamedTuple
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_receipt_comparison as receipt
from scripts.build_receipt_comparison import TOOL, WHEEL, base, wheel_payload
from scripts.build_school_comparison import MANIFEST, digest, offline, require, write_tool
from scripts.classroom_maintenance import PORTAL as SERVERS, RECEIPT as PREVIOUS, FEEDBACK
from scripts.classroom_web_policy import PRACTICE
from scripts.classroom_coaching_policy import COACHING

PREVIOUS_RELEASE = receipt.RELEASE
PREVIOUS_INDEX = "1036a5ef5809ba3e01f33b878e176a2ce65589aec2c81800ae5d48c64cdb3192"
RELEASE = "R10.49.29"
# Exact R10.49.28 transfer artifacts. Disallow a newly accepted lock baseline
# silently carrying over the older list of third-party review subjects.
TRANSFERS = {
    "standard/macos-arm64": "2583a79d99739eb6b4734ae0a42b1f465174ccda5e3986822ce67eaced1bf792",
    "standard/ubuntu-amd64": "94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d",
    "google/macos-arm64": "0499cd2cfc02a2400d42e6fdd865e03d9470fe13f054a819c91651b7f657856a",
    "google/ubuntu-amd64": "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5",
}
MODULES = frozenset({"autograde/assignment_admin.py", "autograde/instructor_results_settings.py"})
CHANGED = frozenset({
    *("src/" + name for name in MODULES),
    "scripts/deploy/deploy.py", "scripts/deploy/upgrade_compatibility.py", "scripts/deploy/upgrade_release.py",
    "web/src/app/error.tsx", "web/src/app/not-found.tsx", "web/src/features/student/PythonSubmission.tsx",
})
ADDED = frozenset({
    "web/src/components/PortalRecovery.tsx", "web/src/components/portalRecovery.module.css",
    "web/tests/classroom-receipt.test.ts", "web/tests/portal-recovery.test.ts",
    "web/tests/practice-comparison.test.ts", "web/tests/practice-guidance.test.ts",
    "web/tests/student-python-picker.test.ts",
})
ENTRY = """import school_comparison as app
app.BOUNDARY += (" R10.49.28의 미검토 항목을 R10.49.29에 연결했습니다. "
                 "설치 소스 8개를 수정하고 7개를 추가했습니다. 수정한 소스 중 서버 모듈은 2개입니다. "
                 "선택한 환경에서 자체 서버 1건과 외부 구성요소 31건의 검토가 필요합니다. "
                 "report.json의 report_sha256은 도구에 포함된 review-targets.json의 지문입니다.")
raise SystemExit(app.main())
"""


FEEDBACK_MODULES = frozenset({
    "autograde/assignment_admin.py", "autograde/assignment_admin_grader.py", "autograde/fixed_stdio_grader.py",
    "autograde/student_attempt_view.py", "autograde/python_faculty_studio.py",
    "autograde/workshops/faculty/author_draft.js", "autograde/workshops/faculty/editor.html",
    "autograde/workshops/faculty/faculty_studio.js",
})
FEEDBACK_CHANGED = frozenset({
    *("src/" + name for name in FEEDBACK_MODULES),
    "scripts/deploy/upgrade_compatibility.py", "scripts/deploy/upgrade_release.py",
    "web/src/features/student/StudentScores.tsx", "web/tests/student-workbench.test.ts",
})
FEEDBACK_INDEX = "ed53ab1b1119aa7d14e84b117e38c19d8dd304002deebc235e5b7ab89a270dad"
PRACTICE_INDEX = "5230cd7d447bb13e87204add34ad93e98d508b9025a50e49f589e88ff393f1af"
COACHING_INDEX = "3a52600a6c1e34356812d14edac2b29f642b2884cf27a55f9a55cb863995a480"
COACHING_MODULES = frozenset({
    "autograde/assignment_import_help.py", "autograde/instructor_case_insights.py",
    "autograde/instructor_import_browser.py", "autograde/instructor_navigation.py",
    "autograde/instructor_results.py", "autograde/instructor_results_query.py",
    "autograde/instructor_web.py", "autograde/instructor_web_api.py",
})
COACHING_CHANGED = frozenset({
    *("src/" + name for name in COACHING_MODULES),
    "web/src/features/results/CaseInsights.tsx", "web/src/features/results/caseInsights.module.css",
    "web/src/features/results/downloads.ts", "web/src/features/results/query.ts",
    "web/src/features/student/PracticeEditor.tsx", "web/src/lib/api/client.ts",
    "web/src/lib/contracts/instructor.ts", "web/tests/client.test.ts", "web/tests/contracts.test.ts",
    "web/tests/instructor-dashboard.test.ts", "web/tests/practice-editor.test.ts", "web/tests/results-view.test.ts",
})
COACHING_ENTRY = """import school_comparison as app
app.BOUNDARY += (" R10.49.31의 미검토 항목을 R10.49.32에 연결했습니다. "
                 "서버 모듈 8개와 웹 파일 12개가 변경되었습니다. "
                 "선택한 환경의 자체 서버 1건과 외부 구성요소 31건은 검토가 필요합니다. "
                 "report.json의 report_sha256은 review-targets.json의 지문입니다.")
raise SystemExit(app.main())
"""
PRACTICE_CHANGED = frozenset({
    "web/src/features/student/PracticeEditor.tsx", "web/src/features/student/practiceEditor.module.css",
    "web/src/features/student/PythonSubmission.tsx", "web/tests/practice-comparison.test.ts",
    "web/tests/student-continuity.test.ts", "web/tests/student-python-picker.test.ts",
})
PRACTICE_ADDED = frozenset({"web/src/features/student/publicOutput.ts", "web/tests/publicOutput.test.ts"})
PRACTICE_ENTRY = """import school_comparison as app
app.BOUNDARY += (" R10.49.30에서 미검토된 항목을 R10.49.31에 연결했습니다. "
                 "포털 구현과 시험 파일 6개를 수정하고 2개를 추가했습니다. 서버 Python 패키지는 동일합니다. "
                 "선택한 환경의 자체 서버 1건과 외부 구성요소 31건은 검토가 필요합니다. "
                 "report.json의 report_sha256은 review-targets.json의 지문입니다.")
raise SystemExit(app.main())
"""
FEEDBACK_ENTRY = """import school_comparison as app
app.BOUNDARY += (" R10.49.29에서 미검토된 항목을 R10.49.30에 연결했습니다. "
                 "변경된 설치 소스 12개 중 8개는 서버 패키지에도 포함됩니다. "
                 "선택한 환경의 자체 서버 1건과 외부 구성요소 31건은 검토가 필요합니다. "
                 "report.json의 report_sha256은 review-targets.json의 지문입니다.")
raise SystemExit(app.main())
"""


class Comparison(NamedTuple):
    release: str
    servers: dict
    previous_release: str
    previous: dict
    previous_index: str
    modules: frozenset
    changed: frozenset
    added: frozenset
    entry: str


def _spec(target):
    if target == 32:
        return Comparison("R10.49.32", COACHING, "R10.49.31", PRACTICE, COACHING_INDEX,
                          COACHING_MODULES, COACHING_CHANGED, frozenset(), COACHING_ENTRY)
    if target == 31:
        return Comparison("R10.49.31", PRACTICE, "R10.49.30", FEEDBACK, PRACTICE_INDEX,
                          frozenset(), PRACTICE_CHANGED, PRACTICE_ADDED, PRACTICE_ENTRY)
    if target == 30:
        return Comparison("R10.49.30", FEEDBACK, RELEASE, SERVERS, FEEDBACK_INDEX,
                          FEEDBACK_MODULES, FEEDBACK_CHANGED, frozenset(), FEEDBACK_ENTRY)
    require(target == 29, "지원하는 설치판을 선택하세요.")
    return Comparison(RELEASE, SERVERS, PREVIOUS_RELEASE, PREVIOUS, PREVIOUS_INDEX, MODULES, CHANGED, ADDED, ENTRY)


def check_edition(edition, before, after, previous_wheel, *, target=29):
    spec = _spec(target)
    require(base.core.opening._locks(before, edition) == base.core.opening._locks(after, edition),
            "의존성이 달라졌습니다. 검토 대상을 다시 구성하세요.")
    old, prior, old_vendor = base.core.source_files(before)
    new, wheel, vendor = base.core.source_files(after)
    require(digest(prior) == previous_wheel and vendor == old_vendor and new[base.LAB] == old[base.LAB],
            "이전 서버 패키지, 실습 파일 또는 웹 구성요소를 확인하세요.")
    expected = spec.changed | {MANIFEST}
    if target == 31:
        require(wheel == prior, "포털 전용 갱신에서 서버 패키지가 변경되었습니다.")
    else:
        expected = expected | {WHEEL}
    require(new.keys() - old.keys() == spec.added and not old.keys() - new.keys()
            and {k for k in old if old[k] != new[k]} == expected,
            "수정·추가한 설치 소스 목록을 확인하세요.")
    # Validate both RECORDs and metadata. Neither an allowed source name nor
    # an updated wheel digest alone proves what ends up in site-packages.
    first, last = wheel_payload(prior, old), wheel_payload(wheel, new)
    require(first.keys() == last.keys() and {k for k in first if first[k] != last[k]} == spec.modules,
            "변경된 서버 모듈 또는 패키지 선언을 확인하세요.")
    require(all(table["src/" + name][2] == payload[name] for name in spec.modules
                for table, payload in ((old, first), (new, last))),
            "서버 원본과 설치 모듈이 일치하지 않습니다.")
    return (digest(wheel), {k: last[k] for k in sorted(spec.modules)},
            {k: new[k][2] for k in sorted(spec.changed)}, {k: new[k][2] for k in sorted(spec.added)})


def _web_targets(prior, wheel, spec, origin):
    """Keep unresolved component identities without requiring a fictitious wheel change."""
    keys = ("group", "name", "version", "targets", "origin", "issues", "evidence")
    components = [{**{key: item[key] for key in keys}, "review_required": True, "status": "pending"}
                  for item in prior["components"] if item["issues"]]
    require(len(components) == len({c["evidence"] for c in components}) == 36
            and [(c["name"], c["evidence"]) for c in components if c["group"] == "server"]
            == [("school-autograde", wheel)], "동일한 서버와 추가 검토 대상 목록을 확인하세요.")
    return dict(schema="autograde.review-targets.v1", release=spec.release, kits=spec.servers,
                target_list_source=origin, changed_server_modules={}, server_wheel_sha256=wheel,
                components=components, production_approved=False, license_review_complete=False, signed=False)


def contents(previous, previous_index, results, dependencies, *, target=29):
    spec = _spec(target)
    data = offline.local(previous_index, 128 << 10)
    require(digest(data) == spec.previous_index, "이전 검토 목록의 지문을 확인하세요.")
    prior = json.loads(data)
    require(prior["release"] == spec.previous_release and prior["kits"] == spec.previous
            and [r["evidence"] for r in prior["components"] if r["group"] == "server"]
            == [prior["server_wheel_sha256"]], "이전 검토 목록과 설치본이 다릅니다.")
    kits, changes = {}, []
    for edition, pin in spec.servers.items():
        name = edition + ".tar.gz"
        before = offline.local(previous / name, 16 << 20)
        after = offline.local(results / name, 16 << 20)
        require(digest(before) == spec.previous[edition] and digest(after) == pin,
                f"{spec.previous_release} 및 {spec.release} {edition} 설치 원본을 확인하세요.")
        changes.append(check_edition(edition, before, after, prior["server_wheel_sha256"], target=target))
        kits[edition] = after
    require(len(changes) == 2 and changes[0] == changes[1], "두 판의 서버 변경 내용이 서로 다릅니다.")
    wheel, modules, changed, added = changes[0]
    origin = dict(release=spec.previous_release, sha256=spec.previous_index)
    if target == 31:
        index = _web_targets(prior, wheel, spec, origin)
    else:
        index = base.pending_targets(prior, wheel, modules, spec.release, spec.servers, origin)
    index.update(changed_source_files=changed, added_source_files=added)
    files = base.comparison_files(index, kits, dependencies, spec.entry)
    require({edition + "/" + target: json.loads(files[edition + "/" + target + ".json"])["transfer"]
             for edition in spec.servers for target in base.TARGETS} == TRANSFERS,
            "이전 판의 검토 대상과 오프라인 의존성 묶음이 다릅니다.")
    return files


def build(previous, previous_index, results, dependencies, output, *, check=False, target=29):
    directory = output.absolute()
    require(directory.resolve(strict=True) == directory and directory.is_dir(), "실제 출력 폴더를 지정하세요.")
    tool, index = directory / TOOL, directory / base.INDEX
    if not check:
        require(not any(os.path.lexists(path) for path in (tool, index)), "검증 도구와 목록을 새 경로에 만드세요.")
    files = contents(previous, previous_index, results, dependencies, target=target)
    if check:
        require(offline.local(index, 128 << 10) == files[base.INDEX], "검토 대상 목록이 다릅니다.")
        return write_tool(files, tool, check=True)
    pin = write_tool(files, tool)
    with index.open("xb") as stream:
        stream.write(files[base.INDEX])
    return pin


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("previous", "previous-index", "results", "offline", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--target", type=int, choices=(29, 30, 31, 32), default=29)
    parser.add_argument("--check", action="store_true", help="rebuild in memory and verify both files")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(build(args.previous, args.previous_index, args.results, args.offline, args.output, check=args.check, target=args.target))
    except (OSError, ValueError, offline.Stop) as exc:
        parser.error(str(exc))
