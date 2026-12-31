"""Compare the most recent or explicitly selected note with a later formal attempt.

A note belongs to a submission, not a test. Changes in individual tests are
observations about both answers and do not imply causality or comprehension.
"""
import json

from .batch_guidance import MAX_BATCH, SHARED_ACTOR, batch_proof
from .instructor_case_insights import _CASES, _CHANGES, _case_statuses, parse_case_filter, precheck_guidance
from .platform_state import PlatformNotFound, utc_iso
from .semester_results import MAX_STUDENTS
from .submission_presentation import RELEASED_GRADE_SQL, active_release_guard


def _criteria(db, params):
    # Earlier deployments can lack the instructor assignment tables.
    names = db.execute("""SELECT COUNT(*) FROM sqlite_master WHERE type='table'
        AND name IN ('instructor_assignment_drafts','instructor_assignment_deletions')""").fetchone()[0]
    return db.execute(_CASES, params).fetchall() if names == 2 else []


_UNAVAILABLE = '이 공통 피드백의 공개 대상과 원래 답안을 모두 확인할 수 없습니다.'


def _batch_scope(db, params, batch, criteria):
    # The caller authenticates the receipt and the instructor. Matching a
    # timestamp alone would mix notes when two writes share a clock tick.
    if not isinstance(batch, dict) or batch.keys() != {'at', 'actor', 'case_filter', 'proof', 'count'}:
        raise PlatformNotFound(_UNAVAILABLE)
    count, at, actor = batch['count'], batch['at'], batch['actor']
    selected = parse_case_filter(batch['case_filter'])
    if (type(count) is not int or not 1 <= count <= MAX_BATCH
            or not isinstance(at, str) or len(at) != 27 or at > params['as_of']
            or not isinstance(actor, str) or not actor.strip() or len(actor) > 128
            or not selected or selected[0] == 'resolved' or not criteria
            or (selected[1] is not None and selected[1] > len(criteria))):
        raise PlatformNotFound(_UNAVAILABLE)
    ids = [row[0] for row in db.execute("""
        SELECT submission_id FROM submission_guidance
        WHERE course_key=:course AND assignment_id=:assignment AND actor=:actor
          AND updated_at=:at AND revision=1 AND message<>''
        LIMIT :limit
    """, dict(params, actor=actor, at=at, limit=count + 1))]
    if len(ids) != count or batch_proof(ids) != batch['proof']:
        raise PlatformNotFound(_UNAVAILABLE)
    params.update(batch_ids=json.dumps(ids), limit=count + 1)
    index = selected[1]
    evaluation = (precheck_guidance(criteria[0]['language']) if index is None else
                  (criteria[index - 1]['evaluation'] or '').strip()[:2048])
    return selected, evaluation


def _focus(raw, index):
    if not raw:
        return 'unknown'
    if index is None:
        # An explicit precheck can be reported even when tests never ran.
        status = json.loads(raw)[0]
        return status if status in ('passed', 'failed', 'blocked') else 'unknown'
    statuses, _ = _case_statuses(raw)
    return statuses[index - 1] if statuses else 'unknown'


def _statuses(alias, count):
    if not count:
        return 'NULL'
    paths = ','.join(f"'$.case_{n}.status'" for n in range(1, count + 1))
    data = alias + '.rubric_json'
    return f"""CASE WHEN typeof({data})='text' AND length(CAST({data} AS BLOB))<=524288
                AND json_valid({data}) THEN json_extract({data},'$.compile.status',{paths}) END"""


