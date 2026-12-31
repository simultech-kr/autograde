"""Keep class data and unreviewed materials out of the faculty handoff."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_mac_resume_lesson as lesson
finally:
    sys.path.pop(0)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def materials(tmp_path, monkeypatch):
    inputs = {"checks": tmp_path, "resume": tmp_path / "resume"}
    for name in ("setup", "student", "extra", "tour"):
        item = inputs[name] = tmp_path / (name + ".fixture")
        item.write_text(name)
    monkeypatch.setattr(lesson, "STUDENT_SHA", digest(inputs["student"]))
    monkeypatch.setattr(lesson, "TOUR_SHA", digest(inputs["tour"]))
    inputs["resume"].mkdir()
    sample = inputs["resume"] / f"Autograde-Semester-{lesson.VERSION}-Instructor-Only.zip"
    with ZipFile(sample, "w") as z:
        z.writestr("START.html", "home")
        for basis in ("best", "latest"):
            for filename in ("grades.csv", "submissions.zip", "check.html"):
                z.writestr(f"{basis}/{filename}", basis)
    for kind, directory, fields in (
        ("setup", "install", dict(setup_sha256=digest(inputs["setup"]))),
        ("lesson", "addition", dict(scores=[70, 100], instructor_zip_sha256=digest(inputs["extra"]))),
        ("authoring", "authoring", dict(scores=[60, 100])),
        ("resume", "resume", dict(scores=[60, 100, 60], restored_versions=[1, 2, 3],
                                  samples_sha256=digest(sample), restore_generated_no_submission=True,
                                  temporary_directories_removed=True, exact_server_answer=True,
                                  all_students_csv_and_sources=True)),
    ):
        path = tmp_path / directory / (kind + ".json")
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(dict(release=lesson.VERSION, passed=True, synthetic=True,
                                        production_approved=False, source_manifest_sha256="source",
                                        application_sha256="app", guide_sha256="guide",
                                        static_inventory_sha256="portal", **fields)))
        monkeypatch.setitem(lesson.REVIEWED, kind, digest(path))
    return inputs


def test_only_public_practice_is_packaged_for_students(materials, tmp_path):
    (materials["resume"] / "unreviewed.csv").write_text("private")
    dest = tmp_path / lesson.NAME
    assert lesson.build(dest, **materials) == digest(dest)
    with ZipFile(dest) as z:
        assert [p for p in z.namelist() if p.startswith("student/")] == [lesson.PRACTICE]
        assert z.read(lesson.PRACTICE) == b"student"
        assert z.read(lesson.EXTRA) == b"extra"
        assert not any("unreviewed" in p for p in z.namelist())


@pytest.mark.parametrize("field", ["setup", "student", "extra", "tour"])
def test_modified_handoff_input_fails_before_output(materials, tmp_path, field):
    materials[field].write_text("changed")
    dest = tmp_path / lesson.NAME
    with pytest.raises(ValueError, match="원본"):
        lesson.build(dest, **materials)
    assert not dest.exists()


@pytest.mark.parametrize("change", [
    {"release": "10.49.7"}, {"synthetic": False}, {"static_inventory_sha256": "other"},
    {"restore_generated_no_submission": False}, {"restored_versions": [1, 2, 2]},
])
def test_inconsistent_evidence_rejected_even_with_matching_digest(materials, monkeypatch, change):
    path = materials["resume"] / "resume.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | change))
    monkeypatch.setitem(lesson.REVIEWED, "resume", digest(path))
    with pytest.raises(ValueError, match="점검 기록|시험 기록"):
        lesson.contents(**materials)


def test_extra_settlement_member_is_not_distributed(materials, monkeypatch):
    sample, = materials["resume"].glob("*.zip")
    with ZipFile(sample, "a") as z:
        z.writestr("student-list.csv", "private")
    path = materials["resume"] / "resume.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"samples_sha256": digest(sample)}))
    monkeypatch.setitem(lesson.REVIEWED, "resume", digest(path))
    with pytest.raises(ValueError, match="정산 예제"):
        lesson.contents(**materials)
