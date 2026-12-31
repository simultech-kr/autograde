"""Credential-bound, read-only student portal projection; never creates IDE tokens.

Only formal receipts for currently published, active assignments participate.
The SQL never selects private grader diagnostics, source paths or provisional grades.
"""
import hmac
import json

from .assignment_choice import choice_context, display_numbers
from .student_deadlines import due_sql
from .platform_state import PlatformAccessDenied, PlatformNotFound, utc_iso
from .submission_presentation import RELEASED_GRADE_SQL, active_release_guard, bundle_previous_best


def validate_credential(db, credential):
    """Recheck the exact password proof inside the projection's DB snapshot."""
    current = db.execute(
        '''SELECT c.password_hash, c.locked_until FROM platform_student_passwords c
           JOIN platform_enrollments e ON e.id=c.enrollment_id
           JOIN platform_students s ON s.id=e.student_id
           WHERE e.id=? AND e.student_id=? AND e.course_key=? AND s.student_key=?
             AND e.active=1 AND s.active=1''',
        (credential.enrollment_id, credential.student_id, credential.course_key, credential.student_key),
    ).fetchone()
    if (current is None or not hmac.compare_digest(current['password_hash'], credential.password_hash)
            or (current['locked_until'] and current['locked_until'] > utc_iso())):
        raise PlatformAccessDenied('student portal credential is no longer active')


_TITLE_COUNTS = 'COUNT(*) OVER (PARTITION BY a.title COLLATE NOCASE) AS same_title'
_VISIBLE = '''a.course_key=:course AND a.active=1 AND a.ready=1
              AND (a.opens_at IS NULL OR a.opens_at<=:now)'''


def visible_title_contexts(db, course_key, now, ids, *, student_id=None):
    """Labels for already authorized IDs using the student's release window.

    Call inside the caller's read transaction. A scheduled announcement uses
    its opening instant, so a later release or a private draft cannot affect it.
    """
    return _visible_contexts(db, course_key, now, active_release_guard(db), set(ids), student_id=student_id)


def _receipt_contexts(db, credential, now, deletion_guard, ids, assignments=()):
    return _visible_contexts(db, credential.course_key, now, deletion_guard, ids, assignments,
                             student_id=credential.student_id)


def _visible_contexts(db, course_key, now, deletion_guard, ids, assignments=(), *, student_id=None):
    # The visible assignment list and receipt lists have independent limits.
    # Count all visible titles before filtering, even for one result permalink.
    visible = {row['assignment_id']: row for row in assignments}
    missing = ids - visible.keys()
    if missing:
        due = due_sql(':student') if student_id is not None else 'a.due_at'
        rows = db.execute(f'''
            SELECT * FROM (
                SELECT a.assignment_id, {due} AS due_at, {_TITLE_COUNTS}
                FROM bundle_assignment_releases a WHERE {_VISIBLE} {deletion_guard}
            ) WHERE assignment_id IN (SELECT value FROM json_each(:ids))''',
            {'course': course_key, 'now': now, 'student': student_id, 'ids': json.dumps(sorted(missing))})
        visible.update((row['assignment_id'], row) for row in rows)
    duplicates = {key: row for key, row in visible.items() if row['same_title'] > 1}
    numbers = display_numbers(db, course_key, duplicates)
    return {key: choice_context(row['due_at'], numbers[key]) for key, row in duplicates.items()}


def _with_context(row, contexts):
    item = dict(row)
    if context := contexts.get(row['assignment_id']):
        item['title_context'] = context
    return item


def claim_choices(state, credential, now, *, target=None):
    """The classic picker and home use the same visible siblings as the score view."""
    return _claim_page(state, credential, now, target=target, limit=-1)[1]


def upcoming_claims(state, credential, now):
    """Count the whole open set but only load the five rows shown on the home page."""
    return _claim_page(state, credential, now, target=None, limit=5)


