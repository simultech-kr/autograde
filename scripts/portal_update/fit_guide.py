"""One reviewed document template for consecutive institutional updates.

Generating a guide never registers a release or changes the switcher's allowlist.
"""
from dataclasses import dataclass
from hashlib import sha256
import re

from . import access_guide
from ..build_web_maintenance import replace_once


# Freeze the last complete operator guide instead of chaining replacements
# against each subsequent edition. Changes to its instructions require review.
PINS = {
    "README.md": "9a2aa967c9b19d56a25aa34f052b0d195f5af6abfcaf93184c65472012f41dc7",
    "START.html": "0afc52c53da7f97e71c2a2a1f7f49170b93d3669914bda5a846b60cb3e0f1cf3",
    "handoff.html": "f7028c51195b9470b9e1de1772ee884acc7c9519f1de9c3ced1c7bb807b8571a",
}
EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
TARGETS = {"macos-arm64": "Mac ARM64", "ubuntu-amd64": "Ubuntu AMD64", "ubuntu-arm64": "Ubuntu ARM64"}
SUMMARY = "권한 확인 중 메뉴 자리를 유지하고 휴대폰에서 긴 수업명의 줄바꿈을 개선합니다."


def _labels(values, choices):
    if not values or len(values) != len(set(values)) or any(key not in choices for key in values):
        raise ValueError("설치판과 기종을 확인하세요.")
    return " · ".join(choices[k] for k in values)


@dataclass(frozen=True)
class UpdateGuide:
    end: int
    summary: str
    checkpoint: str = "변경된 화면을 열고 작업한 뒤 원래 화면으로 돌아가 내용을 확인하세요."
    editions: tuple[str, ...] = tuple(EDITIONS)
    targets: tuple[str, ...] = tuple(TARGETS)

    def __post_init__(self):
        if type(self.end) is not int or not 54 <= self.end <= 99:
            raise ValueError("지원하는 연속 갱신 버전을 확인하세요.")
        for text in (self.summary, self.checkpoint):
            # Only short copy is inserted into HTML, Markdown and the printable
            # handoff. No markup, multiple lines or handoff tokens are allowed.
            if (not isinstance(text, str) or not text.strip() or len(text) > 220 or
                    not text.isprintable() or re.search(r"[<>&\[\]`*_\\]", text)):
                raise ValueError("변경 요약과 점검 항목은 한 줄의 일반 문장으로 작성하세요.")
        _labels(self.editions, EDITIONS)
        _labels(self.targets, TARGETS)

    @property
    def ARCHIVE(self):
        return f"Autograde-Portal-Update-R10.49.{self.end}.zip"

    def render(self, name):
        if name not in PINS:
            raise ValueError("갱신 안내 파일을 확인하세요.")
        text = access_guide.render(name)
        if sha256(text.encode()).hexdigest() != PINS[name]:
            raise ValueError("기준 갱신 안내 원본을 확인하세요.")
        # Bind major and shorthand references before inserting release-specific
        # text. Never replace digits in checksums, scripts, counts or dates.
        versions = {"52": self.end - 1, "53": self.end}
        text = re.sub(r"(R10\.49\.|(?<=\s)\.)(52|53)(?!\d)",
                      lambda m: m[1] + str(versions[m[2]]), text)
        text = replace_once(text, access_guide.MENU, self.checkpoint)
        if name == "handoff.html":
            return text
        editions = _labels(self.editions, EDITIONS)
        targets = _labels(self.targets, TARGETS)
        scope = f"적용 범위 · {editions} / {targets}"
        if name == "README.md":
            text = replace_once(text, SUMMARY, self.summary)
            text = replace_once(text, "표준판 또는 Google 연동판", editions)
            return replace_once(text, "기관 시험용 **", scope + "\n\n기관 시험용 **")
        if len(self.editions) == 1:
            text = replace_once(text, "표준판은 표준판으로, Google 연동판은 Google 연동판으로만 갱신합니다.",
                                f"설치판이 {editions}인 경우에만 같은 판으로 갱신합니다.")
        text = replace_once(text, "기존 수업·자료·성적을 유지하면서 " + SUMMARY,
                            self.summary + "</p>\n<p class=\"small\">" + scope)
        text = replace_once(text, f"복귀 중에는 R10.49.{self.end}이 유지됩니다.",
                            f"복귀 중에는 R10.49.{self.end} 버전이 유지됩니다.")
        return replace_once(text, f"대상 R10.49.{self.end - 1}을 확인하세요.",
                            f"대상 R10.49.{self.end - 1} 표시를 확인하세요.")


MENU = ("교수자 화면에서 ‘수업 설정’을 열어 왼쪽 메뉴의 선택 표시를 확인하세요. "
        "학생 화면에서 긴 수업명의 실습 과제, 학습 자료, 내 점수 탭 위치가 같은지 확인하세요. "
        "자료를 검색하고 내 점수에서 뒤로 가면 검색어와 페이지가 유지되어야 합니다. "
        "Tab과 Enter로 본문으로 이동하세요.")
GUIDE = UpdateGuide(54, "학생 수업 탭과 교수자 메뉴의 위치를 맞추고 자료 검색 복귀 시 중복 요청을 막습니다.", MENU)
ARCHIVE = GUIDE.ARCHIVE
render = GUIDE.render
