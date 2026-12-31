"""Operator instructions and faculty checks for the .54 to .55 account update."""
from .fit_guide import UpdateGuide
from ..build_web_maintenance import replace_once


MENU = ("교수자 로그인 화면을 두 탭에서 열고 한 탭에서 로그인하세요. 다른 탭을 새로 고쳐 같은 계정인지 확인하세요. "
        "관리자는 상단 계정·포털 → 교수자 계정 관리 → 관리 이력에서 담당 분반 기록을 확인하세요. "
        "Tab과 Enter로 메뉴와 조회 조건을 이동하세요.")
GUIDE = UpdateGuide(55, "교수자 로그인과 인증 재시도를 개선하고 담당 분반의 배정·회수 이력을 표시합니다.", MENU)
ARCHIVE = GUIDE.ARCHIVE

PROBE = ("갱신과 복귀 후에는 현재 설치판에 포함된 접속 점검 도구를 사용하세요. "
         "전환 전에 열었던 교수자 로그인 탭은 닫고 새로 여세요. "
         "R10.49.55에서는 로그인 양식과 로그인 세션의 쿠키가 분리됩니다. "
         "프록시가 로그인 성공 응답의 Set-Cookie 헤더 두 개와 각각의 경로를 그대로 전달하는지 확인하세요. "
         "쿠키 값은 기록하거나 공유하지 마세요.")


def render(name):
    text = GUIDE.render(name)
    if name == "README.md":
        text = replace_once(text, "`R10.49.55`을 확인한 뒤", "`R10.49.55`를 확인한 뒤")
        return replace_once(text, "## 모의 수업 확인", "## 모의 수업 확인\n\n" + PROBE)
    if name == "START.html":
        title = '<h2 id="step3"><span class="step">3</span>수업 재개</h2>'
        return replace_once(text, title, title + '\n<p class="small">' + PROBE + '</p>')
    return text