def _claim_page(state, credential, now, *, target, limit):
    with state._connection() as db:
        db.execute('BEGIN')
        validate_credential(db, credential)
        guard = active_release_guard(db)
        # A closed task may still be visible on the score page. Number its
        # siblings before selecting only tasks that can be claimed now.
        rows = db.execute(f'''
            SELECT *, COUNT(*) OVER () AS total FROM (
                SELECT a.assignment_id, a.title, {due_sql(":student")} AS due_at, a.environment_package, {_TITLE_COUNTS}
                FROM bundle_assignment_releases a WHERE {_VISIBLE} {guard}
            ) WHERE (due_at IS NULL OR :now < due_at)
              AND (:target IS NULL OR assignment_id=:target)
            ORDER BY due_at IS NULL, due_at, title COLLATE NOCASE, assignment_id LIMIT :limit
        ''', {'course': credential.course_key, 'now': now, 'target': target, 'limit': limit,
              'student': credential.student_id}).fetchall()
        contexts = _receipt_contexts(db, credential, now, guard, set(), rows)
    choices = [_with_context(row, contexts) for row in rows]
    for row in choices:
        del row['same_title']
        del row['total']
    return (rows[0]['total'] if rows else 0), choices


def _receipt(row, contexts):
    # Share a single, public status. Internal failure descriptions are never
    # returned to the portal or copied into the student's submission history.
    item = _with_context(row, contexts)
    if item.get('publication_wait') is None:
        item.pop('publication_wait', None)
    if item.pop('interrupted'):
        item['grading_interrupted'] = True
    return item


def _owned_query(db, credential, now, assignment_id):
    return _receipt_query(db, credential.student_id, credential.course_key, now, assignment_id)


def _receipt_query(db, student_id, course_key, now, assignment_id, *, ranked=True):
    """Shared release and grade visibility for an already scoped identity."""
    deletion_guard = active_release_guard(db)
    # Filter published results in the JOIN, before any score enters this view.
    # Version numbers and latest selection use formal receipt order, including
    # equal timestamps. A queued resubmission remains latest with a blank score.
    target_guard = 'AND a.assignment_id=?' if assignment_id is not None else ''
    # A version check needs the same visibility rules but no per-assignment
    # sorting. Keep the rank expressions out of its query plan altogether.
    # History pages also render the due date in duplicate-title labels.
    # Fingerprint that effective deadline without adding it to public results.
    tail = f''', {due_sql("r.student_id")} AS effective_due_at''' if not ranked else ''',
               ROW_NUMBER() OVER (PARTITION BY r.assignment_id
                 ORDER BY r.received_at DESC, r.rowid DESC) AS newest_order,
               ROW_NUMBER() OVER (PARTITION BY r.assignment_id
                 ORDER BY r.received_at, r.rowid) AS version'''
    base = f'''
      WITH owned AS (
        SELECT r.submission_id, r.assignment_id, r.rowid AS receipt_order,
               r.received_at, r.state, g.result_id, receipt.source_digest AS code_version,
               (r.state='infra_failed' AND r.failure_code IN ('worker_interrupted','sandbox_execution_failed')) AS interrupted,
               a.title, a.assignment_key, g.score, g.max_score, g.published_at,
               CASE WHEN r.state='graded' AND a.release_id=receipt.release_id
                         AND a.result_policy=receipt.result_policy
                         AND (receipt.result_policy='manual' OR
                              (receipt.result_policy='after_deadline' AND {due_sql("r.student_id")}>?))
                    THEN receipt.result_policy END AS publication_wait,
               CASE WHEN g.published_at IS NULL THEN NULL
                    WHEN receipt.result_policy='score_only' THEN 'score_only'
                    ELSE 'details_allowed' END AS feedback_policy{tail}
        FROM bundle_submission_requests r
        JOIN bundle_submission_receipts receipt ON receipt.submission_id=r.submission_id
          AND receipt.student_id=r.student_id AND receipt.assignment_id=r.assignment_id
        JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id
          AND a.course_key=receipt.course_key
        LEFT JOIN bundle_submission_results g ON g.submission_id=r.submission_id
          AND g.student_id=r.student_id AND receipt.received_at=r.received_at
          AND {RELEASED_GRADE_SQL.replace(':as_of', '?')}
        WHERE r.student_id=? AND a.course_key=? AND a.active=1 AND a.ready=1
          AND (a.opens_at IS NULL OR a.opens_at<=?) {deletion_guard} {target_guard}
      )
    '''
    if ranked:
        base += ''', previous_best AS (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY assignment_id
          ORDER BY score DESC, received_at DESC, receipt_order DESC) AS best_order
        FROM owned WHERE newest_order>1 AND published_at IS NOT NULL
      )
        '''
    scope = (now, now, student_id, course_key, now)
    if assignment_id is not None:
        scope += (assignment_id,)
    return base, scope, deletion_guard


