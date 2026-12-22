"""Teacher authorization for a graded main.py upload, independent of practice.

Only a published Python release backed by the configured isolated grader can
receive a grant. The student revision is a freshness check, not a credential.
Callers still authenticate the student and check enrollment and CSRF.
"""
from __future__ import annotations

import hashlib
import json
import re

from .assignment_documents import unique_document_fields
from .platform_bundle import BundleError, BundleStore
from .platform_runner_image import RunnerImageAvailabilityError, normalize_runner_image
from .platform_state import PlatformAccessDenied, PlatformConflict, utc_iso


_ALLOW = 'student_python_submit_on'
_DENY = 'student_python_submit_off'
_EVENTS = f"action IN ('{_ALLOW}','{_DENY}','hidden','archived','release_deleted','release_restored')"
_INELIGIBLE = '공개 기간과 Python 3.12 격리 채점 설정, 학생용 main.py를 확인하세요.'


def _status(db, course, assignment):
    event = db.execute(f"""SELECT id, action FROM instructor_assignment_events
        WHERE course_key=? AND assignment_id=? AND {_EVENTS} ORDER BY id DESC LIMIT 1""",
        (course, assignment)).fetchone()
    return (str(event[0]), event[1] == _ALLOW) if event else ('0', False)


def _source(row):
    """Check published metadata, never instructions, practice examples or a client language label."""
    try:
        document = json.loads(row['document_json'], object_pairs_hook=unique_document_fields)
        if (document['language'] != 'python' or document['platform'] != 'linux'
                or document['title'].strip() != row['title']
                or normalize_runner_image(row['runner_image']) != row['runner_image']):
            return None
        if document['mode'] == 'template':
            # Template validation generates starter files without storing any uploaded ZIP.
            from .assignment_admin import _template_materials
            return hashlib.sha256(_template_materials(document)['starter']['main.py']).hexdigest()
        metadata = json.loads(row['metadata_json'], object_pairs_hook=unique_document_fields)
        files = metadata['files']
        if (document['mode'] == 'direct' and metadata['role'] == 'starter'
                and isinstance(files, list) and files.count('main.py') == 1
                and all(f == 'main.py' or f.lower().endswith(('.md', '.txt')) for f in files)
                and re.fullmatch('[0-9a-f]{64}', metadata['source_sha256'])):
            return metadata['source_sha256']
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError, RunnerImageAvailabilityError):
        pass
    return None


def _eligible(db, course, now, *, assignment=None, granted=True):
    """One snapshot for a visible list or one submission. Never read ZIPs on dashboard requests."""
    return db.execute(f"""
        WITH latest AS (
            SELECT assignment_id, MAX(id) AS event_id FROM instructor_assignment_events
            WHERE course_key=:course AND {_EVENTS} GROUP BY assignment_id
        ), published AS (
            SELECT published_assignment_id, MIN(draft_id) AS draft_id FROM instructor_assignment_drafts
            WHERE course_key=:course AND published_assignment_id IS NOT NULL AND deleted_at IS NULL
            GROUP BY published_assignment_id HAVING COUNT(*)=1
        )
        SELECT a.assignment_id, a.course_key, a.release_id, a.title, a.starter_digest, a.starter_path,
               a.starter_size_bytes, a.assessment_digest, a.dataset_digest, a.runner_image,
               a.opens_at, a.due_at, l.event_id,
               CASE WHEN length(d.document_json)<=2097152 THEN d.document_json END AS document_json,
               CASE WHEN length(u.metadata_json)<=2097152 THEN u.metadata_json END AS metadata_json
        FROM bundle_assignment_releases a
        JOIN admin_courses c ON c.course_key=a.course_key AND c.status='active'
        JOIN published p ON p.published_assignment_id=a.assignment_id
        JOIN instructor_assignment_drafts d ON d.draft_id=p.draft_id
        LEFT JOIN instructor_assignment_uploads u ON u.draft_id=d.draft_id AND u.role='starter'
        LEFT JOIN latest l ON l.assignment_id=a.assignment_id
        LEFT JOIN instructor_assignment_events e ON e.id=l.event_id
        WHERE a.course_key=:course AND (:assignment IS NULL OR a.assignment_id=:assignment)
          AND (:granted=0 OR e.action=:allow)
          AND a.active=1 AND a.ready=1 AND a.environment_package='python-3.12'
          AND a.rubric_version='fixed-stdio-oci-v1'
          AND (a.opens_at IS NULL OR a.opens_at<=:now) AND (a.due_at IS NULL OR a.due_at>:now)
          AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x WHERE x.assignment_id=a.assignment_id)
    """, dict(course=course, now=now, assignment=assignment, granted=granted, allow=_ALLOW))


def _configured(admin, row):
    return (admin.python_enabled and row is not None and row['runner_image'] == admin.runner_image
            and _source(row) is not None)


def status(admin, course, assignment):
    """Return the instructor form revision, stored grant and current eligibility."""
    with admin.state._connection() as db:
        db.execute('BEGIN')
        revision, granted = _status(db, course, assignment)
        row = _eligible(db, course, utc_iso(), assignment=assignment, granted=False).fetchone()
        return revision, granted, _configured(admin, row)


def _revision(row):
    values = [row[key] for key in ('course_key', 'assignment_id', 'release_id', 'event_id', 'opens_at',
                                    'due_at', 'runner_image', 'starter_digest', 'assessment_digest', 'dataset_digest')]
    return hashlib.sha256(json.dumps(values, separators=(',', ':')).encode()).hexdigest()


