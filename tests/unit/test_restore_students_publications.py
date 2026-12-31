"""Restoring an older backup must not re-publish a student's withdrawn content."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from autograde import deployment_backup, operations_cli
from autograde.backup_integrity import _offline, SnapshotCheckError
from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.course_deletion_runtime import configure_course_deletion
from autograde.course_gradebook import CourseGradebook
from autograde.course_runtime import CourseRuntimeRegistry
from autograde.deployment_backup import create_snapshot
from autograde.exam_papers import ExamPaperService
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.restore_students import check_students
from autograde.settings import AppPaths
from autograde.student_materials import StudentMaterialService
from test_gradebook_excel import excel
from test_student_materials import ZIP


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


@pytest.mark.parametrize("before", ["no_table", "empty", "draft", "hidden"])
def test_backup_before_publication_cannot_erase_student_grades(portal, capsys, before):
    paths, state, credential, backups = portal
    if before == "no_table":
        stale = create_snapshot(paths, backups)
    books = CourseGradebook(state)
    if before == "hidden":
        first = _grades(books, 32)
        books.hide(COURSE, first["draft_id"], first["revision"])
    if before in ("empty", "hidden"):
        stale = create_snapshot(paths, backups)
    draft = books.import_workbook(
        COURSE, excel([["학번", "중간", "출석", "교수자 기록"], [STUDENT, 0, None, 87]]), "synthetic.xlsx")
    if before == "draft":
        stale = create_snapshot(paths, backups)
    books.publish(COURSE, draft["draft_id"], draft["revision"], selected_columns=["column_2", "column_3"])
    expected = books.student_view(COURSE, credential)
    assert [item["value"] for item in expected["items"]] == [0, None]
    _verify_change(paths, backups, stale, capsys)
    restored = CourseGradebook(PlatformStateStore(paths.database))
    assert restored.student_view(COURSE, credential) == expected


def test_uninitialized_and_draft_only_gradebooks_agree_but_partial_schema_is_rejected(portal):
    paths, state, _, _ = portal
    snapshot = paths.root / "saved.sqlite3"
    snapshot.write_bytes(paths.database.read_bytes())
    books = CourseGradebook(state)
    books.import_workbook(COURSE, excel([["학번", "기말"], [STUDENT, 65]]), "draft.xlsx")
    with _offline(snapshot) as staged, _offline(paths.database) as current:
        check_students(staged, current)
        check_students(current, staged)
    with state._write() as db:
        db.execute("DROP TABLE course_gradebook_state")
    with _offline(snapshot) as staged, _offline(paths.database) as current:
        with pytest.raises(SnapshotCheckError) as caught:
            check_students(staged, current)
        assert caught.value.code == "reference_incomplete"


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


def _distributions(paths, state):
    materials = StudentMaterialService(state, paths.root / "student-materials", clock=lambda: NOW)
    original = _release(materials)
    material = materials.upload(COURSE, original["material_id"], filename=STUDENT + ".zip", data=ZIP,
                                revision=original["revision"], actor="teacher")
    exams = ExamPaperService(state, paths.root / "exam-papers", clock=lambda: NOW)
    paper = _release(exams, exam=True)
    return materials, material, exams, paper["paper_id"]


@pytest.mark.parametrize("damage", ["missing", "same-size"])
@pytest.mark.parametrize("kind", ["current", "history", "exam"])
def test_distribution_damage_prevents_verified_backup(portal, kind, damage):
    paths, state, credential, backups = portal
    materials, material, exams, paper = _distributions(paths, state)
    key = (COURSE, material["material_id"], credential.student_id)
    target = {
        "current": materials.file_for_instructor(*key),
        "history": materials.file_for_instructor_revision(*key, 1),
        "exam": exams.file_for_instructor(COURSE, paper),
    }[kind]
    if damage == "missing":
        target.unlink()
    else:
        target.write_bytes(b"x" * target.stat().st_size)
    with pytest.raises(SnapshotCheckError) as error:
        create_snapshot(paths, backups)
    assert error.value.code == "distribution_mismatch"
    assert all(secret not in str(error.value) for secret in (STUDENT, COURSE, target.name, str(paths.root)))
    assert json.loads((paths.root / ".operations/backup-status.json").read_text())["status"] == "failed"
    assert not list(backups.iterdir())


def test_old_backup_missing_removed_recipient_history_fails_even_with_valid_archive_digest(portal, monkeypatch):
    paths, state, credential, backups = portal
    materials, material, _, _ = _distributions(paths, state)
    key = (COURSE, material["material_id"], credential.student_id)
    materials.remove_recipient(*key, revision=material["revision"], actor="teacher")
    target = materials.file_for_instructor_revision(*key, 2)
    # Simulate a pre-check backup writer. Its manifest matches the files on disk
    # even though the last PDF/ZIP reference retained for the instructor is broken.
    target.unlink()
    with monkeypatch.context() as patch:
        patch.setattr(deployment_backup, "verify_snapshot", lambda path: None)
        snapshot = create_snapshot(paths, backups)
    target.write_bytes(ZIP)
    reference = paths.root.rename(paths.root.with_name("preserved"))
    archive = snapshot["archive"]
    options = dict(sha256=snapshot["sha256"], compare_data_root=reference)
    for check in (lambda: deployment_backup.verify_snapshot(archive, sha256=snapshot["sha256"]),
                  lambda: deployment_backup.rehearse_restore(archive, **options),
                  lambda: deployment_backup.restore_snapshot(archive, paths.root, **options)):
        with pytest.raises(SnapshotCheckError) as error:
            check()
        assert error.value.code == "distribution_mismatch"
        assert not paths.root.exists()


@pytest.mark.parametrize("closure", ["open", "archived", "deleted"])
def test_snapshot_preserves_only_retained_downloads_after_course_closure(portal, closure):
    paths, state, credential, backups = portal
    materials, material, exams, paper = _distributions(paths, state)
    exams.create(COURSE, title="Draft without an upload", opens_at=NOW, closes_at=LATER, actor="teacher")
    if closure != "open":
        courses = CourseAdminService(state)
        configure_course_deletion(paths, courses, CourseRuntimeRegistry(courses, lambda _: pytest.fail()))
        if closure == "archived":
            courses.set_status(COURSE, "archived")
        else:
            plan = courses.deletion_preview(COURSE)
            courses.delete_course(COURSE, confirm_course=COURSE, expected_state=plan["expected_state"])
    snapshot = create_snapshot(paths, backups)
    reference = paths.root.rename(paths.root.with_name("preserved"))
    options = dict(sha256=snapshot["sha256"], compare_data_root=reference)
    assert deployment_backup.rehearse_restore(snapshot["archive"], **options)["offline_checks_passed"]
    assert deployment_backup.restore_snapshot(snapshot["archive"], paths.root, **options)["restored"]
    restored = PlatformStateStore(paths.database)
    if closure == "open":
        downloads = StudentMaterialService(restored, materials.root, clock=lambda: NOW)
        key = (COURSE, material["material_id"], credential.student_id)
        assert downloads.download(*key).read_bytes() == ZIP
        assert downloads.file_for_instructor_revision(*key, 1).read_bytes() == PDF
    else:
        assert not list(materials.root.glob("mat_*"))
    if closure == "deleted":
        assert not list(exams.root.glob("ep_*"))
    else:
        assert ExamPaperService(restored, exams.root).file_for_instructor(COURSE, paper).read_bytes() == PDF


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
    "INSERT INTO course_gradebook_rows SELECT course_key,draft_id,'990002',NULL,3,values_json FROM course_gradebook_rows",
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
