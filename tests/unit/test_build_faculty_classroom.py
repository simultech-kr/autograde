"""Small inputs for the private classroom ZIP. Chrome covers the actual 12-lesson workshop."""
from hashlib import sha256
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_classroom as kit
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX release build")


def test_welcome_keeps_tour_history_and_does_not_change_the_pinned_scripts():
    before = ('<script>unchanged()</script>Python 입문 · 교수자 시연 R10.39<a href="#flow">수업 화면</a>'
              '<small>R10.38 모의 수업 화면</small>이전 버전 시험 기록 · R10.38 R10.38 시험 서버에서').encode()
    text = kit.welcome(before).decode()
    assert "R10.38 모의 수업 화면" in text and "R10.39 시험 서버에서" in text
    assert text.count(kit.FIELD) == 2 and text.startswith("<script>unchanged()</script>")
    for bad in (before+before, before.replace(b"#flow", b"#none")):
        with pytest.raises(ValueError, match="메뉴"):
            kit.welcome(bad)


@pytest.fixture
def files(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    teacher, report = root / "teacher.zip", root / "class.json"
    inputs = {"START-HERE.html": b"start", "student/lab.zip": b"student", "MAKE-LESSON.html": b"private",
              "web-class.html": b"old"}
    teacher.write_bytes(kit.delivery._pack_preview(inputs))
    report.write_bytes(b"accepted")
    def pin(path, data):
        return path, len(data), sha256(data).hexdigest()
    lab = pin("lab.zip", b"student")
    monkeypatch.setattr(kit.field, "LAB", lab)
    monkeypatch.setitem(kit.delivery.RELEASES, kit.RELEASE, {
        "student": lab, "instructor": pin("teacher.zip", teacher.read_bytes()),
    })
    monkeypatch.setitem(kit.delivery.PREVIEWS, kit.RELEASE, set(inputs))
    monkeypatch.setattr(kit, "welcome", lambda data: data + b"-new")
    monkeypatch.setattr(kit.field, "render", lambda data: b"field:" + data)
    monkeypatch.setattr(kit.capacity, "SEMESTER_REPORT", sha256(report.read_bytes()).hexdigest())
    monkeypatch.setattr(kit.capacity, "render", lambda data: b"current:" + data)
    return teacher, report, root / kit.OUTPUT


def test_classroom_contains_only_reviewed_inputs_and_no_raw_student_or_trial_files(files):
    teacher, report, target = files
    record = kit.build(teacher, report, output=target)
    assert record["instructor_only"] and not record["production_approved"] and not record["publisher_signed"]
    assert kit.build(teacher, report, check=target) == record
    with ZipFile(target) as z:
        assert {k:z.read(k) for k in z.namelist()} == {
            "START-HERE.html": b"start-new", "student/lab.zip": b"student", "MAKE-LESSON.html": b"private",
            "web-class.html": b"current:accepted", kit.FIELD: b"field:student",
        }
    with pytest.raises(ValueError):
        kit.build(teacher, report, output=target)
    data = target.read_bytes()
    target.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    with pytest.raises(ValueError, match="일치"):
        kit.build(teacher, report, check=target)


@pytest.mark.parametrize("problem", ["student", "teacher", "report", "list", "name", "path"])
def test_unreviewed_or_mislabelled_inputs_never_published(files, problem, monkeypatch):
    teacher, report, target = files
    if problem == "student":
        monkeypatch.setitem(kit.delivery.RELEASES[kit.RELEASE], "student", ("lab.zip", 7, "0"*64))
    elif problem == "teacher":
        teacher.write_bytes(teacher.read_bytes()[:-1])
    elif problem == "report":
        report.write_bytes(b"replaced")
    elif problem == "list":
        monkeypatch.setitem(kit.delivery.PREVIEWS, kit.RELEASE, {"student/lab.zip"})
    elif problem == "name":
        target = target.with_name("student.zip")
    else:
        link = target.parent / "in"
        link.symlink_to(teacher)
        teacher = link
    with pytest.raises(ValueError):
        kit.build(teacher, report, output=target)
    assert not target.exists()
