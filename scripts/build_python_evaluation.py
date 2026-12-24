"""Package reviewed synthetic Python trials for an institutional evaluation."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import escape
import io
import json
import os
from pathlib import Path
import re
import runpy
import stat
from string import Template
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
KIT = "Autograde-Institution-Python.tar.gz"
RUNNER = "Autograde-Check.pyz"
PUBLIC = "Autograde-Public-Check.pyz"
PREPARE = "Autograde-Prepare.py"
R83_DIGESTS = {
    KIT: "2601d326b0173924ace9ed03a8e742593ff5a13b87e1695d8173447d0ad56593",
    RUNNER: "d4fa8e2a34439716e39e4e2a4c3f95e037aee0b118a1887986630c68e14fe2b8",
    PUBLIC: "5f45a5eaded66a134c18651991c3ecc20c3e5f04bd6ad51e16639d59e1bfd2e1",
}
ARM = "Autograde-Python-Grader-linux-arm64.pyz"
AMD = "Autograde-Python-Grader-linux-amd64.pyz"
R84_DIGESTS = {
    KIT: "f832ddf8ee6854db58a5c099c5d4b2c4d18000bd5a2ff27f77152bac07b3011f",
    RUNNER: "5dd5b03a30151ad941f8af9b4e3ffc741500fa07abca73fab63557c0acee570b",
    PUBLIC: R83_DIGESTS[PUBLIC],
    ARM: "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c",
    AMD: "f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60",
}
R84_IMAGE = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
R85_DIGESTS = {
    **R84_DIGESTS,
    KIT: "4b9b87bd366aea076d24b5e0af2bdee6327405f1faa8b04bd612e68185c193e8",
    RUNNER: "c47164e4346ac67c63dd311be838c417fdfcaebb8cf3630a836c020b7afe83c2",
    "Autograde-Classroom.pyz": "4001df069a1490ff086dea48001dc2a37865e7a4f9d19d1ee2bb63fccbe67109",
    "export_classroom_proxy.py": "0f884e3f887efe5855602b9f533fad132e07c2bfbbdeb5aada84d757cb659f2b",
}
R86_DIGESTS = {
    **R85_DIGESTS,
    KIT: "8d27430a5eaf98416ad4219c837396c84ded58f8cb3a852930252c2a15d950bb",
    RUNNER: "087153190829ad52f46a63b1977d1f2a2a770c789a9640bb6b1073a58830afb9",
    "Autograde-Classroom.pyz": "48fdffd723103b44cab18201f504946ebb4ccc9c3cb3c62c3daac394bcb4ceea",
}
R89_DIGESTS = {
    **R86_DIGESTS,
    KIT: "a2f85e408a99ef2407f06d20f35be5bc62a090d7e106b0223c9df16bc707cd6f",
    RUNNER: "62f6f359d734bc0428c591541ad4f77188d6c167bef6a030585678f95aa117e7",
    "Autograde-Classroom.pyz": "f074f198e7b82503b4fd251141ae18e8b7d5b959758eca10204f14d2a789dc2a",
    "export_classroom_proxy.py": "3711a55cbf4fe925f50a8c75f5d2369cba9b1e356e9789366b2c5ba1cf3ae711",
}
R90_DIGESTS = {
    **R89_DIGESTS,
    KIT: "7358d5d6f60fdbc63ad89b087dca02f2c0d27bac06da0c9101726aeb1dde3819",
    RUNNER: "0f17e431086ce84b80f5fe106d715c50368c27e657937fe1bb45cd55f125c985",
    "Autograde-Classroom.pyz": "d1d73499a008ba925ef328f24bf7f04bc329bff256660288fd9f6d824f527bd4",
}
R95_DIGESTS = {
    **R90_DIGESTS,
    KIT: "f3ecc5c45898ac5c4c5d27186bcb2d833fb9315e21c034c04b5eb253c3c20ab1",
    RUNNER: "caf965b2402919bca30b9c02e7040987b171da699e2e93791b18660536e79173",
    "Autograde-Classroom.pyz": "b3140aeb59cb43c897f43730adfb493509f476e4cef5472517b5bddda9bfc5d2",
}
R104_DIGESTS = {
    **R95_DIGESTS,
    KIT: "bcf704bf59d4403dbd4478fd38ea4d1ca5a557db9ac965cb21ca7e29b3e4e1b4",
    RUNNER: "1c584880afa483f437a6795e79388b531be7c65372987acbcdf3d97b06b5e1ca",
    "Autograde-Classroom.pyz": "93bca3fa29784bbba2dc8532671942076b9604edaf09d7e72299d8ab1d0d0eaa",
}
R108_DIGESTS = {
    **R104_DIGESTS,
    KIT: "0b817534bff5c518949477f023ecf6ca88109e6e23fbdd98c49ccf7128785d44",
    RUNNER: "25ce647e74a5a3d579915ba494620dc7d2cd7bb06e00d6ab5b16353c1fc4488a",
    "Autograde-Classroom.pyz": "880552109ad67ccd3790f568b8d0189e7a190282b0ee84740c19c2bfeee5e302",
}
R1010_DIGESTS = {
    **R108_DIGESTS,
    KIT: "9921739bf5c122c980d89ecbe2c5a3d0e38c06368a0f0cc703f95a0bbc4464f4",
    RUNNER: "fbece6d3aa8530a14fd74dec6d450d000a4fdb45a35ec1e0bc15f5be8031b9cb",
    "Autograde-Classroom.pyz": "8462cba9ad4d0be693db1407c7b5e6d183f5d425d71ee9b93cbaf9030a410361",
    PREPARE: "d8e83ba54a5e17f1a67885d4994bd47a042e3b6aa0e4a21535fb2699dd27811b",
}
REVIEWED_FILES = {
    "R8.3": R83_DIGESTS, "R8.4": R84_DIGESTS, "R8.5": R85_DIGESTS, "R8.6": R86_DIGESTS, "R8.9": R89_DIGESTS,
    "R9.0": R90_DIGESTS, "R9.5": R95_DIGESTS, "R10.4": R104_DIGESTS, "R10.8": R108_DIGESTS,
    "R10.10": R1010_DIGESTS,
}
CLASSROOM_RELEASES = {"R8.5", "R8.6", "R8.9", "R9.0", "R9.5", "R10.4", "R10.8", "R10.10"}
PREVIOUS = {
    "R8.2": "8db1d4ecda64eec859b6c4beb9d3773fefc6376ceb3b847ca3306853996cf3f0",
    "R8.3": "f1424dea872659ab245419e5a87ee3f5216e181405bbb6082b3473e8cc927191",
    "R8.4": R83_DIGESTS[KIT],
    "R8.5": R84_DIGESTS[KIT],
    "R8.6": R85_DIGESTS[KIT],
    "R8.9": R86_DIGESTS[KIT],
    "R9.0": R89_DIGESTS[KIT],
    "R9.5": "e9b3219b61f182dab474737c3485ac6ec6810d37fb2bef51fbc5e40202f98917",
    "R10.4": "52c7f942840ec99a52ddd26fde82bc618a91c32fa8842ab4799bddcbec6c19fc",
    "R10.8": R104_DIGESTS[KIT],
    "R10.10": R108_DIGESTS[KIT],
}
CASES = {
    "mac-new.json": ("fresh",),
    "ubuntu-switch.json": ("fresh", "upgrade"),
    "ubuntu-source.json": ("source",),
    "ubuntu-recover.json": ("recover",),
}
BASE = "runtime repeat_install css_failure api_failure readiness probe mfa export scores backup"
SCENARIOS = {
    "fresh": ("신규 설치", BASE + " preview delivery"),
    "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback transition draft damage"),
    "source": ("수업 백업", "ready preview delivery scores mfa exported"),
    "recover": ("새 서버 복원", "ready rotation integrity recovery"),
}
TRIALS = {
    "R8.2": (CASES, SCENARIOS),
    "R8.3": (
        {"mac-switch.json": ("fresh", "upgrade"), "ubuntu-switch.json": ("fresh", "upgrade")},
        {
            "fresh": ("신규 설치", BASE + " preview delivery tls_cli tls_portal"),
            "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback damage tls_cli tls_transition"),
        },
    ),
    "R8.4": (
        {"mac-switch.json": ("fresh", "upgrade"), "ubuntu-switch.json": ("fresh", "upgrade")},
        {
            "fresh": ("신규 설치", BASE + " preview delivery tls_cli tls_portal grade_withdrawn access_review"),
            "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback damage tls_cli review_transition"),
        },
    ),
}
TRIALS["R8.5"] = (
    TRIALS["R8.4"][0],
    {"fresh": TRIALS["R8.4"][1]["fresh"],
     "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback damage tls_cli proxy_transition")},
)
TRIALS["R8.6"] = (
    TRIALS["R8.4"][0],
    {"fresh": ("신규 설치", TRIALS["R8.4"][1]["fresh"][1] + " teaching"),
     "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback damage tls_cli"
                                  " teaching_transition teaching teaching_revert")},
)
TRIALS["R8.9"] = (
    TRIALS["R8.6"][0],
    {"fresh": ("신규 설치", TRIALS["R8.6"][1]["fresh"][1] + " direct_claim_route"),
     "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback damage tls_cli"
                                  " classroom_start_transition teaching teaching_continuity")},
)
TRIALS["R9.0"] = (
    TRIALS["R8.9"][0],
    {"fresh": ("신규 설치", TRIALS["R8.9"][1]["fresh"][1] + " practice"),
     "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback damage tls_cli"
                                  " teaching practice practice_transition practice_revert")},
)
TRIALS["R9.5"] = (
    TRIALS["R9.0"][0],
    {"fresh": ("신규 설치", TRIALS["R9.0"][1]["fresh"][1] + " case_resolved grading_progress"
               " workshop_catalog receipt_feedback"),
     "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback damage tls_cli"
                 " teaching practice case_resolved grading_progress workshop_catalog receipt_feedback"
                 " case_regressed case_repeated progress_rollback feedback_transition feedback_revert")},
)
TRIALS["R10.4"] = (
    TRIALS["R9.5"][0],
    {"fresh": ("신규 설치", TRIALS["R9.5"][1]["fresh"][1] + " web_results_scope portal_practice"),
     "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback damage tls_cli"
                 " teaching practice case_resolved grading_progress workshop_catalog receipt_feedback"
                 " case_regressed case_repeated progress_rollback feedback_rollback"
                 " portal_practice portal_practice_transition portal_practice_revert")},
)
TRIALS["R10.8"] = (
    TRIALS["R10.4"][0],
    {"fresh": ("신규 설치", TRIALS["R10.4"][1]["fresh"][1] + " precheck_lesson"),
     "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback damage tls_cli"
                 " teaching practice case_resolved grading_progress workshop_catalog receipt_feedback"
                 " case_regressed case_repeated progress_rollback feedback_rollback"
                 " portal_practice portal_practice_rollback precheck_lesson precheck_transition precheck_revert")},
)
TRIALS["R10.10"] = (
    TRIALS["R10.8"][0],
    {"fresh": ("신규 설치", TRIALS["R10.8"][1]["fresh"][1] + " table_authoring"),
     "upgrade": ("갱신과 복귀", BASE + " upgrade backup_age missing_css rollback damage tls_cli"
                 " teaching practice case_resolved grading_progress workshop_catalog receipt_feedback"
                 " case_regressed case_repeated progress_rollback feedback_rollback"
                 " portal_practice portal_practice_rollback precheck_lesson"
                 " table_authoring table_transition table_revert")},
)
LABEL = {
    "runtime": "설치된 서버와 원본 패키지 일치", "repeat_install": "반복 설치 시 기존 설치 인식",
    "css_failure": "포털 스타일 파일 누락 감지", "api_failure": "IDE 요청 경로 오류 감지",
    "readiness": "내부 및 HTTPS 경로 16개 점검", "probe": "첫 수업 전 Python 시험 채점",
    "mfa": "교수자 다중 인증과 수업 등록", "export": "학기 성적표와 제출물 대조",
    "scores": "재제출 점수와 이전 최고점 확인", "backup": "중지 후 백업과 복원 점검",
    "preview": "미리보기와 학생 배포 ZIP 일치", "delivery": "IDE 수령 파일과 배포본 일치",
    "upgrade": "갱신 후 세 제출본과 점수 유지", "backup_age": "오래된 백업으로 복귀 차단",
    "missing_css": "스타일 파일 누락 시 갱신 차단", "rollback": "복귀 후 네 제출본과 점수 유지",
    "transition": "검토된 버전 전환 확인", "draft": "복귀 후 새 초안과 검증 기록 조회",
    "damage": "설치된 실습 파일 누락 시 갱신 차단", "ready": "내부 및 HTTPS 경로 16개 점검",
    "exported": "중지 후 복원 자료 생성", "rotation": "좌석 인증 갱신 전 백업 거부",
    "integrity": "손상된 백업과 중복 활성화 거부", "recovery": "복원 후 재제출과 세 제출본 대조",
    "tls_cli": "공개 경로 네 곳의 인증서 만료 예고 확인",
    "tls_portal": "운영 화면에서 포털과 채점 API 경고 확인",
    "tls_transition": "R8.2와 R8.3 사이의 승인된 전환 확인",
    "grade_withdrawn": "공개를 취소한 성적이 다시 노출되는 복원 차단",
    "access_review": "원본 대조 없이 복원할 때 권한 검토 확인 누락과 불일치 차단",
    "review_transition": "R8.3과 R8.4 사이의 승인된 전환 확인",
    "proxy_transition": "R8.4와 R8.5 전환 시 기존 Nginx 설정 보존과 검토 안내 확인",
    "teaching_transition": "R8.5와 R8.6 사이의 수업 설명 화면 전환 확인",
    "teaching": "교수자 설명 탭의 공개 예제와 비공개 정보 제외, 학생 접근 거부 확인",
    "teaching_revert": "복귀 후 이전 과제 유지와 설명 화면 경로 해제 확인",
    "direct_claim_route": "분반 링크의 수령 요청 분리와 로그인 제한 유지 확인",
    "classroom_start_transition": "R8.6과 R8.9 전환 시 기존 Nginx 설정 보존과 수동 검토 안내 확인",
    "teaching_continuity": "갱신·복귀 후 수업 설명 화면과 버전별 학생 포털 파일 대조",
    "practice": "첫 제출 전 공개 연습 예제 확인과 비공개 테스트 제외, 학생 접근 거부 확인",
    "practice_transition": "R8.9에서 R9.0으로 갱신할 때 두 설치본의 호환성 확인",
    "practice_revert": "R8.9 복귀 후 연습 화면 경로 해제와 새 검증 기록 보존 확인",
    "case_resolved": "실패 후 통과한 학생의 최신 코드와 접근 권한 확인",
    "case_regressed": "통과 후 실패한 학생의 최신 코드와 접근 권한 확인",
    "case_repeated": "두 번 연속 실패한 학생의 최신 코드와 접근 권한 확인",
    "grading_progress": "공식 제출 접수와 결과 공개 상태, 학생의 관리 화면 접근 제한 확인",
    "progress_rollback": "복귀 후 접수와 공개 상태, 포털 파일 대조",
    "workshop_catalog": "내장 Python 실습으로 연속 수신 기록 과제의 비공개 초안 생성",
    "receipt_feedback": "선택한 제출본의 점수·원본·공개 힌트 일치 및 비공개 입출력 숨김 확인",
    "feedback_transition": "R9.3과 R9.5 설치본의 갱신 호환성 확인",
    "feedback_revert": "R9.3 복귀 후 기존 검토 화면과 원본·점수 보존, 학생 접근 거부 확인",
    "feedback_rollback": "복귀 후 제출본별 코드와 공개 힌트, 비공개 입출력 보호 확인",
    "web_results_scope": "교수자가 선택한 분반을 결과 화면에 연결",
    "portal_practice": "연습 ZIP 배포 허용과 중단, 공개 예제 및 제출 기록 유지 확인",
    "portal_practice_transition": "R9.8과 R10.4의 학생 포털 연습 파일 전환 확인",
    "portal_practice_revert": "배포 중인 상태에서 R9.8로 복귀 후 연습 파일 접근 차단 확인",
    "portal_practice_rollback": "R10.4 복귀 후 연습 ZIP 배포·수령·중단과 기존 점수 유지 확인",
    "precheck_lesson": "문법 오류 답안의 점수, 교수자용 예시와 학생 접근 제한 확인",
    "precheck_transition": "R10.4에서 R10.8로 문법 점검 예시를 추가하는 갱신 경로 확인",
    "precheck_revert": "R10.4 복귀 후 문법 점검 예시 경로 해제와 기존 원본·점수 유지 확인",
    "table_authoring": "교수자 표 입력 도구와 HTTPS 저장, 학생 미리보기와 채점 자료 확인",
    "table_transition": "R10.8과 R10.10 사이의 갱신 경로 확인",
    "table_revert": "R10.8 복귀 후 표 입력 도구 해제와 초안·공개 범위·채점 자료 유지 확인",
}
FIELDS = set("schema synthetic production_approved started_utc os arch python passed runs "
             "kit_sha256 runner_sha256 image_platform image_sha256".split())


def read(directory: Path, name: str, limit: int) -> bytes:
    path = directory / name
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError(f"Missing or invalid file: {name}")
    return path.read_bytes()


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate report field")
    return dict(pairs)


def validate(name, data, kit, runner, release="R8.2"):
    """Do not reuse evidence for a different version, scenario, or platform."""
    report = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    matrix, scenarios = TRIALS[release]
    cases = matrix[name]
    system = ("Darwin", "arm64") if name.startswith("mac-") else ("Ubuntu 24.04.5 LTS", "aarch64")
    keys = FIELDS | ({"previous_sha256"} if "upgrade" in cases else set())
    if (not isinstance(report, dict) or set(report) != keys
            or report["schema"] != "autograde.institution-rehearsal.v1"
            or report["synthetic"] is not True or report["production_approved"] is not False
            or report["passed"] is not True or (report["os"], report["arch"]) != system
            or report["kit_sha256"] != kit or report["runner_sha256"] != runner
            or report["image_platform"] != "linux/arm64"
            or (release in CLASSROOM_RELEASES | {"R8.4"} and report["image_sha256"] != R84_IMAGE)
            or ("upgrade" in cases and report["previous_sha256"] != PREVIOUS[release])
            or not all(isinstance(report[k], str) and re.fullmatch("[a-f0-9]{64}", report[k])
                       for k in keys if k.endswith("_sha256"))
            or not isinstance(report["python"], str) or not re.fullmatch(r"3\.12\.[0-9]{1,3}", report["python"])
            or not isinstance(report["started_utc"], str)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)", report["started_utc"])
            or not isinstance(report["runs"], list) or len(report["runs"]) != len(cases)):
        raise ValueError(f"Unexpected trial report: {name}")
    datetime.fromisoformat(report["started_utc"])
    for case, run in zip(cases, report["runs"], strict=True):
        expected = scenarios[case][1].split()
        if (not isinstance(run, dict) or set(run) != {"scenario", "passed", "checks", "seconds"}
                or run["scenario"] != case or run["passed"] is not True
                or type(run["seconds"]) not in (float, int) or not 0 < run["seconds"] <= 1810
                or not isinstance(run["checks"], dict) or set(run["checks"]) != set(expected)
                or not all(run["checks"][k] is True for k in expected)):
            raise ValueError(f"Missing or failed trial: {case}")
    return report


def render(reports, kit, runner, release="R8.2", *, classrooms=None):
    rows = []
    labels = LABEL
    if release == "R10.10":
        labels = {**LABEL, "portal_practice_rollback": "R10.8 복귀 후 연습 ZIP 배포·수령·중단과 기존 점수 유지 확인"}
    for report in reports.values():
        os_name = "macOS" if report["os"] == "Darwin" else "Ubuntu 24.04.5"
        for run in report["runs"]:
            title, expected = TRIALS[release][1][run["scenario"]]
            items = "".join(f"<li>{escape(labels[k])}</li>" for k in expected.split())
            count = len(run["checks"])
            rows.append(f'<details><summary><span>{os_name}</span><strong>{title}</strong>'
                        f'<span class="ok">{count} / {count} 통과</span></summary><ul>{items}</ul></details>')
    dates = [datetime.fromisoformat(r["started_utc"]).astimezone(timezone(timedelta(hours=9))).date()
             for r in reports.values()]
    date = str(max(dates)) if min(dates) == max(dates) else f"{min(dates)} – {max(dates)}"
    page = (HERE / "python_evaluation.html").read_text("utf-8")
    if release in REVIEWED_FILES:
        variant = {"R9.5": "r95", "R10.4": "r104", "R10.8": "r108", "R10.10": "r1010"}.get(release, "r83")
        page = page.partition("<header>")[0] + (HERE / f"python_evaluation_{variant}.body.html").read_text("utf-8")
    previous = {"R10.10": "R10.8", "R10.8": "R10.4", "R10.4": "R9.8", "R9.5": "R9.3", "R9.0": "R8.9",
                "R8.9": "R8.6", "R8.6": "R8.5", "R8.5": "R8.4", "R8.4": "R8.3"}.get(release, "R8.2")
    timings = []
    if release in {"R10.8", "R10.10"}:
        if not classrooms or set(classrooms) != {"ubuntu", "mac"}:
            raise ValueError("Both classroom results are required for the timing summary")
        third = ("문법 점검 예시 열기", "실행 전 점검에서 멈춘 답안이 있으면 교수자가 별도 탭에서 "
                 "콜론, 들여쓰기, 괄호, 제출 파일을 설명할 수 있습니다.")
        for key, title in (("ubuntu", "Ubuntu"), ("mac", "Mac")):
            metrics = classrooms[key]["runs"][0]["capacity"]
            timings.append(
                f'<tr><th scope="row">{title}<small>{metrics["students"]}명 · 제출 {metrics["submissions"]}건</small></th>'
                f'<td>{metrics["first_result_seconds"]["p95"]:.3f}초</td>'
                f'<td>{metrics["final_result_seconds"]["p95"]:.3f}초</td></tr>')
    elif release == "R10.4":
        third = ("학생 포털에서 연습", "교수자가 허용한 동안에만 수강생이 과제별 연습 ZIP을 받았습니다. "
                 "다운로드 전후에 공식 제출과 점수가 유지됐습니다.")
    elif release == "R9.5":
        third = ("복귀 후 기록", "R9.3에서는 이전 검토 화면이 열립니다. 네 번의 제출 코드와 점수를 확인했고 "
                 "학생 계정은 교수자 화면을 열 수 없었습니다.")
    elif release == "R9.0":
        third = ("첫 제출 전 연습", "교수자 화면에서는 IDE용 공개 예제만 열렸습니다. "
                 "R8.9로 복귀한 뒤에는 연습 화면이 닫히고 R9.0의 검증 기록이 남았습니다.")
    elif release == "R8.9":
        third = ("수업 시작", "신규 설치에서 분반 링크의 수령 요청을 로그인 한도와 분리했습니다. "
                 "기존 서버의 Nginx 설정은 그대로 유지되며 담당자의 검토와 적용이 필요합니다.")
    elif release == "R8.6":
        third = ("수업 설명 화면", "교수자 탭에 공개 연습 입력 31과 예상 출력 500이 보였습니다. "
                 "비공개 테스트는 평가 요소·힌트만 표시하고 학생 계정의 탭 접근은 거부했습니다.")
    elif release in ("R8.4", "R8.5"):
        third = ("성적 공개 취소", "성적을 숨기기 전의 백업은 복원을 차단했습니다. 최신 백업으로 복원한 뒤에도 학생에게 해당 점수가 보이지 않았습니다.")
    else:
        third = ("수업 전 연결 확인", "곧 만료될 시험용 인증서를 사용해 운영 화면과 점검 명령에서 포털과 채점 API 경고를 확인했습니다.")
    return Template(page).substitute(rows="\n".join(rows), date=date, kit=kit, runner=runner,
                                    release=release, previous=previous, title=third[0], detail=third[1],
                                    count=len(rows), timings="".join(timings), public=R83_DIGESTS[PUBLIC]).encode("utf-8")


def link_reports(files: dict[str, bytes], seats: dict[str, int]) -> None:
    """Link only the self-contained evaluation ZIP. Standalone trial reports have no siblings."""
    reports = {"Python-Readiness.html": "설치·복귀", "ubuntu-class.html": f'Ubuntu {seats["ubuntu"]}명',
               "mac-class.html": f'Mac {seats["mac"]}명'}
    css = b"""<style>