def ide_receipt_snapshot(state, session, verifier, assignment_id, now, *, receipt=None, result=None):
    """Read the latest receipt and its public marks under one SQLite snapshot.

    For a specific authorized history entry, pass the receipt instead. The
    result panel must correspond to the very same public, graded source.
    """
    with state._connection() as db:
        db.execute("BEGIN")
        if not state._active_bundle_session_row(
            db, session_id=session.session_id, student_id=session.student_id,
            access_token_hash=verifier, course_key=session.course_key, now=now,
        ):
            raise PlatformAccessDenied("session unavailable before score refresh")
        if receipt is None:
            # Select before filtering the grade. Never let a missing, pending
            # or corrupt latest receipt promote an older score to "latest".
            latest = db.execute("""
                SELECT r.* FROM bundle_submission_requests r
                JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id
                WHERE r.student_id=? AND r.assignment_id=? AND a.course_key=?
                  AND a.active=1 AND a.ready=1 AND (a.opens_at IS NULL OR a.opens_at<=?)
                ORDER BY r.received_at DESC, r.rowid DESC LIMIT 1""",
                (session.student_id, assignment_id, session.course_key, now),
            ).fetchone()
            if latest is None:
                return None, {}
            receipt = state._bundle_submission(latest)
            if latest["state"] != "published" or latest["updated_at"] > now:
                return receipt, {}
        base, params, _ = _receipt_query(db, session.student_id, session.course_key, now, assignment_id, ranked=False)
        row = db.execute(base + """
            SELECT result_id, published_at, score, max_score FROM owned
            WHERE submission_id=? AND published_at IS NOT NULL
              AND received_at=? AND code_version=?""",
            (*params, receipt.submission_id, receipt.received_at, receipt.source_digest),
        ).fetchone()
        if row is None or (result is not None and (
            result.source_digest != receipt.source_digest or
            any(row[field] != getattr(result, field) for field in row.keys())
        )):
            return receipt, {}
        return receipt, {"score": row["score"], "max_score": row["max_score"],
                         "previous_best": bundle_previous_best(db, receipt.submission_id, now)}


def published_attempt(state, credential, submission_id, *, now=None):
    """Read a single published version and adjacent public scores in one snapshot."""
    from .published_grade import read_public_grade
    from .submission_guidance import student_comment

    with state._connection() as db:
        db.execute('BEGIN')
        validate_credential(db, credential)
        target = db.execute('''SELECT assignment_id FROM bundle_submission_receipts
            WHERE submission_id=? AND student_id=? AND course_key=?''',
            (submission_id, credential.student_id, credential.course_key)).fetchone()
        if not target:
            raise PlatformNotFound('published result is not available')
        now = now or utc_iso()
        base, scope, deletion_guard = _owned_query(db, credential, now, target['assignment_id'])
        row = db.execute(base + '''
            SELECT o.*, p.score AS prior_score, p.max_score AS prior_max_score,
                   p.submission_id AS prior_id, n.submission_id AS following_id
            FROM owned o
            LEFT JOIN owned p ON p.version=o.version-1 AND p.score IS NOT NULL
            LEFT JOIN owned n ON n.version=o.version+1 AND n.score IS NOT NULL
            WHERE o.submission_id=? AND o.score IS NOT NULL''', (*scope, submission_id)).fetchone()
        if row is None:
            raise PlatformNotFound('published result is not available')
        details = row['feedback_policy'] == 'details_allowed'
        result = {'result_id': row['result_id'], 'submission_id': submission_id, 'delivery_mode': 'bundle',
                  'state': 'published', 'source_sha256': row['code_version'], 'score': row['score'],
                  'max_score': row['max_score'], 'published_at': row['published_at'], 'rubric': {}, 'diagnostics': []}
        if details:
            public = read_public_grade(db, row)
            result.update(rubric=dict(public.rubric), diagnostics=list(public.diagnostics))
        payload = {'schema_version': 1, 'student_key': credential.student_key, 'course_key': credential.course_key,
                   'assignment_id': row['assignment_id'], 'submission_id': submission_id,
                   'feedback_available': details, 'result': result}
        if comment := student_comment(db, credential, row):
            payload['instructor_guidance'] = comment
        contexts = _receipt_contexts(db, credential, now, deletion_guard, {row['assignment_id']})
        return _with_context(row, contexts), payload


