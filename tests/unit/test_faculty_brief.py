"""Printed results must match the actual 20-seat portal rehearsals."""
from pathlib import Path

import pytest

from scripts import build_faculty_brief as brief
from scripts import build_performance_room as performance
from scripts.classroom_performance_policy import PERFORMANCE

INPUTS = Path(performance.__file__).parent / "distribution_inputs/classroom-4939"
TRIALS = [INPUTS / "trial39", INPUTS / "repeat39"]


def test_faculty_summary_uses_both_runs_only_for_the_illustrated_edition():
    page = brief.handout(TRIALS)
    assert page == brief.handout(TRIALS[::-1])
    assert "표준판 모의 수업 2회" in page and "80건 중 80건" in page
    assert "@@" not in page and "<script" not in page and "default-src 'none'" in page
    assert "R10.49.38" not in page and "R10.49.39" in page
    for field in ("receipt", "visible"):
        times = [row["runs"][0]["web_capacity"][wave + "_" + field + "_seconds"]["max"]
                 for row in performance.load_measurements(TRIALS) if row["kit_sha256"] == PERFORMANCE["standard"]
                 for wave in ("first", "final")]
        assert len(times) == 4 and f"{max(times):.3f}초" in page


@pytest.mark.parametrize("folders", [[], TRIALS[:1] * 2, [INPUTS / "base38"]])
def test_does_not_count_missing_duplicate_or_previous_release_as_improved(folders):
    with pytest.raises(ValueError):
        brief.handout(folders)



def test_41_print_example_rejects_stale_reports_and_excludes_other_conditions(monkeypatch):
    from scripts import build_draft_room as room
    from scripts.classroom_draft_policy import DRAFT

    old = INPUTS.parent / "classroom-4940"
    with pytest.raises(ValueError, match="승인"):
        brief.handout([old / "trial40"], target=41)
    import runpy
    sample = runpy.run_path(str(Path(__file__).with_name("test_performance_field_briefing.py")))["sample"]
    rows = [
        sample("standard", target=41, longest=30.001),
        sample("google", target=41, longest=121),
        sample("standard", 8, target=41, longest=501),
        sample("standard", target=41, minute=1, longest=25.400),
    ]
    assert rows[0]["kit_sha256"] == DRAFT["standard"]
    monkeypatch.setattr(room, "load_measurements", lambda folders: rows)
    page = brief.handout(["unit-only"], target=41)
    assert "표준판 모의 수업 2회" in page and "80건 중 80건" in page
    assert "R10.49.41" in page and "R10.49.40" not in page
    assert "30.001초" in page and "121.000초" not in page and "501.000초" not in page
    assert "예시 목표 30초 초과" in page and '<section class="over">' in page
    rows[0]["runs"][0]["web_capacity"]["final_visible_seconds"]["max"] = 30.0
    within = brief.handout(["unit-only"], target=41)
    assert "예시 목표 30초 이내" in within and '<section class="within">' in within
    assert "score &gt; 70" in page and "score &gt;= 70" in page
    assert "자동 저장 켜기" in page and "공식 제출" in page
    assert "교수자 전용" in page and "정답과 비공개 테스트" in page
    assert "START.html" in page and "@@" not in page and "<script" not in page
    assert "default-src 'none'" in page and "http:" not in page and "https:" not in page
