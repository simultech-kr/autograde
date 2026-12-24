"""Review the data that reaches the standalone student Python page."""
from __future__ import annotations

import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest


WORKSHOP = Path(__file__).resolve().parents[2] / "examples/python-workshop"
LESSONS = WORKSHOP / "lessons"
exercises = runpy.run_path(str(WORKSHOP / "browser/exercises.py"))["exercises"]
EDITS = {
    "02-signal": ("            current += 1\n", "            current += 1\n        else:\n            current = 0\n"),
    "01-studio": ("if people >= seats:", "if people > seats:"),
    "03-route": ("if stop in result:", "if result and stop == result[-1]:"),
    "04-votes": ("max(scores.get(code, 0), points)", "scores.get(code, 0) + points"),
}


def test_data_only_includes_reviewed_public_fields():
    data = exercises()
    assert json.loads(json.dumps(data)) == exercises()
    assert [lesson["id"] for lesson in data] == list(EDITS)
    assert data[0]["cases"][0]["input"] == "4\n75 80 20 99\n"
    for lesson in data:
        root = LESSONS / lesson["id"]
        assert set(lesson) == {"id", "topic", "title", "task", "inputRule", "outputRule",
                               "starter", "example", "hint", "cases"}
        assert lesson["starter"] == (root / "starter.py").read_text(encoding="utf-8")
        assert lesson["title"] == (root / "README.md").read_text(encoding="utf-8").splitlines()[0][2:]
        assert len(lesson["cases"]) == 3
        for case in lesson["cases"]:
            assert set(case) == {"name", "input", "output", "hint"}
            assert all(value.strip() for value in case.values())
        tests = json.loads((root / "tests.json").read_text(encoding="utf-8"))["tests"]
        assert [(case["name"], case["input"], case["output"]) for case in lesson["cases"][1:]] == [
            (case["title"], case["input"], case["output"]) for case in tests
            if case.get("public") is True and case.get("practice") is True
        ]
        student_text = "\n".join([lesson["example"], lesson["starter"], lesson["hint"], *(
            value for case in lesson["cases"] for value in case.values()
        )])
        for source in ("solution.py", "negative.py"):
            assert (root / source).read_text(encoding="utf-8").strip() not in student_text
        for case in tests:
            if not case["public"]:
                for field in ("input", "title", "evaluation", "hint"):
                    assert case[field] not in student_text


def run_reviewed_code(code, stdin):
    # All scripts and inputs are fixed local teaching fixtures.
    return subprocess.run([sys.executable, "-I", "-S", "-c", code], input=stdin, text=True,
                          timeout=5, capture_output=True, check=True).stdout


@pytest.mark.parametrize("lesson", exercises(), ids=lambda lesson: lesson["id"])
def test_one_visible_failure_then_one_small_edit_passes_all_examples(lesson):
    key = lesson["id"]
    before, after = EDITS[key]
    assert lesson["example"].count(before) == 1
    corrected = lesson["example"].replace(before, after)
    solution = (LESSONS / key / "solution.py").read_text(encoding="utf-8")
    for index, case in enumerate(lesson["cases"]):
        assert run_reviewed_code(solution, case["input"]) == case["output"]
        assert (run_reviewed_code(lesson["example"], case["input"]) == case["output"]) == (index != 0)
        assert run_reviewed_code(corrected, case["input"]) == case["output"]


@pytest.mark.parametrize(("index", "field", "value"), [
    (0, "public", None), (0, "practice", None), (0, "public", "true"), (1, "practice", 1),
    (0, "input", "2\n85 22\n"), (1, "output", "3\n"), (1, "title", "승인 전"),
    (2, "input", "4\n75 80 20 99\n"),
])
def test_changed_or_unpublished_examples_stop_the_build(tmp_path, monkeypatch, index, field, value):
    key = "02-signal"
    data = json.loads((LESSONS / key / "tests.json").read_text(encoding="utf-8"))
    case = data["tests"][index]
    if value is None:
        del case[field]
    else:
        case[field] = value
    (tmp_path / key).mkdir()
    (tmp_path / key / "tests.json").write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setitem(exercises.__globals__, "LESSONS", tmp_path)
    with pytest.raises(ValueError, match=key):
        exercises()
