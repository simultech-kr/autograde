"""Offline .51 ↔ .52 instructions using the reviewed operations guide and commands."""
from . import guide, menu_release, ops_guide
from ..build_web_maintenance import replace_once

ARCHIVE = f"Autograde-Portal-Update-{menu_release.VERSION}.zip"
MENU = ("상단에서 분반을 바꿔도 왼쪽 메뉴 순서와 아이콘 위치가 유지되는지 확인합니다. "
        "좁은 화면에서는 ‘수업 메뉴’를 펼치세요. Tab으로 ‘본문으로 이동’을 선택하고 Enter를 누릅니다.")
READINESS = "관리자와 함께 서버·실습실 운영 → 준비 상태 점검에서 포털, 채점 작업자와 백업을 확인합니다."


def render(name: str) -> str:
    # The prior release is immutable. Both sides now have complete-file backups.
    text = replace_once(ops_guide.render(name), guide.PORTAL, MENU)
    text = replace_once(text, ops_guide.READINESS, READINESS)
    if name != "handoff.html":
        text = replace_once(text, "수업 준비 점검과 백업 검증을 개선합니다.",
                            "상단과 왼쪽 메뉴의 순서와 정렬을 통일합니다.")
        text = replace_once(text, ops_guide.INCOMPLETE,
                            "파일 대조가 실패하면 서버를 중지한 채 접근 권한과 누락 원인을 확인하세요. "
                            "수업 파일을 지우거나 이름을 바꿔 검사를 통과시키지 마세요.")
        text = replace_once(text, ops_guide.LIMITS,
                            "복귀 직전 백업을 보존하고 복귀 후 백업에는 새 보호 폴더를 사용하세요.")
    if name == "README.md":
        text = replace_once(text, "신규 시험 설치는 별도 설치 파일의 START-HERE.md를 따르세요.",
                            "신규 시험 설치는 별도 통합 설치 ZIP의 `START.html`을 여세요.")
        text = replace_once(text, "기존 판의 백업만 있으면 파기 이력을 대조할 수 없다는 경고가 나올 수 있습니다. "
                            "파기 이력을 지우지 말고 새 판에서 백업하세요.",
                            "갱신 전과 후의 백업을 서로 다른 보호 폴더에 보관하세요.")
        text = text.replace(" .51", " .52").replace(" .50", " .51")
    elif name == "START.html":
        text = replace_once(text, "복귀 중 <code>previous-restored</code>가 나오면 R10.49.51이 유지됩니다.",
                            "<code>previous-restored</code>가 나오면 갱신 중에는 R10.49.50, "
                            "복귀 중에는 R10.49.51이 유지됩니다.")
    return text.replace("R10.49.51", menu_release.VERSION).replace("R10.49.50", "R10.49.51")
