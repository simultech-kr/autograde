"""The file meant for a class is independent of the private handoff."""
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import runpy
import shutil
import sys
import zipfile

import pytest


HERE = Path(__file__).resolve().parents[2] / "examples/python-workshop"
BUILD = runpy.run_path(str(HERE / "build_faculty_workshop.py"))
LESSON = BUILD["LESSON"]


def test_one_standalone_exercise_with_only_the_public_start_file():
    page = BUILD["student_page"]().decode()
    assert "{{" not in page
    assert "connect-src 'none'" in page
    assert "default-src 'none'" in page
    script, = re.findall(r"<script>(.*?)</script>", page, re.S)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in page
    assert not re.search(r"private/|reports/|https?://|\.zip|solution\.py|negative\.py|localStorage|cookie|fetch\(", page)
    starter, = re.findall(r'href="data:text/plain;base64,([^"]+)"', page)
    assert page.count("href=") == page.count("download=") == 1
    assert base64.b64decode(starter, validate=True) == (LESSON / "starter.py").read_bytes()
    tests = json.loads((LESSON / "tests.json").read_text("utf-8"))["tests"]
    for test in tests:
        if not test["public"]:
            for hidden in (test["input"].splitlines()[1], test["title"], test["hint"], test["evaluation"]):
                if len(hidden) >= 5:
                    assert hidden not in page and hidden.replace(" ", ",") not in page
    # A stronger check for single-value private cases: the complete set of
    # rendered traces equals the README and the two explicitly public cases.
    examples = re.findall(r"\{values:\[([\d,]+)\],seconds:(\d+),run:\[([\d,]+)\],best:\[([\d,]+)\]", script)
    public = ["75 80 20 99"] + [t["input"].splitlines()[1] for t in tests if t["public"] and t["practice"]]
    assert [e[0].replace(",", " ") for e in examples] == public
    for values, expected, current, peaks in examples:
        streak, best = 0, 0
        for value, length, record in zip(*(map(int, item.split(",")) for item in (values, current, peaks)), strict=True):
            streak = streak + 1 if value >= 70 else 0
            best = max(best, streak)
            assert (length, record) == (streak, best)
        assert int(expected) == best


@pytest.mark.parametrize("change", ["README.md", "starter.py", "visibility", "practice", "input", "output", "new_case"])
def test_public_practice_changes_require_review(change, tmp_path, monkeypatch):
    fixture = tmp_path / "signal"
    shutil.copytree(LESSON, fixture)
    monkeypatch.setitem(BUILD["student_page"].__globals__, "LESSON", fixture)
    if change in BUILD["PUBLIC"]:
        (fixture / change).write_bytes(b"changed")
    else:
        record = json.loads((fixture / "tests.json").read_text("utf-8"))
        tests = record["tests"]
        if change == "new_case":
            tests[-1].update(public=True, practice=True)
        else:
            tests[0][{"visibility": "public"}.get(change, change)] = False
        (fixture / "tests.json").write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError):
        BUILD["student_page"]()


def test_private_content_does_not_change_class_asset(tmp_path, monkeypatch):
    before = BUILD["student_page"]()
    fixture = tmp_path / "signal"
    shutil.copytree(LESSON, fixture)
    tests = json.loads((fixture / "tests.json").read_text("utf-8"))
    for test in tests["tests"]:
        if not test["public"]:
            test["input"] = test["title"] = test["hint"] = test["output"] = "PRIVATE"
    (fixture / "tests.json").write_text(json.dumps(tests), encoding="utf-8")
    for name in ("solution.py", "negative.py"):
        (fixture / name).unlink()
    monkeypatch.setitem(BUILD["student_page"].__globals__, "LESSON", fixture)
    assert BUILD["student_page"]() == before


def test_package_refuses_unreviewed_input_and_does_not_overwrite(tmp_path):
    sample = tmp_path / "sample.zip"
    sample.write_bytes(b"existing")
    with pytest.raises(ValueError, match="SHA-256"):
        BUILD["build"](sample, sample, tmp_path / "output.zip")
    assert not (tmp_path / "output.zip").exists()
    with pytest.raises(ValueError, match="새 ZIP"):
        BUILD["build"](sample, sample, sample)
    assert sample.read_bytes() == b"existing"


def test_workshop_checks_symlink_before_open(tmp_path):
    sample = tmp_path / "sample.zip"
    sample.write_bytes(b"existing")
    link = tmp_path / "link.zip"
    try:
        link.symlink_to(sample)
    except OSError as exc:
        if sys.platform == "win32" and exc.winerror == 1314:
            pytest.skip("Creating symlinks requires Windows developer mode or privilege")
        raise
    with pytest.raises(ValueError):
        BUILD["verified"](link, hashlib.sha256(sample.read_bytes()).hexdigest(), 10)
    assert sample.read_bytes() == b"existing"


def test_student_only_does_not_need_teacher_archives(tmp_path, monkeypatch):
    target = tmp_path / "공개 연습.html"
    monkeypatch.setattr(sys, "argv", ["build", "--student-only", "--output", str(target)])
    BUILD["main"]()
    assert target.read_bytes() == BUILD["student_page"]()
    assert list(tmp_path.iterdir()) == [target]
    with pytest.raises(SystemExit) as error:
        BUILD["main"]()
    assert error.value.code != 0