def _read_pairs(db, params, tests):
    # Rank every request, even when its receipt or grade is absent. Counting
    # only receipts for version numbers agrees with the student history.
    # Keep message text, source and rubric payloads out of the window.
    # Only restrict the note and recipients, never the attempt history. A
    # subsequent individual note must not replace the selected original note.
    cohort = 'AND submission_id IN (SELECT value FROM json_each(:batch_ids))' if 'batch_ids' in params else ''
    note = 'AND n.submission_id IN (SELECT value FROM json_each(:batch_ids))' if cohort else ''
    return db.execute(f"""
        WITH attempts AS (
            SELECT p.student_key,r.student_id,r.received_at,r.state,
                   CASE WHEN receipt.received_at=r.received_at AND length(r.received_at)=27
                        AND length(receipt.accepted_at)=27 AND receipt.accepted_at BETWEEN r.received_at AND :as_of
                        AND receipt.release_id=a.release_id AND receipt.assignment_key=a.assignment_key
                        AND receipt.result_policy=a.result_policy AND receipt.rubric_version=a.rubric_version
                        AND receipt.max_score=a.max_score AND receipt.source_digest=r.source_digest
                        AND receipt.source_size_bytes=r.source_size_bytes THEN receipt.submission_id
                   END AS submission_id,g.rowid AS grade_id,
                   n.updated_at,n.acknowledged_at,
                   COUNT(receipt.submission_id) OVER history AS version,
                   ROW_NUMBER() OVER history AS sequence,
                   COUNT(*) OVER (PARTITION BY r.student_id) AS total
            FROM bundle_assignment_releases a
            JOIN platform_enrollments e ON e.course_key=a.course_key AND e.active=1
            JOIN platform_students p ON p.id=e.student_id AND p.active=1
            JOIN bundle_submission_requests r ON r.assignment_id=a.assignment_id AND r.student_id=p.id
            LEFT JOIN bundle_submission_receipts receipt
              ON receipt.submission_id=r.submission_id AND receipt.student_id=r.student_id
             AND receipt.course_key=a.course_key AND receipt.assignment_id=a.assignment_id
            LEFT JOIN bundle_submission_results g ON g.submission_id=receipt.submission_id
              AND g.student_id=r.student_id AND length(g.created_at)=27 AND {RELEASED_GRADE_SQL}
            LEFT JOIN submission_guidance n ON n.submission_id=g.submission_id
              AND n.student_id=r.student_id AND n.assignment_id=a.assignment_id AND n.course_key=a.course_key
              AND n.message<>'' AND length(n.updated_at)=27 AND n.updated_at BETWEEN g.published_at AND :as_of
              {note}
            WHERE a.assignment_id=:assignment AND a.course_key=:course AND r.student_id IN (
                SELECT student_id FROM submission_guidance
                WHERE course_key=:course AND assignment_id=:assignment AND message<>'' {cohort})
            WINDOW history AS (PARTITION BY r.student_id ORDER BY r.received_at,r.rowid)
        ), annotated AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY student_id ORDER BY updated_at DESC,sequence DESC) AS newest
            FROM attempts WHERE updated_at IS NOT NULL AND submission_id IS NOT NULL
        )
        SELECT n.student_key,n.submission_id,n.version,n.updated_at,n.acknowledged_at,
               original.score,original.max_score,
               last.submission_id AS latest_id,last.version AS latest_version,
               last.received_at AS latest_received_at,last.state AS latest_state,
               current.score AS latest_score,
               {_statuses('original', tests)} AS original_cases,
               {_statuses('current', tests)} AS latest_cases
        FROM annotated n JOIN bundle_submission_results original ON original.rowid=n.grade_id
        LEFT JOIN attempts last ON last.student_id=n.student_id AND last.sequence=last.total
            AND last.sequence>n.sequence AND last.received_at>n.updated_at
        LEFT JOIN bundle_submission_results current ON current.rowid=last.grade_id AND last.submission_id IS NOT NULL
        WHERE n.newest=1 ORDER BY n.student_key LIMIT :limit
    """, params)


def _row(pair, now):
    result = {key: pair[key] for key in ('student_key', 'submission_id', 'version', 'score', 'max_score',
                                         'updated_at', 'acknowledged_at')}
    ack = result['acknowledged_at']
    if ack is not None and not (isinstance(ack, str) and len(ack) == 27 and result['updated_at'] <= ack <= now):
        result['acknowledged_at'] = None
    result.update(latest_id=None, latest_version=None, latest_received_at=None, latest_score=None,
                  status='waiting', delta=None, resolved=[], repeated=[], regressed=[])
    if pair['latest_state'] is None:
        return result
    result['status'] = 'attention'
    if not pair['latest_id']:
        return result
    for field in ('latest_id', 'latest_version', 'latest_received_at'):
        result[field] = pair[field]
    if pair['latest_state'] in ('received', 'accepted', 'queued', 'running', 'graded'):
        result['status'] = 'pending'
    elif pair['latest_score'] is not None:
        delta = pair['latest_score'] - pair['score']
        result.update(latest_score=pair['latest_score'], delta=delta,
                      status='improved' if delta > 0 else 'declined' if delta < 0 else 'same')
        before, _ = _case_statuses(pair['original_cases'])
        after, _ = _case_statuses(pair['latest_cases'])
        if before and after:
            for i, statuses in enumerate(zip(before, after), 1):
                if change := _CHANGES.get(statuses):
                    result[change].append(i)
    return result


def _available_sql(db):
    return f"""
        SELECT a.assignment_id,a.title FROM bundle_assignment_releases a
        JOIN admin_courses c ON c.course_key=a.course_key AND c.status='active'
        WHERE a.course_key=:course AND a.active=1 AND a.ready=1
          AND (a.opens_at IS NULL OR a.opens_at<=:as_of)
          AND (a.result_policy IN ('immediate','manual') OR
              (a.result_policy='after_deadline' AND a.due_at<=:as_of)) {active_release_guard(db)}
    """


def available_assignments(db, course_key, as_of):
    return {row[0] for row in db.execute(_available_sql(db), {'course': course_key, 'as_of': as_of})}


def _assignment(db, params):
    assignment = db.execute(_available_sql(db) + " AND a.assignment_id=:assignment", params).fetchone()
    if not assignment:
        raise PlatformNotFound('공개된 피드백을 확인할 수 없는 과제입니다.')
    return assignment


