"""Operator and teaching checks for the .58 ↔ .59 classroom update."""
from .fit_guide import UpdateGuide
from .start_guide import render_course


MENU = ("모의 학생의 수강 신청과 명단을 연결한 뒤 내 수업에서 해당 분반이 열리는지 확인하세요. "
        "내 점수에서 이번 제출과 이전 최고점을 대조하세요. 채점 중에는 같은 답안을 다시 보낼 필요가 없습니다. "
        "수동 공개나 마감 후 공개 과제는 공개 전까지 이번 점수가 보이지 않아야 합니다.")
GUIDE = UpdateGuide(59, "학생이 수강 승인과 채점 진행을 확인하고 관리자가 채점 지연과 공개 대기를 구분할 수 있습니다.", MENU)
ARCHIVE = GUIDE.ARCHIVE
PROBE = ("이전 포털 탭을 모두 닫고 새로 로그인하세요. 관리자 계정의 서버·실습실 운영 → 채점 현황에서 "
         "작업자 부족과 동시 채점 한도 사용 중을 구분하세요. 학생이 내 점수에서 선택한 과제의 채점이 1분을 넘기면 "
         "접수 후 2분까지 채점 중에는 1초, 대기 중에는 3초마다 갱신됩니다. "
         "직전 판으로 복귀하면 접수 후 1분부터 15초마다 갱신됩니다.")


def render(name):
    return render_course(name, GUIDE, PROBE, "수강 승인과 점수 확인")
