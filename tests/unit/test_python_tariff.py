"""Check the parameterized bicycle assignment from teacher input through student feedback."""
import json
import subprocess
import sys

import pytest

from autograde import assignment_admin
from autograde.assignment_admin_grader import evaluate
from autograde.assignment_case_review import case_review
from autograde.assignment_documents import starter_readme
from autograde.platform_grader import sanitize_grade_result
from autograde.platform_state import PlatformConflict, PlatformStateStore
from autograde.python_tariff import FIELDS, Tariff
from autograde.python_workshop import build_workshop
from autograde.settings import AppPaths


DEFAULT = dict(free_minutes="20", block_minutes="15", block_fee="600", fee_limit="3600")
RATES = [
    (1, 2, 10, 40),             # all lower bounds
    (120, 60, 10000, 120000),  # all upper bounds
    (20, 15, 600, 3600),       # form defaults
    (37, 9, 825, 3900),        # cap between two complete units
]


def test_default_fields_and_unmodified_bicycle_are_separate():
    assert {key: str(value) for key, _, _, _, value in FIELDS} == DEFAULT
    original = build_workshop()
    assert original != build_workshop(tariff=DEFAULT)
    assert build_workshop("python-bicycle", tariff=None) == original
    with pytest.raises(ValueError, match="자전거"):
        build_workshop("python-addition", tariff=DEFAULT)


@pytest.mark.parametrize("bad", [
    {}, [], "20", {key: val for key, val in DEFAULT.items() if key != "block_fee"},
    DEFAULT | {"solution": "x"}, DEFAULT | {"free_minutes": "121"}, DEFAULT | {"free_minutes": "0"},
    DEFAULT | {"block_minutes": "1"}, DEFAULT | {"block_minutes": "61"},
    DEFAULT | {"block_fee": "9", "fee_limit": "90"},
    DEFAULT | {"block_fee": "10001", "fee_limit": "60006"},
    DEFAULT | {"block_fee": "10", "fee_limit": "39"},
    DEFAULT | {"block_fee": "10000", "fee_limit": "120001"},
    DEFAULT | {"fee_limit": "2399"}, DEFAULT | {"fee_limit": "7201"},
])
def test_out_of_range_or_incomplete_rates_do_not_fall_back_to_a_preset(bad):
    with pytest.raises(ValueError):
        build_workshop(tariff=bad)


@pytest.mark.parametrize("value", [None, 20, True, 2.0, "", "020", "20 ", "20\n", "-5", "+5",
                                   "1e1", "２０", "20;print(1)", "<b>20</b>", "9" * 10000],
                         ids=lambda v: str(v)[:16])
def test_accept_only_bounded_ascii_integer_form_fields(value):
    with pytest.raises(ValueError, match="무료 시간"):
        Tariff.parse(DEFAULT | {"free_minutes": value})


def expected_fee(minutes, free, unit, fee, cap):
    # Charge each time a new paid interval begins. Do not reuse the generated
    # solution's division expression or its five hand-picked expected answers.
    total = 0
    for _ in range(free, minutes, unit):
        total += fee
        if total >= cap:
            return cap
    return total


def materials(free, unit, fee, cap):
    inputs = dict(free_minutes=str(free), block_minutes=str(unit), block_fee=str(fee), fee_limit=str(cap))
    package = build_workshop(tariff=inputs)
    assert package == build_workshop(tariff=dict(reversed(inputs.items())))
    student = assignment_admin._zip_files(package["starter"], "python")
    private, config = assignment_admin._grading_bundle(package["grading"], "python")
    document = package["document"]
    assert config == json.loads(private["tests.json"]) == {"tests": document["tests"], "negative_score": 60}
    return document, student, private


@pytest.mark.parametrize("free,unit,fee,cap", RATES)
def test_student_materials_match_only_public_examples(free, unit, fee, cap):
    document, student, private = materials(free, unit, fee, cap)
    assert not case_review(document)["blocker"]
    assert (document["language"], document["mode"], document["platform"]) == ("python", "direct", "linux")
    assert set(student) == {"README.md", "main.py"}
    assert set(private) == {"tests.json", "solution/main.py", "negative/main.py"}
    readme = student["README.md"].decode()
    assert readme == starter_readme(document)
    assert readme.startswith("# " + document["title"] + "\n")
    for phrase in (f"{free}분", f"{unit}분", f"{fee:,}원", f"{cap:,}원", "1440", "rental_fee(minutes)"):
        assert phrase in document["description"]
    assert b"def rental_fee(minutes):" in student["main.py"]
    assert all(answer not in content for answer in private.values() for content in student.values())
    cases = document["tests"]
    assert [case["weight"] for case in cases] == [20] * 5
    assert [case["public"] for case in cases] == [True, True, True, False, False]
    assert assignment_admin.practice_examples(document) == [
        {key: case[key] for key in ("title", "input", "output")} for case in cases[:3]]
    minutes = [free, free + 2 * unit, free + 1, free + 3 * unit + 1, free + 13 * unit]
    for case, minute in zip(cases, minutes, strict=True):
        assert 1 <= minute <= 1440
        assert case["input"] == f"{minute}\n"
        assert case["output"] == f"{expected_fee(minute, free, unit, fee, cap)}\n"
        if case["public"]:
            assert case["title"] in readme
            assert all("\n" + case[key] in readme for key in ("input", "output"))
        else:
            for content in student.values():
                assert all(case[key].encode() not in content for key in ("title", "hint", "evaluation"))
                assert b"\n" + case["input"].encode() not in content
                assert b"\n" + case["output"].encode() not in content


