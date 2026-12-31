"""Deployment and handoff checks for personal faculty sessions."""
from .fit_guide import UpdateGuide
from .start_guide import render_course


MENU = ("개인 교수자 계정으로 시험 분반과 실습 교실을 두 탭에서 여세요. 저장을 마치고 상단 계정·포털 → 로그아웃을 누르세요. "
        "다른 탭으로 돌아갔을 때 성적과 학생 상세가 보이지 않는지 확인하세요. 연결이 끊기면 다시 연결해 로그아웃을 마치세요.")
GUIDE = UpdateGuide(57, "교수자 상단 메뉴에서 바로 로그아웃하고 공용 PC의 다른 탭에서도 로그인 상태를 확인합니다.", MENU)
ARCHIVE = GUIDE.ARCHIVE
PROBE = ("기존 탭은 모두 닫고 새로 로그인하세요. 자동 갱신 중에도 직접 조작하지 않으면 30분 뒤 만료됩니다. "
         "계속 수업할 때는 만료 안내에서 계속 사용을 누르세요. 이전 판으로 복귀했다면 내 계정·로그아웃에서 로그아웃하세요.")


def render(name):
    return render_course(name, GUIDE, PROBE, "교수자 로그아웃과 좌석 교대")
