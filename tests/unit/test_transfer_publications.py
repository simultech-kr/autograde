"""Publication equality on synthetic databases, without starting a server."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tracemalloc

import pytest

pytest.importorskip("pwd", reason="Ubuntu classroom checks require POSIX")
from autograde.content_store import ContentService
from autograde.course_admin import CourseAdminService
from autograde.course_gradebook import CourseGradebook
from autograde.exam_papers import ExamPaperService
from autograde.platform_state import PlatformStateStore
from autograde.student_materials import StudentMaterialService
from scripts.portal_installer import transfer_publications as publications
from test_bundle_platform_state import BundleFixture, NOW as RECEIVED
from test_gradebook_excel import excel
from test_platform_state import PlatformFixture


COURSE = "come2201"
NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)
PDF = b"%PDF-1.4\nprivate-test\n%%EOF\n"
PRIVATE = "synthetic-private"


@pytest.fixture
def room(tmp_path):
    root = tmp_path.resolve() / "자료 ? #"
    root.mkdir()
    state = PlatformStateStore(root / "state.sqlite3")
    CourseAdminService(state)
    student = state.upsert_local_student(student_key="990001", auth_subject="local:990001")
    state.upsert_enrollment(student_id=student.id, course_key=COURSE)
    return root, state, student


def change(root, before, expected):
    after = publications.audit(root)
    assert {key for key in before if before[key] != after[key]} == {expected}
    return after


def issue(service, *, exam=False):
    row = service.create(COURSE, title=PRIVATE, actor="teacher", opens_at=NOW, closes_at=NOW + timedelta(days=1))
    code = row["paper_id" if exam else "material_id"]
    row = service.upload(COURSE, code, actor="teacher", revision=row["revision"], data=PDF,
                         **({} if exam else {"filename": "990001.pdf"}))
    return service.publish(COURSE, code, revision=row["revision"], actor="teacher")


def test_only_digests_in_isolated_python_and_no_write(room, tmp_path):
    root, state, _ = room
    issue(StudentMaterialService(state, root / "student-materials", clock=lambda: NOW))
    db = root / "state.sqlite3"
    before = (sha256(db.read_bytes()).digest(), db.stat().st_mtime_ns, set(root.iterdir()))
    expected = publications.audit(root)
    assert set(expected) == {"grades", "materials", "exams", "results", "content"}
    assert all(re.fullmatch("[a-f0-9]{64}", value) for value in expected.values())
    script = """import sys,json,runpy