def _guidance_flags(db, credential, base, scope, latest, history):
    """Expose only revision/ack metadata, including unread work beyond the history page."""
    by_assignment = {row['assignment_id']: row for row in latest}
    displayed = {row['submission_id'] for row in history + latest}
    owner = (credential.course_key, credential.student_id)
    if not displayed or not db.execute('''SELECT 1 FROM submission_guidance
          WHERE course_key=? AND student_id=? AND message<>'' LIMIT 1''', owner).fetchone():
        return
    notes = db.execute(base + '''
        , visible_notes AS (
            SELECT n.submission_id,n.assignment_id,n.revision,n.updated_at,n.acknowledged_at,o.newest_order
            FROM submission_guidance n JOIN owned o ON o.submission_id=n.submission_id
              AND o.assignment_id=n.assignment_id
            WHERE n.course_key=? AND n.student_id=? AND n.message<>''
              AND o.score IS NOT NULL AND o.feedback_policy='details_allowed'
        ), pending AS (
            SELECT *,COUNT(*) OVER (PARTITION BY assignment_id) AS remaining,
                ROW_NUMBER() OVER (PARTITION BY assignment_id ORDER BY newest_order) AS position
            FROM visible_notes WHERE newest_order>1 AND acknowledged_at IS NULL
              AND assignment_id IN (SELECT value FROM json_each(?))
        )
        SELECT *,0 AS remaining FROM visible_notes WHERE submission_id IN (SELECT value FROM json_each(?))
        UNION ALL
        SELECT submission_id,assignment_id,revision,updated_at,acknowledged_at,newest_order,remaining
        FROM pending WHERE position=1''',
        (*scope, *owner, json.dumps(list(by_assignment)), json.dumps(sorted(displayed))))
    metadata = {}
    for note in notes:
        if note['remaining']:
            by_assignment[note['assignment_id']]['previous_guidance_pending'] = {
                'count': note['remaining'], 'submission_id': note['submission_id'], 'revision': note['revision']}
        else:
            metadata[note['submission_id']] = {key: note[key] for key in ('revision', 'updated_at', 'acknowledged_at')}
    for row in latest + history:
        if row['submission_id'] in metadata:
            row['instructor_guidance'] = metadata[row['submission_id']]


_HISTORY = '''SELECT submission_id, assignment_id, title, assignment_key,
    received_at, state, interrupted, code_version, score, max_score, published_at,
    version, feedback_policy, publication_wait FROM owned
    ORDER BY received_at DESC, receipt_order DESC'''
_LATEST = '''SELECT o.submission_id, o.assignment_id, o.title, o.assignment_key,
    o.received_at, o.state, o.interrupted, o.code_version, o.score, o.max_score, o.published_at,
    o.version, o.feedback_policy, o.publication_wait,
    b.submission_id AS previous_best_id, b.score AS previous_best_score,
    b.max_score AS previous_best_max_score, b.received_at AS previous_best_at
    FROM owned o LEFT JOIN previous_best b ON b.assignment_id=o.assignment_id AND b.best_order=1
    WHERE o.newest_order=1'''
_LATEST_ORDER = ' ORDER BY o.received_at DESC, o.receipt_order DESC'


