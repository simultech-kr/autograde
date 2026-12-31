"""Student-owned main.py snapshots. No receipt, IDE session, grading or public result."""
import base64
import re
import sqlite3

from . import python_lab_browser, python_lab_sharing, python_practice_store as store
from . import python_web_policy as policy, python_web_submission as uploads
from .platform_service import PlatformAPIError
from .platform_state import PlatformConflict, utc_iso
from .student_portal_data import validate_credential

API = re.compile(r'/student/api/course/([a-z0-9_-]{1,96})/assignments/([A-Za-z0-9_-]{1,256})/practice-draft')


def summaries(state, credential, scopes):
    """Only return timestamps and versions for this student's eligible assignments."""
    if not scopes:
        return {}
    with state._connection() as db:
        db.execute('BEGIN')
        validate_credential(db, credential)
        return store.metadata(db, credential.course_key, credential.student_id, scopes)


def _fields(form):
    action = form.get('action')
    required = {'action', 'csrf', 'revision'}
    if action != 'status' or 'version' in form:
        required.add('version')
    if action == 'save':
        required.add('source')
    if (action not in ('status', 'save', 'restore', 'delete')
            or set(form) != required or not all(isinstance(value, str) for value in form.values())
            or not re.fullmatch(r'[0-9a-f]{64}', form['revision'])
            or ('version' in form and not re.fullmatch(r'[0-9a-f]{32}', form['version'])
                and not (action in ('save', 'status') and form['version'] == 'none'))):
        raise PlatformAPIError(400, 'invalid_request', '실습 편집기에서 임시본을 다시 확인하세요.')
    return action, form['revision'], form.get('version')


def _unavailable():
    return PlatformAPIError(409, 'practice_changed',
                            '실습 설정 또는 제출 기간이 바뀌었습니다. 작성한 코드는 파일로 보관하고 과제를 다시 확인하세요.')


def _scope(db, admin, service, course, assignment, revision, student_id):
    now = utc_iso(service._aware_now())
    row = policy._eligible(db, course, now, assignment=assignment, student_id=student_id).fetchone()
    if (not policy._configured(admin, row) or row['result_policy'] != 'immediate'
            or policy._revision(row) != revision or not python_lab_sharing._status(db, course, assignment)[1]):
        raise _unavailable()
    return policy.draft_scope(row)


def request(portal, course, assignment, cookies, form):
    action, revision, version = _fields(form)
    service, credential, recheck = uploads._authorize(portal, course, cookies, form)
    admin = getattr(getattr(portal, 'instructor', None), 'assignments', None)
    if admin is None or not admin.python_enabled:
        raise _unavailable()
    payload = uploads.decode_source(form['source']) if action == 'save' else None
    result = dict(schema_version=1, student_key=credential.student_key, course_key=course,
                  assignment_id=assignment, revision=revision)
    write = action in ('save', 'delete')
    try:
        # Never hold SQLite's writer while checking the browser runtime on disk.
        python_lab_browser._template(admin)
        with (service.state._write() if write else service.state._connection()) as db:
            if not write:
                db.execute('BEGIN')
            recheck(db)
            scope = _scope(db, admin, service, course, assignment, revision, credential.student_id)
            owner = (db, course, credential.student_id)
            if action == 'status':
                metadata = store.metadata(*owner, {assignment: scope}).get(assignment)
            elif action == 'save':
                metadata = store.save(*owner, assignment, scope, version, payload)
            elif action == 'delete':
                store.delete(*owner, assignment, scope, version)
                metadata = None
            else:
                metadata, raw = store.restore(*owner, assignment, scope, version)
                result['source'] = base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')
            # A login replacement or timeout may also occur while reading the draft.
            recheck(db)
            result['practice_draft'] = metadata
    except PlatformConflict as exc:
        raise PlatformAPIError(409, 'draft_changed',
                               '임시본이 변경되었거나 삭제되었습니다. 지금 작성한 코드는 그대로 두고 저장 상태를 다시 확인하세요.') from exc
    except (sqlite3.OperationalError, python_lab_browser.LabUnavailable) as exc:
        raise PlatformAPIError(503, 'draft_unavailable',
                               '임시본 상태를 확인할 수 없습니다. 작성한 코드를 보관하고 잠시 후 다시 확인하세요.') from exc
    return result