from pathlib import Path
print(json.dumps(runpy.run_path(sys.argv[1])['audit'](Path(sys.argv[2]))))
"""
    command = [sys.executable, "-ISB", "-c", script, Path(publications.__file__).resolve(), root]
    run = subprocess.run(command, check=True, cwd=tmp_path, capture_output=True, timeout=15)
    assert not run.stderr and json.loads(run.stdout) == expected
    assert (sha256(db.read_bytes()).digest(), db.stat().st_mtime_ns, set(root.iterdir())) == before
    target = tmp_path.resolve() / "other"
    target.mkdir()
    with closing(sqlite3.connect(db)) as source, closing(sqlite3.connect(target / db.name)) as copy:
        source.backup(copy)
    assert publications.audit(target) == expected


def test_optional_gradebooks_drafts_hidden_and_replacement(room):
    root, state, _ = room
    before = publications.audit(root)
    books = CourseGradebook(state)
    empty = change(root, before, "grades")
    draft = books.import_workbook(COURSE, excel([["학번", "시험", "출석"], ["990001", 0, None]]), "synthetic.xlsx")
    stage = change(root, empty, "grades")
    current = books.publish(COURSE, draft["draft_id"], draft["revision"], selected_columns=["column_2"])
    visible = change(root, stage, "grades")
    books.hide(COURSE, current["draft_id"], current["revision"])
    hidden = change(root, visible, "grades")
    # Both snapshots have no public pointer. Undoing the withdrawal is still a change.
    assert hidden != stage and hidden != empty
    with state._write() as db:
        db.execute("UPDATE course_gradebook_rows SET values_json='{}'")
    change(root, hidden, "grades")


def test_personal_recipient_removed_then_same_file_reissued(room):
    root, state, student = room
    service = StudentMaterialService(state, root / "student-materials", clock=lambda: NOW)
    material = issue(service)
    mid = material["material_id"]
    released = publications.audit(root)
    assert service.download(COURSE, mid, student.id).read_bytes() == PDF
    requested = change(root, released, "materials")
    removed = service.remove_recipient(COURSE, mid, student.id, revision=material["revision"], actor="teacher")
    withdrawn = change(root, requested, "materials")
    assert not service.list_for_student(COURSE, student.id)
    files = {p.name: p.read_bytes() for p in service.root.iterdir()}
    service.upload(COURSE, mid, filename="990001.pdf", data=PDF, revision=removed["revision"], actor="teacher")
    assert {p.name: p.read_bytes() for p in service.root.iterdir()} == files
    assert service.list_for_student(COURSE, student.id)[0]["file_revision"] == 2
    assert change(root, withdrawn, "materials") != released


def test_private_zip_is_streamed_and_even_a_last_byte_change_is_detected(room):
    root, state, _ = room
    service = StudentMaterialService(state, root / "student-materials", clock=lambda: NOW)
    material = issue(service)
    with state._write() as db:
        db.execute("INSERT INTO student_material_batch_reviews VALUES (?,?,?,?,?,?,?,?,zeroblob(?))",
                   ("review", COURSE, material["material_id"], "teacher", material["revision"],
                    "2030-01-01", "2030-01-02", "{}", 5 << 20))
    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()
    try:
        baseline = publications.audit(root)
        if not was_tracing:
            assert tracemalloc.get_traced_memory()[1] < 2 << 20
    finally:
        if not was_tracing:
            tracemalloc.stop()
    with state._write() as db:
        rowid = db.execute("SELECT rowid FROM student_material_batch_reviews").fetchone()[0]
        with db.blobopen("student_material_batch_reviews", "data", rowid) as blob:
            blob[-1] = 1
    change(root, baseline, "materials")


def test_exam_requests_and_archived_state(room):
    root, state, student = room
    service = ExamPaperService(state, root / "exam-papers", clock=lambda: NOW)
    paper = issue(service, exam=True)
    released = publications.audit(root)
    service.download(COURSE, paper["paper_id"], student.id)
    requested = change(root, released, "exams")
    service.archive(COURSE, paper["paper_id"], revision=paper["revision"], actor="teacher")
    change(root, requested, "exams")


def test_content_recipient_draft_and_publication(room):
    root, state, student = room
    service = ContentService(state, root / "content", clock=lambda: NOW)
    row = service.create(COURSE, title=PRIVATE, actor="teacher", opens_at=NOW)
    key = row["collection_id"]
    row = service.upload(COURSE, key, revision=row["revision"], actor="teacher", path="readme.txt", data=b"text")
    draft = publications.audit(root)
    row = service.update(COURSE, key, revision=row["revision"], actor="teacher", title=PRIVATE,
                         instructions="", opens_at=NOW, closes_at=None, student_ids=[student.id])
    restricted = change(root, draft, "content")
    service.publish(COURSE, key, revision=row["revision"], actor="teacher", idempotency_key="initial_publication")
    visible = change(root, restricted, "content")
    service.withdraw(COURSE, key, revision=service.get(COURSE, key)["revision"], actor="teacher")
    change(root, visible, "content")


def test_manual_result_held_and_published_while_session_revocation_is_expected(room):
    root, state, _ = room
    lesson = BundleFixture(state)
    lesson.assignment(result_policy="manual")
    submission = lesson.submit().request.submission_id
    state.transition_bundle_submission(submission, "queued", at=RECEIVED)
    state.transition_bundle_submission(submission, "running", at=RECEIVED)
    pending = publications.audit(root)
    state.record_bundle_graded_result(submission, result_id="graded", score=8, max_score=10,
                                      at=RECEIVED + timedelta(minutes=2))
    held = change(root, pending, "results")
    state.publish_bundle_result(submission, at=RECEIVED + timedelta(minutes=3))
    published = change(root, held, "results")
    with state._write() as db:
        db.execute("UPDATE platform_sessions SET revoked_at='later'")
    assert publications.audit(root) == published


@pytest.mark.parametrize("factory", [BundleFixture, PlatformFixture])
def test_assignment_readiness_is_bidirectional(room, factory):
    root, state, _ = room
    assignment = factory(state).assignment()
    visible = publications.audit(root)
    update = state.set_bundle_assignment_availability if factory is BundleFixture else state.set_assignment_availability
    update(assignment.assignment_id, course_key=assignment.course_key, ready=False)
    change(root, visible, "results")


@pytest.mark.parametrize("sql", [
    "DROP TABLE course_gradebook_rows",
    "DROP TABLE student_material_requests",
    "ALTER TABLE content_releases RENAME COLUMN student_ids_json TO synthetic_private",
    "ALTER TABLE bundle_submission_results RENAME COLUMN published_at TO synthetic_private",
    "ALTER TABLE exam_paper_requests RENAME COLUMN request_count TO synthetic_private",
    "DELETE FROM platform_schema_migrations WHERE version=28",
    "DROP TABLE exam_paper_requests; CREATE VIEW exam_paper_requests AS SELECT 1",
])
def test_schema_failures_are_private(room, sql):
    root, state, _ = room
    CourseGradebook(state)
    with closing(sqlite3.connect(state.database)) as db:
        db.executescript(sql)
    with pytest.raises(ValueError, match="^transfer_publications$"):
        publications.audit(root)


@pytest.mark.parametrize("damage", ["alias", "linked", "hardlink", "wal", "journal", "missing", "invalid"])
def test_untrusted_or_incomplete_trees_are_not_accepted(room, tmp_path, damage):
    root, state, _ = room
    db = state.database
    if damage == "alias":
        alias = tmp_path.resolve() / "alias"
        alias.symlink_to(root, target_is_directory=True)
        root = alias
    elif damage == "linked":
        db.symlink_to(db.rename(root / "other"))
    elif damage == "hardlink":
        os.link(db, root / "extra")
    elif damage in ("wal", "journal"):
        db.with_name(db.name + "-" + damage).write_bytes(b"pending")
    elif damage == "missing":
        db.unlink()
    else:
        db.write_bytes(b"private")
    with pytest.raises(ValueError, match="^transfer_publications$"):
        publications.audit(root)
