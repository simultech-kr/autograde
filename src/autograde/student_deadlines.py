"""Assignment-release accommodations. Only the enrolled student's deadline moves."""
from __future__ import annotations

from hashlib import sha256
import json

from .domain import utc_iso


SCHEMA = """
CREATE TABLE bundle_student_deadline_changes (
    id INTEGER PRIMARY KEY,
    assignment_id TEXT NOT NULL REFERENCES bundle_assignment_releases(assignment_id) ON DELETE RESTRICT,
    student_id INTEGER NOT NULL REFERENCES platform_students(id) ON DELETE RESTRICT,
    old_due_at TEXT NOT NULL,
    new_due_at TEXT NOT NULL,
    actor TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (new_due_at > old_due_at AND new_due_at > created_at),
    CHECK (length(reason) BETWEEN 1 AND 200 AND length(actor) BETWEEN 1 AND 255)
);
CREATE UNIQUE INDEX idx_student_deadline
    ON bundle_student_deadline_changes(assignment_id, student_id, new_due_at);
CREATE TRIGGER trg_student_deadline_immutable
BEFORE UPDATE ON bundle_student_deadline_changes
BEGIN
    SELECT RAISE(ABORT, 'student deadline history is immutable');
END;
"""


def due_sql(student, assignment="a"):
    """SQL fragments are internal aliases/bindings. An unbounded release stays unbounded."""
    # The two-argument max is scalar. NULL from an empty history falls back
    # to the class cutoff. A later class extension must never shorten a grant.
    return f"""COALESCE(max({assignment}.due_at, (
        SELECT max(individual.new_due_at) FROM bundle_student_deadline_changes individual
        WHERE individual.assignment_id={assignment}.assignment_id AND individual.student_id={student}
    )), {assignment}.due_at)"""


def effective_due(db, assignment_id, student_id, due_at):
    """Read inside the caller's snapshot, including pre-v29 maintenance snapshots."""
    if due_at is None:
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                      "AND name='bundle_student_deadline_changes'").fetchone():
        if db.execute("SELECT 1 FROM platform_schema_migrations WHERE version>=29").fetchone():
            from .platform_state import PlatformStateError
            raise PlatformStateError("학생별 마감 이력을 확인할 수 없습니다.")
        return due_at
    latest = db.execute("""SELECT max(new_due_at) FROM bundle_student_deadline_changes
                           WHERE assignment_id=? AND student_id=?""", (assignment_id, student_id)).fetchone()[0]
    return max(due_at, latest) if latest else due_at


def pending_extensions(db, course, assignments, now):
    """Instructor-only archive impact for a bounded set of releases in the caller's snapshot."""
    if not assignments:
        return {}
    # Each grant is immutable, and each later grant must extend the cutoff.
    # Bind the latest row for every active learner, not just the count and
    # latest date. A second learner can change while both aggregates stay equal.
    records = db.execute("""
        SELECT d.assignment_id, a.due_at, d.student_id, MAX(d.id), MAX(d.new_due_at)
        FROM bundle_assignment_releases a
        JOIN bundle_student_deadline_changes d ON d.assignment_id=a.assignment_id
        JOIN platform_students s ON s.id=d.student_id AND s.active=1
        JOIN platform_enrollments e ON e.student_id=s.id AND e.course_key=a.course_key AND e.active=1
        WHERE a.course_key=? AND a.active=1 AND a.ready=1
          AND a.assignment_id IN (SELECT value FROM json_each(?))
          AND d.new_due_at>a.due_at AND d.new_due_at>?
        GROUP BY d.assignment_id, a.due_at, d.student_id
        ORDER BY d.assignment_id,d.student_id
    """, (course, json.dumps(assignments), now))
    by_assignment = {}
    for row in records:
        by_assignment.setdefault(row[0], []).append(tuple(row))
    return {
        assignment: dict(count=len(grants), latest=max(row[-1] for row in grants),
                         revision=sha256(json.dumps(grants).encode()).hexdigest())
        for assignment, grants in by_assignment.items()
    }


def _text(value, limit, label):
    if (not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or not value.isprintable()):
        raise ValueError(f"{label} 입력 내용을 확인하세요. 한 줄에 1~{limit}자로 작성하세요.")
    return value.strip()


def extend(state, *, course_key, assignment_id, student_key, due_at, reason, actor, at=None):
    """Caller authorizes the instructor. Check course, student and publication under one write lock."""
    from .platform_state import PlatformConflict, PlatformNotFound, _require_bundle_release_not_deleted

    student_key = _text(student_key, 255, "학번")
    actor = _text(actor, 255, "담당자")
    reason = _text(reason, 200, "연장 사유")
    if due_at is None:
        raise ValueError("새 마감을 입력하세요.")
    new_due = utc_iso(due_at)
    with state._write() as db:
        now = utc_iso(at)
        release = db.execute("""
            SELECT a.due_at,a.result_policy,a.active,a.ready,c.status
            FROM bundle_assignment_releases a JOIN admin_courses c ON c.course_key=a.course_key
            WHERE a.course_key=? AND a.assignment_id=?""", (course_key, assignment_id)).fetchone()
        if release is None:
            raise PlatformNotFound("이 수업의 과제를 찾을 수 없습니다.")
        _require_bundle_release_not_deleted(db, assignment_id)
        if not (release["status"] == "active" and release["active"] and release["ready"]):
            raise PlatformConflict("운영 중인 수업의 공개 과제만 연장할 수 있습니다.")
        if not release["due_at"]:
            raise PlatformConflict("마감이 없는 과제는 연장할 수 없습니다.")
        student = db.execute("""
            SELECT s.id FROM platform_students s JOIN platform_enrollments e ON e.student_id=s.id
            WHERE s.student_key=? AND e.course_key=? AND s.active=1 AND e.active=1""",
            (student_key, course_key)).fetchone()
        if student is None:
            raise ValueError("이 수업에서 수강 중인 학생의 학번을 확인하세요.")
        old_due = effective_due(db, assignment_id, student["id"], release["due_at"])
        if new_due <= max(old_due, now):
            raise PlatformConflict("새 마감은 현재 시각과 이 학생의 기존 마감보다 늦어야 합니다.")
        if release["result_policy"] == "after_deadline" and db.execute("""
                SELECT 1 FROM bundle_submission_requests
                WHERE assignment_id=? AND state='published' LIMIT 1""", (assignment_id,)).fetchone():
            raise PlatformConflict("마감 후 공개하는 채점 결과가 이미 공개되어 연장할 수 없습니다.")
        change = dict(assignment_id=assignment_id, student_id=student["id"], old_due_at=old_due,
                      new_due_at=new_due, actor=actor, reason=reason, created_at=now)
        db.execute("""INSERT INTO bundle_student_deadline_changes
            (assignment_id,student_id,old_due_at,new_due_at,actor,reason,created_at)
            VALUES (:assignment_id,:student_id,:old_due_at,:new_due_at,:actor,:reason,:created_at)""", change)
    return dict(change, student_key=student_key)


def history(state, *, course_key, assignment_id):
    """Instructor-only history for this exact release, including inactive enrolments."""
    with state._connection() as db:
        return [dict(row) for row in db.execute("""
            SELECT d.*,s.student_key FROM bundle_student_deadline_changes d
            JOIN bundle_assignment_releases a ON a.assignment_id=d.assignment_id
            JOIN platform_students s ON s.id=d.student_id
            WHERE a.course_key=? AND a.assignment_id=? ORDER BY d.id DESC""",
            (course_key, assignment_id))]
