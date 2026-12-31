"""Shared presentation rules for formal submissions across the two portals."""

import math

from .student_deadlines import due_sql


SUBMISSION_LABELS = {
    'verifying': '제출 요청 검증 중', 'pinning': '제출할 코드 버전 확인 중',
    'received': '제출 접수', 'accepted': '제출 접수', 'queued': '채점 대기',
    'running': '채점 중', 'graded': '채점 완료 · 공개 대기', 'published': '결과 공개',
    'rejected': '제출 확인 필요', 'infra_failed': '서버 처리 오류',
    'assessment_failed': '채점 설정 확인 필요', 'failed': '처리 오류',
}

# All result projections alias the stored grade row as g. In particular an
# invalid historical score must not outrank a valid, published previous best.
PUBLISHED_AS_OF_SQL = "(length(g.published_at)=27 AND g.published_at<=:as_of)"
VALID_SCORE_SQL = """typeof(g.score) IN ('integer','real')
    AND typeof(g.max_score) IN ('integer','real')
    AND g.max_score > 0 AND g.max_score < 1e999
    AND g.score >= 0 AND g.score <= g.max_score"""


# The student receipt and the instructor's feedback action must agree on
# publication, policy and the exact source bytes the grader evaluated.
RELEASED_GRADE_SQL = f"""r.state='published' AND g.published_at IS NOT NULL
    AND {PUBLISHED_AS_OF_SQL}
    AND g.created_at<=g.published_at AND receipt.accepted_at<=g.created_at
    AND r.updated_at=g.published_at
    AND r.source_digest=receipt.source_digest AND r.source_size_bytes=receipt.source_size_bytes
    AND g.source_digest=receipt.source_digest AND g.max_score=receipt.max_score
    AND a.max_score=receipt.max_score AND a.release_id=receipt.release_id
    AND a.assignment_key=receipt.assignment_key AND a.result_policy=receipt.result_policy
    AND (receipt.result_policy IN ('immediate','manual','score_only') OR
         (receipt.result_policy='after_deadline'
          AND {due_sql("r.student_id")} BETWEEN receipt.due_at AND g.published_at))
    AND {VALID_SCORE_SQL}"""


def bundle_previous_best(db, submission_id, as_of):
    """Read previous public attempts in the caller's authorized receipt snapshot."""
    row = db.execute(f"""
        SELECT r.submission_id,r.received_at,g.score,g.max_score
        FROM bundle_submission_requests current
        JOIN bundle_submission_requests r ON r.student_id=current.student_id
          AND r.assignment_id=current.assignment_id
        JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id
        JOIN bundle_submission_receipts receipt ON receipt.submission_id=r.submission_id
          AND receipt.student_id=r.student_id AND receipt.assignment_id=a.assignment_id
          AND receipt.course_key=a.course_key AND receipt.received_at=r.received_at
        JOIN bundle_submission_results g ON g.submission_id=r.submission_id AND g.student_id=r.student_id
        WHERE current.submission_id=:current AND {RELEASED_GRADE_SQL}
          AND (r.received_at < current.received_at OR
               (r.received_at=current.received_at AND r.rowid < current.rowid))
        ORDER BY g.score DESC,r.received_at DESC,r.rowid DESC LIMIT 1""",
        {'current': submission_id, 'as_of': as_of}).fetchone()
    return dict(row) if row else None


def active_release_guard(db):
    """Some deployments do not have the instructor authoring tables."""
    has_deletions = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='instructor_assignment_deletions'").fetchone()
    deletion_guard = ('AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions d '
                      'WHERE d.assignment_id=a.assignment_id)') if has_deletions else ''
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='instructor_assignment_drafts'").fetchone():
        deletion_guard += (' AND a.assignment_id NOT IN (SELECT published_assignment_id FROM instructor_assignment_drafts '
                           'WHERE published_assignment_id IS NOT NULL AND deleted_at IS NOT NULL)')
    return deletion_guard


def instructor_stage(state, *, valid_score, published_at, assignment_ready=True):
    if state in ('graded', 'published') and not valid_score:
        return '채점 결과 확인 필요'
    if state == 'published':
        if not published_at:
            return '공개 상태 확인 필요'
        if not assignment_ready:
            return '공개 이력 · 현재 과제 숨김'
    return SUBMISSION_LABELS.get(state, '상태 확인 필요')


def valid_score(score, maximum):
    def finite(value):
        return type(value) is int or (type(value) is float and math.isfinite(value))
    return finite(score) and finite(maximum) and maximum > 0 and 0 <= score <= maximum


def score_pair(score, maximum):
    """Display stored precision so a partial mark cannot round up to full credit."""
    def points(value):
        return str(int(value)) if type(value) is float and value.is_integer() else str(value)
    return f'{points(score)} / {points(maximum)}'
