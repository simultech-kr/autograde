"""Bounded comparison of the student-facing publication ledger.

The status marker and cache only retain aggregate digests. The offline verifier
checks the actual PDF/ZIP payloads. Opening a download does not alter coverage.
"""
from hashlib import sha256
import json
import re
import sqlite3
from time import monotonic


MAX_ROWS = 50_000
MAX_BYTES = 32 << 20
MAX_RECORD_BYTES = 256 << 10
SCAN_SECONDS = .25
_ERRORS = (sqlite3.Error, ValueError, TypeError, OverflowError, RecursionError)

# One bounded scan per table, including skipped drafts in the work budget.
# Limit the driving table, never a filtered result after a full sort. Indexed
# lookups bind the actual recipients, including changes to enrolment. Prior
# publications still count after withdrawal, even for a publish/hide cycle
# entirely between two observations. Ignore download receipts and audit rows.
_BOOKS = {
    "course_gradebook_state": """
        SELECT CASE WHEN publication_id IS NOT NULL OR revision>0 OR version>0
                    THEN json_array(course_key,publication_id,revision,version) END
          FROM course_gradebook_state ORDER BY rowid""",
    "course_gradebooks": """
        SELECT CASE WHEN b.status!='draft' OR b.published_at IS NOT NULL THEN
               json_array(b.draft_id,b.course_key,b.status,b.revision,b.version,b.title,b.published_at,
                          b.columns_json,b.selected_json,c.status) END
          FROM course_gradebooks b LEFT JOIN admin_courses c USING(course_key) ORDER BY b.rowid""",
    "course_gradebook_rows": """
        SELECT CASE WHEN b.status='published' THEN
               json_array(r.course_key,r.draft_id,r.student_id,r.student_key,r.values_json,
                          s.student_key,s.active,e.active) END
          FROM course_gradebook_rows r LEFT JOIN course_gradebooks b USING(draft_id)
          LEFT JOIN platform_students s ON s.id=r.student_id
          LEFT JOIN platform_enrollments e ON e.course_key=r.course_key AND e.student_id=r.student_id
         ORDER BY r.rowid""",
}
_MATERIALS = {
    "student_materials": """
        SELECT CASE WHEN m.status='published' OR m.published_at IS NOT NULL THEN
               json_array(m.material_id,m.course_key,m.title,m.instructions,m.opens_at,m.closes_at,
                          m.status,m.revision,m.published_at,v.series_id,v.edition,v.change_note,c.status) END
          FROM student_materials m LEFT JOIN student_material_versions v USING(material_id)
          LEFT JOIN admin_courses c USING(course_key) ORDER BY m.rowid""",
    "student_material_files": """
        SELECT CASE WHEN m.status='published' THEN
               json_array(f.material_id,f.student_id,f.filename,f.format,f.size_bytes,f.sha256,
                          f.file_revision,s.student_key,s.active,e.active) END
          FROM student_material_files f LEFT JOIN student_materials m USING(material_id)
          LEFT JOIN platform_students s ON s.id=f.student_id
          LEFT JOIN platform_enrollments e ON e.course_key=m.course_key AND e.student_id=f.student_id
         ORDER BY f.rowid""",
}
_EXAMS = {
    "exam_papers": """
        SELECT CASE WHEN p.status='published' OR p.published_at IS NOT NULL THEN
               json_array(p.paper_id,p.course_key,p.title,p.instructions,p.opens_at,p.closes_at,
                          p.status,p.revision,p.published_at,p.pdf_sha256,p.pdf_size_bytes,c.status) END
          FROM exam_papers p LEFT JOIN admin_courses c USING(course_key) ORDER BY p.rowid""",
    # Each enrolled student once per course, not once per exam.
    "exam_recipients": """
        SELECT CASE WHEN e.active=1 AND s.active=1 AND EXISTS(
                    SELECT 1 FROM exam_papers p INDEXED BY idx_exam_papers_course
                     WHERE p.course_key=e.course_key AND p.status='published')
                    THEN json_array(e.course_key,e.student_id,s.student_key) END
          FROM platform_enrollments e LEFT JOIN platform_students s ON s.id=e.student_id
         ORDER BY e.rowid""",
}
_DEADLINES = {
    # A grant changes submission access and can delay grade publication
    # before anyone has made a submission. Keep only the joint digest.
    "bundle_deadline_changes": """
        SELECT json_array(d.id,d.assignment_id,d.old_due_at,d.new_due_at,d.actor,d.reason,d.created_at,
                          a.course_key,a.due_at)
          FROM bundle_deadline_changes d LEFT JOIN bundle_assignment_releases a USING(assignment_id)
         ORDER BY d.id""",
    "bundle_student_deadline_changes": """
        SELECT json_array(d.id,d.assignment_id,d.student_id,d.old_due_at,d.new_due_at,d.actor,d.reason,
                          d.created_at,a.course_key,a.due_at,s.student_key,s.active,e.active)
          FROM bundle_student_deadline_changes d LEFT JOIN bundle_assignment_releases a USING(assignment_id)
          LEFT JOIN platform_students s ON s.id=d.student_id
          LEFT JOIN platform_enrollments e ON e.course_key=a.course_key AND e.student_id=d.student_id
         ORDER BY d.id""",
}


