"""Contract between the public Python lab and the teacher-only Mac package."""
from __future__ import annotations

import io
from pathlib import Path
import re
import runpy
import zipfile

import pytest

from autograde.python_workshop import build_workshop


ROOT = Path(__file__).resolve().parents[2]
BUILD = runpy.run_path(str(ROOT / "examples/python-workshop/browser/build_class.py"))


def test_all_four_lesson_links_use_the_real_teacher_presets_and_start_files():
    lessons = BUILD["_checked_lessons"](build_workshop)
    html = BUILD["_guide"](lessons).decode()
    expected = ["02-signal", "01-studio", "03-route", "04-votes"]
    assert re.findall(r'href="student/Autograde-Python-Lab.html#([^"]+)"', html) == expected
    assert re.findall(r"<code>teacher/([a-z0-9-]+).command</code>", html) == expected
    assert html.count('href="') == len(lessons) == 4
    launcher = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    for record in lessons:
        key = record["id"]
        assert launcher["LAB_PRESETS"][key.split("-")[1]] == "python-" + key
        assert record["title"] in html
    assert "<script" not in html and "교수자 전용" in html
    assert 'id="make-assignment"' in html and "덧셈 예시 넣기" in html
    assert 'id="make-assignment"' not in BUILD["_guide"](lessons, release="R10.7").decode()
    with pytest.raises(ValueError):
        BUILD["_guide"](lessons, release="new")


@pytest.mark.parametrize("changed", ["title", "starter", "practice", "output"])
def test_mismatched_student_and_server_material_is_rejected(changed):
    def different(preset):
        kit = build_workshop(preset)
        if changed == "title":
            kit["document"]["title"] = "다른 과제"
        if changed == "starter":
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, "w") as zipped:
                zipped.writestr("main.py", "print(1)")
            kit["starter"] = archive.getvalue()
        if changed in {"practice", "output"}:
            kit["document"]["tests"][0][changed] = False if changed == "practice" else "10\n"
        return kit

    with pytest.raises(ValueError, match="일치하지 않습니다"):
        BUILD["_checked_lessons"](different)


@pytest.mark.parametrize("args", [["--empty"], ["--restore-check"], [], ["--teach", "--check"]])
def test_lab_requires_an_explicit_temporary_class_or_check(monkeypatch, args):
    launcher = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    monkeypatch.setattr("sys.argv", ["demo", "--image", "local", "--lab", "signal", *args])
    with pytest.raises(SystemExit) as stopped:
        launcher["main"]()
    assert stopped.value.code == 2
