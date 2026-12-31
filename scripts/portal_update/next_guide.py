"""R10.49.48 uses the same offline workflow as the previous portal update."""
from . import guide

ARCHIVE = "Autograde-Portal-Update-R10.49.48.zip"


def render(name):
    text = guide.render(name).replace("R10.49.47", "R10.49.48").replace("R10.49.46", "R10.49.47")
    if name == "README.md":
        text = text.replace(" .47", " .48").replace(" .46", " .47")
    if text.count(guide.PORTAL) != 1:
        raise ValueError("포털 전환 안내가 바뀌었습니다. 수업 전 확인 항목을 검토하세요.")
    return (text.replace(guide.PORTAL, guide.PORTAL + " 기관 관리자와 함께 서버·실습실 운영에서 준비 상태 점검을 실행하고 교수자·학생 포털을 확인합니다.")
            .replace("포털 메뉴를 갱신합니다.", "과제 관리 화면과 수업 시작 준비 점검을 갱신합니다."))
