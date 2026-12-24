"""Restoring an older backup must not re-publish a student's withdrawn content."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from autograde import operations_cli
from autograde.backup_integrity import _offline, SnapshotCheckError
from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.course_gradebook import CourseGradebook
from autograde.deployment_backup import create_snapshot
from autograde.exam_papers import ExamPaperService
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.restore_students import check_students
from autograde.settings import AppPaths
from autograde.student_materials import StudentMaterialService
from test_gradebook_excel import excel


COURSE = "come2201"
STUDENT = "990001"
OTHER = "990002"
NOW = datetime(2030, 12, 15, 4, tzinfo=timezone.utc)
LATER = NOW + timedelta(hours=1)
PDF = b"%PDF-1.4\nsynthetic private document\n%%EOF\n"


@pytest.fixture
def portal(tmp_path):
    paths = AppPaths(tmp_path.resolve() / "data").ensure()
    secret = create_or_load_auth_secret(paths.platform_auth_secret)
    state = PlatformStateStore(paths.database)
    CourseAdminService(state)
    students = EnrollmentAdminService(state, secret)
    for key, password in ((STUDENT, "841529"), (OTHER, "482675")):
        students.add_student(COURSE, student_key=key, name="Synthetic " + key, password=password)
    credential = state.get_student_password_credential(student_key=STUDENT, course_key=COURSE)
    backups = tmp_path / "backups"
    backups.mkdir(mode=0o700)
    return paths, state, credential, backups


def _grades(books, score):
    draft = books.import_workbook(COURSE, excel([["학번", "기말"], [STUDENT, score]]), "synthetic.xlsx")
    return books.publish(COURSE, draft["draft_id"], draft["revision"])


def _release(service, *, exam=False):
    draft = service.create(COURSE, title="Synthetic title", instructions="Private instructions",
                           opens_at=NOW, closes_at=LATER, actor="teacher")
    key = "paper_id" if exam else "material_id"
    fields = {} if exam else {"filename": STUDENT + ".pdf"}
    draft = service.upload(COURSE, draft[key], revision=draft["revision"], actor="teacher", data=PDF, **fields)
    return service.publish(COURSE, draft[key], revision=draft["revision"], actor="teacher")


def _cli(command, snapshot, paths, reference, capsys, *, denied=False):
    args = [command, snapshot["archive"], "--sha256", snapshot["sha256"], "--compare-data-root", str(reference)]
    if command == "restore":
        args.extend(["--target", str(paths.root)])
    assert operations_cli.main(args) == (1 if denied else 0)
    output = capsys.readouterr().out
    if denied:
        assert json.loads(output)["error"] == "student_publication_mismatch"
        assert all(value not in output for value in (STUDENT, OTHER, COURSE, "Synthetic", "Private instructions",
                                                   "841529", "synthetic.xlsx", "mat_", ".pdf", str(reference)))
    else:
        assert json.loads(output)["ok"]
    assert paths.root.exists() == (command == "restore" and not denied)


def _verify_change(paths, backups, stale, capsys):
    fresh = create_snapshot(paths, backups)
    reference = paths.root.with_name("preserved")
    paths.root.rename(reference)
    previous = reference / paths.database.name
    before = previous.read_bytes()
    for denied, snapshot in ((True, stale), (False, fresh)):
        for command in ("rehearse-restore", "restore"):
            _cli(command, snapshot, paths, reference, capsys, denied=denied)
            assert previous.read_bytes() == before


@pytest.mark.parametrize("change", ["hide", "replace"])
def test_gradebook_withdrawal_requires_fresh_snapshot(portal, capsys, change):
    paths, state, credential, backups = portal
    books = CourseGradebook(state)
    book = _grades(books, 32)
    assert books.student_view(COURSE, credential)["items"][0]["value"] == 32
    stale = create_snapshot(paths, backups)
    if change == "hide":
        books.hide(COURSE, book["draft_id"], book["revision"])
    else:
        _grades(books, 87)
    _verify_change(paths, backups, stale, capsys)
    restored = CourseGradebook(PlatformStateStore(paths.database)).student_view(COURSE, credential)
    if change == "hide":
        assert restored is None
    else:
        assert restored["items"][0]["value"] == 87


@pytest.mark.parametrize("change", [
    "archive", "remove", "replace-file", "re-add-same-file", "new-edition", "open-later", "close-earlier", "edit",
])
def test_personal_file_and_window_require_fresh_snapshot(portal, capsys, change):
    paths, state, credential, backups = portal
    service = StudentMaterialService(state, paths.root / "student-materials", clock=lambda: NOW)
    material = _release(service)
    mid = material["material_id"]
    opts = {"revision": material["revision"], "actor": "teacher"}
    stale = create_snapshot(paths, backups)
    if change == "archive":
        service.archive(COURSE, mid, **opts)
    elif change == "remove":
        service.remove_recipient(COURSE, mid, credential.student_id, **opts)
    elif change == "replace-file":
        service.upload(COURSE, mid, data=PDF.replace(b"private", b"updated"), filename=STUDENT + ".pdf", **opts)
    elif change == "re-add-same-file":
        removed = service.remove_recipient(COURSE, mid, credential.student_id, **opts)
        service.upload(COURSE, mid, revision=removed["revision"], actor="teacher", data=PDF, filename=STUDENT + ".pdf")
    elif change == "new-edition":
        draft = service.create_revision(COURSE, mid, change_note="replacement", **opts)
        service.publish(COURSE, draft["material_id"], revision=draft["revision"], actor="teacher")
    else:
        service.update(COURSE, mid, title=material["title"],
                       instructions="" if change == "edit" else material["instructions"],
                       opens_at=NOW + timedelta(minutes=5) if change == "open-later" else NOW,
                       closes_at=LATER - timedelta(minutes=5) if change == "close-earlier" else LATER, **opts)
    _verify_change(paths, backups, stale, capsys)


def test_archived_exam_cannot_be_reopened(portal, capsys):
    paths, state, _, backups = portal
    service = ExamPaperService(state, paths.root / "exam-papers", clock=lambda: NOW)
    exam = _release(service, exam=True)
    stale = create_snapshot(paths, backups)
    service.archive(COURSE, exam["paper_id"], revision=exam["revision"], actor="teacher")
    _verify_change(paths, backups, stale, capsys)


def test_new_drafts_receipts_and_broader_distribution_do_not_block_restore(portal, capsys):
    paths, state, credential, backups = portal
    books = CourseGradebook(state)
    _grades(books, 30)
    service = StudentMaterialService(state, paths.root / "student-materials", clock=lambda: NOW)
    material = _release(service)
    mid = material["material_id"]
    snapshot = create_snapshot(paths, backups)
    books.import_workbook(COURSE, excel([["학번", "기말"], [STUDENT, 65]]), "draft.xlsx")
    service.download(COURSE, mid, credential.student_id)
    updated = service.upload(COURSE, mid, data=PDF, filename=OTHER + ".pdf", actor="teacher",
                             revision=material["revision"])
    updated = service.update(COURSE, mid, title=material["title"], instructions=material["instructions"],
                             opens_at=NOW - timedelta(days=1), closes_at=LATER + timedelta(days=1),
                             revision=updated["revision"], actor="teacher")
    service.create_revision(COURSE, mid, change_note="unpublished", actor="teacher", revision=updated["revision"])
    reference = paths.root.with_name("preserved")
    paths.root.rename(reference)
    for command in ("rehearse-restore", "restore"):
        _cli(command, snapshot, paths, reference, capsys)


@pytest.mark.parametrize("sql", [
    "UPDATE course_gradebooks SET selected_json='[]'",
    "UPDATE course_gradebook_rows SET values_json='{}'",
    "UPDATE course_gradebook_rows SET student_id=NULL",
    "DELETE FROM course_gradebook_rows",
])
def test_unchanged_pointer_alone_is_not_authority_for_student_rows(portal, sql):
    paths, state, _, _ = portal
    _grades(CourseGradebook(state), 42)
    snapshot = paths.root / "saved.sqlite3"
    snapshot.write_bytes(paths.database.read_bytes())
    with state._write() as db:
        db.execute(sql)
    with _offline(snapshot) as staged, _offline(paths.database) as current:
        with pytest.raises(SnapshotCheckError) as caught:
            check_students(staged, current)
        assert caught.value.code == "student_publication_mismatch"


@pytest.mark.parametrize("table, column", [
    ("course_gradebook_rows", "values_json"),
    ("student_material_versions", "change_note"),
    ("student_material_files", "file_revision"),
])
def test_incomplete_release_schema_does_not_expose_sql_or_student_data(portal, table, column):
    paths, state, _, _ = portal
    _grades(CourseGradebook(state), 42)
    _release(StudentMaterialService(state, paths.root / "student-materials", clock=lambda: NOW))
    snapshot = paths.root / "saved.sqlite3"
    snapshot.write_bytes(paths.database.read_bytes())
    with state._write() as db:
        db.execute(f"ALTER TABLE {table} RENAME COLUMN {column} TO private_column")
    with _offline(snapshot) as staged, _offline(paths.database) as current:
        with pytest.raises(SnapshotCheckError) as caught:
            check_students(staged, current)
        assert caught.value.code == "reference_incomplete"
        assert all(value not in str(caught.value) for value in (table, column, "private_column", STUDENT, COURSE))