@pytest.mark.parametrize("args", [
    ["--student-only", "--presenter", "teacher.zip"],
    ["--student-only", "--evaluation", "admin.zip"],
    ["--student-only", "--live-mac", "server.zip"],
    ["--student-only", "--performance-report", "private.html"],
    ["--student-only", "--output", "file.zip"],
    ["--presenter", "teacher.zip"], [],
])
def test_student_and_instructor_outputs_cannot_be_mixed(tmp_path, args, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["build", "--output", "test.html", *args])
    with pytest.raises(SystemExit) as error:
        BUILD["main"]()
    assert error.value.code != 0
    assert not list(tmp_path.iterdir())


def _zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in sorted(files.items()):
            archive.writestr(zipfile.ZipInfo(name), data)
    return buffer.getvalue()


@pytest.fixture
def editions(tmp_path, monkeypatch):
    starter = _zip({"main.py": (LESSON / "starter.py").read_bytes(), "README.md": (LESSON / "README.md").read_bytes()})
    lesson = _zip({"starter.zip": starter})
    guide = runpy.run_path(str(HERE / "build_presenter.py"))["_teaching_guide"]("R9.5")
    old = {"START-HERE.html": guide.encode(), BUILD["MAC_ZIP"]: b"previous live ZIP",
           "Autograde-Python-Feedback-R9.5.html": b"feedback",
           "Python-Lessons-Teacher.zip": _zip({"02-signal-all.zip": lesson})}
    old["SHA256SUMS"] = BUILD["_manifest"](old)
    archives = {
        "PRESENTER_SHA": _zip({"Autograde-Python-0.5.34/" + name: data for name, data in old.items()}),
        "EVALUATION_SHA": _zip({n: b"R9.5" for n in ("Python-Readiness.html", "mac-class.html", "ubuntu-class.html")}),
        "LIVE_MAC_SHA": _zip({"Start.command": b"new live ZIP"}),
        "PERFORMANCE_SHA": b"Mac benchmark R9.6",
    }
    inputs = []
    for pin, data in archives.items():
        path = tmp_path / pin
        path.write_bytes(data)
        inputs.append(path)
        monkeypatch.setitem(BUILD["build"].__globals__, pin, hashlib.sha256(data).hexdigest())
    return inputs


def test_live_workshop_only_replaces_the_private_kit_and_adds_a_separately_labeled_report(editions, tmp_path):
    presenter, evaluation, mac, report = editions
    legacy = BUILD["workshop_files"](presenter, evaluation)
    assert legacy["START.html"] == (HERE / "faculty-workshop.html").read_bytes()
    assert legacy["private/" + BUILD["MAC_ZIP"]] == b"previous live ZIP"
    path = tmp_path / "live.zip"
    digest = BUILD["build"](presenter, evaluation, path, live_mac=mac, performance_report=report)
    assert digest == hashlib.sha256(path.read_bytes()).hexdigest()
    with zipfile.ZipFile(path) as z:
        assert not z.testzip()
        prefix = BUILD["LIVE_NAME"] + "/"
        assert all(n.startswith(prefix) for n in z.namelist())
        contents = {name.removeprefix(prefix): z.read(name) for name in z.namelist()}
        assert len(contents) == len(z.namelist())
    assert set(contents) == set(legacy) | {"reports/" + BUILD["PERFORMANCE"]}
    assert [n for n in contents if n.startswith("public/")] == ["public/Signal-Practice.html"]
    assert contents["public/Signal-Practice.html"] == BUILD["student_page"]()
    assert contents["private/" + BUILD["MAC_ZIP"]] == mac.read_bytes()
    assert not any(b"previous live ZIP" in data for data in contents.values())
    assert contents["reports/" + BUILD["PERFORMANCE"]] == report.read_bytes()
    for name, data in legacy.items():
        if name.startswith("reports/"):
            assert data == contents[name]
    for prefix in ("", "private/"):
        listed = contents[prefix + "SHA256SUMS"].decode().splitlines()
        actual = [f"{hashlib.sha256(data).hexdigest()}  {name.removeprefix(prefix)}"
                  for name, data in sorted(contents.items()) if name.startswith(prefix) and name != prefix + "SHA256SUMS"]
        assert listed == actual
    start = contents["START.html"].decode()
    assert "R9.7" in start and "R9.6" in start and "R9.5" in start
    links = re.findall(r'href="([^"]+)"', start)
    assert len(links) == 7 and set(links) <= set(contents)
    for name in ("START.html", "private/START-HERE.html"):
        page = contents[name].decode()
        assert "교수자 실습판 R9.5" not in page
        assert BUILD["MAC_ZIP"] in page
        for label in ("Start.command", "학생 실습 → 첫 답안 제출", "직접 수정해 채점하기",
                      "main.py", "수정 답안 재제출"):
            assert label in page


@pytest.mark.parametrize("index", [2, 3])
def test_new_materials_must_be_paired_and_match_both_reviewed_hashes(editions, tmp_path, index):
    presenter, evaluation, mac, report = editions
    target = tmp_path / "rejected.zip"
    with pytest.raises(ValueError, match="함께"):
        BUILD["build"](presenter, evaluation, target, live_mac=mac if index == 2 else None,
                       performance_report=report if index == 3 else None)
    editions[index].write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        BUILD["build"](presenter, evaluation, target, live_mac=mac, performance_report=report)
    assert not target.exists()
