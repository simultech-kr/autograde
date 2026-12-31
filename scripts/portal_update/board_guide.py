"""Acceptance tasks for grading visibility on an upgraded server."""
from .fit_guide import UpdateGuide
from .start_guide import render_course


MENU = ("관리자 상단에서 서버·실습실 운영을 여세요. 채점 현황, 수업 준비, 서버·백업, 실습실 기기를 "
        "오가며 메뉴 위치를 확인하세요. 기기를 검색한 뒤 채점 현황이 바뀌어도 검색어는 유지됩니다.")
GUIDE = UpdateGuide(58, "관리자가 채점 대기와 진행 시간을 확인하고, 학생은 과제·자료·점수 메뉴를 같은 위치에서 찾습니다.", MENU)
ARCHIVE = GUIDE.ARCHIVE
PROBE = ("학생의 내 수업에서 모의 과제를 열고 다시 제출하세요. 이번 점수와 이전 최고점을 대조하세요. "
         "관리자 현황은 약 15초마다 갱신됩니다. 갱신이 끊기면 연결을 확인한 뒤 현황 새로고침을 누르세요. "
         "이전 판으로 복귀하면 해당 판에서는 기기 목록만 자동으로 갱신됩니다.")


def render(name):
    return render_course(name, GUIDE, PROBE, "채점 상태와 학생 메뉴")
