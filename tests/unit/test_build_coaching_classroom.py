"""Exercise the distribution boundaries with small, fully local ZIPs."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
try:
    from autograde.assignment_import_help import VISIT_ASSIGNMENT, mismatch
    from scripts import build_coaching_classroom as kit
finally:
    del sys.path[:2]


def _digest(raw):
    return sha256(raw).hexdigest()


def _archive(files):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.fixture
def pair(tmp_path, monkeypatch):
    source = tmp_path.resolve() / "원본"
    (source / "professor").mkdir(parents=True)
    (source / "student").mkdir()
    public = json.dumps("line = input()\n# 한 줄을 출력하세요.\n", ensure_ascii=False).encode()
    monkeypatch.setattr(kit.visit, "LEARNER_HTML", _digest(public))
    example = kit.visit.try_page(public)

    def prepare(*, extra=False, mismatched=False, wrong_code=False, missing=None, tampered=None):
        files = {kit.visit.PAGE: public}
        if extra:
            files["instructor/solution.py"] = b"private"
        student = _archive(files)
        assets = {kit.visit.TEACHER: _archive({"solution.zip": b"private"}),
                  "professor/MAKE-LESSON.html": b"editor",
                  "professor/Browser-Notices.zip": _archive({"notices.txt": b"terms"})}
        monkeypatch.setattr(kit, "PROFESSOR_FILES", {k: _digest(v) for k, v in assets.items()})
        if missing:
            del assets[missing]
        if tampered:
            assets[tampered] += b"!"
        private = _archive({kit.STUDENT: b"other" if mismatched else student,
                            "TRY.html": b"wrong" if wrong_code else example,
                            **assets,
                            "professor/answers.txt": b"private"})
        for name, label, data in ((kit.VISIT, "VISIT_PIN", private), (kit.STUDENT, "STUDENT_PIN", student)):
            (source / name).write_bytes(data)
            monkeypatch.setattr(kit, label, (len(data), _digest(data)))
        return source, source.parent / kit.NAME

    return prepare


def test_release_anchors_and_start_links():
    assert kit.VISIT_PIN == (44348187, "e12e101c7f43156b381bdceb2b570f47f23dd7d873c911b24153f8f123de8105")
    assert kit.STUDENT_PIN == (6822587, "3507f796a75099c0afe2b162adb2717b18b3baf6c32bd09c39e11d1fe7bab2cc")
    assert kit.STUDENT_PIN[1] == kit.visit.LEARNER_ZIP
    assert _digest(kit.coaching.render()) == kit.COACHING_SHA
    assert _digest(kit.START.read_bytes()) == kit.START_SHA
    links = re.findall(r"""href=["']([^"'#]+)["']""", kit.START.read_text(encoding="utf-8"))
    assert set(links) == {"professor/Autograde-Instructor-Python.zip", "professor/MAKE-LESSON.html",
                          kit.STUDENT, "professor/Coaching.html", "professor/visit/TRY.html"}


def test_classroom_zip_is_reproducible_and_only_the_public_file_is_under_student(pair):
    source, output = pair()
    (source / "server").mkdir()
    (source / "server/private.zip").write_bytes(b"admin only")
    (source / "student/answers.txt").write_bytes(b"private")
    (source / "professor/Coaching.html").write_bytes(b"untrusted copy")
    result = kit.build(source, output)
    assert result["sha256"] == _digest(output.read_bytes())
    assert result["audience"] == "instructor" and not result["production_approved"] and not result["signed"]
    assert kit.build(source, output, check=True) == result
    another = output.parent / "repeat" / kit.NAME
    another.parent.mkdir()
    os.utime(source / kit.STUDENT, (1234567890, 1234567890))
    assert kit.build(source, another) == result
    assert output.read_bytes() == another.read_bytes()
    with ZipFile(output) as z:
        names = ["Feedback.html", "START.html", "professor/Coaching.html", "professor/visit/TRY.html", kit.STUDENT,
                 "professor/Autograde-Instructor-Python.zip", "professor/MAKE-LESSON.html",
                 "professor/Browser-Notices.zip"]
        assert z.namelist() == sorted([*names, "SHA256SUMS"])
        assert z.read("SHA256SUMS").decode() == "".join(
            f"{_digest(z.read(name))}  {name}\n" for name in sorted(names))
        assert z.read("professor/Coaching.html") == kit.coaching.render()
        assert z.read("START.html") == kit.START.read_bytes()
        assert kit.VISIT not in z.namelist()
        assert z.read(kit.STUDENT) == (source / kit.STUDENT).read_bytes()
        with ZipFile(source / kit.VISIT) as instructor:
            for name in kit.PROFESSOR_FILES:
                assert z.read(name) == instructor.read(name)
            assert z.read("professor/visit/TRY.html") == instructor.read("TRY.html")
            assert z.read(kit.STUDENT) == instructor.read(kit.STUDENT)
    original = output.read_bytes()
    with pytest.raises(FileExistsError):
        kit.build(source, output)
    assert output.read_bytes() == original
    changed = b"!" + original[1:]
    output.write_bytes(changed)
    with pytest.raises(ValueError):
        kit.build(source, output, check=True)
    assert output.read_bytes() == changed


def test_first_local_header_activates_the_real_import_recovery_hint(pair):
    source, output = pair()
    kit.build(source, output)
    with output.open("rb") as stream:
        message = mismatch(stream.read(126))
    assert VISIT_ASSIGNMENT == kit.visit.TEACHER and VISIT_ASSIGNMENT in message
    assert "시연 ZIP 전체" in message
    with ZipFile(output) as z:
        assert z.namelist()[0] == "Feedback.html"
        html = z.read("Feedback.html").decode()
    assert VISIT_ASSIGNMENT in html and "정답과 비공개" in html
    assert re.findall(r'href="([^"]*)"', html) == ["START.html"]
    assert "<script" not in html and "default-src 'none'" in html
    style, = re.findall(r"<style>(.*?)</style>", html, re.S)
    pin = b64encode(sha256(style.encode()).digest()).decode()
    assert f"style-src 'sha256-{pin}'" in html


@pytest.mark.parametrize("problem", ["extra", "mismatched", "wrong_code"])
def test_inconsistent_lesson_is_rejected_even_with_matching_package_digests(pair, problem):
    source, output = pair(**{problem: True})
    with pytest.raises(ValueError):
        kit.build(source, output)
    assert not output.exists()


@pytest.mark.parametrize("name", [kit.VISIT, kit.STUDENT])
def test_self_reported_digest_never_authorises_a_changed_archive(pair, name):
    source, output = pair()
    raw = bytearray((source / name).read_bytes())
    raw[10] ^= 1
    (source / name).write_bytes(raw)
    (source / "SHA256SUMS").write_text(f"{_digest(raw)}  {name}\n")
    with pytest.raises(ValueError):
        kit.build(source, output)
    assert not output.exists()


@pytest.mark.parametrize("name", list(kit.PROFESSOR_FILES))
@pytest.mark.parametrize("problem", ["missing", "tampered"])
def test_reviewed_registration_archive_editor_and_notices_are_mandatory(pair, name, problem):
    source, output = pair(**{problem: name})
    with pytest.raises(ValueError, match=re.escape(name)):
        kit.build(source, output)
    assert not output.exists()


def test_no_public_destination_or_output_inside_original(pair):
    source, output = pair()
    (output.parent / "student").mkdir()
    for path in (source / kit.NAME, output.parent / "student" / kit.NAME, output.parent / Path(kit.STUDENT).name):
        with pytest.raises(ValueError):
            kit.build(source, path)
        assert not path.exists()


@pytest.mark.skipif(os.name != "posix", reason="Creating symlinks requires privileges on Windows")
def test_no_symlinked_input_or_destination(pair):
    source, output = pair()
    original = source / kit.STUDENT
    real = original.rename(source / "copy.zip")
    original.symlink_to(real)
    with pytest.raises(ValueError):
        kit.build(source, output)
    assert not output.exists()
    dangling = output.parent / "not-yet-created.zip"
    output.symlink_to(dangling)
    with pytest.raises(ValueError):
        kit.build(source, output)
    assert output.is_symlink() and not dangling.exists()


def test_assembled_classroom_rejects_additional_handouts_and_modified_tools(tmp_path):
    source = os.environ.get("AUTOGRADE_COACHING_INPUTS")
    inspector = os.environ.get("AUTOGRADE_COACHING_COMPARISON")
    if not source and not inspector:
        pytest.skip("Supply the reviewed professor inputs and installation comparator")
    assert source and inspector
    result = tmp_path.resolve() / kit.CLASSROOM
    options = dict(source=Path(source), output=result, comparison=Path(inspector))
    report = kit.build(**options)
    assert report["manifest_sha256"] == _digest((result / "SHA256SUMS").read_bytes())
    assert not report["production_approved"] and not report["signed"]
    assert kit.build(**options, check=True) == report
    with pytest.raises(FileExistsError):
        kit.build(**options)

    extra = result / "student" / "private.zip"
    extra.write_bytes((result / kit.NAME[:-4] / kit.visit.TEACHER).read_bytes())
    with pytest.raises(ValueError):
        kit.build(**options, check=True)
    assert extra.is_file()  # checks never delete user data
    extra.unlink()
    tool = result / "Autograde-Compare.pyz"
    tool.write_bytes(b"changed")
    with pytest.raises(ValueError):
        kit.build(**options, check=True)
    assert tool.read_bytes() == b"changed"
    fresh = result.parent / "second"
    fresh.mkdir()
    with pytest.raises(ValueError):
        kit.build(Path(source), fresh / kit.CLASSROOM, comparison=result)
    assert not list(fresh.iterdir())
