"""Execute the generated quiz programs and cross-check the instructor and student views."""
from contextlib import redirect_stdout
from heapq import nlargest
from io import StringIO
from itertools import groupby
from pathlib import Path
import sys

import pytest

from autograde import assignment_admin as admin
from autograde.assignment_case_review import case_review, example_table_rows
from autograde.assignment_documents import starter_readme
from autograde.python_workshop import _lesson_document

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.score_workshop import problems
finally:
    sys.path.pop(0)


VALUES = {"count": tuple(range(50, 91, 5)), "streak": tuple(range(50, 91, 5)), "best": (2, 3, 4, 5)}
CONFIGURATIONS = [(kind, value) for kind, choices in VALUES.items() for value in choices]


def test_full_distinct_lesson_set():
    assert problems.PARAMETERS == VALUES
    titles = set()
    for kind, value in CONFIGURATIONS:
        material = problems.lesson(kind, value)
        title = _lesson_document(material)["title"]
        assert title.startswith(f"{list(VALUES).index(kind) + 1:02d} · ")
        unit = "개" if kind == "best" else "점"
        assert f"{value}{unit}" in title
        titles.add(title)
        material["tests.json"]["tests"].clear()
        assert len(problems.lesson(kind, value)["tests.json"]["tests"]) == 5
    assert len(titles) == 22


@pytest.mark.parametrize("kind,value", [
    ("count", 45), ("count", 95), ("count", 71), ("streak", 49), ("streak", 91),
    ("streak", 60.0), ("count", "60"), ("best", 1), ("best", 6), ("best", True),
    ("best", 2.0), ("best", None), ("count", "70\nprint(123)"), ("other", 50), ([], 3),
])
def test_invalid_configuration_is_not_rendered(kind, value):
    with pytest.raises(ValueError):
        problems.lesson(kind, value)


@pytest.mark.parametrize("kind,value", CONFIGURATIONS)
def test_review_and_student_examples(kind, value):
    material = problems.lesson(kind, value)
    document = _lesson_document(material)
    review = case_review(document)
    assert not review["blocker"] and not review["notes"]
    cases = document["tests"]
    assert [case["public"] for case in cases] == [True, True, True, False, False]
    assert len({case["title"] for case in cases}) == 5
    assert all(case["weight"] == 20 and case["hint"] and case["evaluation"] for case in cases)
    examples = admin.practice_examples(document)
    assert examples == [{k: case[k] for k in ("title", "input", "output")} for case in cases[:3]]
    assert [(i, o) for _, i, o in example_table_rows(document["description"], literal_only=True)] == [
        (example["input"].strip(), example["output"].strip()) for example in examples
    ]
    readme = starter_readme(document)
    starter = {"main.py": material["starter.py"].encode(), "README.md": readme.encode()}
    admin._check_python_disclosure(
        document, material["solution.py"].encode(), admin._public_python_fields(document, starter)
    )
    for case in cases[3:]:
        assert not case.get("practice") and case["input"].strip() not in readme


def _run(program, line):
    # Only the three trusted exercise generators in this repository supply code.
    with redirect_stdout(StringIO()) as stdout:
        exec(program, {"input": lambda: line.rstrip("\n")})
    return stdout.getvalue()


def _expected(kind, value, scores):
    if kind == "count":
        return sum(x >= value for x in scores)
    if kind == "streak":
        runs = groupby(scores, lambda x: x >= value)
        return max((len(list(run)) for passed, run in runs if passed), default=0)
    return sum(nlargest(value, scores)) // value


@pytest.mark.parametrize("kind,value", CONFIGURATIONS)
def test_generated_programs_and_actual_scores(kind, value):
    material = problems.lesson(kind, value)
    document = _lesson_document(material)
    minimum = value if kind == "best" else 1
    lengths, passed = set(), []
    for case in document["tests"]:
        line = case["input"]
        assert line.endswith("\n") and line.count("\n") == 1
        scores = list(map(int, line.split()))
        assert minimum <= len(scores) <= 30 and all(0 <= x <= 100 for x in scores)
        lengths.add(len(scores))
        assert case["output"] == f"{_expected(kind, value, scores)}\n"
        assert _run(material["starter.py"], line) == "-1\n"
        assert _run(material["solution.py"], line) == case["output"]
        passed.append(_run(material["negative.py"], line) == case["output"])
    assert {minimum, 30} <= lengths
    assert passed == [True, True, False, True, False]
    assert sum(c["weight"] for c, ok in zip(document["tests"], passed) if ok) == document["negative_score"] == 60
    for scores in ([0] * minimum, [100] * 30, [0, 100, 50, 60, 75, 90] * 3):
        line = "  ".join(map(str, scores)) + "\n"
        assert _run(material["solution.py"], line) == f"{_expected(kind, value, scores)}\n"
