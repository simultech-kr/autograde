"""Course-scoped, paginated instructor read model with one SQLite snapshot.

No credential, submission file, diagnostics, or HTML fields enter this model.
The version covers the course, roster and assignment catalog, plus attempts
in the selected assignment (all attempts in the whole-course view).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from urllib.parse import quote

from .assignment_choice import add_choice_contexts
from .domain import utc_iso
from .grading_recovery import INTERRUPTED_SQL
from .instructor_case_insights import parse_case_filter, read_case_insights
from .submission_presentation import (RELEASED_GRADE_SQL, VALID_SCORE_SQL, active_release_guard,
                                      bundle_previous_best, instructor_stage)
from .platform_service import PlatformAPIError
from .operations import GRADING_STAGE_START_SQL, age_seconds


# All submission scans start from this course's active assignments and roster.
# Existing course-availability and student-assignment indexes serve these joins.
_SCOPE = """
WITH releases AS (
    SELECT assignment_id,assignment_key,release_id,title,due_at,result_policy,max_score,
      (ready=1 AND (opens_at IS NULL OR opens_at<=:as_of)) AS ready
    FROM bundle_assignment_releases WHERE course_key=:course AND active=1 /* assignment scope */
), roster AS (
    SELECT p.id,p.student_key,COALESCE(profile.name,'') AS student_name
    FROM platform_enrollments e
    JOIN platform_students p ON p.id=e.student_id AND p.active=1
    LEFT JOIN admin_student_profiles profile ON profile.student_id=p.id
    WHERE e.course_key=:course AND e.active=1
)
"""

_ROWS = _SCOPE + f""", attempts AS (
    SELECT r.submission_id,r.student_id,r.assignment_id,r.state,r.received_at,
      r.rowid AS receipt_order,
      CASE WHEN {INTERRUPTED_SQL} THEN 1 ELSE 0 END AS interrupted,
      COUNT(*) FILTER (WHERE {INTERRUPTED_SQL}) OVER
        (PARTITION BY r.student_id,r.assignment_id) AS interruptions,
      ROW_NUMBER() OVER (PARTITION BY r.student_id,r.assignment_id
        ORDER BY r.received_at DESC,r.rowid DESC) AS position,
      COUNT(*) OVER (PARTITION BY r.student_id,r.assignment_id) AS submission_count
    FROM roster p JOIN bundle_submission_requests r ON r.student_id=p.id
    JOIN releases a ON a.assignment_id=r.assignment_id
), raw_rows AS (
    SELECT p.id AS student_id,p.student_key,p.student_name,
      a.assignment_id,a.assignment_key,a.release_id,a.title,a.ready AS assignment_ready,
      latest.submission_id,latest.received_at,latest.receipt_order,
      latest.interrupted,latest.interruptions,
      CASE WHEN a.ready=1 AND receipt.result_policy<>'score_only' AND {RELEASED_GRADE_SQL}
        AND EXISTS (SELECT 1 FROM admin_courses WHERE course_key=:course AND status='active')
        /* deletion guard */ THEN 1 ELSE 0 END AS guidable,
      n.revision AS note_revision,n.updated_at AS note_updated,n.acknowledged_at AS note_ack,
      CASE WHEN {RELEASED_GRADE_SQL} THEN g.published_at END AS published_at,
      COALESCE(latest.state,'unsubmitted') AS state,
      COALESCE(latest.submission_count,0) AS submission_count,
      CASE WHEN latest.state IN ('graded','published') AND {VALID_SCORE_SQL} THEN g.score END AS score,
      CASE WHEN latest.state IN ('graded','published') AND {VALID_SCORE_SQL} THEN g.max_score END AS max_score
    FROM roster p CROSS JOIN releases a
    LEFT JOIN attempts latest ON latest.student_id=p.id
      AND latest.assignment_id=a.assignment_id AND latest.position=1
    LEFT JOIN bundle_submission_results g ON g.submission_id=latest.submission_id AND g.student_id=p.id
    LEFT JOIN bundle_submission_requests r ON r.rowid=latest.receipt_order AND latest.state='published'
    LEFT JOIN bundle_submission_receipts receipt ON receipt.submission_id=r.submission_id
      AND receipt.course_key=:course AND receipt.assignment_id=a.assignment_id AND receipt.student_id=p.id
      AND receipt.received_at=r.received_at
    LEFT JOIN submission_guidance n ON n.submission_id=r.submission_id AND n.message<>''
      AND n.course_key=:course AND n.assignment_id=a.assignment_id AND n.student_id=p.id
    WHERE a.ready=1 OR latest.submission_id IS NOT NULL
), result_rows AS (
    SELECT *,state IN ('received','accepted','queued','running') AS pending,
      (state IN ('graded','published') AND score IS NOT NULL) AS completed,
      (submission_id IS NOT NULL AND (
        state NOT IN ('received','accepted','queued','running','graded','published')
        OR (state IN ('graded','published') AND (score IS NULL OR score < max_score))
        OR (state='published' AND published_at IS NULL)
      )) AS attention
    FROM raw_rows
)
"""

# Same latest receipt and same roster as the table, never an estimate of
# global worker load. A previous attempt in flight cannot count twice.
_PROGRESS = """
    COUNT(submission_id) AS submitted,
    COALESCE(SUM(interrupted),0) AS latest_interrupted,
    COALESCE(SUM(interruptions-interrupted),0) AS earlier_interrupted,
    COALESCE(SUM(pending),0) AS pending,
    COALESCE(SUM(completed),0) AS completed,
    COUNT(*) FILTER (WHERE state='running') AS running,
    COUNT(*) FILTER (WHERE state='graded' AND completed=1) AS awaiting_publication,
    MIN(received_at) FILTER (WHERE pending=1) AS oldest_pending_at
