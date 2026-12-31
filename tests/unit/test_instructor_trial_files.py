"""Import the exact three trial uploads using the production services."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from zipfile import ZipFile

import pytest

from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.course_gradebook import CourseGradebook
from autograde.gradebook_excel import parse_workbook
from autograde.instructor_trial_files import STUDENTS, build_files
from autograde.platform_state import PlatformStateStore
from autograde.student_materials import StudentMaterialService
from autograde.student_registration import StudentRegistration


COURSE = "come2201"


def test_reproducible_private_inputs_have_no_live_roster_or_disk_dependency(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    files = build_files()
    assert set(files) == {"roster.csv", "materials.zip", "grades.xlsx"}
    assert sum(map(len, files.values())) < 8192
    assert files == build_files()
    files.clear()
    assert not list(tmp_path.iterdir())
    for name in ("materials.zip", "grades.xlsx"):
        with ZipFile(BytesIO(build_files()[name])) as archive:
            assert archive.testzip() is None
            assert all(item.date_time == (1980, 1, 1, 0, 0, 0) for item in archive.infolist())
    with pytest.raises(TypeError):
        build_files(["actual-student"])


def test_roster_and_gradebook_preview_the_same_two_students():
    files = build_files()
    assert STUDENTS == ("990001", "990002")
    assert files["roster.csv"] == "학번\r\n990001\r\n990002\r\n".encode("utf-8-sig")
    assert StudentRegistration.parse_roster(files["roster.csv"]) == (set(STUDENTS), 0)
    parsed = parse_workbook(files["grades.xlsx"], "grades.xlsx")
    assert parsed["sheet_names"] == ["성적"]
    assert [c["label"] for c in parsed["columns"]] == ["중간고사", "개인 확인 문구", "교수자 메모"]
    assert [row["student_key"] for row in parsed["rows"]] == list(STUDENTS)
    assert [row["values"] for row in parsed["rows"]] == [
        {"column_2": 72, "column_3": "SEAT_ALPHA", "column_4": "FACULTY_ONLY"},
        {"column_2": 98, "column_3": "SEAT_BRAVO", "column_4": "FACULTY_ONLY"},
    ]


def test_teacher_can_publish_two_distinct_materials_and_only_the_selected_columns(tmp_path):
    files = build_files()
    state = PlatformStateStore(tmp_path / "state.sqlite3")
    CourseAdminService(state)
    enrollment = EnrollmentAdminService(state, b"s" * 32)
    now = datetime(2026, 9, 1, tzinfo=timezone.utc)
    materials = StudentMaterialService(state, tmp_path / "materials", clock=lambda: now)
    material = materials.create(COURSE, title="좌석 확인", instructions="", actor="teacher",
                                opens_at=now, closes_at=now + timedelta(hours=1))
    key = material["material_id"]

    def preview():
        return materials.prepare_batch(COURSE, key, revision=material["revision"],
                                       data=files["materials.zip"], actor="teacher")

    enrollment.add_student(COURSE, student_key=STUDENTS[0], password="123001")
    with pytest.raises(ValueError, match="990002"):
        preview()
    assert materials.get(COURSE, key)["file_count"] == 0
    enrollment.add_student(COURSE, student_key=STUDENTS[1], password="123002")
    review = preview()
    assert [(row["student_key"], row["filename"], row["change"]) for row in review["rows"]] == [
        ("990001", "990001.pdf", "new"), ("990002", "990002.pdf", "new")]
    applied = materials.apply_batch(COURSE, key, review["review_id"], actor="teacher")
    materials.publish(COURSE, key, revision=applied["revision"], actor="teacher")

    book = CourseGradebook(state)
    draft = book.import_workbook(COURSE, files["grades.xlsx"], "grades.xlsx")
    assert draft["matched_count"] == draft["student_count"] == 2
    assert draft["selected_columns"] == []
    book.publish(COURSE, draft["draft_id"], draft["revision"], selected_columns=["column_2", "column_3"])
    with ZipFile(BytesIO(files["materials.zip"])) as archive:
        assert archive.namelist() == ["990001.pdf", "990002.pdf"]
        for i, student in enumerate(STUDENTS):
            credential = state.get_student_password_credential(student_key=student, course_key=COURSE)
            own = materials.download(COURSE, key, credential.student_id).read_bytes()
            assert own == archive.read(f"{student}.pdf")
            assert f"(Seat {student})".encode() in own and STUDENTS[1 - i].encode() not in own
            assert book.student_view(COURSE, credential)["items"] == [
                {"key": "column_2", "label": "중간고사", "value": (72, 98)[i]},
                {"key": "column_3", "label": "개인 확인 문구", "value": ("SEAT_ALPHA", "SEAT_BRAVO")[i]},
            ]
