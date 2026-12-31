"""Institutional acceptance and rollback checks for the .59 ↔ .60 update."""
from .fit_guide import UpdateGuide
from .start_guide import render_course

MENU = ("두 모의 학생이 한 좌석을 번갈아 사용하세요. 작성 중인 실습 보고서를 저장한 뒤 로그아웃하고 "
        "다음 학생에게 이전 과제와 점수가 보이지 않는지 확인하세요. "
        "과제 관리와 제출·채점 현황을 오갈 때 상단 분반 선택과 왼쪽 수업 메뉴의 위치를 대조하세요.")
GUIDE = UpdateGuide(60, "공용 PC의 계정 교대, 분반별 채점과 실습 보고서 복원 확인을 개선합니다.", MENU)
ARCHIVE = GUIDE.ARCHIVE
PROBE = ("관리자 화면에서 백업 이후 제출 건수와 분반별 채점 대기를 확인하세요. "
         "복원 연습은 분리된 장비에서 진행하고 보고서 수정 이력과 제출 코드를 함께 대조하세요. "
         "직전 판으로 돌아갈 때는 갱신 후 제출한 자료를 보존하고 공용 PC에서 이전 포털 탭을 모두 닫으세요.")


def render(name):
    return render_course(name, GUIDE, PROBE, "공용 좌석 교대와 수업 자료 복원")
