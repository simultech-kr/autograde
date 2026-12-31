"""Cross-check the classroom copies against the pinned institution list, offline."""
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from . import build_faculty_start as hub, faculty_pack_notices as pack
from .build_cohort_receiving import _read
from .inspect_portal_runtime import digest, require

TARGETS = "compare/review-targets.json"
NOTICES = "Browser-Notices.zip"
CHECKS = {
    "blake2": "빌드에서 선택한 참조 구현과 수정 이력",
    "hacl": "CPython 빌드에 포함한 HACL* 소스와 빌드 설정",
    "karamel": "포함된 헤더 목록과 CPython의 가공 범위",
    "compiler-rt": "실제 링크한 내장 함수와 LLVM 소스 리비전",
    "stackframe": "Pyodide에 이식한 TypeScript 코드와 원본의 차이",
    "musl": "실제 링크한 소스와 Emscripten의 수정 이력",
}


def _inventory(faculty, student):
    for name, raw in ((hub.FACULTY, faculty), (pack.STUDENT, student)):
        require(type(raw) is bytes and digest(raw) == hub.LESSON[name], f"배포 파일의 지문을 확인하세요. {name}")
    expected = {p.removeprefix("faculty/"): pin for p, pin in hub.LESSON.items() if p.startswith("faculty/")}
    with ZipFile(BytesIO(faculty)) as archive:
        require(sorted(archive.namelist()) == sorted(expected), "교수자 ZIP의 파일 목록을 확인하세요.")
        pages = {name: archive.read(name) for name in expected}
    require(all(digest(pages[n]) == pin for n, pin in expected.items()) and pages[pack.STUDENT] == student,
            "교수자 ZIP 내부 파일과 별도 학생용 사본을 확인하세요.")
    require(pack.review(pages) == pages[NOTICES], "실습 화면에서 재구성한 고지와 동봉본이 다릅니다.")
    with ZipFile(BytesIO(pages[NOTICES])) as archive:
        return json.loads(archive.read("inventory.json"))


def review(folder: Path, faculty: bytes, student: bytes) -> bytes:
    inventory = _inventory(faculty, student)
    raw = _read(folder / hub.STUDIO / TARGETS, 64 << 10)
    require(digest(raw) == hub.SERVER_FILES[TARGETS], "기관 검토 목록의 지문을 확인하세요.")
    report = json.loads(raw)
    require(report["release"] == inventory["release"] == pack.RELEASE, "같은 배포판의 검토 목록이 필요합니다.")
    # HACL* has different display names in the two lists. Bind both content and source.
    notices = {(n["sha256"], n["source"]): n["key"] for n in inventory["notices"]}
    rows = [r for r in report["components"] if r["group"] == "browser"]
    matches = {notices.get((r["evidence"], r["origin"])): r for r in rows}
    require(len(notices) == 14 and len(rows) == len(CHECKS) and matches.keys() == CHECKS.keys()
            and all(r["review_required"] is True and r["status"] == "pending" and r["version"] == "" for r in rows),
            "기관 목록의 미확인 항목 6건과 고지 원문 지문·출처를 확인하세요.")
    lines = [
        f"# Python 실습 자료 구성 검토 · {pack.RELEASE}", "",
        "**기관 내부 평가용 · 확인 필요 6건**", "",
        "교수자 모의 제출 화면과 과제 편집기, 학생 연습 화면에서 실행 자료 5개와 고지 14건이 일치했습니다. "
        "교수자 ZIP 안의 학생용 ZIP도 별도 배포 사본과 같습니다.", "",
        f"기관 검토 목록 {len(report['components'])}건 중 브라우저 항목 6건에서 고지 원문의 SHA-256과 출처가 모두 일치했습니다. "
        "여섯 항목의 실제 포함 버전은 미확인입니다. 비교용 원본이나 상위 프로젝트의 버전과 구분하세요.", "",
        "| 기관 검토 항목 | 고지 원문 | 제작 담당자에게 요청할 근거 |", "|---|---|---|",
    ]
    for key, action in CHECKS.items():
        lines.append(f"| {matches[key]['name']} | `notices/{key}.txt` | {action} |")
    lines += [
        "", "## 대조 절차", "",
        "1. 교수자 ZIP의 `Browser-Notices.zip`에서 `inventory.json`과 표의 고지 원문을 확인합니다.",
        "2. 고지별 `sha256`과 `source`를 기관 비교 도구의 `review-targets.json`에서 `evidence`, `origin`과 대조합니다.",
        "3. 항목별 빌드 기록과 변경 내역을 받아 실제 포함 버전과 검토 결과를 별도로 기록합니다.", "",
        "이 대조는 로컬 파일에 한정합니다. 서버와 IDE 전체, 새로 만든 과제, 발행자 신원 및 외부 재배포 조건은 별도 검토 대상입니다.",
        "", "## 대조한 파일의 SHA-256", "",
        f"- `{hub.FACULTY}`　`{digest(faculty)}`",
        f"- `{Path(pack.STUDENT).name}`　`{digest(student)}`",
        f"- `{NOTICES}`　`{hub.LESSON['faculty/' + NOTICES]}`",
        f"- `review-targets.json`　`{digest(raw)}`", "",
    ]
    return "\n".join(lines).encode("utf-8")
