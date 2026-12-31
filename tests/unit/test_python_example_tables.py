"""Public examples must follow the teacher's current visibility choices."""
from copy import deepcopy

import pytest

from autograde import assignment_admin as admin
from autograde.python_workshop import _bicycle_document


def test_swapping_bicycle_visibility_preserves_points_but_exposes_the_old_example():
    document, starter, instructor, _ = _bicycle_document()
    files = {"main.py": starter.joinpath("main.py").read_bytes()}
    solution = instructor.joinpath("solution.py").read_bytes()

    def check():
        admin._check_python_disclosure(document, solution, admin._public_python_fields(document, files))

    check()
    document["tests"][2].update(public=False, practice=False)
    document["tests"][3].update(public=True, practice=True)
    assert not admin.case_review(document)["blocker"]
    original = deepcopy(document)
    row = next(n for n, line in enumerate(document["description"].splitlines(), 1) if "| `31` |" in line)
    with pytest.raises(ValueError, match=rf"과제 설명.*{row}행.*3번") as error:
        check()
    assert "500" not in str(error.value)
    assert document == original
    document["description"] = document["description"].replace("`31` | `500`", "`63` | `2000`")
    check()


@pytest.mark.parametrize("text", [
    "| 입력 | 출력 |\n| --- | --- |\n| 7 | 49 |",
    "Expected Output | note | INPUT\r\n:--- | --- | ---:\r\n`49` | 값 | `7`",
    "# 예시 입력 | 예제 예상 출력\n# :---: | ---:\n# ` 7 ` | 49",
])
def test_pair_locations_do_not_echo_private_values(text):
    doc = {"tests": [{"input": "7\n", "output": "49\n", "public": False}]}
    with pytest.raises(ValueError, match=r"최신 과제 설명.*3행.*1번") as error:
        admin._check_python_disclosure(doc, b"pass", [("최신 과제 설명", text)])
    assert "49" not in str(error.value) and "7" not in str(error.value)


@pytest.mark.parametrize("text", [
    "7의 제곱은 49입니다.",
    "| 번호 | 점수 |\n| --- | --- |\n| 7 | 49 |",
    "| 입력 | 출력 |\n| 7 | 49 |",
    "입력 | 출력\n--- | --- | ---\n7 | 49",
    "입력 | 출력\n--- | ---\n7 | 490\n17 | 49\n7 | 49.0",
    "입력 | 출력\n--- | ---\n\n7 | 49",
    "입력 | 출력\n--- | ---\n값을 설명합니다.\n7 | 49",
    "입력 | 출력\n--- | ---\n8 | 64",
])
def test_only_exact_private_pairs_on_a_single_row_of_an_example_table_are_flagged(text):
    doc = {"tests": [
        {"input": "7\n", "output": "49\n", "public": False},
        {"input": "8\n", "output": "64\n", "public": True},
    ]}
    admin._check_python_disclosure(doc, b"pass", [("과제 설명", text)])


def test_hidden_feedback_follows_the_result_policy_but_the_description_is_always_visible():
    table = "입력 | 출력\n--- | ---\n7 | 49"
    doc = admin._document({"language": "python", "mode": "direct", "result_policy": "score_only",
                           "tests": [{"input": "7", "output": "49", "hint": table}]})

    def check():
        admin._check_python_disclosure(doc, b"pass", admin._public_python_fields(doc, {}))

    check()
    doc["result_policy"] = "immediate"
    with pytest.raises(ValueError, match="1번 테스트 힌트.*3행"):
        check()
    doc.update(result_policy="score_only", description=table)
    with pytest.raises(ValueError, match="과제 설명.*3행"):
        check()