"""


def _progress(row, assignment):
    # Older attempts remain reviewable after a new submission. Keep them
    # out of the latest-only counters and never infer replay eligibility.
    interrupted = dict(latest=row['latest_interrupted'], earlier=row['earlier_interrupted'])
    return dict(**({'interrupted': interrupted} if any(interrupted.values()) else {}),
                assignment_id=assignment, submitted=row['submitted'], completed=row['completed'],
                waiting=row['pending'] - row['running'], running=row['running'],
                awaiting_publication=row['awaiting_publication'], oldest_pending_at=row['oldest_pending_at'])


def _activity(db, parameters):
    """All live attempts for this roster, including superseded submissions.

    Use the same snapshot and assignment scope as the latest-only counters.
    Only read active requests and a two-minute range of the results index.
    No student detail, worker health or estimated completion time is inferred.
    """
    prefix = _SCOPE.replace('/* assignment scope */',
                            'AND assignment_id=:assignment' if parameters['assignment'] else '')
    now = datetime.fromisoformat(parameters['as_of'].replace('Z', '+00:00'))
    waiting = dict(count=0, oldest_seconds=None, delayed=0, unknown=0)
    running = waiting.copy()
    unconfirmed = 0
    for state, start in db.execute(prefix + f"""
            SELECT r.state, {GRADING_STAGE_START_SQL}
            FROM bundle_submission_requests r
            JOIN roster p ON p.id=r.student_id
            JOIN releases a ON a.assignment_id=r.assignment_id
            WHERE r.state IN ('received','accepted','queued','running')
            """, parameters):
        bucket = running if state == 'running' else waiting
        bucket['count'] += 1
        unconfirmed += int(state == 'received')
        elapsed = age_seconds(start, now)
        if elapsed is None:
            bucket['unknown'] += 1
        else:
            bucket['oldest_seconds'] = max(bucket['oldest_seconds'] or 0, elapsed)
            bucket['delayed'] += int(elapsed >= 120)
    if not waiting['count'] and not running['count']:
        return None
    # Start with the active roster, not all of this semester's grades. Delayed
    # publication of an old result cannot count as a newly completed job.
    finished = db.execute(prefix + """
        SELECT COUNT(*) FROM roster p
        CROSS JOIN bundle_submission_results g
        CROSS JOIN bundle_submission_requests r
        JOIN releases a ON a.assignment_id=r.assignment_id
        WHERE g.student_id=p.id AND g.created_at>:since AND g.created_at<=:as_of
          AND r.submission_id=g.submission_id AND r.student_id=p.id
          AND r.state IN ('graded','published')
        """, {**parameters, 'since': utc_iso(now - timedelta(seconds=120))}).fetchone()[0]
    return dict(waiting=waiting, running=running, unconfirmed=unconfirmed, finished_last_120s=finished)


def result_rows_sql(db, *, selected=False):
    """Latest visible results shared by both instructor dashboards."""
    # Narrow the input to the ranking windows, not just the final rows.
    scope = 'AND assignment_id=:assignment' if selected else ''
    return _ROWS.replace('/* assignment scope */', scope).replace('/* deletion guard */', active_release_guard(db))


def _guidance_versions(db, rows_sql, parameters, base, *, waiting):
    """Keep pagination stable when only a feedback badge changed.

    Feedback has no effect on sorting. Only the waiting filter changes its
    membership on acknowledgment. Ignore old attempts, hidden feedback and
    other assignments, and never send identifiers in the progress response.
    """
    if not db.execute("""SELECT 1 FROM submission_guidance WHERE course_key=:course
            AND (:assignment='' OR assignment_id=:assignment) AND message<>'' LIMIT 1""",
                      parameters).fetchone():
        return base, {}
    badges = hashlib.sha256()
    membership = hashlib.sha256(base.encode('ascii'))
    has_badges = has_pending = False
    for sid, revision, updated, ack in db.execute(rows_sql + """
            SELECT submission_id,note_revision,note_updated,note_ack FROM result_rows
            WHERE (:assignment='' OR assignment_id=:assignment) AND guidable=1
              AND note_revision IS NOT NULL ORDER BY submission_id""", parameters):
        has_badges = True
        badges.update(json.dumps([sid, revision, updated, ack], separators=(',', ':')).encode() + b'\n')
        if waiting and ack is None:
            has_pending = True
            membership.update(json.dumps(sid).encode() + b'\n')
    return (membership.hexdigest() if has_pending else base,
            {'guidance_version': badges.hexdigest()} if has_badges else {})


_STATUS = {
    'all': '1', 'submitted': 'submission_id IS NOT NULL',
    'unsubmitted': 'submission_id IS NULL', 'pending': 'pending=1',
    'completed': 'completed=1', 'awaiting_publication': "state='graded' AND completed=1",
    'published': "state='published' AND published_at IS NOT NULL AND completed=1 AND assignment_ready=1",
    'attention': 'attention=1',
    'guidance_pending': 'guidable=1 AND note_revision IS NOT NULL AND note_ack IS NULL',
}
_SORT = {
    'recent': '(submission_id IS NOT NULL) DESC,received_at DESC,student_key,assignment_key,release_id,assignment_id,student_id',
    'student': 'student_key,assignment_key,release_id,assignment_id,student_id',
    'assignment': 'assignment_key,release_id,assignment_id,student_key,student_id',
}


def _invalid():
    return PlatformAPIError(400, 'invalid_query', '조회 조건을 확인해 주세요.')


def _text(query, name, default='', *, limit=128):
    value = query.get(name, default)
    if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise _invalid()
    return value


def _integer(query, name, default, maximum):
    value = _text(query, name, str(default), limit=8)
    if not re.fullmatch(r'[1-9][0-9]*', value) or int(value) > maximum:
        raise _invalid()
    return int(value)


class CourseResultsQuery:
    def __init__(self, state, *, include_semester_student=False, can_write_guidance=False):
        self.can_write_guidance = can_write_guidance
        self.state = state
        self.include_semester_student = include_semester_student

    @staticmethod
    def _version(db, course_key, as_of, assignment_id=''):
        """Hash observable source facts, without materializing the roster matrix.

        Include inactive records and publication timestamps: removal, restoration,
        a new grade, and a visibility change all invalidate an open result set.
        Include opening and publication boundaries, not wall-clock time. Even
        an older grade can become the previous best without a database write.
        Ordered, streamed rows bound additional memory to one source record.
        """
        # Keep the entire catalog for opening, visibility and label changes.
        # A submission on another assignment changes only its picker counters.
        scope = 'AND a.assignment_id=:assignment' if assignment_id else ''
        queries = (
            ('course', 'SELECT course_key,name,status,revision FROM admin_courses WHERE course_key=:course'),
            ('roster', '''SELECT p.id,p.student_key,p.active,e.active,COALESCE(profile.name,'')
                FROM platform_enrollments e JOIN platform_students p ON p.id=e.student_id
                LEFT JOIN admin_student_profiles profile ON profile.student_id=p.id
                WHERE e.course_key=:course ORDER BY p.id'''),
            ('assignments', f'''SELECT assignment_id,assignment_key,release_id,title,active,ready,
                max_score,due_at,updated_at,opens_at,result_policy,
                (1=1 {active_release_guard(db)}),
                (active=1 AND ready=1 AND (opens_at IS NULL OR opens_at<=:as_of))
                FROM bundle_assignment_releases a WHERE course_key=:course ORDER BY assignment_id'''),
            ('submissions', f'''SELECT r.submission_id,r.rowid,r.student_id,r.assignment_id,
                r.state,r.received_at,g.score,g.max_score,g.published_at,
                CASE WHEN {INTERRUPTED_SQL} THEN r.updated_at ELSE NULL END,
                CASE WHEN {RELEASED_GRADE_SQL} THEN 1 ELSE 0 END
                FROM bundle_assignment_releases a
                JOIN bundle_submission_requests r ON r.assignment_id=a.assignment_id
                LEFT JOIN bundle_submission_results g ON g.submission_id=r.submission_id AND g.student_id=r.student_id
                LEFT JOIN bundle_submission_receipts receipt ON receipt.submission_id=r.submission_id
                  AND receipt.student_id=r.student_id AND receipt.assignment_id=a.assignment_id
                  AND receipt.course_key=a.course_key AND receipt.received_at=r.received_at
                WHERE a.course_key=:course {scope} ORDER BY a.assignment_id,r.student_id,r.received_at,r.rowid'''),
        )
        digest = hashlib.sha256(b'instructor-results-v1\n')
        if assignment_id:
            # Even two empty assignments have distinct pagination tokens.
            digest.update(b'assignment=' + json.dumps(assignment_id).encode('ascii') + b'\n')
        params = {'course': course_key, 'as_of': as_of, 'assignment': assignment_id}
        for name, sql in queries:
            digest.update(name.encode() + b'\n')
            for row in db.execute(sql, params):
                digest.update(json.dumps(list(row), ensure_ascii=True, separators=(',', ':')).encode() + b'\n')
        return digest.hexdigest()

    def read(self, course_key, query):
        allowed = {'assignment_id', 'student', 'status', 'sort', 'page', 'page_size', 'version', 'case_filter'}
        progress_only = 'progress_only' in query
        if progress_only:
            if query['progress_only'] != '1':
                raise _invalid()
            allowed = {'assignment_id', 'progress_only'}
            if query.get('status') == 'guidance_pending':
                allowed.add('status')
        if 'activity' in query:
            if query['activity'] != '1':
                raise _invalid()
            allowed.add('activity')
        if set(query) - allowed:
            raise _invalid()
        assignment_id = _text(query, 'assignment_id')
        case_filter = parse_case_filter(query.get('case_filter'), results=True)
        if 'case_filter' in query and (not assignment_id or not case_filter):
            raise _invalid()
        student = _text(query, 'student', limit=100).strip()
        status = _text(query, 'status', 'all')
        sort = _text(query, 'sort', 'recent')
        page = _integer(query, 'page', 1, 1_000_000)
        page_size = _integer(query, 'page_size', 20, 100)
        expected_version = _text(query, 'version', limit=64)
        if status not in _STATUS or sort not in _SORT:
            raise _invalid()
        if expected_version and not re.fullmatch(r'[a-f0-9]{64}', expected_version):
            raise _invalid()
        parameters = {'course': course_key, 'assignment': assignment_id,
                      'student': student, 'limit': page_size, 'offset': (page - 1) * page_size}
        selected = '(:assignment=\'\' OR assignment_id=:assignment)'
        filtered = selected + ' AND ' + _STATUS[status]
        # instr treats %, _ and quotes literally instead of as query wildcards.
        filtered += " AND (:student='' OR instr(lower(student_key),lower(:student))>0 OR instr(lower(student_name),lower(:student))>0)"
        with self.state._connection() as db:
            db.execute('BEGIN')
            parameters['as_of'] = utc_iso()
            rows_sql = result_rows_sql(db, selected=bool(assignment_id))
            version = self._version(db, course_key, parameters['as_of'], assignment_id)
            version, badges = _guidance_versions(db, rows_sql, parameters, version,
                                                 waiting=status == 'guidance_pending')
            insights = read_case_insights(db, course_key, assignment_id, case_filter,
                                          as_of=parameters['as_of']) if assignment_id else None
            if insights:
                version = hashlib.sha256(version.encode('ascii') + insights.revision).hexdigest()
            if expected_version and expected_version != version:
                raise PlatformAPIError(409, 'result_set_changed', '결과가 변경되었습니다. 첫 페이지에서 다시 조회해 주세요.')
            activity = _activity(db, parameters) if 'activity' in query else None
            if progress_only:
                # An open table owns its version. Check the new version and
                # counters only, without resending grades or student details.
                counts = db.execute(rows_sql + 'SELECT ' + _PROGRESS + ' FROM result_rows WHERE ' +
                                    selected + ' AND submission_id IS NOT NULL', parameters).fetchone()
                if assignment_id and not counts['submitted'] and not db.execute(
                        '''SELECT 1 FROM bundle_assignment_releases WHERE course_key=? AND assignment_id=?
                           AND active=1 AND ready=1 AND (opens_at IS NULL OR opens_at<=?)''',
                        (course_key, assignment_id, parameters['as_of'])).fetchone():
                    raise PlatformAPIError(404, 'not_found', '현재 수업에 해당 과제가 없습니다.')
                progress = _progress(counts, assignment_id)
                if activity:
                    progress['activity'] = activity
                return dict(course_key=course_key, version=version, grading_progress=progress,
                            **badges)
            if case_filter:
                # Match a bounded list of rowids from this same read snapshot.
                # An absent or embargoed cohort is an empty set, never "all".
                parameters['matches'] = json.dumps(insights.matches if insights else [])
                filtered += ' AND receipt_order IN (SELECT value FROM json_each(:matches))'
            # The picker always shows live counters across the course, even
            # when paging through a single assignment's pinned results.
            catalog_sql = result_rows_sql(db) if assignment_id else rows_sql
            assignments = [dict(row) for row in db.execute(catalog_sql + '''
                SELECT a.assignment_id,a.assignment_key,a.release_id,a.title,a.ready,a.due_at,
                  COUNT(r.student_id) AS students,
                  COUNT(r.submission_id) AS submitted,
                  CASE WHEN a.ready=1 THEN COUNT(r.student_id)-COUNT(r.submission_id) END AS unsubmitted
                FROM releases a LEFT JOIN result_rows r ON r.assignment_id=a.assignment_id
                WHERE a.ready=1 OR r.submission_id IS NOT NULL
                GROUP BY a.assignment_id
                ORDER BY a.assignment_key,a.release_id,a.assignment_id''', parameters)]
            if assignment_id and not any(a['assignment_id'] == assignment_id for a in assignments):
                raise PlatformAPIError(404, 'not_found', '현재 수업에 해당 과제가 없습니다.')
            add_choice_contexts(assignments, db, course_key)
            if self.can_write_guidance:
                from .guidance_followup import available_assignments
                available = available_assignments(db, course_key, parameters['as_of'])
            for assignment in assignments:
                if self.can_write_guidance and assignment['assignment_id'] not in available:
                    assignment['followup_unavailable'] = True
                assignment.pop('due_at')
                assignment['ready'] = bool(assignment['ready'])
            summary = dict(db.execute(rows_sql + '''
                SELECT COUNT(DISTINCT CASE WHEN submission_id IS NOT NULL THEN student_id END) AS submitted_students,
                  ''' + _PROGRESS + ''',
                  COUNT(*)-COUNT(submission_id) AS unsubmitted,
                  COALESCE(SUM(attention),0) AS attention,
                  COALESCE(SUM(submission_count),0) AS submission_attempts,
                  COALESCE(SUM(CASE WHEN ''' + filtered + ''' THEN 1 ELSE 0 END),0) AS filtered_total
                FROM result_rows WHERE ''' + selected, parameters).fetchone())
            total = summary.pop('filtered_total')
            progress = _progress(summary, assignment_id)
            if activity:
                progress['activity'] = activity
            for field in ('running', 'awaiting_publication', 'oldest_pending_at',
                          'latest_interrupted', 'earlier_interrupted'):
                summary.pop(field)
            summary['active_students'] = db.execute('''SELECT COUNT(*) FROM platform_enrollments e
                JOIN platform_students p ON p.id=e.student_id AND p.active=1
                WHERE e.course_key=? AND e.active=1''', (course_key,)).fetchone()[0]
            summary['scope'] = 'assignment' if assignment_id else 'course'
            page_rows = db.execute(rows_sql + 'SELECT * FROM result_rows WHERE ' + filtered +
                                   ' ORDER BY ' + _SORT[sort] + ' LIMIT :limit OFFSET :offset', parameters).fetchall()
            rows = [self._row(db, course_key, dict(row), parameters['as_of']) for row in page_rows]
        result = dict(course_key=course_key, version=version, page=page, page_size=page_size,
                      total=total, summary=summary, assignments=assignments, rows=rows, grading_progress=progress,
                      **badges)
        if insights:
            result['case_insights'] = insights.public
        return result

    def _row(self, db, course_key, row, as_of):
        previous = bundle_previous_best(db, row['submission_id'], as_of) if row['submission_id'] else None
        row_key = hashlib.sha256(json.dumps([course_key, row['student_key'], row['assignment_id']],
                                           ensure_ascii=True).encode()).hexdigest()[:24]
        detail_url = ('/courses/' + quote(course_key, safe='') + '/instructor/submissions/' +
                      quote(row['submission_id'], safe='')) if row['submission_id'] else None
        fields = ('student_key', 'student_name', 'assignment_id', 'assignment_key', 'release_id',
                  'title', 'submission_id', 'received_at', 'state', 'score', 'max_score', 'submission_count')
        guidance = {}
        if row['guidable']:
            if self.can_write_guidance:
                guidance['can_write_guidance'] = True
            if row['note_revision'] is not None:
                guidance['instructor_guidance'] = dict(revision=row['note_revision'], updated_at=row['note_updated'],
                                                        acknowledged_at=row['note_ack'])
        return {**guidance, **{name: row[name] for name in fields}, 'row_key': row_key,
                **({'interrupted': True} if row['interrupted'] else {}),
                **({'semester_student_id': row['student_id']} if self.include_semester_student else {}),
                'assignment_ready': bool(row['assignment_ready']), 'attention': bool(row['attention']),
                'status_label': '미제출' if not row['submission_id'] else instructor_stage(
                    row['state'], valid_score=row['score'] is not None, published_at=row['published_at'],
                    assignment_ready=row['assignment_ready']),
                'previous_best': previous, 'detail_url': detail_url}
