"""Exercise public and private Python lesson artifacts without fetching a browser or a runtime."""
from base64 import b64encode
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

from autograde import assignment_admin, python_lab_browser as lab, python_semester as course


ROOT = Path(__file__).resolve().parents[2] / "examples/python-workshop"
PACK = runpy.run_path(str(ROOT / "semester/build_semester.py"))
OLD = runpy.run_path(str(ROOT / "lessons/build.py"))
SCORES = {
    "01-studio": 80, "02-signal": 60, "03-route": 60, "04-votes": 40, "05-labels": 60,
    "06-attendance": 60, "07-ranking": 60, "08-grid": 60, "09-undo": 60, "10-summary": 80,
}


def unpack(raw):
    with ZipFile(io.BytesIO(raw)) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist()))
        return {key: archive.read(key) for key in archive.namelist()}


@pytest.fixture
def shell(tmp_path, monkeypatch):
    page = lab._PREFIX + b'[{"title":"unused"}]' + lab._SUFFIX + b'"stub"}</script>'
    path = tmp_path / lab.PACKAGE
    with ZipFile(path, "w") as archive:
        archive.writestr(lab.PAGE, page)
    monkeypatch.setattr(lab, "PAGE_SHA256", sha256(page).hexdigest())
    monkeypatch.setattr(lab, "PACKAGE_SHA256", sha256(path.read_bytes()).hexdigest())
    return path


@pytest.mark.parametrize("name", SCORES)
def test_import_and_student_projection_are_bound_to_the_same_sources(name):
    source = PACK["reviewed"](name)
    raw = PACK["teacher_archive"](name)
    if name in OLD["LESSONS"]:
        assert raw == OLD["lesson_zip"](name)
    doc, archives = assignment_admin._read_assignment_archive(raw)
    members = unpack(raw)
    assert json.loads(members["download-info.json"]) == {
        "origin": "web", "assignment_id": None, "draft_id": "draft_python_" + name, "unavailable": {}}
    assert (doc["language"], doc["mode"], doc["platform"]) == ("python", "direct", "linux")
    assert doc["negative_score"] == SCORES[name]
    assert [t["weight"] for t in doc["tests"]] == [20] * 5
    assert [t["public"] for t in doc["tests"]] == [True, True, False, False, False]
    grading = unpack(members["grading.zip"])
    assert json.loads(grading["tests.json"]) == {k: doc[k] for k in ("tests", "negative_score")}
    for role in ("negative", "solution"):
        code = source[role + ".py"].encode()
        assert unpack(archives[role]) == {"main.py": code}
        assert grading[role + "/main.py"] == code
    starter = unpack(archives["starter"])
    assert set(starter) == {"README.md", "main.py"}
    assert starter["main.py"].decode() == source["starter.py"]
    readme = starter["README.md"].decode()
    for case in doc["tests"]:
        assert case["evaluation"].strip() and case["hint"].strip()
        if case["public"]:
            assert all(case[key] in readme for key in ("input", "output", "title"))
        else:
            assert not any(case[key] in readme for key in ("input", "title", "hint", "evaluation"))
    assert course.public_lab(name) == dict(
        id="assigned", topic="수업 과제", title=doc["title"], task=doc["description"],
        starter=source["starter.py"],
        cases=[dict(name=t["title"], input=t["input"], output=t["output"]) for t in doc["tests"][:2]])


@pytest.mark.parametrize("name", SCORES)
def test_only_reviewed_examples_are_executed(name, tmp_path):
    # Use the hash-pinned local teaching fixtures only. Never execute an archive or student submission.
    material = PACK["reviewed"](name)
    for role, expected in (("starter", 0), ("negative", SCORES[name]), ("solution", 100)):
        points = 0
        for item in material["tests.json"]["tests"]:
            result = subprocess.run(
                [sys.executable, "-ISB", "-c", material[role + ".py"]], cwd=tmp_path, timeout=5,
                input=item["input"].encode(), capture_output=True, check=True)
            assert result.stderr == b""
            passed = result.stdout.replace(b"\r\n", b"\n") == item["output"].encode()
            if role != "starter" and item["public"]:
                assert passed
            if passed:
                points += item["weight"]
        assert points == expected


