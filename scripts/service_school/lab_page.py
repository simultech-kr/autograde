"""Offline acceptance of a newly installed, school-issued evaluation server."""
import json
from pathlib import Path

from scripts import build_service_lab_tools as tools
from scripts.field_review.desk_site import _hash, _once
from scripts.qa_files import _read, _require
from scripts.service_lab import page as template
from scripts.service_school import distribution as intake

RELEASE = intake.RELEASE
ERROR = "학교 수령 명세와 최초 설치판의 서버·좌석 점검기 지문을 확인하세요."
TASKS = {
    "attachment": ["연습 ZIP 수신", "시험 학생 두 명이 각자 포털에서 같은 과제의 연습 ZIP을 받았습니다. "
                   "새 폴더에 압축을 풀고 시작 코드와 공개 예제를 열어 봤습니다."],
    "unresolved": ["중단된 채점 확인", "관리자와 교수자가 시험 분반의 미해결 건이 없음을 확인했습니다. "
                   "복구한 경우 원래 접수 시각과 제출 횟수가 유지되고 공개 설정에 따라 결과가 보입니다."],
}


def _config():
    # The receipt covers three signatures. The fourth belongs to the status
    # response, which School-Intake verifies before publishing either file.
    raw = _read(intake.INDEX, 32 << 10)
    _require(intake.digest(raw) == intake.INDEX_SHA, ERROR)
    index = json.loads(raw)
    profile = index["profile"]
    pins = profile["entries"]
    _require(index["release"] == RELEASE == tools.RELEASE == "81c570880dc0"
             and index["tool_sha256"] == intake.PIN
             and pins["Lab.pyz"] == tools.LAB_PIN and pins["Seat.pyz"] == tools.SEAT_PIN
             and profile["images"] == intake.kit.school_grader.IMAGES
             and tools.PREPARED_COUNTS == {"standard": 507, "google": 508}, ERROR)
    return dict(lab=pins["Lab.pyz"], seat=pins["Seat.pyz"], receiver=intake.PIN,
                images=profile["images"], manifests={k: pin[:16] for k, pin in tools.MANIFESTS.items()})


def render(media: Path) -> bytes:
    """Reuse the digest-checked school wizard, including the two separate timers."""
    original = template.previous(media)
    line, = (s for s in original.splitlines() if s.startswith("const cfg = "))
    body = _once(original, line, "const cfg = " + json.dumps(_config(), sort_keys=True) + ";")
    tasks = json.dumps(list(TASKS.values()), ensure_ascii=False)
    for old, new in (
        (f'const version = "{template.PREVIOUS}";', f'const version = "{RELEASE}";'),
        ("학생별 마감판 " + template.PREVIOUS, "학교 최초 설치판 " + RELEASE),
        ('r.edition==="standard"?505:506', 'r.edition==="standard"?507:508'),
        ("전산 담당자와 교수자가 함께 진행합니다.", f"학교 최초 설치판 {RELEASE} · 전산 담당자와 교수자가 함께 확인합니다."),
        ("파일을 열면 서버 기종과 설치판을 자동으로 선택합니다.",
         "수령 도구로 서명을 확인한 최신 자료를 사용하세요. 취소·교체 통지를 받았다면 여기서 멈추세요."),
        ("여기서는 수령 도구가 확인한 발급 당시 상태를 대조합니다. 변경이 의심되면 새로 확인하세요. 서명 확인은 설치 안내의 학교 수령 절차에서 진행합니다.",
         "수령 도구에서 자료 서명 3개와 상태 응답 서명 1개를 확인합니다. 이 화면은 응답 이후의 변경을 알 수 없습니다. "
         "상태가 불확실하면 작업 폴더에서 <code>python3.12 -ISB tool/School-Intake.pyz --new</code>로 새 요청을 만드세요."),
        ('"발급 당시 유효 · "+time(r.issued_at)', '"응답 당시 유효 · "+r.issued_at+" (UTC)"'),
        ("갱신이 중단됐다면 서버를 중지하고 갱신 도구의 recover-upgrade 절차를 확인하세요.",
         "설치 작업이 끝나면 verified/classroom/school/START.html의 ‘설치 중단 점검’을 따르세요."),
        ("설치나 갱신이 끝난 뒤", "설치 작업이 끝난 뒤"),
        ("설치·갱신·복구 작업", "설치·복구 작업"),
        ("‘결과 파일도 저장’을 선택해 다시 점검하세요.", "이 화면의 명령으로 새 결과 폴더에 다시 점검하세요."),
        ("별도 시험 경로에서 백업 복원 연습을 마치고 제출물과 성적표를 대조했습니다.",
         "최신 백업을 검증하고 별도 시험 경로에 복원했습니다. 원본과 접수 건수, 제출물, 보고서 이력과 성적표가 일치합니다."),
        ('"restore","google"', '"restore","attachment","unresolved","google"'),
        ('if (edition==="google") practice.push', f'practice.push(...{tasks});\n    if (edition==="google") practice.push'),
        ('edition==="google"?15:14', 'edition==="google"?17:16'),
        ('14:"외부 계정 연동"', '14:"파일 수신과 채점 복구",16:"외부 계정 연동"'),
        ('<div id="practice"></div>', '<div id="practice"></div>\n  <details><summary>연습 ZIP이나 채점이 중단된 경우</summary>\n'
         '    <p>연습 ZIP 수신이 계속 끊기면 마지막 요청 ID와 시각을 관리자에게 알려 주세요. '
         '관리자는 서버·실습실 운영에서 웹 첨부파일 전송 기록을 확인합니다.</p>\n'
         '    <p>접수증이 있으면 재제출하지 마세요. 관리자가 이전 작업 종료와 채점기 정상 작동을 확인한 뒤 '
         '교수자가 수업 개요 → 중단된 채점 확인에서 원래 답안을 대조하고 한 번만 복구합니다. '
         '결과를 확인하기 전까지 해당 항목은 비워 두세요.</p>\n  </details>'),
        ("설치 폴더 경로를 입력하고", "설치 폴더의 절대 경로를 입력하고"),
        ("학번이나 비밀번호는 사용하지 않습니다.", "수령 자료, 로그인 정보와 관리자 진단 파일은 좌석에 복사하지 마세요."),
        ("서로 다른 컴퓨터에서 실행했습니다.", "서로 다른 실물 PC에서 실행했습니다. 모의 좌석은 제외했습니다."),
        ('"서버 내부·HTTPS 각 8/8', 'version+" · "+names[edition]+" · "+targets[receipt.target], "서버 내부·HTTPS 각 8/8'),
    ):
        body = _once(body, old, new)
    body = _once(body, _hash(original, "script"), _hash(body, "script"))
    _require(template.PREVIOUS not in body and "recover-upgrade" not in body
             and body.count("<script>") == body.count("</script>") == 1
             and 'r.release===version && r.action==="prepare"' in body and 'r.release === version' in body, ERROR)
    return body.encode()
