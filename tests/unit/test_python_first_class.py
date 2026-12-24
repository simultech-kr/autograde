"""Independent scoring and boundary checks for the authored café lesson fixtures only."""
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

from autograde import assignment_admin, python_workshop
from autograde.assignment_documents import starter_readme

ROOT = Path(__file__).resolve().parents[2] / "examples/python-first-class"
# Review the three source files together before changing any fingerprint.
PINS = {
    "01-functions": "8070fbcabd074a95fcc15859d58aff2561deb4a4add6fd84e5e9510797fd5c71",
    "02-validation": "052e58b6ee95b595d53f2c0b7ba40f17905f5e2559d583ee1897ed37c9f2de8b",
    "03-receipt": "d6e08d31ac19acbea1e3503d2df6dcb728833a2a9c735b73cf67d523c33595f2",
}


def _trusted(lesson):
    # Only the reviewed example files can reach the interpreter. No uploads, ZIPs or student code.
    programs = {role: (ROOT / lesson / f"{role}.py").read_text(encoding="utf-8")
                for role in ("starter", "negative", "solution")}
    digest = sha256(json.dumps(programs, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if digest != PINS[lesson]:
        pytest.fail(f"Review the {lesson} example programs before executing them")
    return programs


def _run(source, payload, folder):
    completed = subprocess.run([sys.executable, "-ISB", "-X", "utf8", "-c", source], input=payload,
                               cwd=folder, capture_output=True, encoding="utf-8", check=True, timeout=5)
    assert not completed.stderr
    return completed.stdout


def _oracle(lesson, payload):
    """Return the exact output and whether the designated misconception should lose credit."""
    lines = payload.splitlines()
    if lesson == "02-validation":
        line, = lines
        tokens = line.split()
        assert 1 <= len(tokens) <= 30
        assert all(re.fullmatch(r"[A-Za-z0-9+.-]{1,12}", t) for t in tokens)
        valid = [int(t) for t in tokens if re.fullmatch(r"\+?0*[1-9]", t)]
        return f"{sum(valid)} {len(tokens) - len(valid)}\n", 9 in valid

    assert 1 <= int(lines[0]) == len(lines) - 1 <= 20
    pairs = [list(map(int, line.split())) for line in lines[1:]]
    if lesson == "01-functions":
        assert all(0 <= a <= 20 and 0 <= b <= 20 and a + b for a, b in pairs)
        amounts = [500 * (5 * a + 7 * b - int(a + b >= 3)) for a, b in pairs]
        return "".join(f"{fee}\n" for fee in amounts), any(a + b == 3 for a, b in pairs)

    assert lesson == "03-receipt"
    assert all(1 <= price <= 100_000 and 1 <= quantity <= 9 for price, quantity in pairs)
    total = sum(price * quantity for price, quantity in pairs)
    points = (Decimal(total) / 20).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return f"TOTAL {total:,}\nPOINTS {points:,}\n", total % 20 >= 10


@pytest.mark.parametrize("lesson", PINS)
def test_grading_cases_and_feedback_follow_the_student_contract(lesson, tmp_path):
    folder = ROOT / lesson
    rubric = json.loads((folder / "tests.json").read_text(encoding="utf-8"))
    source = _trusted(lesson)
    doc = python_workshop._lesson_document({
        "tests.json": rubric, "README.md": (folder / "README.md").read_text(encoding="utf-8"),
    })
    cases = doc["tests"]
    assert len(cases) == len({case["input"] for case in cases}) == 5
    for field in ("title", "evaluation", "hint"):
        assert len({case[field].strip() for case in cases if case[field].strip()}) == 5
    assert [case["weight"] for case in cases] == [20] * 5
    assert [case["public"] for case in cases] == [True, True, False, False, False]
    assert assignment_admin.practice_examples(doc) == [
        {key: case[key] for key in ("title", "input", "output")} for case in cases[:2]]
    handout = starter_readme(doc)
    fields = assignment_admin._public_python_fields(doc, {"main.py": source["starter"].encode()})
    assignment_admin._check_python_disclosure(doc, source["solution"].encode(), fields)

    points = dict.fromkeys(source, 0)
    for i, case in enumerate(cases):
        payload = case["input"]
        expected, misconception = _oracle(lesson, payload)
        assert expected == case["output"], case["title"]
        # The instructor comparison marks exactly items 4 and 5 as newly passed.
        assert misconception == (i >= 3)
        if case["public"]:
            assert not misconception and payload in handout and expected in handout
        else:
            assert "\n" + payload not in handout
            assert all(case[k] not in handout for k in ("title", "evaluation", "hint"))
        passed = {role: _run(code, payload, tmp_path) == expected for role, code in source.items()}
        assert passed == {"starter": False, "solution": True, "negative": not misconception}, case["title"]
        for role, correct in passed.items():
            if correct:
                points[role] += case["weight"]
    assert doc["negative_score"] == 60
    assert points == {"starter": 0, "negative": 60, "solution": 100}


def _orders(pairs):
    return f"{len(pairs)}\n" + "".join(f"{a} {b}\n" for a, b in pairs)


def _boundaries(lesson):
    if lesson == "01-functions":
        # All 440 admissible combinations, with the maximum number of orders per run.
        pairs = [(a, b) for a in range(21) for b in range(21) if a or b]
        for i in range(0, len(pairs), 20):
            yield _orders(pairs[i:i + 20])
        yield _orders([(1, 2)] * 20)
    elif lesson == "02-validation":
        for case in ("9", "0", "+ - . -0 +0 00 10 1e1 1.0", "A -1 1 2.3 9 + 5",
                     "+00000000009 000000000001 999999999999", "1-2 3+4 --5 ++6 +-7 8",
                     " ".join(["9"] * 30), " ".join(["x", "1", "+9", "-2", "01"] * 6)):
            yield case + "\n"
    else:
        # Every fractional remainder, including half-way values with even/odd lower integers.
        for total in [*range(1, 21), 30, 50, 999, 1_000, 19_989, 19_990, 99_999, 100_000]:
            yield _orders([(total, 1)])
        yield _orders([(9, 1), (9, 1)])
        yield _orders([(10, 1), (10, 1)])
        yield _orders([(100_000, 9)] * 20)


@pytest.mark.parametrize("lesson", PINS)
def test_reviewed_solutions_on_extra_boundary_inputs(lesson, tmp_path):
    solution = _trusted(lesson)["solution"]
    for payload in _boundaries(lesson):
        expected, _ = _oracle(lesson, payload)
        assert _run(solution, payload, tmp_path) == expected, payload