@pytest.mark.parametrize("free,unit,fee,cap", RATES)
def test_reference_all_minutes_and_actual_partial_credit(tmp_path, free, unit, fee, cap):
    document, student, private = materials(free, unit, fee, cap)
    reference = private["solution/main.py"].decode()
    program = reference + "\nfor m in range(2, 1441): print(rental_fee(m))\n"
    result = subprocess.run([sys.executable, "-ISB", "-X", "utf8", "-c", program], input=b"1\n",
                            capture_output=True, check=True, timeout=5)
    assert result.stdout.splitlines() == [str(expected_fee(m, free, unit, fee, cap)).encode()
                                          for m in range(1, 1441)]

    # Run only local, generated teacher fixtures, never arbitrary student code.
    for name, source, score, failures in (
        ("starter", student["main.py"], 0, {1, 2, 3, 4, 5}),
        ("partial", private["negative/main.py"], 60, {3, 4}),
        ("reference", private["solution/main.py"], 100, set()),
    ):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "main.py").write_bytes(source)

        def runner(path, label, timeout, stdin=b""):
            if label in {"probe", "compile"}:
                compile(path.read_bytes(), "main.py", "exec")
                return 0, b"", None
            run = subprocess.run([sys.executable, "-ISB", "-X", "utf8", "-c", source.decode()],
                                 input=stdin, capture_output=True, check=True, timeout=timeout)
            return 0, run.stdout, None

        raw = evaluate(folder, document, tmp_path, runner=runner)
        grade = sanitize_grade_result(raw, assignment_max_score=100)
        assert (grade.score, grade.max_score) == (score, 100)
        for index, case in enumerate(document["tests"], 1):
            row = grade.rubric[f"case_{index}"]
            assert row["status"] == ("failed" if index in failures else "passed")
            assert case["evaluation"] in row["feedback"]
            if index in failures:
                assert case["hint"] in row["hint"]
            if not case["public"]:
                text = row["feedback"] + row.get("hint", "")
                assert all(case[key].strip() not in text for key in ("title", "input", "output"))


def test_creation_replays_exact_tariff_per_course_without_overwriting_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(assignment_admin.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    admin = assignment_admin.AssignmentAdminService(
        PlatformStateStore(paths.database), paths, grading_runtime="docker", languages=("python",),
        runner_image="registry.example.edu/autograde/python@sha256:" + "a" * 64)
    key = "tariff-request-0001"
    course = "come2201"
    altered = DEFAULT | {"fee_limit": "3601"}
    with pytest.raises(ValueError):
        admin.create_python_workshop(course, creation_key=key, tariff=DEFAULT | {"fee_limit": "1"})
    assert not admin.list_drafts(course)
    draft = admin.create_python_workshop(course, creation_key=key, tariff=DEFAULT)
    assert draft["visibility"] == "draft" and not draft["published_assignment_id"]
    assert draft["tests"] == build_workshop(tariff=DEFAULT)["document"]["tests"]
    assert {item["role"] for item in draft["uploads"]} == {"starter", "solution", "negative"}
    assert admin.create_python_workshop(course, creation_key=key, tariff=dict(reversed(DEFAULT.items()))) == draft
    updated = admin.update_draft(course, draft["draft_id"], draft["revision"], title="실습 1")
    for tariff in (altered, None):
        with pytest.raises(PlatformConflict):
            admin.create_python_workshop(course, creation_key=key, tariff=tariff)
    other = admin.create_python_workshop("come3105", creation_key=key, tariff=altered)
    assert other["draft_id"] != updated["draft_id"] and other["tests"][-1]["output"] == "3601\n"
    assert admin.create_python_workshop(course, creation_key=key, tariff=DEFAULT) == updated
    assert len(admin.list_drafts(course)) == 1
    assert admin.queue_check(course, updated["draft_id"], updated["revision"], True)["status"] == "queued"
