"""Keep lecture exercises and the instructor-only ZIP completely separate."""
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

from autograde import python_semester as course, python_lab_browser as lab

SOURCE = Path(__file__).resolve().parents[2] / "examples/python-workshop/semester"


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.syspath_prepend(str(SOURCE))
    import build_classroom
    return build_classroom


@pytest.mark.parametrize("key", course.STEPS)
def test_public_handout_is_one_lesson_with_two_cases_only(tool, key):
    material = course.lesson(key)
    projected = tool.student_lesson(key)
    assert set(projected) == {"id","topic","title","task","starter","cases"}
    assert len(projected["cases"]) == 2
    assert projected["starter"] == material["starter.py"]
    public = json.dumps(projected, ensure_ascii=False)
    for case in material["tests.json"]["tests"]:
        assert (case["title"] in public) == case["public"]
        assert case["hint"] not in public and case["evaluation"] not in public


@pytest.mark.parametrize("corruption", ["source", "hidden", "practice", "projection"])
def test_changed_export_cannot_inject_private_values(tool, monkeypatch, corruption):
    key = "02-signal"
    lesson = course.lesson(key)
    projection = course.public_lab(key)
    monkeypatch.setattr(tool,"reviewed",lambda _: lesson)
    monkeypatch.setattr(course,"public_lab",lambda _: projection)
    if corruption == "source":
        lesson["starter.py"] = projection["starter"] = lesson["solution.py"]
    elif corruption == "hidden":
        lesson["README.md"] += "\n" + lesson["tests.json"]["tests"][2]["hint"]
        projection["task"] = lesson["README.md"].strip()
    elif corruption == "practice":
        lesson["tests.json"]["tests"][2]["public"] = True
    else:
        projection["hint"] = "teacher only"
    with pytest.raises(ValueError):
        tool.student_lesson(key)


def test_public_zip_construction_and_csp_are_independent_of_private_code(tool, tmp_path, monkeypatch):
    runtime = dict(worker="reviewed", bridge="<script>bridge</script>", assets={}, notices=[],
                   version="3.12.7", pyodide="test")
    trusted = lab._PREFIX + tool.encoded([]) + b"," + tool.encoded(runtime)[1:] + b"</script>"
    monkeypatch.setattr(lab, "PAGE_SHA256", sha256(trusted).hexdigest())
    monkeypatch.setattr(tool, "verified_page", lambda _: trusted)
    monkeypatch.setattr(tool, "verify_runtime", lambda _: None)
    notice = dict(title="synthetic",url="internal",text="</script>")
    monkeypatch.setattr(tool, "extra_notices", lambda:[notice])
    old = tool.preview_data
    def with_private(page):
        data = old(page)
        data["lessons"][0]["solution"] = "</script><b>synthetic private answer</b>"
        return data
    monkeypatch.setattr(tool,"preview_data",with_private)
    page = tool.render(tmp_path).decode()
    assert tool.NAME.rsplit("-", 1)[1] + " 내부 평가판" in page
    assert "@CLASSROOM_RELEASE@" not in page
    assert "connect-src 'none'" in page and "unsafe-inline" not in page
    assert "synthetic private answer" in page and "<b>synthetic private answer" not in page
    assert "localStorage" not in page and "sessionStorage" not in page
    for tag in ["style","script"]:
        raw, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        assert "'sha256-" + b64encode(sha256(raw.encode()).digest()).decode() + "'" in page
    data = json.loads(page.split('id="data">', 1)[1].split("</script>",1)[0])
    for item in data["lessons"]:
        handout = item["handout"]
        assert handout["name"] == tool.student_filename(item["key"])
        raw = b"".join(b64decode(x,validate=True) for x in
                       (handout["start"],data["publicBody"],handout["end"]))
        assert sha256(raw).hexdigest() == handout["digest"]
        with ZipFile(BytesIO(raw)) as z:
            assert z.namelist() == [lab.PAGE]
            student = z.read(lab.PAGE)
        assert b"synthetic private answer" not in student
        student_data = json.loads(student.split(b'id="data">')[1].split(b"</script>")[0])
        assert student_data == dict(runtime,notices=[notice],lessons=[course.public_lab(item["key"])])
    with pytest.raises(lab.LabUnavailable):
        tool.public_archives(trusted + b"extra", [notice])


def test_reproducible_single_file_kit_never_replaces_existing_output(tool, tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "render", lambda _: b"offline classroom")
    a,b=tmp_path/"1",tmp_path/"2"
    assert tool.build(None,a) == tool.build(None,b)
    assert len(list(a.iterdir())) == 3
    with ZipFile(a / (tool.NAME + ".zip")) as z:
        assert z.namelist() == [tool.FACULTY] and z.read(tool.FACULTY) == b"offline classroom"
    with pytest.raises(ValueError):
        tool.build(None,a)
    alias = tmp_path / "new"
    alias.symlink_to(tmp_path/"absent")
    with pytest.raises(ValueError):
        tool.build(None,alias)
    assert not (tmp_path/"absent").exists()
