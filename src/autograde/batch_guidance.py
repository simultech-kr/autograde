"""Create individual feedback for an explicit subset of a live case filter.

The instructor route checks the course grant. Preview and publication each
resolve the entire cohort in their own snapshot. A personal instructor can
retrieve the publication proof without a second copy of the student list.
"""
from hashlib import sha256
import json

from .instructor_case_insights import parse_case_filter, precheck_guidance, read_case_insights
from .platform_auth import new_public_id
from .platform_state import PlatformConflict, PlatformNotFound, utc_iso
from .submission_guidance import normalize_guidance_message, validate_guidance_actor
from .submission_presentation import RELEASED_GRADE_SQL, active_release_guard


MAX_BATCH = 100
SHARED_ACTOR = 'shared-instructor'
_FILTERS = {'failed', 'blocked', 'repeated', 'regressed', 'precheck'}
_CHANGED = '대상 학생의 제출이나 피드백 상태가 바뀌었습니다. 아무에게도 공개하지 않았습니다. 대상을 다시 확인하세요.'


def normalize_message(message):
    return normalize_guidance_message(message)


def batch_proof(submission_ids):
    """Bind the instructor receipt to the exact original set of submissions."""
    return sha256(json.dumps(sorted(submission_ids), separators=(',', ':')).encode()).hexdigest()


def _cohort(db, course_key, assignment_id, case_filter, now):
    selected = parse_case_filter(case_filter)
    if not selected or selected[0] not in _FILTERS:
        raise PlatformNotFound('피드백 대상을 확인할 수 없습니다.')
    projection = read_case_insights(db, course_key, assignment_id, selected, as_of=now)
    if not projection or not projection.matches:
        raise PlatformNotFound('해당 조건에 맞는 공개 결과가 없습니다.')
    summary = projection.public
    if selected[0] == 'precheck':
        evaluation = precheck_guidance(summary['precheck_language'])
    else:
        evaluation = next(case['evaluation'] for case in summary['cases'] if case['index'] == selected[1])
    params = dict(course=course_key, assignment=assignment_id, as_of=now,
                  matches=json.dumps(projection.matches))
    return params, evaluation, len(projection.matches)


def _eligible(db):
    # read_case_insights has already ranked *all* requests for active enrolled
    # students by received_at and rowid. Its matches are strictly the latest,
    # including when a newer ungraded request rules out the previous answer.
    # Apply the stricter personal-feedback receipt policy in that same snapshot.
    # A withdrawn note still has a revision and must not be recreated here.
    return f"""
        SELECT r.submission_id, r.student_id, r.received_at, s.student_key
        FROM json_each(:matches) m
        JOIN bundle_submission_requests r ON r.rowid=m.value AND r.assignment_id=:assignment
        JOIN platform_students s ON s.id=r.student_id
        JOIN bundle_submission_receipts receipt ON receipt.submission_id=r.submission_id
          AND receipt.assignment_id=r.assignment_id AND receipt.student_id=r.student_id
          AND receipt.course_key=:course
        JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id AND a.course_key=:course
        JOIN bundle_submission_results g ON g.submission_id=r.submission_id AND g.student_id=r.student_id
        WHERE receipt.result_policy<>'score_only' AND {RELEASED_GRADE_SQL} {active_release_guard(db)}
          AND NOT EXISTS (SELECT 1 FROM submission_guidance n WHERE n.submission_id=r.submission_id)
    """


def audience(state, course_key, assignment_id, case_filter: str) -> dict:
    with state._connection() as db:
        db.execute('BEGIN')
        params, evaluation, matched = _cohort(db, course_key, assignment_id, case_filter, utc_iso())
        title = db.execute("""SELECT title FROM bundle_assignment_releases
                              WHERE course_key=:course AND assignment_id=:assignment""", params).fetchone()[0]
        # The latest formal receipt's version is the number of formal receipts,
        # including unsuccessful attempts, just as in the student portal.
        rows = db.execute(f"""
            SELECT e.submission_id,e.student_key,COUNT(*) AS version,e.received_at
            FROM ({_eligible(db)}) e
            JOIN bundle_submission_requests r ON r.student_id=e.student_id AND r.assignment_id=:assignment
            JOIN bundle_submission_receipts c ON c.submission_id=r.submission_id
              AND c.student_id=e.student_id AND c.course_key=:course AND c.assignment_id=:assignment
            GROUP BY e.submission_id ORDER BY e.student_key
        """, params)
        recipients = [dict(row) for row in rows]
    return dict(title=title, evaluation=evaluation, matched=matched, excluded=matched-len(recipients),
                recipients=recipients)


def publish_batch(state, course_key, assignment_id, case_filter: str, *,
                  submission_ids: list[str], message: str, actor: str) -> int:
    count, _ = publish_with_receipt(state, course_key, assignment_id, case_filter,
                                    submission_ids=submission_ids, message=message, actor=actor)
    return count


def publish_with_receipt(state, course_key, assignment_id, case_filter: str, *,
                         submission_ids: list[str], message: str, actor: str) -> tuple[int, str]:
    """Return the timestamp written in this transaction, never a later wall clock."""
    if (not isinstance(submission_ids, list) or not 1 <= len(submission_ids) <= MAX_BATCH
            or any(not isinstance(sid, str) or not sid.strip() for sid in submission_ids)
            or len(set(submission_ids)) != len(submission_ids)):
        raise ValueError(f'피드백을 받을 학생을 1명 이상 {MAX_BATCH}명 이하로 중복 없이 선택하세요.')
    validate_guidance_actor(actor)
    message = normalize_message(message)
    with state._write() as db:
        try:
            params, _, _ = _cohort(db, course_key, assignment_id, case_filter, utc_iso())
        except PlatformNotFound as exc:
            raise PlatformConflict(_CHANGED) from exc
        # Never update a note. A stale selection (including a retry) aborts the
        # entire transaction, even if only one recipient became ineligible.
        inserted = db.execute(f"""
            INSERT INTO submission_guidance
                (submission_id,course_key,assignment_id,student_id,actor,revision,message,updated_at)
            SELECT e.submission_id,:course,:assignment,e.student_id,:actor,1,:message,:as_of
            FROM ({_eligible(db)}) e
            WHERE e.submission_id IN (SELECT value FROM json_each(:selected))
        """, dict(params, selected=json.dumps(submission_ids), actor=actor, message=message)).rowcount
        if inserted != len(submission_ids):
            raise PlatformConflict(_CHANGED)
        if actor != SHARED_ACTOR:
            # Both writes succeed together. A missing initializer must not
            # produce a partial publication with no personal history.
            db.execute("""INSERT INTO instructor_guidance_groups
                          (group_id,course_key,assignment_id,actor,case_filter,at,proof,count)
                          VALUES (?,?,?,?,?,?,?,?)""",
                       (new_public_id('group'), course_key, assignment_id, actor, case_filter,
                        params['as_of'], batch_proof(submission_ids), inserted))
    return inserted, params['as_of']