def _queries(db):
    # Gradebooks are initialized on demand. A partial migration must not
    # silently turn missing student rows into an empty publication ledger.
    tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table' LIMIT 1025")}
    if len(tables) > 1024:
        raise ValueError
    if tables & _BOOKS.keys():
        if not _BOOKS.keys() <= tables:
            raise ValueError
        yield from _BOOKS.items()
    if tables & {"student_materials", "student_material_versions", "student_material_files"}:
        yield from _MATERIALS.items()
    if "exam_papers" in tables:
        yield from _EXAMS.items()
    if "platform_schema_migrations" in tables and db.execute(
            "SELECT 1 FROM platform_schema_migrations WHERE version>=29 LIMIT 1").fetchone():
        if not _DEADLINES.keys() <= tables:
            raise ValueError
    for table, query in _DEADLINES.items():
        if table in tables:
            yield table, query


def _digest(db):
    # Preserve the caller's snapshot, progress handler and any tighter limits.
    # Python 3.11+ can also stop oversized JSON inside SQLite before it is
    # copied into Python. The per-record check applies to all runtimes.
    limit = db.getlimit(sqlite3.SQLITE_LIMIT_LENGTH) if hasattr(db, "getlimit") else None
    tighten = limit is not None and limit > MAX_RECORD_BYTES
    if tighten:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_RECORD_BYTES)
    try:
        return _scan(db)
    finally:
        if tighten:
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, limit)


def _scan(db):
    deadline = monotonic() + SCAN_SECONDS
    remaining, size, exams = MAX_ROWS, 0, False
    digest = sha256()
    for name, query in _queries(db):
        if name == "exam_recipients" and not exams:
            continue
        prefix = name.encode("ascii") + b":"
        for record, in db.execute(query + " LIMIT ?", (remaining + 1,)):
            if remaining <= 0 or monotonic() > deadline:
                raise ValueError
            remaining -= 1
            if record is None:
                continue
            raw = record.encode("utf-8")
            size += len(raw)
            if len(raw) > MAX_RECORD_BYTES or size > MAX_BYTES:
                raise ValueError
            exams = exams or name == "exam_papers"
            digest.update(prefix + raw + b"\n")
    if monotonic() > deadline:
        raise ValueError
    return digest.hexdigest() if size else "empty"


def _proof(value, identity, snapshot_id, created_at):
    return sha256(json.dumps(["publications-v1", value, identity, snapshot_id, created_at],
                             separators=(",", ":")).encode()).hexdigest()


def publication_stamp(staged, identity, snapshot_id, created_at):
    """Build the baseline exclusively from the verified staged database."""
    try:
        value = _digest(staged)
        return [value, _proof(value, identity, snapshot_id, created_at)]
    except _ERRORS:
        # Distinguish a failed comparison from a pre-feature marker, even if
        # every publication has since been removed. Keep the backup usable.
        return "unavailable"


def changes(db, marker, identity, *, monitor=None, root=None, before=None):
    """Compare within the caller's read transaction, caching no individual row."""
    try:
        stable = before is not None and monitor is not None and before == monitor.snapshot_key(root)
        previous = getattr(monitor, "publications", None)
        if stable and previous and previous[0] == before:
            current = previous[1]
        else:
            current = _digest(db)
            if stable and before == monitor.snapshot_key(root):
                monitor.publications = before, current
        if "publication_stamp" not in marker and current == "empty":
            return None
        saved = marker.get("publication_stamp")
        if (identity is None or not isinstance(saved, list) or len(saved) != 2
                or not isinstance(saved[0], str) or not re.fullmatch("empty|[0-9a-f]{64}", saved[0])
                or saved[1] != _proof(saved[0], identity, marker.get("snapshot_id"), marker.get("last_success_at"))):
            return "unknown"
        if current != saved[0]:
            return "changed"
        return None if current == "empty" else "same"
    except _ERRORS:
        return "unknown"
