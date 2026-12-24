"""Public grading changes for two receipts of one release."""
import pytest

from autograde.instructor_feedback import render_case_changes


def receipt(*statuses, objective="올림 <정수>"):
    items = {"compile": {"title": "문법", "status": "passed"}}
    for i, status in enumerate(statuses, 1):
        items[f"case_{i}"] = dict(status=status, title=f"테스트 {i}",
            feedback=f"본문\n평가 요소: {objective}\n입력: raw-input\n예상 출력: raw-output")
    return dict(max_score=100, feedback_state="available", public_feedback=dict(rubric=items))


def test_unexecuted_is_not_a_recovery_or_regression():
    html = render_case_changes(receipt("blocked", "passed", "partial", "partial"),
                               receipt("passed", "blocked", "failed", "passed"))
    assert "미검사 포함 2개" in html and "부분 통과 포함 1개" in html and "새로 통과 1개" in html
    assert "다시 확인" not in html and "연속 실패" not in html and "문법" not in html
    assert html.count("올림 &lt;정수&gt;") == 4
    assert all(t not in html for t in ("raw-input", "raw-output", "본문"))


def test_inconsistent_objective_is_not_shown_and_long_lists_collapse():
    html = render_case_changes(receipt(*["passed"] * 50), receipt(*["failed"] * 50, objective="다른 문장"))
    assert "다시 확인 50개" in html and "<details><summary>" in html
    assert html.index("테스트 2<") < html.index("테스트 10<")
    assert "올림" not in html and "다른 문장" not in html


@pytest.mark.parametrize("change", ["title", "missing", "max_score", "key", "status", "total"])
def test_no_guessing_if_criteria_no_longer_match(change):
    prior, current = receipt("passed", "passed"), receipt("failed", "passed")
    cases = current["public_feedback"]["rubric"]
    if change == "missing":
        cases.pop("case_1")
    elif change == "total":
        current["max_score"] = 50
    elif change == "key":
        cases["case_01"] = cases.pop("case_1")
    else:
        cases["case_1"][change] = 20 if change == "max_score" else "unknown"
    html = render_case_changes(prior, current)
    assert "공개된 평가 항목" in html and "테스트 1" not in html
