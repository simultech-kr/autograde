"""Check the faculty-only delivery boundary with small synthetic inputs."""
from hashlib import sha256
from io import BytesIO
import json
import re
from zipfile import ZipFile

import pytest

from scripts import build_faculty_pack as pack


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    photos = {"feedback.html": b"feedback", "opening.html": b"opening",
              "walkthrough.html": b'<a href="practice.html">class</a>',
              "extra.csv": b"not authorized", "MAKE-LESSON.html": b"expired",
              "Browser-Notices.zip": b"expired"}
    previous = pack.packet(photos)
    (root / pack.hub.PORTABLE).write_bytes(previous)
    monkeypatch.setattr(pack.hub, "PORTABLE_SHA", sha256(previous).hexdigest())
    teacher = pack.packet({"document.json": b'{"title":"case"}'})
    for name, data in {
        pack.hub.LINKS["scores"]: b"photos",
        pack.hub.LINKS["editor"]: b"approved editor",
        pack.notices.INSTRUCTOR: teacher,
        pack.notices.STUDENT: b"public exercise",
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        monkeypatch.setitem(pack.hub.LESSON, name, sha256(data).hexdigest())
    (root / "student_roster.csv").write_bytes(b"not authorized")
    (root / "bicycle-120/student/grades.xlsx").write_bytes(b"not authorized")

    def render(editor, sample, *, featured):
        assert editor == b"approved editor" and sample == teacher and featured["title"] == "case"
        return b"teaching runtime"

    monkeypatch.setattr(pack.rehearsal, "render", render)
    monkeypatch.setattr(pack, "PRACTICE_PIN", sha256(b"teaching runtime").hexdigest())
    monkeypatch.setattr(pack.notices, "review", lambda pages: b"updated evidence")
    return root, root / pack.notices.DISTRIBUTION


def test_new_editor_needs_a_separate_review_and_does_not_relabel_old_zip(inputs, monkeypatch):
    root, old = inputs
    pack.build(root, old)
    original = old.read_bytes()
    target = root / pack.notices.POINTS_DISTRIBUTION
    editor = root / "new-editor.html"
    editor.write_bytes(b"approved editor")
    with pytest.raises(ValueError):
        pack.build(root, target, points_editor=editor)
    with pytest.raises(ValueError):
        pack.build(root, old, points_editor=editor)
    assert not target.exists()
    monkeypatch.setattr(pack.notices, "POINTS_EDITOR", sha256(editor.read_bytes()).hexdigest())
    monkeypatch.setattr(pack.notices, "review", lambda pages, *, review_points: b"current" if review_points else b"old")
    pack.build(root, target, points_editor=editor)
    with ZipFile(target) as result:
        assert result.read("Browser-Notices.zip") == b"current"
        assert pack.notices.POINTS_RELEASE in result.read("START.html").decode()
        assert pack.notices.POINTS_RELEASE in result.read("00-START-HERE.txt").decode()
    assert old.read_bytes() == original


def test_only_reviewed_inputs_enter_the_instructor_archive(inputs):
    folder, target = inputs
    assert pack.build(folder, target) == pack.build(folder, target, check=True)
    with ZipFile(target) as z:
        assert set(z.namelist()) == {
            "START.html", "00-START-HERE.txt", "SHA256SUMS", "practice.html",
            "scores.html", "walkthrough.html", "feedback.html", "opening.html",
            "MAKE-LESSON.html", "Browser-Notices.zip", pack.notices.INSTRUCTOR, pack.notices.STUDENT}
        assert not any(b"not authorized" in z.read(name) or b"expired" in z.read(name) for name in z.namelist())
        assert z.read("SHA256SUMS") == pack._manifest({k: z.read(k) for k in z.namelist() if k != "SHA256SUMS"})
        assert b'practice.html#standard' in z.read("walkthrough.html")
        html = z.read("START.html").decode()
        for tag in ("script", "style"):
            block, = re.findall(rf"<{tag}>(.*?)</{tag}>", html, re.S)
            assert pack.rehearsal._pin(block) in html
        for name in (pack.notices.INSTRUCTOR, pack.notices.STUDENT):
            assert sha256(z.read(name)).hexdigest() in html
        assert "connect-src 'none'" in html and "학생 공유 금지" in html and "@@" not in html
    with pytest.raises(FileExistsError):
        pack.build(folder, target)
    target.write_bytes(b"old bytes")
    with pytest.raises(ValueError):
        pack.build(folder, target, check=True)
    assert target.read_bytes() == b"old bytes"


@pytest.mark.parametrize("part", [pack.hub.PORTABLE, pack.hub.LINKS["scores"], pack.hub.LINKS["editor"],
                                  pack.notices.STUDENT, pack.notices.INSTRUCTOR, "runtime"])
def test_stale_sources_never_produce_a_partial_archive(inputs, monkeypatch, part):
    folder, target = inputs
    if part == "runtime":
        monkeypatch.setattr(pack, "PRACTICE_PIN", "a" * 64)
    else:
        (folder / part).write_bytes(b"changed")
    with pytest.raises(ValueError):
        pack.build(folder, target)
    assert not target.exists()


def test_rehearsal_keeps_original_and_seven_case_versions_separate(monkeypatch):
    rehearsal = pack.rehearsal
    base = [{"public": i < 3, "weight": 20} for i in range(5)]
    extra = [{"public": False, "weight": 10}] * 2
    monkeypatch.setattr(rehearsal.teaching, "_page", lambda *args: None)
    monkeypatch.setattr(rehearsal, "_lessons", lambda page: [{"key": "bicycle", "title": "bike", "tests": base}])
    runtime = dict(worker="", bridge="<script>x</script>", version="", notices=[], assets={}, pyodide="")
    safe = json.dumps(runtime).replace("<", r"\u003c")
    page = ('<script type="application/json" id="runtime">' + safe + '</script>').encode()
    doc = dict(title="bike", description="120", tests=base + extra)
    data = rehearsal.teaching.portal.block(rehearsal.render(page, b"teacher", featured=doc), "runtime")
    assert data["lessons"][0]["tests"] == base
    assert data["featured"]["tests"] == base + extra
    for change in (dict(public=True), dict(practice=True), dict(weight=5)):
        bad = dict(doc, tests=[*base, extra[0], {**extra[1], **change}])
        with pytest.raises(ValueError):
            rehearsal.render(page, b"teacher", featured=bad)