def available_revisions(portal, course, items):
    """Project only requested releases, using the current server configuration."""
    admin = getattr(getattr(portal, 'instructor', None), 'assignments', None)
    ids = {item['assignment_id'] for item in items}
    if not ids or admin is None or not admin.python_enabled:
        return {}
    with admin.state._connection() as db:
        rows = _eligible(db, course, utc_iso(), assignment=next(iter(ids)) if len(ids) == 1 else None)
        return {row['assignment_id']: _revision(row) for row in rows
                if row['assignment_id'] in ids and _configured(admin, row)}


def require_revision(db, course, assignment_id, revision, now):
    """Repeat the release and grant checks inside the transaction that issues the receipt."""
    row = _eligible(db, course, utc_iso(now), assignment=assignment_id).fetchone()
    if row is None or _source(row) is None:
        raise PlatformAccessDenied('이 과제는 현재 웹에서 제출할 수 없습니다.')
    if _revision(row) != revision:
        raise PlatformConflict('제출 설정이 변경되었습니다. 과제를 다시 열어 확인하세요.')


def _verify_starter(admin, row):
    try:
        starter = BundleStore(admin.paths.bundles).get(row['starter_digest'])
        if (starter.metadata.kind == 'starter' and str(starter.path) == row['starter_path']
                and starter.compressed_bytes == row['starter_size_bytes']
                and [f.sha256 for f in starter.metadata.files if f.path == 'main.py'] == ['sha256:' + _source(row)]
                and all(f.path == 'main.py' or f.path.lower().endswith(('.md', '.txt'))
                        for f in starter.metadata.files)):
            return
    except (BundleError, OSError, ValueError):
        pass
    raise PlatformConflict('학생 배포본의 main.py를 확인할 수 없습니다. 등록 파일을 확인하세요.')


def change(admin, course, assignment, form):
    enable = form.get('state') == 'on'
    if (set(form) - {'csrf', 'state', 'revision', 'confirm', 'q', 'visibility', 'page'}
            or form.get('state') not in ('on', 'off') or enable and form.get('confirm') != 'yes'):
        raise ValueError('웹에서 제출한 main.py가 공식 채점에 반영되는 것을 확인해 주세요.')
    if enable:
        # Validate the immutable starter before taking SQLite's writer lock.
        with admin.state._connection() as db:
            checked = _eligible(db, course, utc_iso(), assignment=assignment, granted=False).fetchone()
        if not _configured(admin, checked):
            raise PlatformConflict(_INELIGIBLE)
        _verify_starter(admin, checked)
    with admin.state._write() as db:
        admin._course_transaction(db, course, publishing=enable)
        admin._release(db, course, assignment)
        revision, granted = _status(db, course, assignment)
        if revision != form.get('revision') or granted == enable:
            raise PlatformConflict('제출 설정이 변경되었습니다. 과제를 새로 열어 현재 상태를 확인하세요.')
        if enable:
            row = _eligible(db, course, utc_iso(), assignment=assignment, granted=False).fetchone()
            if not _configured(admin, row) or row != checked:
                raise PlatformConflict(_INELIGIBLE)
        admin._event(db, course, None, _ALLOW if enable else _DENY, assignment)


def enable_browser(admin, store, course, assignment, form):
    """Enable only missing grants, committing both decisions in one write."""
    from . import python_lab_browser, python_lab_sharing
    from .instructor_assignment_handoff import _practice_snapshot

    required = {'practice_revision', 'web_revision', 'confirm_practice', 'confirm_web'}
    if (not required <= form.keys() or set(form) - required - {'csrf', 'q', 'visibility', 'page'}
            or form['confirm_practice'] != 'yes' or form['confirm_web'] != 'yes'
            or not all(isinstance(form[k], str) and re.fullmatch(r'0|[1-9][0-9]{0,18}', form[k])
                       for k in ('practice_revision', 'web_revision'))):
        raise ValueError('연습 자료의 공개 범위와 웹 공식 제출의 성적 반영을 모두 확인해 주세요.')

    def snapshot(db):
        practice_id, practice_on = python_lab_sharing._status(db, course, assignment)
        web_id, web_on = _status(db, course, assignment)
        if (practice_on and web_on or practice_id != form['practice_revision'] or web_id != form['web_revision']):
            raise PlatformConflict('실습 설정이 변경되었습니다. 새로고침 후 두 권한을 다시 확인하세요.')
        web = _eligible(db, course, utc_iso(), assignment=assignment, granted=False).fetchone()
        if not _configured(admin, web):
            raise PlatformConflict(_INELIGIBLE)
        practice = _practice_snapshot(db, course, assignment)
        if not practice:
            raise PlatformConflict('공개된 연습 예제와 수령 기간을 확인하세요.')
        return practice_on, web_on, web, practice

    # ZIP inspection and template verification can be slow. Keep them outside
    # the write transaction, then compare the release and both policy versions.
    with admin.state._connection() as db:
        db.execute('BEGIN')
        checked = snapshot(db)
    _verify_starter(admin, checked[2])
    if python_lab_browser.availability(admin, store, course, assignment) != 'available':
        raise PlatformConflict('학생용 연습 ZIP과 공개 예제를 확인한 후 다시 시도하세요.')
    with admin.state._write() as db:
        admin._course_transaction(db, course, publishing=True)
        admin._release(db, course, assignment)
        if snapshot(db) != checked:
            raise PlatformConflict('과제 내용이나 기간이 변경되었습니다. 새로고침 후 다시 확인하세요.')
        practice_on, web_on, _, _ = checked
        if not practice_on:
            admin._event(db, course, None, python_lab_sharing._ALLOW, assignment)
        if not web_on:
            admin._event(db, course, None, _ALLOW, assignment)