def test_teacher_index_is_pinned_and_describes_exact_downloads():
    assert list(course.STEPS) == list(SCORES)
    page = PACK["teacher_index"]().decode()
    for tag in ("style", "script"):
        block, = re.findall(rf"<{tag}>(.*?)</{tag}>", page, re.S)
        pin = b64encode(sha256(block.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page
    payload, = re.findall(r'<template id="data">(.*?)</template>', page, re.S)
    assert not set(payload) & set("<>&")
    rows = json.loads(payload)
    assert [row["name"] for row in rows] == list(SCORES)
    for row in rows:
        name = row["name"]
        doc = json.loads(unpack(PACK["teacher_archive"](name))["document.json"])
        assert row["cases"] == doc["tests"] and row["negative_score"] == SCORES[name]
        assert row["title"] == doc["title"] and row["starter"] == course.public_lab(name)["starter"]
        assert row["archive"] == name + "-all.zip"
        assert row["student"] == f"../student/Autograde-Python-{name}.zip"


def test_code_is_data_even_if_it_contains_html_delimiters(monkeypatch):
    marker = 'print("</template><script>hello()</script>&")\n'
    index = PACK["teacher_index"]
    original = PACK["reviewed"]
    monkeypatch.setitem(index.__globals__, "reviewed",
                        lambda name: {**original(name), "starter.py": marker})
    page = index().decode()
    payload, = re.findall(r'<template id="data">(.*?)</template>', page, re.S)
    assert "<script>hello()" not in page and "&" not in payload
    assert all(row["starter"] == marker for row in json.loads(payload))


def test_term_build_has_separate_deterministic_student_downloads(shell, tmp_path):
    build = PACK["build"]
    first, second = tmp_path / "one", tmp_path / "two"
    digest = build(first, shell)
    payload = (first / PACK["TEACHER_ZIP"]).read_bytes()
    assert sha256(payload).hexdigest() == digest == build(second, shell)
    items = unpack(payload)
    assert set(items) == {
        "README.md", "SHA256SUMS", "instructor/START.html",
        *(f"instructor/{name}-all.zip" for name in SCORES),
        *(f"student/Autograde-Python-{name}.zip" for name in SCORES)}
    for key, data in items.items():
        assert (first / key).read_bytes() == data
    sums = items.pop("SHA256SUMS")
    assert sums == "".join(f"{sha256(data).hexdigest()}  {key}\n"
                           for key, data in sorted(items.items())).encode()
    for name in SCORES:
        assert items[f"instructor/{name}-all.zip"] == PACK["teacher_archive"](name)
        files = unpack(items[f"student/Autograde-Python-{name}.zip"])
        assert list(files) == [lab.PAGE]
        before, after = files[lab.PAGE].split(lab._SUFFIX)
        assert before.startswith(lab._PREFIX) and after == b'"stub"}</script>'
        assert json.loads(before[len(lab._PREFIX):]) == [course.public_lab(name)]
    (first / "README.md").write_bytes(b"keep")
    with pytest.raises(ValueError):
        build(first, shell)
    assert (first / "README.md").read_bytes() == b"keep"


def test_late_disk_failure_does_not_leave_partially_delivered_materials(shell, tmp_path, monkeypatch):
    original = Path.open

    def limited(path, mode="r", *args, **kwargs):
        if mode == "xb" and path.name == "Autograde-Python-10-summary.zip":
            raise OSError("full disk")
        return original(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", limited)
    with pytest.raises(OSError, match="full disk"):
        PACK["build"](tmp_path / "out", shell)
    assert list(tmp_path.iterdir()) == [shell]


def test_mismatched_runtime_never_creates_output(tmp_path, shell):
    shell.write_bytes(b"substitute")
    with pytest.raises(lab.LabUnavailable):
        PACK["build"](tmp_path / "out", shell)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("file", ["solution.py", "tests.json"])
def test_mismatched_fixture_is_rejected(tmp_path, monkeypatch, file):
    folder = "05-labels"
    shutil.copytree(ROOT / "semester" / folder, tmp_path / folder)
    target = tmp_path / folder / file
    if file == "tests.json":
        data = json.loads(target.read_bytes())
        data["tests"][0]["public"] = 1
        target.write_text(json.dumps(data), encoding="utf-8")
    else:
        target.write_bytes(b"print('edited')\n")
    monkeypatch.setitem(PACK["reviewed"].__globals__, "ROOT", tmp_path)
    with pytest.raises(ValueError, match=folder):
        PACK["teacher_archive"](folder)


def test_extra_lesson_hash_and_catalog_are_checked(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        course.lesson("../01-studio")
    resources = tmp_path / "workshops"
    resources.mkdir()
    raw = b'{"01-studio":{}}\n'
    (resources / "python_semester.json").write_bytes(raw)
    monkeypatch.setattr(course, "files", lambda _: tmp_path)
    with pytest.raises(ValueError, match="버전"):
        course.bank()
    monkeypatch.setattr(course, "_PIN", sha256(raw).hexdigest())
    with pytest.raises(ValueError, match="목록"):
        course.bank()
