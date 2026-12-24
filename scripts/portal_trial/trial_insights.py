"""Instructor-only counts for the selected Python assignment in the temporary classroom."""
import json
import re


_RELEASE = """
    SELECT d.draft_id,
           CASE WHEN length(d.document_json)<=2097152 THEN d.document_json END AS document_json
    FROM bundle_assignment_releases a
    JOIN admin_courses c ON c.course_key=a.course_key AND c.status='active'
    LEFT JOIN instructor_assignment_drafts d ON d.course_key=a.course_key
      AND d.published_assignment_id=a.assignment_id AND d.deleted_at IS NULL
    WHERE a.assignment_id=:assignment AND a.course_key=:course AND a.active=1 AND a.ready=1
      AND a.environment_package='python-3.12' AND (a.opens_at IS NULL OR a.opens_at<=:now)
      AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x WHERE x.assignment_id=a.assignment_id)
    LIMIT 2
"""

# A claim, a download and a request without a matching receipt are not formal submissions.
# EXISTS also keeps a resubmitting student in the denominator just once.
_COUNTS = """
    SELECT COUNT(*), COUNT(*) FILTER (WHERE EXISTS (
        SELECT 1 FROM bundle_submission_requests r
        JOIN bundle_submission_receipts t ON t.submission_id=r.submission_id
          AND t.assignment_id=r.assignment_id AND t.student_id=r.student_id AND t.course_key=e.course_key
          AND t.received_at=r.received_at AND t.source_digest=r.source_digest
        WHERE r.assignment_id=:assignment AND r.student_id=e.student_id
    ))
    FROM platform_enrollments e JOIN platform_students s ON s.id=e.student_id AND s.active=1
    WHERE e.course_key=:course AND e.active=1
"""


def _snapshot(db, course, assignment):
    from autograde.assignment_admin import DOCUMENT_FIELDS, _document
    from autograde.assignment_documents import unique_document_fields
    from autograde.instructor_case_insights import can_teach_precheck, read_case_insights, teaching_focus
    from autograde.platform_state import utc_iso

    params = dict(course=course, assignment=assignment, now=utc_iso())
    rows = db.execute(_RELEASE, params).fetchall()
    if len(rows) != 1:
        return None
    # Match lesson_content validation without opening a second database snapshot.
    draft, raw = rows[0]
    if draft is not None:
        doc = json.loads(raw, object_pairs_hook=unique_document_fields)
        fields = {key: doc[key] for key in DOCUMENT_FIELDS}
        if fields["language"] != "python" or _document(fields) != fields:
            return None

    enrolled, submitted = db.execute(_COUNTS, params).fetchone()
    result = dict(enrolled=enrolled, submitted=submitted, graded=None, perfect=None, improved=None,
                  focus=None, missed=None, label=None, teachable=False)
    if not submitted or draft is None:
        return result
    projection = read_case_insights(db, course, assignment)
    if projection is None:
        return result
    summary = projection.public
    cases = summary["cases"]
    if len(cases) != len(fields["tests"]) or not 0 < summary["total"] <= submitted:
        return None
    result.update(graded=summary["total"], perfect=summary["perfect"], improved=summary["improved"])
    focus = teaching_focus(cases, summary.get("precheck_failed", 0))
    if focus is not None:
        # evaluation is explicitly student-facing. Never fall back to a case title,
        # input, hint, expected output, or feedback from an individual submission.
        label = focus["evaluation"]
        if not label or len(label) > 160 or not label.isprintable() or "<" in label or ">" in label:
            label = None
        result.update(focus=focus["index"], missed=focus["failed"], label=label, teachable=True)
    elif can_teach_precheck(summary):
        result.update(focus=0, missed=summary["precheck_failed"], label="실행 전 문법 점검", teachable=True)
    return result


def class_summary(shelf, cookies, assignment):
    """Read a fresh aggregate. Never cache it past expiry or a change of course grant."""
    if not isinstance(assignment, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", assignment):
        return None
    try:
        scoped = shelf._access(cookies)
        course = shelf.room["course"]
        with scoped.assignments.state._connection() as db:
            db.execute("BEGIN")
            result = _snapshot(db, course, assignment)
        shelf._access(cookies)
        return result
    except Exception:
        # The guide may be projected. Do not expose errors or last-known counts.
        return None
