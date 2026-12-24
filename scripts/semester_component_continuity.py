"""Offline Mac component comparison for explicitly reviewed Python classroom builds.

Authenticate the previous Mac ZIP, its separate review and the new Mac ZIP before
reading them. No software from the archives is imported, executed or extracted.
Notice paths are relative to the original review's root, never a license approval.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from typing import NamedTuple
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import instructor_release_payload as payload
import semester_release_payload as semester

BASE = semester.R1020
REVIEW_ROOT = "Autograde-Class-Mac-Review-R10.20"
REVIEW_SIZE = 4_292_367
REVIEW_SHA256 = "ba2369d71dd6450eedfd9f572f1864929a89e1a2799d7f62285f2fa7c1e8f213"
RES = semester.RESOURCES
TEACHER = RES + "Teacher.zip"
SERVER = "Autograde-Python-Class/teacher/server/"
KIT = SERVER + "KIT-SHA256.json"
WHEEL = SERVER + "school_autograde-0.1.0-py3-none-any.whl"
DIST = "school_autograde-0.1.0.dist-info/"
CHANGED_APP = {semester.INFO, semester.SEAL, semester.LAUNCHER, TEACHER,
               RES + "Library.py", RES + "Classroom.py", RES + "START.html"}
CHANGED_WHEEL = frozenset({"autograde/" + name + ".py" for name in (
    "assignment_admin", "instructor_assignment_catalog", "instructor_assignment_style",
    "instructor_draft_browser", "instructor_semester_picker", "instructor_web",
    "platform_http", "python_semester", "semester_results"
)} | {DIST + "top_level.txt", DIST + "RECORD"})
# The packaging change in R10.23 removes incidental namespace names from
# top_level.txt. Only the embedded README changes in the METADATA file.
OPENING_WHEEL = (CHANGED_WHEEL - {DIST + "top_level.txt"}) | {
    DIST + "METADATA", "autograde/classroom_commands.py", "autograde/classroom_state.py",
    "autograde/course_admin.py", "autograde/instructor_download_web.py", "autograde/instructor_results_query.py",
    "autograde/platform_service.py", "autograde/platform_state.py",
}
PENDING = ("재배포 권리와 고지 적용 범위 검토", "자체 제품 변경 내역 확인", "공급자 서명과 Mac 공증",
           "서명본 재시험과 학교 현장 인수")
FLAGS = dict(production_approved=False, license_review_complete=False, publisher_signed=False, notarized=False)


class Target(NamedTuple):
    size: int
    digest: str
    code_directory: str
    teacher: str
    wheel: str
    wheel_changes: frozenset[str]


# The complete archive pins cover every byte, including all first-party changes.
# Member constraints below independently exclude changes to third-party software.
TARGETS = {
    "R10.22": Target(
        688_445_187,
        "83a5c18567efb5d3257812f545e481d413967884d7a92ae77d231c3d543d7752",
        "165f4f7663317002fbbdf2e6f2d48d0317b8a32f0a4146f3f0ce2848424db923",
        "23d66ecc59e51f8dc4e06b054ddd9ddb28bb381a8117f8b1a49c01f57f9e1f03",
        "ccd48460d6b0181a5d613e8ff583c68f799e24f86038bf60ea719e68ad776695",
        CHANGED_WHEEL),
    "R10.23": Target(
        688_446_636,
        "0fb08d978218e0131dad85e1980b340b5fcfe02b069374d506f902d15ec86cef",
        "74125e0d3423f56e518b7be31e28a182aa05e9ef66f86719ff5deff2d3d781cf",
        "5c2bd80cff51e23578d93063ae015392d9889c2e6031a913b1984afebb883425",
        "691f99d33c00f8ccb6c98fb07f7bba6ee3a001f882e9fd56398725da566c2cc1",
        OPENING_WHEEL),
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _review(path):
    with (payload._verified_source(path, REVIEW_SIZE, REVIEW_SHA256, "기관 검토 ZIP") as stream,
          ZipFile(stream) as review):
        prefix = REVIEW_ROOT + "/"
        entries = review.namelist()
        _require(len(entries) == len(set(entries)) and all(n.startswith(prefix) for n in entries),
                 "기관 검토 ZIP의 파일 구성이 다릅니다.")
        lines = review.read(prefix + "SHA256SUMS").decode().splitlines()
        checks = {name: pin for line in lines for pin, name in [line.split("  ", 1)]}
        _require(len(checks) == len(lines) == len(entries) - 1, "검토 ZIP의 검사 목록이 다릅니다.")
        for name, pin in checks.items():
            _require(sha256(review.read(prefix + name)).hexdigest() == pin, "검토 파일이 변경되었습니다.")
        report = json.loads(review.read(prefix + "report.json"))
        sbom = json.loads(review.read(prefix + "SBOM.cdx.json"))
    _require(report["release"] == BASE.release and report["payload"]["sha256"] == BASE.SHA256
             and all(report[k] is False for k in FLAGS)
             and len(sbom["components"]) == report["component_count"] == 1442,
             "기준 Mac 앱과 검토 기록이 일치하지 않습니다.")
    return report, checks


def _target(path):
    # Reject unrelated archives before ZIP parsing. Never accept a pin supplied
    # by the archive or the caller. _verified_source authenticates it once more
    # on the exact open descriptor used for parsing.
    size = path.lstat().st_size
    options = {k: v for k, v in TARGETS.items() if size == v.size}
    _require(options and stat.S_ISREG(path.lstat().st_mode) and path.resolve(strict=True) == path.absolute(),
             "검토한 Mac 앱 ZIP 원본을 지정하세요.")
    if len(options) == 1:
        return next(iter(options.items()))
    with path.open("rb") as source:
        pin = payload._digest(source, size)
    for release, target in options.items():
        if target.digest == pin:
            return release, target
    raise ValueError("검토한 Mac 앱 ZIP과 다릅니다.")


def _app(path, release, target):
    """The R10.20 and subsequent reviewed builds have the same arm64 signature layout."""
    size, pin = (target.size, target.digest) if target else (BASE.SIZE, BASE.SHA256)
    with payload._verified_source(path, size, pin) as stream, ZipFile(stream) as archive:
        files, bundle = BASE.files.copy(), BASE.bundle.copy()
        if target:
            for name in CHANGED_APP:
                data = archive.read(name)
                files[name] = len(data), sha256(data).hexdigest()
            _require(files[TEACHER][1] == target.teacher, "교수자 ZIP 검증값이 다릅니다.")
            bundle.update(CFBundleShortVersionString=release[1:] + ".0",
                          CFBundleVersion=release[1:].replace(".", ""))
        members = payload._contents(archive, semester.DIRECTORIES, files, bundle)
        semester._check_code(archive.read(semester.LAUNCHER),
                             target.code_directory if target else BASE.APP_CODE, BASE.release)
        package = archive.read(TEACHER)
    return {n: m["sha256"] for n, m in members.items()}, package


def _inventory(package):
    entries = package.infolist()
    _require(len(entries) == len(set(package.namelist())) and all(
        info.orig_filename == info.filename and stat.S_ISREG(info.external_attr >> 16)
        and not info.filename.startswith("/") and ".." not in info.filename.split("/") for info in entries
    ), "패키지 내 중복 또는 일반 파일이 아닌 항목이 있습니다.")
    return {name: sha256(package.read(name)).hexdigest() for name in sorted(package.namelist())}


def _nested(data, expected_wheel):
    with ZipFile(io.BytesIO(data)) as teacher:
        members = _inventory(teacher)
        _require(json.loads(teacher.read(KIT)) == {
            name.removeprefix(SERVER): pin for name, pin in members.items()
            if name.startswith(SERVER) and name != KIT
        }, "오프라인 서버의 구성 파일과 선언이 다릅니다.")
        _require(members[WHEEL] == expected_wheel, "서버 wheel 검증값이 다릅니다.")
        with ZipFile(io.BytesIO(teacher.read(WHEEL))) as wheel:
            files = _inventory(wheel)
            headers = wheel.read(DIST + "METADATA").split(b"\n\n", 1)[0]
            return members, files, headers


def _compare(before, after, allowed):
    _require(before.keys() == after.keys(), "구성 파일이 추가되거나 누락되었습니다.")
    changes = {n: dict(before=before[n], after=after[n]) for n in sorted(after) if before[n] != after[n]}
    _require(changes.keys() == allowed, "검토한 변경 범위와 다릅니다.")
    return dict(files=len(after), identical=len(after) - len(changes), changed=changes)


def _component_rows(report, checks, anchors):
    """Match every cited notice to the original review and a verified containing artifact."""
    rows, texts = [], set()
    for item in report["rows"]:
        key = item["group"]
        if key == "교수자 서버":
            key = item["location"]
        anchor = anchors[key]
        _require(anchor["identical"] or (key == WHEEL and item["status"] == "자체 제품"),
                 "외부 구성요소의 검증 근거가 달라졌습니다.")
        texts.update(path for _, path in item["links"])
        rows.append(dict(item, evidence=key))
    texts.update(path for _, path in report["unassigned"])
    _require(len(texts) == report["notice_count"] == 682 and
             all(p.startswith("notices/") and p.endswith(".txt") and p in checks for p in texts),
             "고지 원문 연결을 확인하세요.")
    priority = sum(bool(row["attention"]) for row in rows)
    internal = sum(row["status"] == "자체 제품" for row in rows)
    _require(priority == report["priority_count"] == 26 and internal == 5
             and Counter(row["group"] for row in rows) == report["groups"] and len(rows) == 1423,
             "검토 대상 구성요소 수가 일치하지 않습니다.")
    coverage = dict(inventory_rows=len(rows), unchanged_external_rows=len(rows) - internal,
                    first_party_rows=internal, notice_texts=len(texts), priority_rows=priority,
                    baseline_sbom_components=report["component_count"])
    return rows, {path: checks[path] for path in sorted(texts)}, coverage


def audit(baseline_mac: Path, baseline_review: Path, mac: Path) -> dict:
    release, target = _target(mac)
    report, checks = _review(baseline_review)
    old_app, old_data = _app(baseline_mac, BASE.release, None)
    _require(old_app == {k: v["sha256"] for k, v in report["payload"]["members"].items()},
             "기준 앱의 파일과 기관 검토 기록이 다릅니다.")
    old_teacher = {row["name"]: row["sha256"] for row in report["teacher_files"]}
    verified, old_wheel, old_headers = _nested(old_data, old_teacher[WHEEL])
    _require(verified == old_teacher, "기준 교수자 ZIP과 검토 기록이 다릅니다.")
    del old_data
    app, data = _app(mac, release, target)
    teacher, wheel, headers = _nested(data, target.wheel)
    _require(headers == old_headers, "서버 패키지 의존성 또는 메타데이터 선언이 다릅니다.")
    changed = dict(app=_compare(old_app, app, CHANGED_APP),
                   teacher=_compare(old_teacher, teacher, {KIT, WHEEL}),
                   server_wheel=_compare(old_wheel, wheel, target.wheel_changes))
    # Each external package must inherit from an unchanged, verified container.
    # The one changed first-party server wheel is explicitly marked as such.
    evidence = {"Mac 학생 IDE": RES + "IDE.zip", "학생 실습실": RES + "Lab.html",
                "격리 채점기": SERVER + "offline/python-arm64.tar", "pip 내장": SERVER + "offline/python-arm64.tar",
                "서버 내장 명세": SERVER + "offline/cryptography-50.0.2-cp311-abi3-macosx_11_0_arm64.whl"}
    evidence.update({name: name for name in teacher if name.endswith(".whl")})
    before, after = old_app | old_teacher, app | teacher
    anchors = {key: dict(path=name, baseline_sha256=before[name], sha256=after[name],
                         identical=before[name] == after[name]) for key, name in evidence.items()}
    rows, notices, coverage = _component_rows(report, checks, anchors)
    return dict(schema="autograde.mac.component-continuity.v1", release=release, **FLAGS,
                scope="Mac 교수자 앱 안의 구성요소와 이전 기관 검토 ZIP의 고지 원문을 대조했습니다. "
                      "이전 SBOM과 고지 후보는 참고 자료이며 새 배포 승인은 별도로 필요합니다.",
                application=dict(name=semester.ARCHIVE, sha256=target.digest, bytes=target.size,
                                 code_directory_sha256=target.code_directory, ide_version=BASE.ide_version),
                baseline=dict(release=BASE.release, sha256=BASE.SHA256, review=REVIEW_ROOT + ".zip",
                              review_sha256=REVIEW_SHA256, notice_root=REVIEW_ROOT + "/",
                              sbom_sha256=checks["SBOM.cdx.json"], report_sha256=checks["report.json"]),
                comparison=changed, coverage=coverage, anchors=anchors, components=rows, notices=notices,
                unassigned=report["unassigned"], remaining_approvals=list(PENDING))


def _publish(path, report, check=False):
    content = (json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    path = path.absolute()
    if check:
        with payload._verified_source(path, len(content), sha256(content).hexdigest(), "기존 대조 결과"):
            pass
    else:
        _require(path.parent.resolve(strict=True) == path.parent and not os.path.lexists(path),
                 "기존 파일과 링크를 피하고 새 출력 파일을 지정하세요.")
        with TemporaryDirectory(dir=path.parent) as private:
            staged = Path(private) / "report"
            staged.write_bytes(content)
            staged.chmod(0o600)
            os.link(staged, path)
    return sha256(content).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("baseline-mac", "baseline-review", "mac", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="기존 JSON을 새로 대조해 확인합니다.")
    args = parser.parse_args()
    try:
        report = audit(args.baseline_mac, args.baseline_review, args.mac)
        digest = _publish(args.output, report, args.check)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(release=report["release"], sha256=digest, coverage=report["coverage"],
                          production_approved=False), ensure_ascii=False))


if __name__ == "__main__":
    main()