def _assignment_query(credential, now, deletion_guard, assignment_id=None):
    # Acceptance means a code was redeemed by an IDE, not merely issued on
    # the website. Keep this projection credential-bound as well: it must
    # never mint a broad IDE token to read a student's course workspace.
    # The latest-receipt list is bounded independently. Check formal receipt
    # ownership here so an old submission cannot be mistaken for new work.
    assignment_order = '''CASE WHEN a.due_at<=:now THEN 2 WHEN has_submission THEN 1 ELSE 0 END,
        (a.due_at IS NULL), CASE WHEN a.due_at>:now THEN a.due_at END, a.due_at DESC'''
    # _TITLE_COUNTS partitions by this exact collation.
    # On a result poll, skip unrelated titles before joining acceptances
    # and checking receipts. Keep every visible sibling until after counting.
    title_partition = '''AND a.title COLLATE NOCASE = (
        SELECT title FROM bundle_assignment_releases
        WHERE assignment_id=:target AND course_key=:course
    )''' if assignment_id is not None else ''
    visible = f'''
        SELECT a.assignment_id, a.assignment_key, a.title, a.opens_at, {due_sql(":student")} AS due_at,
               a.max_score, a.result_policy,
               a.environment_package, c.remote_practice_enabled,
               MAX(accepted.accepted_at) AS accepted_at,
               {_TITLE_COUNTS},
               EXISTS (
                   SELECT 1 FROM bundle_submission_requests r
                   JOIN bundle_submission_receipts receipt ON receipt.submission_id=r.submission_id
                     AND receipt.student_id=r.student_id AND receipt.assignment_id=r.assignment_id
                   WHERE r.student_id=:student AND r.assignment_id=a.assignment_id
                     AND receipt.course_key=a.course_key
               ) AS has_submission
        FROM bundle_assignment_releases a
        LEFT JOIN admin_courses c ON c.course_key=a.course_key
        LEFT JOIN platform_assignment_acceptances accepted
          ON accepted.assignment_id=a.assignment_id AND accepted.delivery_mode='bundle'
         AND accepted.enrollment_id=:enrollment
        WHERE {_VISIBLE} {deletion_guard} {title_partition}
        GROUP BY a.assignment_id'''
    bindings = {'course': credential.course_key, 'student': credential.student_id,
                'enrollment': credential.enrollment_id, 'now': now}
    if assignment_id is None:
        query = f'SELECT * FROM ({visible}) a ORDER BY {assignment_order}, a.title, a.assignment_id'
    else:
        # Filter after the title counts, before any dashboard limit.
        query = f'SELECT * FROM ({visible}) WHERE assignment_id=:target'
        bindings['target'] = assignment_id
    return query, bindings


def _public_assignments(assignments, contexts):
    visible_assignments = []
    for row in assignments:
        item = _with_context(row, contexts)
        # These describe the currently visible release, not the outcome of a
        # submission. Sort and display using the same deadline for this student.
        if item['environment_package'] != 'python-3.12':
            del item['max_score'], item['result_policy']
        item['has_submission'] = bool(item['has_submission'])
        item['remote_practice_enabled'] = bool(item['remote_practice_enabled'])
        del item['same_title']
        visible_assignments.append(item)
    return visible_assignments


def submission_overview(state, credential, *, limit=100, include_history=True, assignment_id=None,
                        include_reservation=False):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('invalid student portal history limit')
    with state._connection() as db:
        db.execute('BEGIN')
        validate_credential(db, credential)
        now = utc_iso()
        base, scope, deletion_guard = _owned_query(db, credential, now, assignment_id)
        history = db.execute(base + _HISTORY + ' LIMIT ?', (*scope, limit + 1)).fetchall() if include_history else []
        latest = db.execute(base + _LATEST + _LATEST_ORDER + ' LIMIT ?', (*scope, limit + 1)).fetchall()
        query, bindings = _assignment_query(credential, now, deletion_guard, assignment_id)
        if assignment_id is None:
            query += ' LIMIT :limit'
            bindings['limit'] = limit + 1
        assignments = db.execute(query, bindings).fetchall()
        ids = {row['assignment_id'] for row in latest[:limit] + history[:limit]}
        contexts = _receipt_contexts(db, credential, now, deletion_guard, ids, assignments[:limit])
        recent = [_receipt(row, contexts) for row in latest[:limit]]
        attempts = [_receipt(row, contexts) for row in history[:limit]]
        _guidance_flags(db, credential, base, scope, recent, attempts)
        opening = None
        if include_reservation and assignment_id and not (assignments or latest or history):
            from .python_web_policy import reserved_opening
            opening = reserved_opening(db, credential.course_key, assignment_id, now)
    return {
        **({'reserved_opens_at': opening} if opening else {}),
        'latest': recent,
        'history': attempts,
        'history_truncated': len(history) > limit,
        'latest_truncated': len(latest) > limit,
        'assignments': _public_assignments(assignments[:limit], contexts),
        'assignments_truncated': len(assignments) > limit,
        'limit': limit,
    }
