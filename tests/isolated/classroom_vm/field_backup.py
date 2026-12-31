"""Check the installed backup monitor between HTTPS lessons in disposable guests.

No credentials or HTTP sessions here: the service is stopped for the backup
steps. Verify the committed download receipts written by the real clients.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
import re
import sqlite3
import stat


TITLE = "교체 점검 전용 철회 시험지"
PDF = b"%PDF-1.4\n% temporary synthetic publication\n%%EOF\n"


def _ledger(paths, phase):
    with closing(sqlite3.connect(paths.database.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        courses = db.execute("""
            SELECT c.course_key FROM admin_courses c
            JOIN course_gradebook_state g USING(course_key)
            JOIN course_gradebooks b ON b.course_key=c.course_key AND b.draft_id=g.publication_id
            WHERE c.status='active' AND b.status='published'
            AND EXISTS(SELECT 1 FROM course_gradebook_rows WHERE draft_id=b.draft_id AND student_id IS NOT NULL)
            AND EXISTS(SELECT 1 FROM student_materials m JOIN student_material_files f USING(material_id)
                       WHERE m.course_key=c.course_key AND m.status='published')
            AND EXISTS(SELECT 1 FROM exam_papers WHERE course_key=c.course_key AND status='published')
        """).fetchall()
        assert len(courses) == 1
        course = courses[0][0]
        if phase != "baseline":
            for table, events, key in (("student_materials", "student_material_requests", "material_id"),
                                       ("exam_papers", "exam_paper_requests", "paper_id")):
                assert db.execute(f"SELECT 1 FROM {table} p JOIN {events} r USING({key}) "
                                  "WHERE p.course_key=? AND p.status='published' AND r.request_count>0 LIMIT 1",
                                  (course,)).fetchone()
        probe = db.execute("SELECT status,published_at IS NOT NULL FROM exam_papers "
                           "WHERE course_key=? AND title=?", (course, TITLE)).fetchall()
        assert probe == ([("archived", 1)] if phase in ("saved", "replacement") else [])
        return course


def _withdraw(paths, course):
    from autograde.exam_papers import ExamPaperService
    from autograde.platform_state import PlatformStateStore

    service = ExamPaperService(PlatformStateStore(paths.database, initialize=False), paths.root / "exam-papers")
    actor = "field-backup"
    now = datetime.now(timezone.utc)
    # Keep the temporary paper outside the access window even if interrupted.
    draft = service.create(course, title=TITLE, opens_at=now + timedelta(days=1),
                           closes_at=now + timedelta(days=2), actor=actor)
    key = draft["paper_id"]
    uploaded = service.upload(course, key, revision=draft["revision"], data=PDF, actor=actor)
    paper = service.publish(course, key, revision=uploaded["revision"], actor=actor)
    assert paper["status"] == "published"
    archived = service.archive(course, key, revision=paper["revision"], actor=actor)
    assert archived["status"] == "archived"


def exercise(lesson, phase: str) -> bool:
    """Require an independently verified snapshot in each guest; return no student data."""
    if not __debug__ or phase not in ("baseline", "download", "change", "saved", "replacement"):
        raise ValueError("Invalid backup check")
    lesson.guard()
    from autograde.backup_health import read_marker
    from autograde.operations import OperationsService
    from autograde.operations_live_view import overview
    from autograde.settings import AppPaths

    paths = AppPaths(lesson.DATA)
    assert paths.root == lesson.ROOT / "data"
    marker = read_marker(paths.root)
    assert marker["status"] == "verified"
    proof = marker["publication_stamp"]
    assert isinstance(proof, list) and len(proof) == 2 and all(re.fullmatch("[0-9a-f]{64}", s) for s in proof)
    course = _ledger(paths, phase)
    changed = phase == "change"
    operations = OperationsService(paths, read_only_seats=True)
    if changed:
        # The supervisor keeps its file after shutdown. Hold its actual
        # kernel lock across the synthetic write; never remove its file.
        import fcntl
        lock = lesson.ROOT / "run/supervisor.lock"
        with os.fdopen(os.open(lock, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
            info = os.fstat(stream.fileno())
            assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert os.path.samestat(info, lock.lstat()) and not os.path.lexists(lock.parent / "control.sock")
            assert operations.snapshot(force=True)["backup"]["publication_changes"] == "same"
            _withdraw(paths, course)
            assert _ledger(paths, "saved") == course
    report = operations.snapshot(force=True)
    assert read_marker(paths.root) == marker
    backup = report["backup"]
    assert backup["status"] == "verified"
    assert backup["publication_changes"] == ("changed" if changed else "same")
    assert backup["coverage"] == ("publication_changed" if changed else "current")
    assert ("backup_attention" in report["alerts"]) is changed
    card, = (item for item in report["readiness"]["checks"] if item["id"] == "backup")
    assert card["state"] == ("warning" if changed else "ok")
    board = overview(report, personal=True)
    detail = "백업 이후 성적표·개인 자료·시험지 · " + ("변경 있음" if changed else "변경 없음")
    assert detail in card["details"] and detail in dict(board["health"])["백업 안내"]
    public = json.dumps([backup, card, board], ensure_ascii=False)
    assert all(s not in public for s in (TITLE, "publication_stamp", *proof))
    return True
