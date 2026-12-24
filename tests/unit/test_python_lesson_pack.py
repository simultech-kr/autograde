"""Check the teaching aids and exact instructor import artifacts using only reviewed fixtures."""
from __future__ import annotations

import io
import itertools
import json
import runpy
import sys
import zipfile
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path

import pytest

from autograde import assignment_admin as service
from autograde.course_admin import CourseAdminService
from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


SOURCE = Path(__file__).resolve().parents[2] / "examples/python-workshop/lessons"
PACK = runpy.run_path(str(SOURCE / "build.py"))
EXPECTED = {"01-studio": 80, "02-signal": 60, "03-route": 60, "04-votes": 40}


def unpack(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None and len(archive.namelist()) == len(set(archive.namelist()))
        return {name: archive.read(name) for name in archive.namelist()}


def test_package_is_reproducible_and_never_overwrites_other_materials(tmp_path):
    package = PACK["build"](tmp_path / "first")
    assert PACK["build"](tmp_path / "second").read_bytes() == package.read_bytes()
    with pytest.raises(FileExistsError):
        PACK["build"](package.parent)
    members = unpack(package.read_bytes())
    assert set(members) == {"README.md", *(name + "-all.zip" for name in EXPECTED)}
    guide = members["README.md"].decode()
    assert "교수자 전용" in guide
    assert all(f"{name}-all.zip" in guide and f"{score} → 100점" in guide for name, score in EXPECTED.items())
    assert all((package.parent / name).read_bytes() == data for name, data in members.items())


@pytest.mark.parametrize("lesson", EXPECTED)
def test_import_creates_private_python_draft_with_reviewed_examples(tmp_path, monkeypatch, lesson):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    monkeypatch.setattr(service.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    admin = service.AssignmentAdminService(
        PlatformStateStore(paths.database), paths, grading_runtime="docker", languages=("python",),
        runner_image="registry.example.edu/autograde/python@sha256:" + "b" * 64)
    data = PACK["lesson_zip"](lesson)
    course = CourseAdminService(admin.state).create_course(
        code="py101", name="Python 프로그래밍 입문", year=2026, semester="1")["course_key"]
    draft = admin.import_assignment_archive(course, data, creation_key="lesson-rehearsal-" + lesson)
    assert draft["language"] == "python" and draft["mode"] == "direct"
    assert draft["result_policy"] == "immediate" and not draft["due_at"]
    assert not draft["published_assignment_id"] and not draft["latest_check"] and not draft["can_publish"]
    assert draft["negative_score"] == EXPECTED[lesson]
    assert {upload["role"] for upload in draft["uploads"]} == {"starter", "negative", "solution"}
    assert len(draft["tests"]) == 5 and all(case["weight"] == 20 for case in draft["tests"])
    examples = service.practice_examples(draft)
    assert len(examples) == 2
    assert examples == [{k: c[k] for k in ("title", "input", "output")} for c in draft["tests"] if c["public"]]
    exported = InstructorAssignmentDownloads(admin).download(course, "all", draft_id=draft["draft_id"])
    source, copy = unpack(data), unpack(exported["path"].read_bytes())
    assert json.loads(copy["document.json"]) == json.loads(source["document.json"])
    for role in ("starter", "negative", "solution"):
        assert copy[f"{role}.zip"] == source[f"{role}.zip"]
    starter = unpack(source["starter.zip"])
    assert set(starter) == {"README.md", "main.py"}
    readme = starter["README.md"].decode()
    assert all(label in readme for label in ("## 입력", "## 출력", "## 구현 힌트", "## 제출 전 연습 예제"))
    for case in draft["tests"]:
        assert case["hint"].strip() and case["evaluation"].strip()
        if case["public"]:
            assert all(case[k] in readme for k in ("input", "output", "title"))
        else:
            assert not any(case[k] in readme for k in ("input", "title", "hint", "evaluation"))


@pytest.mark.parametrize("lesson", EXPECTED)
def test_reviewed_examples_pass_public_tests_then_teach_a_specific_mistake(monkeypatch, lesson):
    tests = json.loads((SOURCE / lesson / "tests.json").read_text(encoding="utf-8"))["tests"]
    for role, expected in (("starter", 0), ("negative", EXPECTED[lesson]), ("solution", 100)):
        score = 0
        for case in tests:
            # Never execute from an uploaded archive or an externally supplied path.
            monkeypatch.setattr(sys, "stdin", io.StringIO(case["input"]))
            with redirect_stdout(io.StringIO()) as output:
                runpy.run_path(str(SOURCE / lesson / f"{role}.py"))
            if output.getvalue() == case["output"]:
                score += case["weight"]
            elif role != "starter":
                assert not case["public"]
        assert score == expected


def test_answers_beyond_the_five_scored_examples(monkeypatch):
    def reference(name, function):
        cases = json.loads((SOURCE / name / "tests.json").read_text(encoding="utf-8"))["tests"]
        monkeypatch.setattr(sys, "stdin", io.StringIO(cases[0]["input"]))
        with redirect_stdout(io.StringIO()):
            return runpy.run_path(str(SOURCE / name / "solution.py"))[function]

    booking = reference("01-studio", "booking")
    longest_run = reference("02-signal", "longest_run")
    visits = reference("03-route", "visits")
    winner = reference("04-votes", "winner")

    # Exhaust the published booking domain, including overlapping rejections.
    for seats, people, minutes in itertools.product(range(41), range(1, 41), range(181)):
        expected = "OK" if minutes >= 30 else "SHORT"
        if people > seats:
            expected = "FULL"
        assert booking(seats, people, minutes) == expected

    # Compare small sequences against independent grouping and counting oracles.
    for size in range(1, 9):
        for values in itertools.product((69, 70, 71), repeat=size):
            runs = itertools.groupby(values, lambda v: v >= 70)
            assert longest_run(list(values)) == max((len(list(g)) for ok, g in runs if ok), default=0)
            assert visits(list(values)) == [key for key, _ in itertools.groupby(values)]
    choices = list(itertools.product("BAZ", (1, 10)))
    for size in range(1, 6):
        for votes in itertools.product(choices, repeat=size):
            scores = Counter()
            for code, points in votes:
                scores[code] += points
            best = max(scores.values())
            assert winner(list(votes)) == (min(c for c in scores if scores[c] == best), best)
