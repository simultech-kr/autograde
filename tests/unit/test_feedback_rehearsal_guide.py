"""Check the offline teaching guide without launching the classroom."""
from base64 import b64decode
from html import unescape
from pathlib import Path
import re
import runpy

import pytest


ROOT = Path(__file__).resolve().parents[2]
write_guide = runpy.run_path(str(ROOT / "tests/isolated/feedback_rehearsal_guide.py"))["write_guide"]
FIRST = ["desk-1366", "compose", "confirm", "student"]
EDITOR = ["guided-comparison", "guided-correction"]
LAST = ["followup-1366", "followup-comparison"]
PNG = b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize(("options", "images"), [
    ({}, FIRST + ["retry"]),
    ({"followup": True}, FIRST + ["retry"] + LAST),
    ({"guided": True}, FIRST + EDITOR + ["retry"]),
    ({"followup": True, "guided": True}, FIRST + EDITOR + ["retry"] + LAST),
])
def test_guide_uses_only_selected_screens_in_teaching_order(tmp_path, options, images):
    for name in images:
        (tmp_path / f"{name}.png").write_bytes(PNG + name.encode())
    output = tmp_path / "수업 시연 안내.html"
    write_guide(tmp_path, output, **options)
    page = output.read_text(encoding="utf-8")
    assert "<script" not in page and "default-src 'none'" in page
    anchors = [f"p{i}" for i in range(1, len(images) + 1)]
    assert re.findall(r'<a href="#(.*?)">', page) == anchors
    assert re.findall(r'<section id="(.*?)">', page) == anchors
    controls = [f"shot{i}" for i in range(1, len(images) + 1)]
    assert re.findall(r'aria-controls="(shot\d+)"', page) == controls
    assert re.findall(r'id="(shot\d+)"', page) == controls
    assert page.count('href="#steps"') == len(images) and page.count('id="steps"') == 1
    assert "실패 3명" in page and "종료하고 삭제" in page
    sources = re.findall(r'<img [^>]*src="(.*?)"', page)
    assert [b64decode(src.removeprefix("data:image/png;base64,"), validate=True)
            for src in sources] == [PNG + name.encode() for name in images]
    assert f"{len(images)} / {len(images)} ·" in page
    if not options.get("guided"):
        assert "서버 제출본으로 이어서 실습" not in page and "<code>" not in page
        return

    comparison, correction = page.split("</section>")[4:6]
    for label in ("과제로 돌아가기", "서버 제출본으로 이어서 실습", "교수자 피드백 보기", "입력 비교", "비교 실행"):
        assert label in comparison
    assert "40분 → 500원" in comparison and "41분 → 500원" in comparison
    assert "40분 → 500원" in correction and "41분 → 1,000원" in correction
    for label in ("공개 예제 3개", "예제 실행", "제출 전 확인하기", "이 코드로 공식 제출"):
        assert label in correction
    snippet = unescape(re.search(r"<code>(.*?)</code>", correction, re.S)[1])
    answers = ROOT / "src/autograde/workshops/python_bicycle/instructor"
    partial = (answers / "partial.py").read_text(encoding="utf-8")
    assert partial.replace("    return", snippet + "\n    return", 1) == (
        answers / "solution.py").read_text(encoding="utf-8")


def test_damaged_comparison_cannot_publish_a_partial_guide(tmp_path):
    for name in FIRST:
        (tmp_path / f"{name}.png").write_bytes(PNG)
    (tmp_path / "guided-comparison.png").write_bytes(b"invalid screenshot")
    output = tmp_path / "guide.html"
    with pytest.raises(ValueError, match="guided-comparison"):
        write_guide(tmp_path, output, followup=True, guided=True)
    assert not output.exists()


def test_combined_walkthrough_uses_the_new_lesson_only_after_feedback(tmp_path):
    second = tmp_path / "new"
    second.mkdir()
    for name in FIRST + EDITOR + ["retry"] + LAST:
        (tmp_path / f"{name}.png").write_bytes(PNG + name.encode())
    for name in ("studio", "prepared", "zip-review", "setup-ready", "lesson-1366"):
        (second / f"{name}.png").write_bytes(PNG + name.encode())
    target = tmp_path / "combined.html"
    write_guide(tmp_path, target, followup=True, guided=True, assignment=second)
    html = target.read_text(encoding="utf-8")
    assert html.count("<img ") == 14 and 'id="p14"' in html
    assert "Python 수업 시작.command" in html and "피드백 수업 시작.command" not in html
    assert "교수자만" in html and "방금 만든 ZIP 검토" in html
    assert html.index("코드 비교") < html.index("직접 출제")

    (tmp_path / "third-submission.png").write_bytes(PNG)
    (tmp_path / "review-form.png").write_bytes(PNG)
    (second / "permissions.png").write_bytes(PNG)
    desk = tmp_path / "desk.html"
    write_guide(tmp_path, desk, followup=True, guided=True, assignment=second, desk=True)
    full = desk.read_text(encoding="utf-8")
    assert full.count("<img ") == 17 and "12단계부터" in full and "10단계부터" not in full
    assert full.index("직접 실습 기록") < full.index("점수 해석") < full.index("직접 출제") < full.index("웹 실습 권한")
    assert "이전 최고는 2차 100점" in full and "관찰에 동의" in full