.reports{max-width:1024px;margin:auto;display:flex;justify-content:flex-start;align-items:stretch;
min-height:44px;gap:10px;padding:0 30px;font-size:14px;font-weight:650}
.reports a,.reports span{display:flex;align-items:center;justify-content:center;padding:8px 12px;
min-height:44px;color:var(--sub);text-decoration:none;border-bottom:3px solid transparent}
.reports span,.reports a:hover{color:var(--accent,var(--blue));border-color:currentColor}
.reports a:focus-visible{outline:3px solid var(--accent,var(--blue));outline-offset:-4px}
@media(max-width:560px){.reports{display:grid;grid-template-columns:repeat(3,1fr);
padding:0 8px;gap:2px;font-size:13px}.reports a,.reports span{padding-inline:1px;text-align:center}}
@media screen and (prefers-color-scheme:dark){
 :root{--ink:#f1f5fc;--sub:#b8c6dc;--line:#354358;--blue:#aecaff;--teal:#82eac8}
 body{background:#101722}header,article,.panel{background:#1b2534}mark{background:#194eba}
 .ok{background:#103f37}.score span{color:var(--sub)}thead{background:#21365b;color:var(--ink)}
 .chart div{background:#536a92}.chart i{background:#a9c9ff}.retry{background:#503915;color:#ffdd99}
}
@media print{.reports{display:none}}
</style>"""
    for name in reports:
        page = files[name]
        if page.count(b"<header>") != 1 or page.count(b"</header>") != 1:
            raise ValueError("Unexpected evaluation report layout")
        links = "".join(f'<span aria-current="page">{title}</span>' if target == name else
                        f'<a href="{target}">{title}</a>' for target, title in reports.items())
        menu = f'<nav class="reports" aria-label="기관 시험 보고서">{links}</nav>'.encode()
        files[name] = page.replace(b"<header>", css + b"<header>").replace(b"</header>", menu + b"</header>")


def build(source: Path, output: Path, release="R8.2") -> dict:
    if release not in TRIALS:
        raise ValueError("Unknown evaluation release")
    source, output = source.absolute(), output.absolute()
    if (source.resolve() != source or output.parent.resolve() != output.parent
            or output.suffix != ".zip" or os.path.lexists(output)):
        raise ValueError("Choose original paths and a new .zip output")
    files = {KIT: read(source, KIT, 64 << 20), RUNNER: read(source, RUNNER, 4 << 20)}
    for name, digest in REVIEWED_FILES.get(release, {}).items():
        if name not in files:
            files[name] = read(source, name, (1 if name in {PUBLIC, PREPARE} else 60) << 20)
        if sha256(files[name]).hexdigest() != digest:
            raise ValueError(f"Unreviewed {release} file: {name}")
    kit, runner = (sha256(files[k]).hexdigest() for k in (KIT, RUNNER))
    reports = {}
    for name in TRIALS[release][0]:
        files[name] = read(source, name, 32 << 10)
        reports[name] = validate(name, files[name], kit, runner, release)
    if ("ubuntu-source.json" in reports
            and reports["ubuntu-source.json"]["image_sha256"] != reports["ubuntu-recover.json"]["image_sha256"]):
        raise ValueError("Different images in the two handover reports")
    classrooms, seats = {}, {}
    if release in CLASSROOM_RELEASES:
        capacity = runpy.run_path(str(HERE / "render_python_capacity.py"))
        if release != "R8.5" and capacity["RELEASES"].get(kit) != (release, runner):
            raise ValueError("Unverified classroom release or test runner")
        seats = {"mac": 40 if release in {"R10.4", "R10.8", "R10.10"} else 60, "ubuntu": 40}
        for system, count in seats.items():
            key = system + "-class"
            data = read(source, key + ".json", 32 << 10)
            report, metrics, _ = capacity["validate"](data, kit, runner)
            other = reports[system + "-switch.json"]
            if (metrics["students"] != count or any(report[field] != other[field] for field in (
                    "os", "arch", "image_sha256", "image_platform", "python"))):
                raise ValueError("Unexpected classroom host, image or student count")
            classrooms[system] = report
            files[key + ".json"] = data
            files[key + ".html"] = capacity["render"](data, kit, runner)
    files["Python-Readiness.html"] = render(reports, kit, runner, release, classrooms=classrooms)
    if release in {"R8.9", "R9.0", "R9.5", "R10.4", "R10.8", "R10.10"}:
        link_reports(files, seats)
    suffix = "" if release == "R8.2" else "_" + release.lower().replace(".", "")
    files["README.md"] = (HERE / f"python_evaluation{suffix}.md").read_bytes()
    if release in {"R9.0", "R9.5", "R10.4", "R10.8", "R10.10"}:
        # Keep the commands in the operator's copy tied to the exact reviewed binaries.
        guide = files["README.md"].decode()
        values = {"{{KIT_SHA256}}": kit, "{{RUNNER_SHA256}}": runner, "{{PREVIOUS_SHA256}}": PREVIOUS[release]}
        if release == "R10.10":
            values["{{PREPARE_SHA256}}"] = sha256(files[PREPARE]).hexdigest()
            values["{{VERIFIED_FILES}}"] = str(len(files))
        if release in {"R10.8", "R10.10"}:
            fresh, upgrade = reports["mac-switch.json"]["runs"]
            values.update({
                "{{FRESH_CHECKS}}": str(len(fresh["checks"])),
                "{{UPGRADE_CHECKS}}": str(len(upgrade["checks"])),
                "{{CLASS_CHECKS}}": str(len(classrooms["mac"]["runs"][0]["checks"])),
                "{{CLASS_SIZE}}": str(classrooms["mac"]["runs"][0]["capacity"]["students"]),
            })
        for tag, value in values.items():
            if tag not in guide:
                raise ValueError(f"Missing evaluation guide field: {tag}")
            guide = guide.replace(tag, value)
        if "{{" in guide:
            raise ValueError("Unresolved evaluation guide field")
        files["README.md"] = guide.encode()
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name, data in sorted(files.items())).encode("ascii")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, contents in sorted(files.items()):
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(info, contents)
    payload = buffer.getvalue()
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as stage:
        temp = Path(stage) / "bundle.zip"
        temp.write_bytes(payload)
        temp.chmod(0o600)
        os.link(temp, output)
    return {"sha256": sha256(payload).hexdigest(), "files": len(files), "production_approved": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--release", choices=TRIALS, default="R8.2")
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output, args.release)))
