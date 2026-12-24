"""The staff classroom contains a separate, byte-identical public handout."""
import base64
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from autograde.python_workshop import build_workshop


@pytest.fixture
def demo(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import build_python_live as release

    teacher = tmp_path / "teacher.zip"
    assignment = build_workshop()["document"]
    with ZipFile(teacher, "w") as z:
        z.writestr("instructor/assignment.json", json.dumps(assignment))
        for file in ("partial.py", "solution.py"):
            z.write(release.SOURCE / file, "instructor/" + file)
    monkeypatch.setattr(release, "KIT", sha256(teacher.read_bytes()).hexdigest())
    cases = [{"input": t["input"], "output": t["output"]} for t in assignment["tests"] if t["public"]]
    return release, teacher, cases


def public(demo, monkeypatch):
    release, teacher, cases = demo
    payload = {"lessons": [{"cases": cases}], "bridge": "<script>bridge</script>"}
    encoded = json.dumps(payload).replace("<", r"\u003c").encode()
    raw = b'<script type="application/json" id="data">' + encoded + b"</script>"
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        z.writestr(release.PUBLIC, raw)
    monkeypatch.setattr(release, "LAB_DIGEST", sha256(raw).hexdigest())
    monkeypatch.setattr(release.student, "build_handout", lambda *_: archive.getvalue())
    return raw


def test_separate_recipients_and_bound_scripts(demo, tmp_path, monkeypatch):
    tool, teacher, _ = demo
    raw = public(demo, monkeypatch)
    root = tmp_path / "release"
    one = tool.build(teacher, None, root)
    assert one == tool.build(teacher, None, tmp_path / "repeat")
    assert (root / "student" / tool.PUBLIC).read_bytes() == raw
    html = (root / tool.TEACHER).read_bytes()
    payload = json.loads(html.split(b'id="exercise">')[1].split(b"</script>")[0])
    assert base64.b64decode(payload["lab"], validate=True) == raw
    assert len(payload["tests"]) == 5 and len([r for r in payload["tests"] if r["public"]]) == 3
    assert b"unsafe-inline" not in html and b"connect-src" in html
    for file in ("teaching.css", "teaching.js"):
        data = (tool.HERE / "python_live" / file).read_text(encoding="utf-8")
        assert tool._script_hash(data).strip("'").encode() in html
    with ZipFile(root / tool.FACULTY) as z:
        assert z.namelist() == ["START-HERE.txt", tool.TEACHER]
        assert z.read(tool.TEACHER) == html
    with pytest.raises(ValueError):
        tool.build(teacher, None, root)


def test_public_and_private_rules_must_agree(demo, monkeypatch):
    tool, teacher, cases = demo
    cases[0]["output"] = "999"
    public(demo, monkeypatch)
    with pytest.raises(ValueError, match="공개 예제"):
        tool.render(teacher, None)


def test_unknown_input_stops_publication(demo, tmp_path, monkeypatch):
    tool, teacher, _ = demo
    public(demo, monkeypatch)
    monkeypatch.setattr(tool, "LAB_DIGEST", "0" * 64)
    with pytest.raises(ValueError, match="학생용"):
        tool.build(teacher, None, tmp_path / "new")
    assert not (tmp_path / "new").exists()
    teacher.write_bytes(b"incorrect")
    with pytest.raises(ValueError, match="교수자용"):
        tool.render(teacher, None)
