"""Exercise the built-in Python lesson with reviewed examples only."""

import json
from pathlib import Path
import re
import runpy
import subprocess
import sys

import pytest

from autograde.assignment_admin import _grading_bundle, _zip_files
from autograde.assignment_admin_grader import evaluate
from autograde.platform_grader import sanitize_grade_result
from autograde.python_workshop import build_workshop


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "src/autograde/workshops/python_bicycle"


def test_web_and_offline_materials_match_and_keep_answers_private(tmp_path):
    export = runpy.run_path(str(ROOT / "examples/python-workshop/export.py"))["main"]
    export(["--export", str(tmp_path)])
    workshop = build_workshop()
    assert (tmp_path / "starter.zip").read_bytes() == workshop["starter"]
    assert (tmp_path / "grading-private.zip").read_bytes() == workshop["grading"]
    document = json.loads((tmp_path / "assignment.json").read_text(encoding="utf-8"))
    assert document == workshop["document"]
    assert (document["language"], document["mode"], document["platform"]) == ("python", "direct", "linux")
    assert document["result_policy"] == "immediate" and document["negative_score"] == 0
    assert document["opens_at"] is None and document["due_at"] is None

    starter = _zip_files(workshop["starter"], "python")
    assert starter == {name: (SOURCE / "starter" / name).read_bytes() for name in ("main.py", "README.md")}
    assert starter["README.md"].decode() == document["description"] + "\n"
    files, configuration = _grading_bundle(workshop["grading"], "python")
    assert set(files) == {"solution/main.py", "negative/main.py", "tests.json"}
    for role in ("solution", "negative"):
        assert files[f"{role}/main.py"] == (SOURCE / "instructor" / f"{role}.py").read_bytes()
    assert configuration == {key: document[key] for key in ("tests", "negative_score")}
    cases = configuration["tests"]
    assert [case["weight"] for case in cases] == [20] * 5
    assert [case["public"] for case in cases] == [True, True, True, False, False]
    examples = re.findall(r"\| `(\d+)` \| `(\d+)` \|", document["description"])
    assert examples == [(case["input"].strip(), case["output"].strip()) for case in cases if case["public"]]


def test_reference_solution_covers_every_allowed_minute():
    rental_fee = runpy.run_path(str(SOURCE / "instructor/solution.py"))["rental_fee"]
    for minutes in range(1, 1441):
        expected = 500 * sum(minutes > boundary for boundary in (30, 40, 50, 60, 70, 80))
        assert rental_fee(minutes) == expected, minutes


@pytest.mark.parametrize("example,score,failed", [
    ("starter/main.py", 0, {1, 2, 3, 4, 5}),
    ("instructor/negative.py", 0, {1, 2, 3, 4, 5}),
    ("instructor/partial.py", 60, {3, 4}),
    ("instructor/solution.py", 100, set()),
])
def test_example_scores_and_student_feedback(tmp_path, example, score, failed):
    document = build_workshop()["document"]
    source = tmp_path / "source"
    source.mkdir()
    fixture = SOURCE / example
    (source / "main.py").write_bytes(fixture.read_bytes())

    # Exercise the scoring rules with stdout from these four trusted fixtures.
    # Never execute a path supplied by the grader or by a student.
    def fixture_runner(path, label, timeout, stdin=b""):
        if label in {"probe", "compile"}:
            compile(path.read_bytes(), "main.py", "exec")
            return 0, b"", None
        result = subprocess.run([sys.executable, "-I", "-B", str(fixture)], input=stdin,
                                capture_output=True, timeout=timeout, check=True)
        return result.returncode, result.stdout, None

    raw = evaluate(source, document, tmp_path, runner=fixture_runner)
    result = sanitize_grade_result(raw, assignment_max_score=100)
    assert (result.score, result.max_score) == (score, 100)
    for number, case in enumerate(document["tests"], 1):
        item = result.rubric[f"case_{number}"]
        assert item["status"] == ("failed" if number in failed else "passed")
        assert case["evaluation"] and case["evaluation"] in item["feedback"]
        assert case["hint"] and (case["hint"] in item.get("hint", "")) == (number in failed)
        if case["public"]:
            assert case["title"] in item["feedback"]
            assert f"입력: {case['input'].strip()}" in item["feedback"]
            assert f"예상 출력: {case['output'].strip()}" in item["feedback"]
        else:
            for field in ("title", "input", "output"):
                assert case[field].strip() not in item["feedback"] + item.get("hint", "")
