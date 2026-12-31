"""Instructor checks and operator guidance for the update-only trial."""
from .fit_guide import UpdateGuide
from .start_guide import render_course
from ..build_web_maintenance import replace_once

LIMITS = ("R10.49.61은 갱신 전용 내부 시험판입니다. 원본 .60 설치 파일과 갱신 전 백업을 보관하세요. "
          "이 판에는 신규 설치 및 재해 복구용 통합 매체가 없습니다. .60용 Autograde-Operate.pyz는 "
          ".61에서 작동하지 않습니다. 기동·상태 확인에는 이 안내의 deploy.py를, 백업과 복원 연습에는 "
          "이 ZIP의 classroom.py를 사용하세요. .60으로 복귀한 뒤에만 .60 운영 도구를 다시 사용하세요.")

MENU = ("분반 홈에서 수업 시작 전 확인할 항목을 열어 보세요. 모의 학생의 실습 보고서를 작성하고 "
        "저장한 뒤 다시 열어 보세요. 학생이 IDE에서 저장한 코드와 공식 제출 결과를 따로 확인하세요.")
GUIDE = UpdateGuide(61, "내부 시험용 갱신입니다. 수업 시작 점검과 보고서 편집을 개선하고 IDE 저장본과 확장 배포 이력을 백업과 대조합니다.", MENU)
ARCHIVE = GUIDE.ARCHIVE
PROBE = ("먼저 기존 과제로 갱신과 복귀를 시험하세요. 새 채점 규칙을 쓰는 과제는 검증 중인 초안도 .60 복귀를 막을 수 있습니다. "
         "복귀가 거부되면 과제나 제출물을 삭제하지 말고 .61을 유지하세요. "
         "모의 수업에서 IDE 저장본과 승인된 확장 목록을 확인하세요. IDE 이력은 갱신 시 새 버전을 적용한 뒤, "
         "복귀 시 이전 버전으로 되돌리기 전에 검사합니다. 검사에 실패하면 저장본과 확장 원본을 보존하고 "
         "운영 화면에서 백업 상태를 확인하세요. 복귀한 .60의 복원 점검에는 이 두 검사가 없습니다.")


def render(name):
    text = render_course(name, GUIDE, PROBE, "수업 시작과 IDE 저장본 확인")
    if name == "START.html":
        title = "<h1>수업 포털 업데이트</h1>"
        return replace_once(text, title, title + '\n<div class="warning">' + LIMITS + '</div>')
    if name == "README.md":
        text = replace_once(text, "신규 시험 설치는 별도 통합 설치 ZIP의 `START.html`을 여세요.",
                            "신규 시험은 .60 통합 설치 ZIP의 `START.html`부터 시작하세요.")
        return replace_once(text, "## 작업 전", "## 작업 전\n\n" + LIMITS)
    return text
