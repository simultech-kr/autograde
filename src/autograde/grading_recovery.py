"""Explicit, course-scoped recovery of interrupted direct uploads.

The caller authenticates a writing instructor and confirms the old worker has
stopped. Never infer replay permission from a timeout, a poll or a restart.
"""
from __future__ import annotations

from .platform_auth import new_public_id
from .platform_bundle_worker import GRADING_BUDGET_MESSAGE
from .platform_runner_image import RunnerImageAvailabilityError, normalize_runner_image
from .platform_state import PlatformConflict, PlatformNotFound, utc_iso

_INTERRUPTED = "r.state='infra_failed' AND r.failure_code IN ('worker_interrupted','sandbox_execution_failed')"
MAX_BATCH = 50


def interrupted_submissions(state, course_key, *, limit=MAX_BATCH, offset=0, with_details=False):
    """Include older attempts even when the student has submitted since."""
    with state._connection() as db:
        if with_details:
            # Keep the visible selection and its failure versions in one snapshot.
            db.execute('BEGIN')
        records = [dict(row) for row in db.execute(f"""
            SELECT r.submission_id,r.received_at,a.title,p.student_key,COUNT(*) OVER () AS total
            FROM bundle_submission_requests r
            JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id
            JOIN platform_students p ON p.id=r.student_id
            WHERE a.course_key=? AND {_INTERRUPTED}
            ORDER BY r.updated_at DESC,r.rowid DESC LIMIT ? OFFSET ?
        """, (course_key, limit, offset))]
        if with_details:
            for record in records:
                record.update(_details(db, course_key, record['submission_id']))
        return records


def _details(db, course_key, submission_id):
    row = db.execute(f"""
        SELECT r.state, r.failure_code, r.updated_at, r.received_at, p.student_key, a.title, ({_INTERRUPTED}) AS interrupted,
               (r.failure_code='sandbox_execution_failed' AND r.failure_message=?) AS budget_exhausted,
               c.status='active' AND a.active AND a.ready AND d.assignment_id IS NULL AS available,
               t.runner_image, t.receipt_id, g.result_id,
               (SELECT count(*) FROM bundle_grading_retries h WHERE h.submission_id=r.submission_id) AS retries,
               (SELECT requested_at FROM bundle_grading_retries h WHERE h.submission_id=r.submission_id
                   ORDER BY rowid DESC LIMIT 1) AS last_retry,
               EXISTS (SELECT 1 FROM bundle_submission_requests newer
                       WHERE newer.assignment_id=r.assignment_id AND newer.student_id=r.student_id
                       AND (newer.received_at,newer.rowid)>(r.received_at,r.rowid)) AS has_newer
        FROM bundle_submission_requests r
        JOIN platform_students p ON p.id=r.student_id
        JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id
        JOIN admin_courses c ON c.course_key=a.course_key
        LEFT JOIN instructor_assignment_deletions d ON d.assignment_id=a.assignment_id
        LEFT JOIN bundle_submission_results g ON g.submission_id=r.submission_id
        LEFT JOIN bundle_submission_receipts t ON t.submission_id=r.submission_id
             AND t.course_key=a.course_key AND t.assignment_id=a.assignment_id
             AND t.student_id=r.student_id AND t.received_at=r.received_at
             AND t.source_digest=r.source_digest AND t.source_size_bytes=r.source_size_bytes
             AND t.assignment_key=a.assignment_key AND t.release_id=a.release_id
             AND t.runner_image=a.runner_image AND t.rubric_version=a.rubric_version
             AND t.assessment_path=a.assessment_path AND t.assessment_digest=a.assessment_digest
             AND t.data_path IS a.data_path AND t.dataset_digest=a.dataset_digest
             AND t.result_policy=a.result_policy AND t.max_score=a.max_score
        WHERE a.course_key=? AND r.submission_id=?
    """, (GRADING_BUDGET_MESSAGE, course_key, submission_id)).fetchone()
    if row is None:
        raise PlatformNotFound('submission not found in this course')
    details = dict(row)
    if not row['interrupted'] or row['result_id'] is not None:
        reason = '채점 상태가 변경되었습니다. 제출 이력에서 현재 결과를 확인하세요.'
    elif not row['available']:
        reason = '운영 중인 수업의 공개 과제만 복구할 수 있습니다. 수업 상태와 과제 공개 여부를 확인하세요.'
    elif row['receipt_id'] is None:
        reason = '접수증과 채점 자료의 일치 여부를 확인할 수 없습니다. 운영자에게 원본 확인을 요청하세요.'
    else:
        try:
            normalize_runner_image(row['runner_image'])
        except RunnerImageAvailabilityError:
            reason = '격리 채점 환경이 지정된 과제만 복구할 수 있습니다.'
        else:
            reason = None
    details['blocked'] = reason
    return details


def recovery_details(state, course_key, submission_id):
    with state._connection() as db:
        return _details(db, course_key, submission_id)


def retry_interrupted(state, *, course_key, submission_id, failure_at, actor_id):
    """Confirm exactly one interruption and atomically expose it to the worker.

    SharedCourseWorker reads the durable queue. A crash before the commit
    leaves the failure intact. A crash after it requires no client replay.
    """
    return _retry(state, course_key, {submission_id: failure_at}, actor_id, latest_only=False)[0]


def retry_interrupted_batch(state, *, course_key, selections, actor_id):
    """Queue one page of explicitly selected latest attempts, or none."""
    if not isinstance(selections, dict) or not 1 <= len(selections) <= MAX_BATCH:
        raise ValueError(f'복구할 접수를 1~{MAX_BATCH}건 선택하세요.')
    return _retry(state, course_key, selections, actor_id, latest_only=True)


def _retry(state, course_key, selections, actor_id, *, latest_only):
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise ValueError('교수자 인증을 확인하세요.')
    with state._write() as db:
        # BEGIN IMMEDIATE also excludes a new submission between the latest
        # attempt check and the queue update. No worker sees a partial batch.
        requests = []
        now = utc_iso()
        for submission_id, failure_at in selections.items():
            row = _details(db, course_key, submission_id)
            if latest_only and row['has_newer']:
                raise PlatformConflict('더 최근 제출이 있는 답안은 상세 화면에서 개별 복구하세요.')
            if row['blocked']:
                raise PlatformConflict(row['blocked'])
            if row['updated_at'] != failure_at or db.execute(
                    'SELECT 1 FROM bundle_grading_retries WHERE submission_id=? AND failure_at=?',
                    (submission_id, failure_at)).fetchone():
                raise PlatformConflict('이미 처리했거나 새 중단 기록이 있습니다. 제출 이력을 다시 확인하세요.')
            requests.append((new_public_id('bretry'), submission_id, course_key, failure_at,
                             row['failure_code'], actor_id, now))
        db.executemany('''INSERT INTO bundle_grading_retries
                           (retry_id, submission_id, course_key, failure_at, failure_code, actor_id, requested_at)
                           VALUES(?,?,?,?,?,?,?)''', requests)
        db.executemany("""UPDATE bundle_submission_requests SET state='queued',updated_at=?,
                          failure_code=NULL,failure_message=NULL WHERE submission_id=?""",
                       ((now, sid) for sid in selections))
    return [request[0] for request in requests]
