"""Build the standalone R10.49.28 installation verifier from pinned release inputs.

Only outstanding review questions carry forward. Recompute all installed file
references, including the wheel's new README metadata, from the actual kits.
"""
from __future__ import annotations

import argparse
from base64 import urlsafe_b64encode
import csv
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_cohort_comparison as base
from scripts.build_school_comparison import MANIFEST, digest, offline, require, write_tool
from scripts.classroom_maintenance import CURRENT as PREVIOUS, RECEIPT as SERVERS

PREVIOUS_RELEASE = "R10.49.27"
PREVIOUS_INDEX = "fb92d79d5a39e4b9472f965c9b0b468faf3864b580731f9b734771ff3a01e775"
RELEASE = "R10.49.28"
TOOL = "Autograde-Compare.pyz"
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
INFO = "school_autograde-0.1.0.dist-info/"
CHANGED = frozenset({
    "README.md", "scripts/deploy/upgrade_compatibility.py", "scripts/deploy/upgrade_release.py",
    "web/src/features/student/PythonSubmission.tsx", "web/src/features/student/StudentPortal.tsx",
    "web/src/features/student/webSubmission.ts", "web/tests/student-continuity.test.ts",
})
ENTRY = """import school_comparison as app
app.BOUNDARY += (" R10.49.27의 미검토 목록을 새 설치본과 대조했습니다. "
                 "학생 포털의 제출 복구 기능과 갱신 도구가 바뀌었습니다. "
                 "설치된 서버 Python 코드는 동일하고 패키지의 설명이 바뀌었습니다. "
                 "자체 서버 1건과 외부 구성요소 31건은 검토가 필요합니다. "
                 "report.json의 report_sha256은 도구에 포함된 review-targets.json의 지문입니다.")
raise SystemExit(app.main())
"""


def wheel_payload(raw, source):
    """Return content pins excluding the README body and RECORD, verifying both."""
    require(source[WHEEL][1:] == [len(raw), digest(raw)], "설치할 서버 패키지 원본이 다릅니다.")
    with ZipFile(BytesIO(raw)) as wheel:
        record = INFO + "RECORD"
        metadata = INFO + "METADATA"
        names = set(wheel.namelist())
        require(len(names) == len(wheel.namelist()) and {metadata, record} <= names,
                "서버 패키지 파일 목록을 확인하세요.")
        rows = list(csv.reader(StringIO(wheel.read(record).decode("utf-8")), strict=True))
        expected = [[record, "", ""]]
        pins = {}
        for name in names - {record}:
            data = wheel.read(name)
            encoded = urlsafe_b64encode(bytes.fromhex(digest(data))).rstrip(b"=").decode("ascii")
            expected.append([name, "sha256=" + encoded, str(len(data))])
            if name == metadata:
                data, sep, description = data.partition(b"\n\n")
                require(sep and source["README.md"][1:] == [len(description), digest(description)],
                        "서버 패키지의 설명과 README.md가 다릅니다.")
            pins[name] = digest(data)
        require(sorted(rows) == sorted(expected), "서버 패키지의 RECORD가 파일과 다릅니다.")
    return pins


def check_edition(edition, before, after, previous_wheel):
    require(base.core.opening._locks(before, edition) == base.core.opening._locks(after, edition),
            "의존성이 달라졌습니다. 검토 대상을 다시 구성하세요.")
    old, prior, old_vendor = base.core.source_files(before)
    new, wheel, vendor = base.core.source_files(after)
    require(digest(prior) == previous_wheel and vendor == old_vendor and new[base.LAB] == old[base.LAB],
            "이전 서버 패키지, 실습 파일 또는 웹 구성요소를 확인하세요.")
    require(old.keys() == new.keys() and {k for k in old if old[k] != new[k]} == CHANGED | {WHEEL, MANIFEST},
            "변경된 설치 파일 목록을 확인하세요.")
    require(wheel_payload(prior, old) == wheel_payload(wheel, new),
            "서버 코드 또는 패키지 선언이 달라졌습니다.")
    return digest(wheel), {k: new[k][2] for k in sorted(CHANGED)}


def contents(previous, previous_index, results, dependencies):
    prior_data = offline.local(previous_index, 128 << 10)
    require(digest(prior_data) == PREVIOUS_INDEX, "이전 검토 목록의 지문을 확인하세요.")
    prior = json.loads(prior_data)
    require(prior["release"] == PREVIOUS_RELEASE and prior["kits"] == PREVIOUS,
            "이전 검토 목록과 설치본이 다릅니다.")
    kits, changes = {}, []
    for edition, pin in SERVERS.items():
        name = edition + ".tar.gz"
        before = offline.local(previous / name, 16 << 20)
        after = offline.local(results / name, 16 << 20)
        require(digest(before) == PREVIOUS[edition] and digest(after) == pin,
                f"{PREVIOUS_RELEASE} 및 {RELEASE} {edition} 설치 원본을 확인하세요.")
        changes.append(check_edition(edition, before, after, prior["server_wheel_sha256"]))
        kits[edition] = after
    require(len(changes) == 2 and changes[0] == changes[1], "두 판의 서버 변경 내용이 서로 다릅니다.")
    wheel, paths = changes[0]
    index = base.pending_targets(prior, wheel, {}, RELEASE, SERVERS,
                                 dict(release=PREVIOUS_RELEASE, sha256=PREVIOUS_INDEX))
    index["changed_source_files"] = paths
    return base.comparison_files(index, kits, dependencies, ENTRY)


def build(previous, previous_index, results, dependencies, output, *, check=False):
    directory = output.absolute()
    require(directory.resolve(strict=True) == directory and directory.is_dir(), "실제 출력 폴더를 지정하세요.")
    tool, index = directory / TOOL, directory / base.INDEX
    if not check:
        require(not any(os.path.lexists(path) for path in (tool, index)), "검증 도구와 목록을 새 경로에 만드세요.")
    files = contents(previous, previous_index, results, dependencies)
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
    parser.add_argument("--check", action="store_true", help="rebuild in memory and verify both files")
    args = parser.parse_args()
    os.umask(0o077)
    print(build(args.previous, args.previous_index, args.results, args.offline, args.output, check=args.check))
