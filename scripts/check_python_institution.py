"""Acceptance runner for disposable institutional test hosts. Build as a .pyz."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from xml.etree import ElementTree
import zipfile

ROOT = "Autograde-Institution-Python"
IMAGE = re.compile(r"[a-z0-9][a-z0-9.:-]*(?:/[a-z0-9][a-z0-9._-]*)+@sha256:[a-f0-9]{64}")
TEST = "test_python_institution_from_clean_archive"
SCHEDULE_TEST = "test_semester_schedule_round_trip"
CAFE_BANK = "src/autograde/workshops/python_cafe.json"
TERM_IMPORT = "src/autograde/python_term_import.py"
TERM_SCHEDULE = b"def _schedule("
R1041_KIT = "b366d72ac9eeeec0a0398a2a471b9802202832b58af788bf35089c7497932844"
R1046_KIT = "198ab0589c2bfd43667c58a26913cb1152a579711158d77852f122acaa61a67f"
R1047_KIT = "40173da9e1d9fa5b4f6327c9431aeb7dff69e3a7f1911bb1321bad63f4b44b9d"
R1048_KIT = "2aaa94aa7a026416c1c536a8cfa6365533830664dbe52ed04eb11571ec7ee895"
# The two installations have distinct lock sets even though they share a wheel.
CASE_UPDATES = {
    "c5f02bc35ee7c8d79312b127b12347625e136fd631354ea8d1feb293c82afc81":
        "06cc15207b31e64d0c360f8ee3063c8bd0258c4a9ecc65c5d959a8e9e62fda38",
    "066e2ee360423edc060240698ab7d200131c297e6673dd585b788fb30737cce2":
        "2ba39df7ce17e706d025f47dd01efbaea6b601c4586a164f7b0bc89f7237785f",
}
CASE_REVIEW = {
    "case_review_transition": "Reviewed transition verified · python-case-review-r10.49.2-r10.49.3",
    "case_review_upgrade": "Python case review verified · upgrade",
    "case_review_rollback": "Python case review verified · rollback",
}
R1047_GRADER = "ba9144c0795897ffba8c9d339b1cc295a6bec64ef9a420bdf0d3ef079cb4b90f"
R1047_PORTAL = "fdb0d65a5472d6e0d85d10a05b6f0f4bf62845074c9c2d1a9a5fb55ebe7fccc0"
GRADE_CONTINUITY = {
    "grade_continuity_transition": "Reviewed transition verified · grade-continuity-r10.46-r10.47",
    "grade_continuity_upgrade": "Grade continuity verified · upgrade",
    "grade_continuity_rollback": "Grade continuity verified · rollback",
}
GRADING_BUDGET = {
    "grading_budget_transition": "Reviewed transition verified · grading-budget-r10.47-r10.48",
    "grade_continuity_upgrade": "Grade continuity verified · upgrade",
    "grading_budget_draft": "Retained grading draft verified · original private files and preview",
    "grading_budget_plan": "Newer grading recipe blocked rollback planning",
    "grading_budget_guard": "Newer grading recipe blocked rollback before switching",
    "grade_continuity_rollback": "Grade continuity verified · rollback",
    "grading_budget_restored": "Legacy grading recipe verified across upgrade and rollback",
}
DIRECT_CLAIM = b"location ~ ^/courses/[a-z0-9_-]+/claims$ {"
PRACTICE_MODULE = "src/autograde/instructor_check_feedback.py"
COMPARISON_MODULE = "src/autograde/instructor_case_insights.py"
COMPARISON_MARKER = b"def _comparison("
PROGRESS_MODULE = "src/autograde/instructor_results_query.py"
PROGRESS_MARKER = b"progress_only"
WORKSHOP_CATALOG = "src/autograde/workshops/python_lessons.json"
RECEIPT_FEEDBACK = "src/autograde/instructor_feedback.py"
STUDENT_ATTEMPTS = "src/autograde/student_attempt_view.py"
WEB_SUBMISSION = "src/autograde/python_web_submission.py"
BROWSER_PRACTICE = "web/src/app/python-lab/frame/route.ts"
RESULTS_SETTINGS = "src/autograde/instructor_results_settings.py"
PORTAL_PRACTICE = "src/autograde/python_lab_sharing.py"
TEACHING_MODULE = "src/autograde/instructor_teaching.py"
PRECHECK_MARKER = b"def render_python_precheck("
TABLE_MODULE = "src/autograde/instructor_case_batch.py"
GRADING_DRIVER = "src/autograde/fixed_stdio_container_driver.py"
CLASS_STAGES = {
    "enroll": "합성 학생 등록에 실패했습니다. 시험 수업의 수강 명단과 분반 등록을 확인하세요.",
    "login": "동시 로그인·수령 단계에서 중단됐습니다. 포털 인증, 요청 제한과 IDE 다운로드를 확인하세요.",
    "first": "첫 제출 처리에 실패했습니다. 접수 응답과 채점 대기열, 학생별 첫 점수 표시를 확인하세요.",
    "final": "재제출 처리에 실패했습니다. 채점 작업자와 최신 점수·이전 최고점 표시를 확인하세요.",
    "export": "학기 정산에 실패했습니다. 최신·최고 점수와 CSV·ZIP 제출본이 일치하는지 확인하세요.",
    "logout": "학생 로그아웃 검증에 실패했습니다. 로그아웃 후 학생 세션이 만료되는지 확인하세요.",
}
CLASS_METRICS = "CLASS_METRICS "
WEB_CLASS_STAGES = {
    **CLASS_STAGES,
    **{wave + "_visibility_timeout":
       f"{label} 접수 후 360초 안에 점수를 확인하지 못했습니다. 운영 상태에서 채점 대기와 동시 채점 상한을 확인하고 "
       "채점이 끝난 건은 공개 설정을 확인하세요. 시험 장비에서 같은 인원으로 다시 검증하세요."
       for wave, label in (("first", "첫 제출"), ("final", "재제출"))},
    **{wave + "_interrupted":
       f"{label} 접수 후 채점이 중단됐습니다. 해당 과제의 처리 실패 내역에서 채점 엔진과 과제 설정을 확인하세요."
       for wave, label in (("first", "첫 제출"), ("final", "재제출"))},
    "guidance": "제출별 피드백 검증에 실패했습니다. 교수자 작성 권한과 공개 범위, 학생별 확인 기록, 재제출 이력을 점검하세요.",
    "login": "학생 웹 로그인에 실패했습니다. 수강 명단과 세션, 포털 요청 제한을 확인하세요.",
    "practice": "실습 파일을 받지 못했습니다. 연습 ZIP 공개와 웹 제출 허용 여부, 파일 전송을 확인하세요.",
    "restore": "최신 제출본 복원 또는 접근 제한을 확인하지 못했습니다. 제출본 보관, 과제 권한과 이전 답안·다른 학생 답안 차단을 점검하세요.",
}
TIMINGS = ("setup_seconds", "first_receipt_seconds", "first_result_seconds",
           "final_receipt_seconds", "final_result_seconds")
RETRIES = ("web_429", "api_429", "api_busy", "result", "catalog")
WEB_TIMINGS = (*TIMINGS, "practice_seconds", "first_visible_seconds", "final_visible_seconds")
WEB_RETRIES = ("web_429", "web_busy")
WEB_RETRY_STAGES = {"login": "로그인·수업 열기", "practice": "실습 ZIP", "first": "첫 제출·점수 확인",
                    "final": "재제출·점수 확인", "export": "결과 대조", "logout": "로그아웃·세션 확인"}
HELP = {
    "input": "설치본과 별도로 받은 SHA-256, 파일 경로와 시험 도구 버전을 확인하세요.",
    "host": "일반 사용자 계정, Python 3.12, Git, Node.js, npm, Nginx, OpenSSL, Docker 설치를 확인하세요.",
    "ports": "내부 포트 18080~18082를 사용 중입니다. 운영 서버를 중지하지 말고 별도 시험 장비를 사용하세요.",
    "image": "로컬 Docker 엔진과 승인된 Linux 채점 이미지의 이름, 다이제스트, CPU 종류를 확인하세요.",
    "dependencies": "Python 가상환경과 패키지 저장소 연결, 잠금 파일의 해시를 확인하세요.",
    "install": "서버 설치와 Next.js 빌드에 필요한 의존성, 임시 저장 공간, 내부 포트를 확인하세요.",
    "install_timeout": "최초 설치가 900초 안에 끝나지 않았습니다. 시험 장비의 CPU·디스크 여유 공간과 패키지 캐시, Next.js 빌드 진행 상태를 확인하세요.",
    "repeat_install_timeout": "최초 설치 후 같은 설정으로 다시 실행한 설치 확인이 120초 안에 끝나지 않았습니다. 이전 설치 프로세스의 종료 여부와 설치 경로 잠금을 확인하세요.",
    "portal": "포털과 IDE API의 Nginx 전달 경로, HTTPS 인증서와 CSS·JS 응답을 확인하세요.",
    "grading": "격리 채점기, MFA 시계, 학생용 파일, 제출과 성적 정산을 확인하세요.",
    "syntax": "별도 모의 분반에서 문법 오류 답안의 점수와 강의 예시 권한을 확인하세요. 수정 후에는 예시가 닫혀야 하며 복귀 후에는 원본과 점수가 유지돼야 합니다.",
    "table": "과제 초안에서 두 테스트와 배점, 학생 미리보기, 채점 자료 ZIP을 확인하세요. 복귀 후에도 공개 범위와 저장된 채점 파일이 같아야 합니다.",
    "backup": "서버 중지와 백업·복원 검사를 확인하세요.",
    "switch": "이전 설치본과의 호환성, 설치 파일, 백업 및 프로그램 복귀를 확인하세요.",
    "cafe": "캠퍼스 카페 초안과 검증 결과를 확인하세요. 과제 원본 4개, 제출 비교 화면과 학생 계정의 접근 제한을 함께 점검하세요.",
    "term_import": "교수자 학기 ZIP 전용 경로의 Nginx 용량 설정과 선택한 초안 두 개를 확인하세요. 복귀 후에도 각 초안의 원본 파일 네 개가 모두 같아야 합니다.",
    "term_schedule": "학기 ZIP에서 선택한 첫째·셋째 과제의 수령 시작과 마감이 한국 시간으로 저장되는지 확인하세요. 같은 요청의 일정 변경은 거부되고 이전 버전에서도 저장한 초안별 일정이 유지돼야 합니다.",
    "handover": "서로 다른 시험 장비, 동일한 설치 경로, 전달 폴더 권한과 백업 일치 여부를 확인하세요.",
    "evidence": "모든 필수 시험이 실행됐는지 확인하세요. 건너뛴 시험은 통과로 기록하지 않습니다.",
    "capacity_evidence": "동시 수업 시험 기록이 누락됐거나 일치하지 않습니다. 지정 인원과 채점 작업자 수, 단계별 기록을 확인하세요.",
    "roster_rate_limit": "수강 명단 CSV 미리보기 요청이 제한됐습니다(HTTP 429). 등록 확정 전입니다. 잠시 기다린 뒤 별도 시험 서버에서 다시 점검하세요.",
    "semester_exports": "학기 정산 원본 대조에 실패했습니다. 같은 수업과 점수 기준의 CSV, ZIP, 대조 도구 다운로드와 Nginx 설정을 확인하세요.",
    **{"capacity_" + stage: message for stage, message in CLASS_STAGES.items()},
    **{"web_capacity_" + stage: message for stage, message in WEB_CLASS_STAGES.items()},
}
COMMON = {
    "runtime": "Installed runtime matches archive wheel ·",
    "repeat_install": "Installed locked wheel, compiled Next and confirmed repeat install",
    "css_failure": "HTTPS-only CSS loss correctly reported for both portals",
    "api_failure": "Detected IDE traffic routed to portal despite passing /readyz",
    "readiness": "8 internal and 8 external checks including IDE API, JS and CSS verified",
    "probe": "Admin Python grading probe passed before the first course was registered",
    "mfa": "Fresh installation · MFA, new course, registration, scoped Next.js enable/disable/re-enable",
    "export": "TLS gradebook · CSV, ZIP and source verified 1 submitted, 0 missing",
    "scores": "Fresh installation · course claim, 60 -> 100, previous 60, export verified",
    "backup": "Stopped installation · backup and offline rehearsal verified",
}
PREVIEW = {
    "preview": "HTTPS · validated preview matches published student ZIP; stale preview refused",
    "delivery": "HTTPS · student IDE archive matches preview and delivery ZIP for README.md and main.py",
}
SWITCH = {
    "upgrade": "After upgrade · MFA, 3 sources, latest 60 / best 100 in portal, CSV and ZIP",
    "backup_age": "Rollback rejected stale backup from same release",
    "missing_css": "Missing CSS blocked release switch, recovered installed application",
    "rollback": "After rollback · MFA, 4 sources, latest 60 / best 100 in portal, CSV and ZIP",
}


class Failure(Exception):
    pass


def _installation_timeout(lines):
    # Only an explicit subprocess timeout establishes the cause. The outer
    # rehearsal clock includes provisioning, grading and backup as well.
    markers = [line for line in lines if line.startswith("INSTALL_TIMEOUT ")]
    if not markers:
        return None
    if len(markers) != 1 or any(line.startswith((COMMON["runtime"], COMMON["repeat_install"])) for line in lines):
        return "evidence"
    return {"INSTALL_TIMEOUT initial 900": "install_timeout",
            "INSTALL_TIMEOUT repeat 120": "repeat_install_timeout"}.get(markers[0], "evidence")


def valid_class_size(value):
    return type(value) is int and 20 <= value <= 60


def _timing_pair(timing):
    if (type(timing) is not dict or set(timing) != {"p95", "max"}
            or any(type(v) not in (int, float) for v in timing.values())
            or not 0 <= timing["p95"] <= timing["max"] <= sys.float_info.max):
        raise Failure("capacity_evidence")
    return {"p95": timing["p95"], "max": timing["max"]}


def _valid_workers(workers):
    return type(workers) is int and 1 <= workers <= 16


def validate_capacity(metrics: dict, class_size: int, *, web=False, workers=4) -> dict:
    """Accept only synthetic aggregate measurements, excluding the warm-up account."""
    if not valid_class_size(class_size) or type(metrics) is not dict or not _valid_workers(workers):
        raise Failure("capacity_evidence")
    n = class_size
    counts = dict(students=n, workers=workers, submissions=2 * n, replays=2 * ((n + 4) // 5),
                  improved=(n + 1) // 2, regressed=n // 2, verified_exports=2, portal_results=2 * n,
                  previous_verified=n, verified_logouts=n)
    if web:
        counts.update(practice_downloads=n, web_submissions=2 * n, ide_claims=0, cross_student_denials=1)
    timings, retry_names = (WEB_TIMINGS, WEB_RETRIES) if web else (TIMINGS, RETRIES)
    # The standalone reader also verifies older archives without a breakdown.
    breakdown = web and "retry_stages" in metrics
    expected = {*counts, *timings, "retries"}
    if breakdown:
        expected.add("retry_stages")
    if (set(metrics) != expected
            or any(type(metrics[k]) is not int or metrics[k] != v for k, v in counts.items())):
        raise Failure("capacity_evidence")
    retries = metrics["retries"]
    if (type(retries) is not dict or set(retries) != set(retry_names)
            or any(type(v) is not int or not 0 <= v <= n * 100 for v in retries.values())):
        raise Failure("capacity_evidence")
    clean = {**counts, "retries": {k: retries[k] for k in retry_names}}
    if breakdown:
        stages = metrics["retry_stages"]
        if type(stages) is not dict or stages.keys() != WEB_RETRY_STAGES.keys():
            raise Failure("capacity_evidence")
        for stage, row in stages.items():
            if (type(row) is not dict or row.keys() != retries.keys()
                    or any(type(v) is not int or v < 0 for v in row.values())
                    or (stage not in ("first", "final") and row["web_busy"])):
                raise Failure("capacity_evidence")
        if any(sum(row[k] for row in stages.values()) != v for k, v in retries.items()):
            raise Failure("capacity_evidence")
        clean["retry_stages"] = {stage: {k: stages[stage][k] for k in WEB_RETRIES} for stage in WEB_RETRY_STAGES}
    for field in timings:
        clean[field] = _timing_pair(metrics[field])
    return clean


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def _capacity_record(lines, class_size, *, web=False, workers=4):
    marker = ("WEB_" if web else "") + CLASS_METRICS
    try:
        payload, = (line[len(marker):] for line in lines if line.startswith(marker))
        if len(payload) > 4096:
            raise Failure("capacity_evidence")
        return validate_capacity(json.loads(payload, object_pairs_hook=_unique_object), class_size,
                                 web=web, workers=workers)
    except (ValueError, RecursionError):
        raise Failure("capacity_evidence") from None


def _restore_record(lines, students):
    """Require one complete restore wave without retaining student identities or code."""
    marker = "WEB_RESTORE_METRICS "
    try:
        payload, = (line[len(marker):] for line in lines if line.startswith(marker))
        if len(payload) > 512:
            raise ValueError
        raw = json.loads(payload, object_pairs_hook=_unique_object)
        counts = dict(verified_latest=students, stale_denied=1, other_student_denied=1)
        if (type(raw) is not dict or set(raw) != {*counts, "restore_seconds"}
                or any(type(raw[k]) is not int or raw[k] != v for k, v in counts.items())):
            raise ValueError
        seconds = _timing_pair(raw["restore_seconds"])
        if seconds["max"] > 1800 or any(round(v, 3) != v for v in seconds.values()):
            raise ValueError
        return dict(**counts, restore_seconds=seconds)
    except (Failure, ValueError, OverflowError, RecursionError):
        raise Failure("web_capacity_restore") from None


def _guidance_record(lines, students):
    """Require all seats and negative controls. No identifiers enter the report."""
    marker = "WEB_GUIDANCE_METRICS "
    try:
        payload, = (line[len(marker):] for line in lines if line.startswith(marker))
        if len(payload) > 256:
            raise ValueError
        raw = json.loads(payload, object_pairs_hook=_unique_object)
        expected = dict(messages=students, acknowledged=students, retained=students,
                        other_student_denied=1, stale_denied=1, replay_verified=1)
        if raw != expected or any(type(count) is not int for count in raw.values()):
            raise ValueError
        return expected
    except (ValueError, OverflowError, RecursionError):
        raise Failure("web_capacity_guidance") from None


def _phase_records(lines, metrics, *, web=False):
    """Only export aggregate timings for both fully observed waves of this route."""
    prefix = ("WEB_" if web else "") + "CLASS_TIMING "
    fields = ("receipt_to_running_seconds", "running_to_graded_seconds",
              "graded_to_publication_seconds", "receipt_to_publication_seconds")
    phases = {}
    for line in lines:
        if not line.startswith(("CLASS_TIMING ", "WEB_CLASS_TIMING ")):
            continue
        wave, _, payload = line.removeprefix(prefix).partition(" ")
        if wave not in ("first", "final") or wave in phases or len(payload) > 2048:
            raise Failure("capacity_evidence")
        try:
            raw = json.loads(payload, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError):
            raise Failure("capacity_evidence") from None
        if (type(raw) is not dict or set(raw) != {"submissions", *fields}
                or type(raw["submissions"]) is not int or raw["submissions"] != metrics["students"]):
            raise Failure("capacity_evidence")
        values = {name: _timing_pair(raw[name]) for name in fields}
        total = values["receipt_to_publication_seconds"]
        # A phase cannot outlast the whole job at the same percentile.
        # Never add percentiles: the slowest receipts may differ by phase.
        if (total != metrics[wave + "_result_seconds"] or not 0 < total["p95"] <= total["max"] <= 360
                or any(round(t, 3) != t for part in values.values() for t in part.values())
                or total["max"] > sum(values[k]["max"] for k in fields[:-1]) + .002001
                or any(part[k] > total[k] for part in values.values() for k in total)):
            raise Failure("capacity_evidence")
        phases[wave] = {"submissions": raw["submissions"], **values}
    if tuple(phases) != ("first", "final"):
        raise Failure("capacity_evidence")
    return phases


def _active_class_stage(lines, *, web=False):
    # After the metrics marker normal backup and recovery checks take over.
    prefix = "WEB_" if web else ""
    stages = WEB_CLASS_STAGES if web else CLASS_STAGES
    for line in reversed(lines):
        if line.startswith(prefix + CLASS_METRICS):
            break
        marker, _, stage = line.partition(" ")
        if marker == prefix + "CLASS_STAGE" and stage in stages:
            return prefix.lower() + "capacity_" + stage
    return None


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified_copy(source, digest, dest):
    if (not re.fullmatch("[0-9a-f]{64}", digest) or source.is_symlink()
            or not source.is_file() or not 0 < source.stat().st_size <= 64 << 20):
        raise Failure("input")
    shutil.copyfile(source, dest)
    if sha(dest) != digest:
        raise Failure("input")
    return dest


def unpack(kit, runner, stage):
    # Both archives have been pinned by the operator. Accept ordinary files
    # only. All further use of the kit is from this private verified copy.
    with tarfile.open(kit, "r:gz") as archive:
        names = set()
        total = 0
        for member in archive:
            path = Path(member.name)
            total += member.size
            if (not member.isfile() or len(path.parts) < 2 or path.parts[0] != ROOT
                    or ".." in path.parts or member.name != path.as_posix() or member.name in names
                    or total > 128 << 20 or len(names) >= 5000):
                raise Failure("input")
            names.add(member.name)
            archive.extract(member, stage, filter="data")
    root = stage / ROOT / "source"
    with zipfile.ZipFile(runner) as archive:
        for info in archive.infolist():
            name = info.filename
            if name == "__main__.py":
                continue
            if not re.fullmatch(r"qa-requirements\.txt|scripts/demo_python_class\.py|tests/isolated/[a-z_]+\.py", name):
                raise Failure("input")
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(archive.read(info))
    return root


def verify_junit(path, expected=TEST):
    # Only the local test process writes this private file, never the school.
    root = ElementTree.parse(path)
    cases = root.findall(".//testcase")
    suites = root.findall(".//testsuite")
    if (len(cases) != 1 or cases[0].get("name") != expected or len(suites) != 1
            or suites[0].get("tests") != "1" or any(suites[0].get(x) != "0" for x in ("errors", "failures", "skipped"))
            or any(cases[0].find(x) is not None for x in ("skipped", "failure", "error"))):
        raise Failure("evidence")


def check_handover_paths(role, site, transfer, report):
    """Reject known unusable handovers before installing any dependencies."""
    output = report.resolve()
    if (not site.is_absolute() or not transfer.is_absolute()
            or site.resolve() != site or transfer.resolve() != transfer
            or site.is_relative_to(transfer) or transfer.is_relative_to(site)
            or output.is_relative_to(transfer) or output.is_relative_to(site)):
        raise ValueError("설치 폴더와 전달 폴더는 서로 독립된 실제 절대 경로로 지정하고 결과 JSON은 두 폴더 밖에 저장하세요.")
    if os.path.lexists(site) or not site.parent.is_dir():
        raise ValueError("두 장비에서 같은 절대 경로를 지정하세요. 설치 폴더는 없어야 하고 상위 폴더는 있어야 합니다.")
    if role == "source":
        if os.path.lexists(transfer) or not transfer.parent.is_dir():
            raise ValueError("원본 장비에서는 기존 상위 폴더 아래에 새 전달 폴더 경로를 지정하세요.")
        return
    if not transfer.is_dir() or transfer.stat().st_uid != os.getuid() or transfer.stat().st_mode & 0o077:
        raise ValueError("복원 장비에는 현재 사용자만 접근할 수 있는 전달 폴더가 필요합니다.")
    for name in ("expected.json", "synthetic.json", "backup.tar.gz", "before-rotation.tar.gz", "latest"):
        item = transfer / name
        if item.is_symlink() or not (item.is_dir() if name == "latest" else item.is_file()):
            raise ValueError(f"전달 폴더에서 {name}을 확인하세요. 원본 장비에서 만든 자료를 빠짐없이 복사하세요.")
    proof = (transfer / "synthetic.json").stat()
    if proof.st_nlink != 1 or proof.st_uid != os.getuid() or proof.st_mode & 0o077:
        raise ValueError("synthetic.json은 링크 없이 현재 사용자만 읽을 수 있도록 전달하세요.")


def host_checks(image):
    if (not __debug__ or sys.version_info[:2] != (3, 12) or sys.platform not in {"linux", "darwin"}
            or os.geteuid() == 0 or not all(shutil.which(p) for p in ("node", "npm", "git", "nginx", "docker", "openssl"))):
        raise Failure("host")
    try:
        for port in (18080, 18081, 18082):
            with socket.socket() as listener:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(("127.0.0.1", port))
    except OSError:
        raise Failure("ports") from None
    if not IMAGE.fullmatch(image):
        raise Failure("image")
    try:
        current = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", image],
            stderr=subprocess.DEVNULL, timeout=25).decode().strip()
        server = subprocess.check_output(
            ["docker", "info", "--format", "{{.OSType}}/{{.Architecture}}"],
            stderr=subprocess.DEVNULL, timeout=25).decode().strip()
    except (OSError, subprocess.SubprocessError):
        raise Failure("image") from None
    if current not in {"linux/arm64", "linux/amd64"} or current != server.replace("aarch64", "arm64").replace("x86_64", "amd64"):
        raise Failure("image")
    return current


def environment(root, stage, env):
    python = stage / "qa/bin/python"
    pip = [python, "-IB", "-m", "pip"]
    wheel, = (root / "release").glob("school_autograde-*.whl")
    for command in (
        [sys.executable, "-IB", "-m", "venv", stage / "qa"],
        [*pip, "install", "--require-hashes", "--only-binary=:all:", "-r", root / "qa-requirements.txt",
         "-r", root / "release/server-requirements.txt"],
        [*pip, "install", "--no-index", "--no-deps", wheel],
        [*pip, "check"],
    ):
        subprocess.run(command, cwd=stage, env=env, check=True, timeout=240,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return python


def _grade_continuity_target(root, previous_sha256):
    # verified_copy authenticates the exact prior kit. Identify the new pair
    # by the shipped grader and student screen, independent of README changes
    # in wheel metadata. The installed upgrade plan verifies both full servers.
    if previous_sha256 != R1046_KIT:
        return False
    member = "autograde/platform_grader.py"
    source = root / "src" / member
    portal = root / "web/src/features/student/StudentPortal.tsx"
    wheels = list((root / "release").glob("*.whl"))
    if not source.is_file() or not portal.is_file() or len(wheels) != 1:
        raise Failure("input")
    grader = source.read_bytes()
    try:
        with zipfile.ZipFile(wheels[0]) as package:
            entries = [item for item in package.infolist() if item.filename == member]
            if len(entries) != 1 or entries[0].file_size != len(grader) or package.read(entries[0]) != grader:
                raise Failure("input")
    except (OSError, RuntimeError, zipfile.BadZipFile):
        raise Failure("input") from None
    current_ui = sha(portal) == R1047_PORTAL
    if b"def _shorten_rubric(" not in grader and not current_ui:
        return False
    if not current_ui or hashlib.sha256(grader).hexdigest() != R1047_GRADER:
        raise Failure("input")
    return True


def run_tests(root, python, args, kit, previous, env, result):
    """Run one synthetic class at a time. The test owns its Nginx and HTTPS endpoints."""
    xml = root.parent.parent / ("upgrade-results.xml" if previous else "results.xml")
    cafe = (root / CAFE_BANK).is_file()
    schedule = previous and cafe and args.previous_sha256 == R1041_KIT
    continuity = previous and _grade_continuity_target(root, args.previous_sha256)
    budget = previous and args.previous_sha256 == R1047_KIT
    case_review = previous and (args.previous_sha256 in CASE_UPDATES or args.sha256 in CASE_UPDATES.values())
    if case_review and CASE_UPDATES.get(args.previous_sha256) != args.sha256:
        raise Failure("input")
    if budget and args.sha256 != R1048_KIT:
        # Both tarballs were verified before extraction. Never infer this
        # directional recipe transition from a matching package version.
        raise Failure("input")
    scenario = ("test_institution_semester_upgrade.py::" + SCHEDULE_TEST if schedule
                else "test_python_institution_install.py::" + TEST)
    call = [python, "-IB", "-m", "pytest", "-q", "-s", "--tb=no", "--disable-warnings",
            "-p", "no:cacheprovider", "--junitxml", xml,
            "tests/isolated/" + scenario,
            "--rehearse-institution-install", "--isolated-grading-image", args.image,
            "--candidate-archive", kit, "--candidate-sha256", args.sha256]
    class_size = getattr(args, "class_size", None)
    workers = getattr(args, "workers", None)
    phases = getattr(args, "phases", False)
    web = getattr(args, "web_class_size", None) is not None
    if web:
        if class_size is not None:
            raise Failure("input")
        class_size = args.web_class_size
    if (workers is not None or phases) and class_size is None:
        raise Failure("input")
    env = env.copy()
    env.pop("AUTOGRADE_CAPACITY_TIMING", None)
    if class_size is not None:
        if args.role or previous or not valid_class_size(class_size):
            raise Failure("input")
        call.extend(["--institution-web-class-size" if web else "--institution-class-size", str(class_size)])
        if workers is not None:
            if not _valid_workers(workers):
                raise Failure("input")
            call.extend(["--institution-workers", str(workers)])
        if phases:
            env["AUTOGRADE_CAPACITY_TIMING"] = "1"
    checks = dict(COMMON)
    proxy = root / "config/nginx-autograde-portal.conf.example"
    template = proxy.read_bytes() if proxy.is_file() else b""
    public_check = (root / "src/autograde/operations_public.py").is_file()
    ops = root / "src/autograde/operations_cli.py"
    guarded_restore = ops.is_file() and b"--confirm-access-review" in ops.read_bytes()
    if public_check:
        checks["tls_cli"] = "Short-lived TLS warning verified across four HTTPS routes"
    teaching = (root / TEACHING_MODULE).is_file()
    if teaching:
        checks["teaching"] = "HTTPS classroom · instructor example, hidden tests and student denial verified"
    practice = (root / PRACTICE_MODULE).is_file()
    if practice:
        checks["practice"] = "HTTPS classroom · pre-submission practice, hidden tests and student denial verified"
    comparison = root / COMPARISON_MODULE
    compare = comparison.is_file() and COMPARISON_MARKER in comparison.read_bytes()
    if compare:
        checks["case_resolved"] = "Adjacent results verified · resolved and latest code, student denied"
    progress_query = root / PROGRESS_MODULE
    progress = progress_query.is_file() and PROGRESS_MARKER in progress_query.read_bytes()
    phase = "upgrade" if previous else "fresh"
    if cafe and not previous:
        checks["cafe_fresh"] = "Cafe review verified · fresh private preview, four ZIPs, selected comparison and student denial"
    term_import = (root / TERM_IMPORT).is_file()
    term_schedule = term_import and TERM_SCHEDULE in (root / TERM_IMPORT).read_bytes()
    term_marker = "Term import verified · {} two private drafts, eight ZIPs and student denial"
    schedule_marker = "Term schedule verified · {} two KST windows and changed replay rejected"
    if term_import and not previous:
        checks["term_fresh"] = term_marker.format("fresh")
        if term_schedule:
            checks["term_schedule_fresh"] = schedule_marker.format("fresh")
    checker = "src/autograde/semester_check.py"
    if (root / checker).is_file():
        checks["semester_checker"] = (
            f"Semester verification · {phase} HTTPS grade, source and checker digests for both policies")
    table = (root / TABLE_MODULE).is_file()
    if table:
        checks["table_authoring"] = f"Table draft verified · {phase} two tests, private grader and student preview"
    precheck = teaching and PRECHECK_MARKER in (root / TEACHING_MODULE).read_bytes()
    if precheck:
        checks["precheck_lesson"] = (
            f"Syntax lesson verified · {phase} zero score, four examples and student denial")
    portal_practice = (root / PORTAL_PRACTICE).is_file()
    if portal_practice:
        checks["portal_practice"] = (
            f"Portal practice verified · {phase} grant, public ZIP, unchanged grades and withdrawal")
    feedback = (root / RECEIPT_FEEDBACK).is_file()
    attempts = (root / STUDENT_ATTEMPTS).is_file()
    web_submission = (root / WEB_SUBMISSION).is_file()
    browser_practice = (root / BROWSER_PRACTICE).is_file()
    if browser_practice:
        checks["browser_practice"] = (
            f"Browser practice verified · {phase} portal, isolated frame and script digest")
    if web_submission and not previous:
        checks["web_submission"] = "Web submission verified · fresh, replay, withdrawal and IDE result"
    if feedback:
        checks["receipt_feedback"] = (
            f"Receipt feedback verified · {phase} selected scores, hints, private cases and student denial")
    if progress:
        checks["grading_progress"] = (
            f"Grading progress verified · {phase} receipt, publication, student denial and portal assets")
    catalog = (root / WORKSHOP_CATALOG).is_file()
    if catalog:
        checks["workshop_catalog"] = f"Workshop catalog verified · {phase} private signal draft"
    settings = (root / RESULTS_SETTINGS).is_file()
    if settings and not previous:
        checks["web_results_scope"] = (
            "HTTPS classroom · admin settings switched scoped Next.js results on, off and on with navigation verified")
    if previous:
        call.extend(["--upgrade-from-archive", previous, "--upgrade-from-sha256", args.previous_sha256])
        with tarfile.open(previous, "r:gz") as archive:
            old_term = ROOT + "/source/" + TERM_IMPORT
            if (term_schedule and old_term in archive.getnames()
                    and TERM_SCHEDULE not in archive.extractfile(old_term).read(1 << 20)):
                checks["term_schedule_transition"] = "Reviewed transition verified · term-schedule-r10.43-r10.44"
                checks["term_schedule_upgrade"] = schedule_marker.format("upgrade")
                checks["term_schedule_rollback"] = "Term schedule verified · rollback two KST windows and receipt retained"
                for step in ("upgrade", "rollback"):
                    checks["term_" + step] = term_marker.format(step)
            elif term_import and old_term not in archive.getnames():
                checks["term_transition"] = "Reviewed transition verified · python-term-import-r10.42-r10.43"
                for step in ("upgrade", "rollback"):
                    checks["term_" + step] = term_marker.format(step)
            if cafe and ROOT + "/source/" + CAFE_BANK not in archive.getnames():
                checks["cafe_transition"] = "Reviewed transition verified · cafe-review-r10.41-r10.42"
                for step in ("upgrade", "rollback"):
                    checks["cafe_" + step] = (
                        f"Cafe review verified · {step} private preview, four ZIPs, selected comparison and student denial")
            if schedule:
                for step in ("fresh", "upgrade", "rollback"):
                    checks["schedule_" + step] = (
                        f"Private semester · {step} two dates, drafts and selected validation verified")
            if browser_practice:
                practice = "src/autograde/python_lab_browser.py"
                prior_practice = ROOT + "/source/" + practice
                if ((root / practice).is_file() and prior_practice in archive.getnames()
                        and b"_COURSE_NOTICES_SHA256" in (root / practice).read_bytes()
                        and b"_COURSE_NOTICES_SHA256" not in archive.extractfile(prior_practice).read(1 << 20)):
                    checks["resume_practice_transition"] = (
                        "Reviewed transition verified · resume-practice-r10.40-r10.41")
                progress_ui = "web/src/features/student/PendingReceipt.tsx"
                old_progress = ROOT + "/source/" + progress_ui
                if ((root / progress_ui).is_file() and old_progress in archive.getnames()
                        and b"WebSubmissionProgress" in (root / progress_ui).read_bytes()
                        and b"WebSubmissionProgress" not in archive.extractfile(old_progress).read(1 << 20)):
                    checks["receipt_recovery_transition"] = (
                        "Reviewed transition verified · receipt-recovery-r10.39-r10.40")
                editor = "src/autograde/python_faculty.py"
                if (root / editor).is_file() and ROOT + "/source/" + editor not in archive.getnames():
                    checks["faculty_editor_transition"] = (
                        "Reviewed transition verified · faculty-editor-r10.34-r10.35")
                draft = "src/autograde/workshops/faculty/author_draft.js"
                if ((root / draft).is_file() and ROOT + "/source/" + editor in archive.getnames()
                        and ROOT + "/source/" + draft not in archive.getnames()):
                    checks["faculty_draft_transition"] = (
                        "Reviewed transition verified · faculty-draft-r10.35-r10.36")
                guard = "scripts/deploy/supervisor.py"
                previous_guard = ROOT + "/source/" + guard
                if ((root / guard).is_file() and b"supports_stop_report" in (root / guard).read_bytes()
                        and previous_guard in archive.getnames()
                        and b"supports_stop_report" not in archive.extractfile(previous_guard).read(1 << 20)):
                    checks["portal_stop_transition"] = (
                        "Reviewed transition verified · portal-drain-r10.36-r10.37")
                if (root / checker).is_file() and ROOT + "/source/" + checker not in archive.getnames():
                    checks["semester_checker_transition"] = "Reviewed transition verified · semester-check-r10.38-r10.39"
                    checks["semester_checker_rollback"] = "Semester verification · rollback preserved prior exports without checker"
                studio = "src/autograde/python_faculty_studio.py"
                if (root / studio).is_file() and ROOT + "/source/" + studio not in archive.getnames():
                    checks["faculty_studio_transition"] = (
                        "Reviewed transition verified · faculty-studio-r10.37-r10.38")
                policy = "src/autograde/python_web_policy.py"
                old_policy = ROOT + "/source/" + policy
                if ((root / policy).is_file() and b"def enable_browser(" in (root / policy).read_bytes()
                        and old_policy in archive.getnames()
                        and b"def enable_browser(" not in archive.extractfile(old_policy).read(1 << 20)):
                    checks["browser_setup_transition"] = (
                        "Reviewed transition verified · browser-setup-r10.33-r10.34")
                panel = root / "web/src/features/student/PracticeEditor.tsx"
                old_panel = ROOT + "/source/web/src/features/student/PracticeEditor.tsx"
                if (panel.is_file() and b"practice-editor-renew-submit" in panel.read_bytes()
                        and old_panel in archive.getnames()
                        and b"practice-editor-renew-submit" not in archive.extractfile(old_panel).read(1 << 20)):
                    checks["browser_handoff_transition"] = (
                        "Reviewed transition verified · browser-handoff-r10.32-r10.33")
                checks["browser_practice_rollback"] = (
                    "Browser practice verified · rollback portal, isolated frame and script digest"
                    if ROOT + "/source/" + BROWSER_PRACTICE in archive.getnames()
                    else "Browser practice rollback verified · prior portal, frame absent")
            if web_submission:
                if ROOT + "/source/" + WEB_SUBMISSION in archive.getnames():
                    checks["web_submission"] = "Web submission verified · fresh, replay, withdrawal and IDE result"
                else:
                    checks.update(
                        web_submission_transition="Reviewed transition verified · python-web-r10.27-r10.30",
                        web_submission="Web submission verified · upgrade, replay, withdrawal and IDE result",
                        web_submission_rollback="Web rollback verified · previous course reads web receipt, rejects portal submissions")
            if table and ROOT + "/source/" + TABLE_MODULE not in archive.getnames():
                checks["table_transition"] = "Reviewed transition verified · python-table-r10.8-r10.10"
                checks["table_revert"] = "Table rollback verified · draft, preview and private grading files preserved"
            if precheck:
                name = ROOT + "/source/" + TEACHING_MODULE
                if name not in archive.getnames():
                    raise Failure("input")
                old = archive.getmember(name)
                if not old.isreg() or not 0 < old.size < 1 << 20:
                    raise Failure("input")
                if PRECHECK_MARKER not in archive.extractfile(old).read():
                    checks["precheck_transition"] = "Reviewed transition verified · python-precheck-r10.4-r10.8"
                    checks["precheck_revert"] = (
                        "Syntax lesson rollback verified · old view, original file and zero score")
            if portal_practice:
                if ROOT + "/source/" + PORTAL_PRACTICE in archive.getnames():
                    checks["portal_practice_rollback"] = (
                        "Portal practice verified · rollback grant, public ZIP, unchanged grades and withdrawal")
                else:
                    checks["portal_practice_transition"] = (
                        "Reviewed transition verified · python-portal-practice-r9.8-r10.4")
                    checks["portal_practice_revert"] = (
                        "Portal practice rollback verified · prior portal and denied student ZIP despite prior grant")
            if settings and ROOT + "/source/" + RESULTS_SETTINGS not in archive.getnames():
                checks.update(scope_transition="Reviewed transition verified · results-scope-r9.6-r9.8",
                              scope_revert="HTTPS classroom · settings rollout and rollback preserved scoped results navigation")
            driver = root / GRADING_DRIVER
            if driver.is_file() and b"python_first" in driver.read_bytes():
                name = ROOT + "/source/" + GRADING_DRIVER
                if name not in archive.getnames():
                    raise Failure("input")
                member = archive.getmember(name)
                if not member.isreg() or not 0 < member.size <= 1 << 20:
                    raise Failure("input")
                if b"python_first" not in archive.extractfile(member).read():
                    checks.update(
                        recipe_transition="Reviewed transition verified · python-first-case-r9.5-r9.6",
                        recipe_guard="Newer grading recipe blocked rollback before switching",
                        recipe_revert="Legacy grading recipe verified across upgrade and rollback")
            if feedback:
                if ROOT + "/source/" + RECEIPT_FEEDBACK in archive.getnames():
                    checks["feedback_rollback"] = (
                        "Receipt feedback verified · rollback selected scores, hints, private cases and student denial")
                else:
                    checks["feedback_transition"] = "Reviewed transition verified · receipt-feedback-r9.3-r9.5"
                    checks["feedback_revert"] = (
                        "Receipt feedback rollback verified · prior viewer, original scores and sources, student denied")
            if attempts:
                checks["student_attempts"] = "HTTPS classroom · 3 student attempts verified after IDE logout · HTML and API"
                if ROOT + "/source/" + STUDENT_ATTEMPTS in archive.getnames():
                    checks["student_attempts_rollback"] = (
                        "HTTPS classroom · 4 student attempts verified after IDE logout · HTML and API")
                else:
                    checks["student_attempts_transition"] = (
                        "Reviewed transition verified · student-feedback-r10.23-r10.27")
                    checks["student_attempts_revert"] = (
                        "HTTPS classroom · 4 student attempts verified after IDE logout · prior API without new HTML")
                # The candidate tool controls both directions, including a
                # rollback to a release that predates the read-only command.
                deploy = root / "scripts/deploy/deploy.py"
                if deploy.is_file() and b"rollback-plan" in deploy.read_bytes():
                    checks["rollback_plan"] = "Read-only rollback plan verified · saved release and backup requirement"
            if catalog:
                preserved = "Workshop catalog rollback verified · private signal draft and files preserved"
                if ROOT + "/source/" + WORKSHOP_CATALOG not in archive.getnames():
                    checks["catalog_transition"] = "Reviewed transition verified · workshop-catalog-r9.2-r9.3"
                    checks["catalog_revert"] = preserved
                elif attempts:
                    checks["catalog_rollback"] = preserved
            if progress:
                name = ROOT + "/source/" + PROGRESS_MODULE
                if name not in archive.getnames():
                    raise Failure("input")
                member = archive.getmember(name)
                if not member.isreg() or not 0 < member.size <= 1 << 20:
                    raise Failure("input")
                if PROGRESS_MARKER in archive.extractfile(member).read():
                    checks["progress_rollback"] = (
                        "Grading progress verified · rollback receipt, publication, student denial and portal assets")
                else:
                    checks["progress_transition"] = "Reviewed transition verified · grading-progress-r9.1-r9.2"
                    checks["progress_revert"] = (
                        "Grading progress rollback verified · old table, query rejection and portal assets")
            if compare:
                name = ROOT + "/source/" + COMPARISON_MODULE
                if name not in archive.getnames():
                    raise Failure("input")
                member = archive.getmember(name)
                if not member.isreg() or not 0 < member.size <= 1 << 20:
                    raise Failure("input")
                checks["case_regressed"] = "Adjacent results verified · regressed and latest code, student denied"
                if COMPARISON_MARKER not in archive.extractfile(member).read():
                    checks["case_transition"] = "Reviewed transition verified · case-comparison-r9.0-r9.1"
                    checks["case_revert"] = "Adjacent results rollback verified · old filter preserved and new filter rejected"
                else:
                    checks["case_repeated"] = "Adjacent results verified · repeated and latest code, student denied"
            if practice and ROOT + "/source/" + PRACTICE_MODULE not in archive.getnames():
                checks["practice_transition"] = "Reviewed transition verified · instructor-practice-r8.9-r9.0"
                checks["practice_revert"] = (
                    "HTTPS classroom · prior version restored without practice and newer check record preserved")
            if teaching and ROOT + "/source/src/autograde/instructor_teaching.py" not in archive.getnames():
                checks["teaching_transition"] = "Reviewed transition verified · instructor-teaching-r8.5-r8.6"
                checks["teaching_revert"] = "HTTPS classroom · prior version restored without projection"
            if b"zone=portal_course:" in template:
                prior_proxy = archive.getmember(ROOT + "/source/config/nginx-autograde-portal.conf.example")
                if not prior_proxy.isreg() or not 0 < prior_proxy.size < 1 << 20:
                    raise Failure("input")
                prior_template = archive.extractfile(prior_proxy).read()
                if (b"zone=portal_course_reads:" in template and b"zone=portal_course_reads:" not in prior_template
                        and DIRECT_CLAIM in prior_template):
                    checks["web_class_transition"] = "Reviewed transition verified · web-class-r10.30-r10.31"
                elif DIRECT_CLAIM in template and DIRECT_CLAIM not in prior_template:
                    # Upgrade retains the operator's R8.6 proxy. The new route
                    # itself is exercised separately in the clean installation.
                    checks["classroom_start_transition"] = "Reviewed transition verified · classroom-start-r8.6-r8.9"
                    checks["teaching_continuity"] = (
                        "HTTPS classroom · projection and student retry assets verified across upgrade and rollback")
                elif b"zone=portal_course:" not in prior_template:
                    checks["proxy_transition"] = "Reviewed transition verified · classroom-proxy-r8.4-r8.5"
            old_preview = ROOT + "/source/src/autograde/instructor_student_preview.py" in archive.getnames()
            prior_tls = ROOT + "/source/src/autograde/operations_public.py" in archive.getnames()
            prior_review = False
            if guarded_restore:
                name = ROOT + "/source/src/autograde/operations_cli.py"
                if name not in archive.getnames():
                    raise Failure("input")
                member = archive.getmember(name)
                if not member.isreg() or not 0 < member.size <= 1 << 20:
                    raise Failure("input")
                prior_review = b"--confirm-access-review" in archive.extractfile(member).read()
        if guarded_restore and not prior_review:
            checks["review_transition"] = "Reviewed transition verified · restore-review-r8.3-r8.4"
        if public_check and not prior_tls:
            checks["tls_transition"] = "Reviewed transition verified · public-tls-r8.2-r8.3"
        checks.update(SWITCH)
        if not old_preview:
            checks.update(transition="Reviewed transition verified · python-preview-r5-r8.1",
                          draft="Rolled-back app reads the newer draft and validation record")
        if b"def _verify_installed_package(" in (root / "scripts/deploy/upgrade_release.py").read_bytes():
            checks.update(damage="Missing installed lesson blocked planning and upgrade before switching")
    else:
        checks.update(PREVIEW)
        if DIRECT_CLAIM in template:
            checks["direct_claim_route"] = "HTTPS classroom · direct claim route and login limits verified"
        if guarded_restore:
            checks.update(grade_withdrawn="Restore blocked withdrawn grade in rehearsal and activation",
                          access_review="Restore rejected missing and wrong manual attestation and preserved hidden grade")
        if public_check:
            checks["tls_portal"] = "Administrator TLS warning matches the two short-lived listeners"
    if args.role:
        checks = {"ready": "Readiness verified on 8 internal and 8 loopback TLS routes"}
        if args.role == "source":
            checks.update(PREVIEW, scores=COMMON["scores"], mfa=COMMON["mfa"],
                          exported="Source stopped, synthetic backup and closure history ready")
            if portal_practice:
                checks["portal_practice"] = (
                    "Portal practice verified · fresh grant, public ZIP, unchanged grades and withdrawal")
        else:
            checks.update(rotation="Verified rejection of backup predating seat token rotation",
                          integrity="Restore verified, bad checksum and second activation denied",
                          recovery="Recovered installation · MFA, gradebook, 3 verified sources, 60 -> 100 -> 60, previous 100, logout")
        call = [python, "-B", "tests/isolated/institution_handover.py", args.role, "--latest",
                "--kit", kit, "--sha256", args.sha256, "--site", args.site, "--handover", args.handover,
                "--image", args.image]
    if attempts and not previous and args.role != "recover":
        checks["student_attempts"] = "HTTPS classroom · 2 student attempts verified after IDE logout · HTML and API"
    try:
        output = subprocess.run(call, cwd=root, env=env, capture_output=True, timeout=1800)
    except subprocess.TimeoutExpired as exc:
        if not args.role and exc.stdout:
            lines = exc.stdout.decode(errors="replace").splitlines()
            stage = _installation_timeout(lines)
            if not stage and class_size is not None:
                stage = _active_class_stage(lines, web=web)
            if stage:
                raise Failure(stage) from None
        raise
    lines = output.stdout.decode(errors="replace").splitlines()
    result["checks"] = {name: any(line.startswith(marker) for line in lines)
                        for name, marker in checks.items()}
    if not args.role:
        stage = _installation_timeout(lines)
        if stage:
            raise Failure(stage if output.returncode else "evidence")
    if continuity or budget or case_review:
        # Require each exact milestone once, in order, within this run only.
        last = -1
        milestones = CASE_REVIEW if case_review else GRADING_BUDGET if budget else GRADE_CONTINUITY
        for name, marker in milestones.items():
            hits = [i for i, line in enumerate(lines) if line.startswith(marker)]
            valid = len(hits) == 1 and lines[hits[0]] == marker and hits[0] > last
            result["checks"][name] = valid
            if valid:
                last = hits[0]
    if output.returncode:
        if args.role:
            raise Failure("handover")
        # Upgrade also runs a fresh course on the prior release. A completed
        # check there must not mask a later failure during the actual switch.
        for label, name in (("Term schedule", "term_schedule"), ("Term import", "term_import"), ("Cafe review", "cafe")):
            for step in ("fresh", "upgrade", "rollback"):
                if (f"{label} started · {step}" in lines and
                        not any(line.startswith(f"{label} verified · {step} ") for line in lines)):
                    raise Failure(name)
        # Prior-version exercises also run in the fresh phase, before backup.
        # Use phase-specific completion evidence for diagnostics only.
        for step in ("fresh", "upgrade", "rollback"):
            if (f"Semester verification started · {step}" in lines and
                    not any(line.startswith(f"Semester verification · {step} ") for line in lines)):
                raise Failure("semester_exports")
            for label, rollback, name in (("Table draft", "Table rollback", "table"),
                                          ("Syntax lesson", "Syntax lesson rollback", "syntax")):
                done = f"{rollback} verified · " if step == "rollback" else f"{label} verified · {step} "
                if f"{label} started · {step}" in lines and not any(line.startswith(done) for line in lines):
                    raise Failure(name)
        if class_size is not None:
            if "ROSTER_PREVIEW_LIMITED" in lines:
                raise Failure("roster_rate_limit")
            stage = _active_class_stage(lines, web=web)
            if stage:
                raise Failure(stage)
        for stage, group in (("install", ["runtime", "repeat_install"]),
                             ("portal", ["css_failure", "api_failure", "readiness"]),
                             ("grading", ["probe", "mfa", "export", "scores"]),
                             ("backup", ["backup"])):
            if not all(result["checks"][k] for k in group):
                raise Failure(stage)
        raise Failure("switch" if previous else "evidence")
    if not all(result["checks"].values()):
        raise Failure("evidence")
    if args.role:
        try:
            status = json.loads(lines[-1], object_pairs_hook=_unique_object)
        except (ValueError, RecursionError):
            raise Failure("evidence") from None
        if (not isinstance(status, dict) or status.get("role") != args.role or status.get("sha256") != args.sha256
                or any(status.get(key) is not True for key in ("stopped", "latest", "synthetic"))):
            raise Failure("evidence")
    else:
        verify_junit(xml, SCHEDULE_TEST if schedule else TEST)
        if class_size is not None:
            key = "web_capacity" if web else "capacity"
            expected = workers if workers is not None else 4
            if workers is not None or phases:
                marker = "Installed grading workers verified at startup · "
                if [line for line in lines if line.startswith(marker)] != [marker + str(expected)]:
                    raise Failure("capacity_evidence")
                result["checks"]["worker_count"] = True
            metrics = _capacity_record(lines, class_size, web=web, workers=expected)
            if web and web_submission and b"def restore(" in (root / WEB_SUBMISSION).read_bytes():
                metrics["restore"] = _restore_record(lines, class_size)
            if web and (root / "src/autograde/submission_guidance.py").is_file():
                metrics["guidance"] = _guidance_record(lines, class_size)
            if phases:
                result["phases"] = _phase_records(lines, metrics, web=web)
                result["checks"]["phases"] = True
            result[key] = metrics
            result["checks"][key] = True


def execute(args, runner, result):
    stage_name = "input"
    try:
        with tempfile.TemporaryDirectory(prefix="ag-qa-", dir="/tmp") as name:
            stage = Path(name).resolve()
            kit = verified_copy(args.kit, args.sha256, stage / "kit.tar.gz")
            previous = None
            if args.previous:
                previous = verified_copy(args.previous, args.previous_sha256, stage / "previous.tar.gz")
                result["previous_sha256"] = args.previous_sha256
            result.update(kit_sha256=args.sha256, runner_sha256=sha(runner))
            source = unpack(kit, runner, stage)
            stage_name = "host"
            result["image_platform"] = host_checks(args.image)
            result["image_sha256"] = args.image.split("@sha256:")[1]
            stage_name = "dependencies"
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("PYTHON", "PYTEST", "VIRTUAL_ENV", "NODE_OPTIONS"))}
            env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", NEXT_TELEMETRY_DISABLED="1",
                       npm_config_update_notifier="false", PIP_DISABLE_PIP_VERSION_CHECK="1")
            print("설치 파일 검사를 통과했습니다. 전용 시험 환경을 준비합니다.", flush=True)
            python = environment(source, stage, env)
            stages = [None, previous] if previous else [None]
            stage_name = "handover" if args.role else "install"
            for prior in stages:
                step = args.role or ("upgrade" if prior else "fresh")
                print({"source": "원본 시험 서버에서 수업과 이관 자료를 만듭니다.",
                       "recover": "두 번째 서버에서 수업 복원과 재제출을 점검합니다.",
                       "fresh": "신규 설치부터 학생 제출과 학기 정산까지 점검합니다.",
                       "upgrade": "이전 버전에서 갱신하고 원래 버전으로 복귀합니다."}[step], flush=True)
                record = {"scenario": step, "passed": False}
                result["runs"].append(record)
                started = time.monotonic()
                stage_name = "switch" if prior else stage_name
                try:
                    run_tests(source, python, args, kit, prior, env, record)
                    record["passed"] = True
                finally:
                    record["seconds"] = round(time.monotonic() - started, 1)
        result["passed"] = True
    except Failure as exc:
        result["failed_stage"] = str(exc)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError,
            KeyError, IndexError, tarfile.TarError, zipfile.BadZipFile, ElementTree.ParseError):
        result["failed_stage"] = stage_name
    if not result["passed"]:
        result["guidance"] = HELP[result["failed_stage"]]


def main():
    parser = argparse.ArgumentParser(description="전용 시험 장비에서 합성 Python 수업으로 기관 설치를 점검합니다.")
    parser.add_argument("--kit", type=Path, required=True, help="기관용 설치 압축 파일")
    parser.add_argument("--sha256", required=True, help="배포처로부터 따로 받은 설치 파일 SHA-256")
    parser.add_argument("--image", required=True, help="로컬에 준비한 Linux 채점 이미지 이름@sha256:다이제스트")
    parser.add_argument("--report", type=Path, required=True, help="새 결과 JSON 경로")
    parser.add_argument("--previous", type=Path, help="갱신·복귀도 시험할 이전 설치 파일")
    parser.add_argument("--previous-sha256", help="이전 설치 파일 SHA-256")
    size = parser.add_mutually_exclusive_group()
    size.add_argument("--class-size", type=int, metavar="N",
                      help="합성 학생 20~60명의 IDE 수령·동시 제출·재제출과 정산을 추가 점검합니다.")
    size.add_argument("--web-class-size", type=int, metavar="N",
                      help="합성 학생 20~60명이 IDE 없이 웹에서 실습 ZIP을 받고 제출·재제출한 뒤 정산을 검증합니다.")
    parser.add_argument("--workers", type=int, metavar="N",
                        help="동시 수업 시험의 임시 서버에 사용할 채점 작업자 수(1~16개, 기본 4개)")
    parser.add_argument("--phases", action="store_true",
                        help="첫 제출과 재제출 각각의 대기·채점·공개 시간 통계를 수집합니다.")
    parser.add_argument("--role", choices=("source", "recover"), help="두 장비 이관 시험의 역할")
    parser.add_argument("--site", type=Path, help="두 장비에서 같은 새 설치 경로")
    parser.add_argument("--handover", type=Path, help="원본 장비에서는 새 경로, 복원 장비에서는 복사한 비공개 전달 폴더")
    args = parser.parse_args()
    web = args.web_class_size is not None
    class_size = args.web_class_size if web else args.class_size
    if (args.workers is not None or args.phases) and class_size is None:
        parser.error("작업자 수와 단계별 시간은 --class-size 또는 --web-class-size를 지정할 때만 사용하세요.")
    if args.workers is not None and not _valid_workers(args.workers):
        parser.error("채점 작업자 수는 1~16개로 지정하세요.")
    if class_size is not None:
        if not valid_class_size(class_size):
            parser.error("동시 수업 시험 인원은 20~60명으로 지정하세요.")
        if args.role or args.previous or args.previous_sha256:
            parser.error("동시 수업 시험은 갱신·이관 시험과 별도로 실행하세요.")
    if bool(args.previous) != bool(args.previous_sha256):
        parser.error("이전 설치 파일과 해당 파일의 SHA-256을 함께 지정하세요.")
    if args.role:
        if args.previous or not args.site or not args.handover or sys.platform != "linux":
            parser.error("전용 Linux 시험 장비에서 이관용 절대 경로와 역할을 확인하세요. 갱신 시험과 별도로 실행합니다.")
        try:
            check_handover_paths(args.role, args.site, args.handover, args.report)
        except ValueError as exc:
            parser.error(str(exc))
        except (OSError, RuntimeError):
            parser.error("설치·전달 폴더의 경로와 접근 권한을 확인하세요.")
    elif args.site or args.handover:
        parser.error("이관 시험의 역할을 지정하세요.")
    if not hasattr(os, "geteuid") or sys.version_info[:2] != (3, 12) or not __debug__:
        parser.error("Ubuntu 또는 macOS에서 최적화 옵션을 끄고 Python 3.12로 실행하세요.")
    os.umask(0o077)
    result = dict(schema="autograde.institution-rehearsal.v1", synthetic=True,
                  production_approved=False, started_utc=datetime.now(timezone.utc).isoformat(),
                  os=platform.system(), arch=platform.machine(), python=platform.python_version(),
                  passed=False, runs=[])
    if sys.platform == "linux":
        result["os"] = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    try:
        handle = args.report.open("x", encoding="utf-8")
    except OSError:
        parser.error("쓰기 가능한 새 JSON 파일 경로를 지정하세요. 기존 파일은 덮어쓰지 않습니다.")
    with handle:
        execute(args, Path(sys.argv[0]).resolve(), result)
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    if result["passed"] and class_size is not None:
        data = result["runs"][0]["web_capacity" if web else "capacity"]
        if args.workers is not None or args.phases:
            print(f"임시 서버 채점 작업자 {data['workers']}개")
        if args.phases:
            for key, label in (("first", "첫 제출"), ("final", "재제출")):
                phase = result["runs"][0]["phases"][key]
                print(f"{label}(p95) · 대기 {phase['receipt_to_running_seconds']['p95']:.3g}초 · "
                      f"준비 및 채점 {phase['running_to_graded_seconds']['p95']:.3g}초 · "
                      f"공개 처리 {phase['graded_to_publication_seconds']['p95']:.3g}초")
        if web:
            print(f"웹 전용 수업 · 실습 ZIP {data['practice_downloads']}건 · IDE 수령 0건")
            if "restore" in data:
                print(f"최신 제출본 {data['restore']['verified_latest']}건 복원 · 이전 제출본과 다른 학생 답안 접근 차단")
            print(f"제출 요청부터 점수 확인까지(p95) · 첫 제출 {data['first_visible_seconds']['p95']:.3g}초 · "
                  f"재제출 {data['final_visible_seconds']['p95']:.3g}초")
        print(f"합성 학생 {data['students']}명 · 제출 {data['submissions']}건 · "
              f"점수 상승 {data['improved']}명 · 하락 {data['regressed']}명 · "
              f"자동 재시도 {sum(data['retries'].values())}회")
        if web and "retry_stages" in data:
            for stage, label in WEB_RETRY_STAGES.items():
                counts = data["retry_stages"][stage]
                if any(counts.values()):
                    print(f"{label} · 요청 제한(429) {counts['web_429']}회 · 제출 서버 지연 {counts['web_busy']}회")
        print(f"접수부터 결과 공개까지(p95) · 첫 제출 {data['first_result_seconds']['p95']:.3g}초 · "
              f"재제출 {data['final_result_seconds']['p95']:.3g}초")
    print(result.get("guidance", "요청한 설치 시험을 통과했습니다. 결과 JSON에서 검증 범위를 확인하세요."))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
