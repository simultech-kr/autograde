"""Field checks for the .61 to .62 internal portal update."""
from .fit_guide import UpdateGuide
from .start_guide import render_course
from ..build_web_maintenance import replace_once

LIMITS = ("기존 R10.49.61 기관 시험 설치에서만 사용하세요. Git 파일럿과 운영 서버에는 적용하지 마세요. "
          "미서명 내부 시험본으로 판매와 외부 배포는 승인 전입니다. 이 ZIP에는 실습용 정답이 들어 있습니다. "
          "수업 데이터는 별도로 백업하고 .61 원본과 함께 보관하세요.")
TOOLS = ("이 ZIP에는 신규 설치 및 재해 복구용 매체가 없습니다. .62에서는 이 안내의 deploy.py로 기동과 상태를 확인하고 "
         "동봉한 classroom.py로 백업과 복원 연습을 진행하세요. .61용 Autograde-Operate.pyz는 .61에서만 사용하세요.")
MENU = ("Python 웹 제출 후 자동 조회 안내가 보이면 과제 탭을 열어 두세요. 접수번호를 한 번 조회하며 답안은 다시 보내지 않습니다. "
        "확인되지 않으면 대기 안내가 끝난 뒤 ‘접수번호만 조회’를 누르세요. 마감 시간은 그대로입니다.")
GUIDE = UpdateGuide(62, "웹 답안 요청이 몰릴 때 대기 시간을 조정하고, 제출 응답이 끊겼을 때 접수번호 확인을 돕습니다.", MENU)
ARCHIVE = GUIDE.ARCHIVE
PROBE = ("관리자가 서버·실습실 운영 → 웹·IDE 요청 처리에서 ‘웹 답안 요청’을 확인합니다. "
         "ASGI 서버에서 대기나 오류가 관찰된 경우에 표시됩니다. 제출과 조회 등을 합한 누적 요청 수입니다. "
         "제출 학생 수는 과제별 제출 현황에서 확인하세요.")
BACKUP = ("갱신과 복귀 모두 IDE 저장본과 확장 배포 이력도 대조합니다. "
          "불일치하면 서버를 중지한 채 원본과 최신 백업을 보존하세요.")
RETURN = ("복귀 후에는 자동 조회와 웹 답안 요청 세부 집계가 제공되지 않습니다. "
          "제출 응답이 끊기면 ‘접수번호만 조회’를 눌러 확인하세요.")


def render(name):
    text = render_course(name, GUIDE, PROBE, "웹 제출 접수 확인")
    if name == "START.html":
        title = "<h1>수업 포털 업데이트</h1>"
        text = replace_once(text, title, title + '\n<div class="warning">' + LIMITS + '</div>')
        text = replace_once(text, "백업 폴더는 담당자만 열 수 있도록 관리하세요.",
                            BACKUP + " 백업 폴더는 담당자만 열 수 있도록 관리하세요. " + TOOLS)
        return replace_once(text, "새로 설치한 R10.49.62에는 복귀할 프로그램이 없습니다.", RETURN)
    if name == "README.md":
        text = replace_once(text, "신규 시험 설치는 별도 통합 설치 ZIP의 `START.html`을 여세요.",
                            "신규 시험은 .61 통합 설치 ZIP의 `START.html`부터 시작하세요.")
        text = replace_once(text, "## 작업 전", f"## 작업 전\n\n{LIMITS}\n\n{TOOLS}\n\n{BACKUP}")
        return replace_once(text, "## 프로그램만 이전 판으로 복귀", "## 프로그램만 이전 판으로 복귀\n\n" + RETURN)
    return text
