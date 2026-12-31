"""Explicit, course-scoped recovery of interrupted direct uploads.

The caller authenticates a writing instructor and confirms the old worker has
stopped. Never infer replay permission from a timeout, a poll or a restart.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from hashlib import sha256
import json
import re

from .platform_auth import new_public_id
from .platform_bundle_worker import GRADING_BUDGET_MESSAGE
from .platform_runner_image import RunnerImageAvailabilityError, normalize_runner_image
from .platform_state import PlatformConflict, PlatformNotFound, utc_iso
from .submission_presentation import RELEASED_GRADE_SQL, VALID_SCORE_SQL

_INTERRUPTED = "r.state='infra_failed' AND r.failure_code IN ('worker_interrupted','sandbox_execution_failed')"
INTERRUPTED_SQL = _INTERRUPTED
MAX_BATCH = 50
RECEIPT_TOKEN = r'[0-9]{20}-[0-9a-f]{32}'
_MISSING = '복구 요청 내역을 확인할 수 없습니다. 중단된 채점 목록에서 다시 확인하세요.'
_RETRY_ID = re.compile(r'bretry_[A-Za-z0-9_-]{24}')


def _request_time(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0) or stamp.isoformat(timespec='microseconds').replace('+00:00', 'Z') != value:
        raise ValueError('invalid recovery timestamp')
    return stamp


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


def retry_interrupted(state, *, course_key, submission_id, failure_at, actor_id, reauthorize=None):
    """Confirm exactly one interruption and atomically expose it to the worker.

    SharedCourseWorker reads the durable queue. A crash before the commit
    leaves the failure intact. A crash after it requires no client replay.
    """
    return _retry(state, course_key, {submission_id: failure_at}, actor_id,
                  latest_only=False, reauthorize=reauthorize)[0]


def retry_interrupted_batch(state, *, course_key, selections, actor_id, reauthorize=None):
    """Queue one page of explicitly selected latest attempts, or none."""
    if not isinstance(selections, dict) or not 1 <= len(selections) <= MAX_BATCH:
        raise ValueError(f'복구할 접수를 1~{MAX_BATCH}건 선택하세요.')
    return _retry(state, course_key, selections, actor_id, latest_only=True, reauthorize=reauthorize)


def _retry(state, course_key, selections, actor_id, *, latest_only, reauthorize):
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise ValueError('교수자 인증을 확인하세요.')
    with state._write() as db:
        # BEGIN IMMEDIATE also excludes a new submission between the latest
        # attempt check and the queue update. No worker sees a partial batch.
        requests = []
        now = utc_iso()
        # One timestamp per transaction in a course, even if the system clock
        # repeats. The existing (course_key, requested_at) index also serves
        # the progress view, with no additional student records to archive.
        previous = db.execute('''SELECT MAX(requested_at) FROM bundle_grading_retries
                                 WHERE course_key=?''', (course_key,)).fetchone()[0]
        if previous is not None:
            try:
                if previous >= now:
                    stamp = _request_time(previous) + timedelta(microseconds=1)
                    now = stamp.isoformat(timespec='microseconds').replace('+00:00', 'Z')
            except (TypeError, ValueError, OverflowError):
                raise PlatformConflict('기존 채점 복구 요청의 시각을 확인하세요.') from None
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
        # Instructor accounts have a separate database. A grant or the
        # original login may have expired while waiting for the write lock.
        if reauthorize is not None:
            reauthorize()
        db.executemany('''INSERT INTO bundle_grading_retries
                           (retry_id, submission_id, course_key, failure_at, failure_code, actor_id, requested_at)
                           VALUES(?,?,?,?,?,?,?)''', requests)
        db.executemany("""UPDATE bundle_submission_requests SET state='queued',updated_at=?,
                          failure_code=NULL,failure_message=NULL WHERE submission_id=?""",
                       ((now, sid) for sid in selections))
    return [request[0] for request in requests]


def _receipt_group(db, course_key, requested_at):
    """Read one audit group and its original submissions in one snapshot.

    A token identifies a fixed set, never permission to view it. Callers must
    still authorize the instructor for this course on every read.
    """
    try:
        _request_time(requested_at)
    except (TypeError, ValueError, OverflowError):
        raise PlatformNotFound(_MISSING) from None
    rows = db.execute(f"""
        SELECT h.retry_id, h.submission_id, h.actor_id, h.failure_at, h.failure_code,
               p.student_key, a.title, r.received_at, receipt.receipt_id, r.state,
               ({_INTERRUPTED}) AS interrupted,
               EXISTS (SELECT 1 FROM bundle_grading_retries later
                       WHERE later.submission_id=h.submission_id AND later.rowid>h.rowid) AS superseded,
               EXISTS (SELECT 1 FROM bundle_submission_requests newer
                       WHERE newer.student_id=r.student_id AND newer.assignment_id=r.assignment_id
                        AND (newer.received_at,newer.rowid)>(r.received_at,r.rowid)) AS has_newer,
               g.submission_id AS result, g.published_at, ({RELEASED_GRADE_SQL}) AS released,
               (g.student_id=r.student_id AND g.source_digest=r.source_digest
                AND g.result_id<>'' AND length(g.created_at)=27 AND receipt.accepted_at<=g.created_at
                AND g.max_score=receipt.max_score AND a.max_score=receipt.max_score
                AND a.result_policy=receipt.result_policy AND {VALID_SCORE_SQL}) AS valid_result
        FROM bundle_grading_retries h
        LEFT JOIN bundle_submission_requests r ON r.submission_id=h.submission_id
        LEFT JOIN platform_students p ON p.id=r.student_id
        LEFT JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id AND a.course_key=h.course_key
        LEFT JOIN bundle_submission_receipts receipt ON receipt.submission_id=h.submission_id
             AND receipt.course_key=a.course_key AND receipt.assignment_id=a.assignment_id AND receipt.student_id=r.student_id
             AND receipt.assignment_key=a.assignment_key AND receipt.release_id=a.release_id
             AND receipt.received_at=r.received_at AND receipt.source_digest=r.source_digest
             AND receipt.source_size_bytes=r.source_size_bytes
        LEFT JOIN bundle_submission_results g ON g.submission_id=h.submission_id
        WHERE h.course_key=:course AND h.requested_at=:requested_at
        ORDER BY h.rowid LIMIT :limit
    """, dict(as_of=utc_iso(), course=course_key, requested_at=requested_at, limit=MAX_BATCH + 1)).fetchall()
    required = ('student_key', 'title', 'received_at', 'submission_id', 'receipt_id', 'actor_id',
                'failure_code', 'failure_at', 'retry_id')
    if (not 1 <= len(rows) <= MAX_BATCH or len({row['actor_id'] for row in rows}) != 1
            or len({row['submission_id'] for row in rows}) != len(rows)
            or any(not isinstance(row[k], str) or not row[k].strip() for row in rows for k in required)
            or any(not _RETRY_ID.fullmatch(row['retry_id']) for row in rows)):
        raise PlatformNotFound(_MISSING)
    members = [(r['retry_id'], r['submission_id'], r['receipt_id'], r['failure_at'], r['failure_code']) for r in rows]
    raw = json.dumps([course_key, requested_at, rows[0]['actor_id'], members], separators=(',', ':')).encode()
    token = re.sub('[^0-9]', '', requested_at) + '-' + sha256(raw).hexdigest()[:32]
    return token, rows


def retry_receipt(state, course_key, retry_ids):
    """Mint a read-only locator only for an exact set of committed retry IDs."""
    if (not isinstance(retry_ids, (tuple, list)) or not 1 <= len(retry_ids) <= MAX_BATCH
            or not all(isinstance(r, str) and _RETRY_ID.fullmatch(r) for r in retry_ids)):
        raise PlatformNotFound(_MISSING)
    with state._connection() as db:
        db.execute('BEGIN')
        first = db.execute('''SELECT requested_at FROM bundle_grading_retries
                              WHERE course_key=? AND retry_id=?''', (course_key, retry_ids[0])).fetchone()
        if first is None:
            raise PlatformNotFound(_MISSING)
        token, rows = _receipt_group(db, course_key, first['requested_at'])
        if sorted(retry_ids) != sorted(row['retry_id'] for row in rows):
            raise PlatformNotFound(_MISSING)
        return token


def _progress_state(row):
    # The request and result tables hold the last attempt. Do not reuse a
    # subsequent retry's grade or failure as this earlier attempt's outcome.
    if row['superseded']:
        return 'superseded'
    if row['result'] is not None:
        if row['valid_result']:
            if row['released']:
                return 'published'
            if row['state'] == 'graded' and row['published_at'] is None:
                return 'held'
        return 'attention'
    if row['interrupted']:
        return 'interrupted'
    return {'queued': 'waiting', 'running': 'running'}.get(row['state'], 'attention')


def recovery_progress(state, course_key, token):
    """Return the original ordered selection with only instructor-facing status fields."""
    if not isinstance(token, str) or not re.fullmatch(RECEIPT_TOKEN, token):
        raise PlatformNotFound(_MISSING)
    requested_at = (f'{token[:4]}-{token[4:6]}-{token[6:8]}T{token[8:10]}:'
                    f'{token[10:12]}:{token[12:14]}.{token[14:20]}Z')
    with state._connection() as db:
        expected, rows = _receipt_group(db, course_key, requested_at)
        if token != expected:
            raise PlatformNotFound(_MISSING)
    return dict(requested_at=requested_at, rows=[
        dict(submission_id=row['submission_id'], student_key=row['student_key'], title=row['title'],
             received_at=row['received_at'], has_newer=bool(row['has_newer']), state=_progress_state(row))
        for row in rows])


def recent_recoveries(state, course_key, limit=3):
    """Show only verifiable requests among the latest few audit groups."""
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError('최근 복구 요청은 1~10건까지 확인할 수 있습니다.')
    recent = []
    with state._connection() as db:
        db.execute('BEGIN')
        times = db.execute('''SELECT DISTINCT requested_at FROM bundle_grading_retries
                              WHERE course_key=? ORDER BY requested_at DESC LIMIT ?''', (course_key, limit))
        for (stamp,) in times:
            try:
                token, rows = _receipt_group(db, course_key, stamp)
            except PlatformNotFound:
                continue
            recent.append(dict(token=token, requested_at=stamp, count=len(rows)))
    return recent
