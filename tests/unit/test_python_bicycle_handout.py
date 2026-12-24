"""Only authenticated public materials can reach the one-page student ZIP."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from autograde.python_workshop import build_workshop


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import python_bicycle_handout
    return python_bicycle_handout


@pytest.fixture
def teacher(tmp_path, monkeypatch, tool):
    def prepare(lesson):
        path = tmp_path / "teacher.zip"
        with ZipFile(path, "w") as z:
            z.writestr("student/starter.zip", lesson["starter"])
            z.writestr("instructor/assignment.json", json.dumps(lesson["document"]))
            z.writestr("instructor/grading-private.zip", lesson["grading"])
            z.writestr("instructor/solution.py", "PRIVATE ANSWER")
        monkeypatch.setattr(tool, "TEACHER_SHA256", sha256(path.read_bytes()).hexdigest())
        return path
    return prepare


def test_exact_public_lesson_and_runtime_only(tool, teacher, monkeypatch, tmp_path):
    sample = build_workshop()
    lab = tool.lab
    source = teacher(sample)
    data = dict(worker="worker", bridge="<script>bridge</script>", assets={},
                notices=[{"title": str(i)} for i in range(9)], version="3.12.7", pyodide="0.27.7")
    encoded = json.dumps(data).replace("<", r"\u003c").encode()
    page = (b"csp" + lab._PREFIX + b'["old lesson"],' + encoded[1:]
            + b"</script>original scripts")
    package = tmp_path / "lab.zip"
    with ZipFile(package, "x") as z:
        z.writestr(lab.PAGE, page)
    monkeypatch.setattr(lab, "PAGE_SHA256", sha256(page).hexdigest())
    monkeypatch.setattr(lab, "PACKAGE_SHA256", sha256(package.read_bytes()).hexdigest())
    monkeypatch.setattr(tool, "verify_runtime", lambda _: None)

    public = tool.build_handout(source, package)
    assert public == tool.build_handout(source, package)
    with ZipFile(BytesIO(public)) as z:
        assert z.namelist() == [lab.PAGE]
        html = z.read(lab.PAGE)
    assert html.startswith(b"csp" + lab._PREFIX) and html.endswith(b"</script>original scripts")
    assert b"old lesson" not in html and b"PRIVATE ANSWER" not in html
    payload = json.loads(html.split(b'id="data">')[1].split(b"</script>")[0])
    lesson, = payload.pop("lessons")
    assert payload == tool.runtime(package) == {**data, "notices": data["notices"] + tool.extra_notices()}
    assert len(payload["notices"]) == 14
    assert set(lesson) == {"id", "topic", "title", "task", "starter", "cases"}
    with ZipFile(BytesIO(sample["starter"])) as z:
        assert lesson["task"] == z.read("README.md").decode().strip()
        assert lesson["starter"] == z.read("main.py").decode()
    assert [(c["input"], c["output"]) for c in lesson["cases"]] == [
        ("30\n", "0\n"), ("50\n", "1000\n"), ("31\n", "500\n")]
    for case in lesson["cases"]:
        assert set(case) == {"name", "input", "output"}
    student = json.dumps(lesson, ensure_ascii=False)
    for case in sample["document"]["tests"]:
        assert (case["title"] in student) == case["public"]
        assert case["hint"] not in student and case["evaluation"] not in student


@pytest.mark.parametrize("change", ["starter", "description", "public", "practice", "input", "private"])
def test_even_repacking_teacher_cannot_change_reviewed_public_fields(tool, teacher, change):
    sample = build_workshop()
    doc = sample["document"]
    if change == "starter":
        sample["starter"] = sample["grading"]
    elif change == "description":
        doc["description"] += "private content"
    elif change == "private":
        doc["tests"][-1].update(public=True, practice=True)
    else:
        doc["tests"][0][change] = "changed" if change == "input" else False
    with pytest.raises(ValueError, match="학생"):
        tool.public_lesson(teacher(sample))


def test_no_zip_processing_before_digest_checks(tool, tmp_path):
    unknown = tmp_path / "unknown.zip"
    unknown.write_bytes(b"invalid zip")
    with pytest.raises(ValueError, match="교수자 ZIP"):
        tool.public_lesson(unknown)
    with pytest.raises(tool.lab.LabUnavailable):
        tool.runtime(unknown)