def recent_batches(state, course_key, assignment_id, actor, *, offset=0, limit=10):
    """Return a teacher's exact reusable receipts, after authorization by the caller.

    Eligibility and the original message set must both agree. Never infer a
    publication from timestamps alone or include a roster in the response.
    A new signed link will be scoped to the teacher's current session.
    """
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= MAX_BATCH:
        raise ValueError('피드백 목록 범위를 확인하세요.')
    with state._connection() as db:
        db.execute('BEGIN')
        params = dict(course=course_key, assignment=assignment_id, as_of=utc_iso(), actor=actor, maximum=MAX_BATCH)
        result = dict(title=_assignment(db, params)['title'], groups=[])
        if (not isinstance(actor, str) or not actor.strip() or actor == SHARED_ACTOR or len(actor) > 128
                or not db.execute("""SELECT 1 FROM sqlite_master WHERE type='table'
                                     AND name='instructor_guidance_groups'""").fetchone()):
            return result
        criteria = _criteria(db, params)
        if not criteria:
            return result
        # Group *all* initial notes before checking the proof. Dropping an
        # inactive or unpublished member first could hide a timestamp collision.
        rows = db.execute(f"""
            WITH originals AS (
                SELECT n.updated_at AS at, count(*) AS size, json_group_array(n.submission_id) AS ids
                FROM submission_guidance n
                LEFT JOIN platform_students s ON s.id=n.student_id
                LEFT JOIN platform_enrollments e ON e.student_id=n.student_id AND e.course_key=n.course_key
                LEFT JOIN bundle_assignment_releases a ON a.assignment_id=n.assignment_id AND a.course_key=n.course_key
                LEFT JOIN bundle_submission_requests r ON r.submission_id=n.submission_id
                    AND r.assignment_id=n.assignment_id AND r.student_id=n.student_id
                LEFT JOIN bundle_submission_receipts receipt ON receipt.submission_id=n.submission_id
                    AND receipt.student_id=n.student_id AND receipt.assignment_id=n.assignment_id
                    AND receipt.course_key=n.course_key
                LEFT JOIN bundle_submission_results g ON g.submission_id=n.submission_id AND g.student_id=n.student_id
                WHERE n.course_key=:course AND n.assignment_id=:assignment AND n.actor=:actor
                    AND n.revision=1 AND n.message<>'' AND n.updated_at<=:as_of
                GROUP BY n.updated_at
                HAVING count(*)<=:maximum AND min(CASE WHEN s.active=1 AND e.active=1
                    AND receipt.received_at=r.received_at AND receipt.rubric_version=a.rubric_version
                    AND g.published_at<=n.updated_at AND {RELEASED_GRADE_SQL} THEN 1 ELSE 0 END)=1
            )
            SELECT h.at,h.actor,h.case_filter,h.count,h.proof,o.ids
            FROM instructor_guidance_groups h JOIN originals o ON h.at=o.at AND h.count=o.size
            WHERE h.course_key=:course AND h.assignment_id=:assignment AND h.actor=:actor
            ORDER BY h.at DESC,h.group_id
        """, params)
        for row in rows:
            selected = parse_case_filter(row['case_filter'])
            if (not selected or selected[0] == 'resolved'
                    or selected[1] is not None and selected[1] > len(criteria)
                    or batch_proof(json.loads(row['ids'])) != row['proof']):
                continue
            if offset:
                offset -= 1
                continue
            result['groups'].append({key: row[key] for key in ('at', 'actor', 'case_filter', 'count', 'proof')})
            if len(result['groups']) == limit:
                break
        return result


def read_followup(state, course_key, assignment_id, *, batch=None):
    """Read a single active assignment after the caller has checked the course grant."""
    with state._connection() as db:
        db.execute('BEGIN')
        params = dict(course=course_key, assignment=assignment_id, as_of=utc_iso(), limit=MAX_STUDENTS + 1)
        assignment = _assignment(db, params)
        criteria = _criteria(db, params)
        rows = []
        result = dict(title=assignment['title'], rows=rows)
        if batch is not None:
            (kind, index), result['evaluation'] = _batch_scope(db, params, batch, criteria)
            expected = 'blocked' if kind == 'blocked' else 'failed'
        for pair in _read_pairs(db, params, len(criteria)):
            row = _row(pair, params['as_of'])
            if batch is not None:
                if _focus(pair['original_cases'], index) != expected:
                    raise PlatformNotFound(_UNAVAILABLE)
                row['focus'] = _focus(pair['latest_cases'], index) if row['delta'] is not None else None
            rows.append(row)
        if batch is not None and len(rows) != batch['count']:
            # Revoked enrollment, policy, visibility or a broken receipt must
            # not leave a plausible-looking partial follow-up.
            raise PlatformNotFound(_UNAVAILABLE)
        if len(rows) > MAX_STUDENTS:
            raise PlatformNotFound('전체 피드백을 한 번에 확인할 수 없습니다.')
        return result
