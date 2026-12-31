"""Bounded, student-owned pages of visible assignments and official receipts."""
from hashlib import sha256
import json
import re

from . import student_portal_data as view
from .student_deadlines import due_sql
from .platform_state import PlatformConflict, PlatformNotFound


PAGE_SIZE = 20


def _options(form):
    if (not isinstance(form, dict) or set(form) - {'kind', 'page', 'assignment', 'version'}
            or not all(isinstance(value, str) for value in form.values())):
        raise ValueError('invalid student record parameters')
    kind, page = form.get('kind'), form.get('page', '1')
    target, version = form.get('assignment'), form.get('version')
    if (kind not in ('assignments', 'history') or not re.fullmatch('[1-9][0-9]{0,8}', page)
            or (target is not None and (kind != 'history' or not re.fullmatch('[A-Za-z0-9_-]{1,256}', target)))
            or (version is not None and not re.fullmatch('[a-f0-9]{64}', version))
            or (page != '1' and not version)):
        raise ValueError('invalid student records page')
    return kind, int(page), target, version


def _stamp(digest, row):
    digest.update(json.dumps(tuple(row), separators=(',', ':')).encode('ascii') + b'\n')


def _snapshot(db, credential, now, kind, target, expected, *, offset=None):
    """Fingerprint the public list without ranking or materializing every attempt."""
    base, scope, guard = view._receipt_query(
        db, credential.student_id, credential.course_key, now, target, ranked=False)
    digest = sha256(b'student-records-v3\n')
    _stamp(digest, (credential.course_key, credential.student_id, credential.enrollment_id, kind, target))
    if target is not None:
        visible = db.execute(f"""SELECT a.assignment_id, {due_sql(":student")} AS due_at
            FROM bundle_assignment_releases a
            WHERE a.assignment_id=:target AND {view._VISIBLE} {guard}""",
            {'course': credential.course_key, 'target': target, 'now': now,
             'student': credential.student_id}).fetchone()
        if visible is None:
            raise PlatformNotFound('assignment unavailable')
        _stamp(digest, visible)

    # Stream one unambiguous record per row, in the same tie order as _HISTORY.
    # A score withdrawal must invalidate even a page showing only a previous
    # best. Neither hidden grade changes nor other students affect this digest.
    total = 0
    for total, row in enumerate(db.execute(base + """
        SELECT CAST(json_array(assignment_id, submission_id, received_at, state, interrupted,
            score, max_score, published_at, publication_wait, feedback_policy, effective_due_at) AS BLOB)
        FROM owned ORDER BY received_at DESC, receipt_order DESC""", scope), 1):
        digest.update(row[0])
    assignments = []
    if kind == 'assignments':
        query, bindings = view._assignment_query(credential, now, guard)
        total = 0
        for total, row in enumerate(db.execute(query, bindings), 1):
            _stamp(digest, row)
            if offset is not None and offset < total <= offset + PAGE_SIZE:
                assignments.append(row)
    version = digest.hexdigest()
    if expected is not None and expected != version:
        raise PlatformConflict('student records changed')
    return total, version, assignments


def confirm_records(state, credential, page):
    """Recheck a rendered page against a fresh snapshot before serving it.

    The caller must also revalidate the browser session and course grant.
    """
    with state._connection() as db:
        db.execute('BEGIN')
        view.validate_credential(db, credential)
        _snapshot(db, credential, view.utc_iso(), page['kind'], page['assignment_id'], page['version'])


def read_records(state, credential, form):
    """Return one snapshot. The version detects list changes, never grants access."""
    kind, page, target, expected = _options(form)
    offset = (page - 1) * PAGE_SIZE
    latest, history = [], []
    with state._connection() as db:
        db.execute('BEGIN')
        view.validate_credential(db, credential)
        now = view.utc_iso()
        total, version, assignments = _snapshot(db, credential, now, kind, target, expected, offset=offset)
        if page > 1 and offset >= total:
            raise ValueError('student records page out of range')

        base, scope, guard = view._owned_query(db, credential, now, target)
        if kind == 'history':
            history = db.execute(base + view._HISTORY + ' LIMIT ? OFFSET ?',
                                 (*scope, PAGE_SIZE, offset)).fetchall()
        elif assignments:
            # Restrict by the displayed IDs, not by the most recent 20 receipts.
            ids = [row['assignment_id'] for row in assignments]
            latest = db.execute(base + view._LATEST + '''
                AND o.assignment_id IN (SELECT value FROM json_each(?))''' + view._LATEST_ORDER,
                (*scope, json.dumps(ids))).fetchall()
        contexts = view._receipt_contexts(db, credential, now, guard,
                                         {row['assignment_id'] for row in history}, assignments)
        latest = [view._receipt(row, contexts) for row in latest]
        history = [view._receipt(row, contexts) for row in history]
        view._guidance_flags(db, credential, base, scope, latest, history)
    return dict(kind=kind, assignment_id=target, page=page, page_size=PAGE_SIZE,
                total=total, version=version, assignments=view._public_assignments(assignments, contexts),
                latest=latest, history=history)
