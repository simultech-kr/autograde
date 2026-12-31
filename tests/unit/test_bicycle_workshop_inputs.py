"""Small synthetic, pinned ZIPs exercise the lesson boundary without a release tree."""

from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
import os
from zipfile import ZipFile

import pytest

from scripts import bicycle_workshop_inputs as workshop


def _zip(**entries):
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return out.getvalue()


def _fixture(tmp_path, monkeypatch, change=""):
    rows = [(25, 0), (55, 1400), (26, 700), (71, 2800), (220, 4200)]
    tests = [dict(title=f"case{i}", input=f"{m}\n", output=f"{n}\n", weight=20.0,
                  public=i < 3, hint=f"hint{i}", evaluation=f"reason{i}",
                  **({"practice": True} if i < 3 else {})) for i, (m, n) in enumerate(rows)]
    if change == "case-count":
        tests.pop()
    elif change == "fee":
        tests[3]["output"] = "2100\n"
    elif change == "weights":
        tests[3]["weight"], tests[4]["weight"] = 30, 10
    elif change == "case-order":
        tests[3], tests[4] = tests[4], tests[3]
    elif change == "public":
        tests[4]["public"] = True
    elif change == "practice":
        tests[3]["practice"] = True
    elif change == "hint":
        tests[4]["hint"] = ""

    start, partial, solution = "return -1\n", "return incomplete\n", "return private_answer\n"
    starter = _zip(**{"main.py": start, "README.md": "71\n" if change == "readme" else "rules"})
    rubric = dict(negative_score=60, tests=tests)
    document = dict(title="Bicycle", description="rules", language="python", **rubric)
    if change == "score":
        document["negative_score"] = 40
    grading = _zip(**{"negative/main.py": partial,
                      "solution/main.py": start if change == "grading-solution" else solution,
                      "tests.json": json.dumps({} if change == "rubric" else rubric)})
    upload = _zip(**{"document.json": json.dumps(document), "download-info.json": "{}",
                     "grading.zip": grading, "starter.zip": starter,
                     "solution.zip": _zip(**{"main.py": solution}),
                     "negative.zip": _zip(**{"main.py": partial})})

    public = [dict(name=t["title"], input=t["input"], output=t["output"])
              for t in tests if t["public"] or change == "extra-case"]
    lesson = dict(id="assigned", topic="수업 과제", title="Bicycle", task="rules", starter=start, cases=public)
    data = dict(lessons=[lesson], worker="worker", bridge="bridge", notices=["notice"],
                assets={key: "asset" for key in ("pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")},
                version="3.12.7", pyodide="0.27.7")
    if change == "runtime":
        del data["assets"]["python_stdlib.zip"]
    if change == "private-code":
        data["worker"] += solution
    html = workshop.MARKER + json.dumps(data) + "</script>"
    if change == "private-hint":
        html += "<!--hint3-->"
    entries = {workshop.PAGE: html if change != "swapped" else "another"}
    if change == "extra-file":
        entries["solution.zip"] = upload
    files = {"student/practice.html": html.encode(), "student/practice.zip": _zip(**entries),
             "student/starter.zip": b"different" if change == "starter" else starter,
             "instructor-only/1-60.py": b"different" if change == "partial" else partial.encode(),
             "instructor-only/2-100.py": solution.encode()}
    folder = tmp_path / "lesson"
    for name, raw in files.items():
        (folder / name).parent.mkdir(exist_ok=True, parents=True)
        (folder / name).write_bytes(raw)
    instructor = tmp_path / "1.5.zip"
    instructor.write_bytes(upload)
    monkeypatch.setattr(workshop, "PINS", {name: sha256(data).hexdigest() for name, data in files.items()})
    monkeypatch.setattr(workshop, "INSTRUCTOR_SHA256", sha256(upload).hexdigest())
    return folder, instructor


def test_identical_downloads_from_only_the_pinned_inputs(tmp_path, monkeypatch):
    folder, teacher = _fixture(tmp_path, monkeypatch)
    (folder / "instructor-only/instructor.zip").write_bytes(b"obsolete")
    (folder / "student/roster.csv").write_text("private-student-info")
    first = workshop.collect(folder, teacher)
    assert first == workshop.collect(folder, teacher)
    assert "private-student-info" not in json.dumps(first)
    exports = first["exports"]
    assert b64decode(exports["student"], validate=True) == (folder / "student/practice.zip").read_bytes()
    assert b64decode(exports["instructor"], validate=True) == teacher.read_bytes()
    lesson = first["lesson"]
    assert lesson["partial"] == "return incomplete\n" and lesson["solution"] == "return private_answer\n"
    assert lesson["starter"] == first["runtimeData"]["lessons"][0]["starter"]
    assert lesson["cases"][3] == dict(label="case3", stdin="71\n", expected="2800\n", points=20,
                                      public=False, hint="hint3", evaluation="reason3")
    assert sum(test["points"] for test in lesson["cases"]) == 100
    assert len(first["runtimeData"]["lessons"][0]["cases"]) == 3


@pytest.mark.parametrize("name", [*workshop.PINS, "upload"])
def test_every_input_has_an_independent_pin(tmp_path, monkeypatch, name):
    folder, teacher = _fixture(tmp_path, monkeypatch)
    target = teacher if name == "upload" else folder / name
    target.write_bytes(target.read_bytes() + b"X")
    with pytest.raises(ValueError, match="SHA256"):
        workshop.collect(folder, teacher)


@pytest.mark.parametrize("change", [
    "case-count", "fee", "weights", "case-order", "public", "practice", "hint", "score", "rubric",
    "grading-solution", "partial", "starter", "runtime", "extra-case", "private-code", "private-hint",
    "readme", "swapped", "extra-file",
])
def test_rejects_inconsistencies_even_if_repinned(tmp_path, monkeypatch, change):
    folder, teacher = _fixture(tmp_path, monkeypatch, change)
    with pytest.raises(ValueError):
        workshop.collect(folder, teacher)


@pytest.mark.skipif(os.name == "nt", reason="Symbolic links may require elevated Windows rights")
def test_linked_input_folder_is_not_followed(tmp_path, monkeypatch):
    folder, teacher = _fixture(tmp_path, monkeypatch)
    alias = tmp_path / "alias"
    alias.symlink_to(folder, target_is_directory=True)
    with pytest.raises(ValueError, match="regular file"):
        workshop.collect(alias, teacher)
