"""Carry the reviewed menu-release instructions forward for a web-only update."""
from hashlib import sha256
import re

from . import access_release, menu_guide
from ..build_web_maintenance import replace_once


ARCHIVE = f"Autograde-Portal-Update-{access_release.VERSION}.zip"
MENU = ("제출·채점 현황과 실습 교실을 열고 뒤로 이동합니다. 권한을 확인하는 동안 "
        "이전 계정의 이름과 수업 메뉴가 보이지 않고 본문이 움직이지 않는지 확인하세요. "
        "좁은 화면에서 긴 수업명과 제목이 겹치지 않는지 확인하세요. "
        "Tab으로 ‘본문으로 이동’을 선택하고 Enter를 누릅니다.")
PINS = {
    "README.md": "f1d18444c8c37505f7ca816a4dec77355733312cfb1fd4b7d2895d22d366bb16",
    "START.html": "98d704086c64400ab149977a746ad0f8e3b8d49d1545d82c6a7edf92d1466d60",
    "handoff.html": "b6eb1658dfb226510a251bccdf91e330a5dbf1d863f73465d708ad212a084663",
}


def render(name: str) -> str:
    text = menu_guide.render(name)
    if sha256(text.encode()).hexdigest() != PINS[name]:
        raise ValueError("이전 갱신 안내 자료의 원본을 확인하세요.")
    # Bind full release names and Korean short references in a single pass.
    # The scripts, checksums and dates in the source are not version fields.
    text = re.sub(r"(R10\.49\.|(?<=\s)\.)(51|52)(?!\d)",
                  lambda m: m[1] + str(int(m[2]) + 1), text)
    text = replace_once(text, menu_guide.MENU, MENU)
    if name != "handoff.html":
        text = replace_once(text, "상단과 왼쪽 메뉴의 순서와 정렬을 통일합니다.",
                            "권한 확인 중 메뉴 자리를 유지하고 휴대폰에서 긴 수업명의 줄바꿈을 개선합니다.")
    return text
