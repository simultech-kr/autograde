"""Opt-in Python main.py receipts for signed-in students, without an IDE token."""
import base64
import gzip
import hashlib
import hmac
import io
import re
import sqlite3
import tarfile

from . import python_web_policy, student_course_identity
from .platform_auth import new_public_id
from .platform_bundle import BUNDLE_MANIFEST_NAME, BUNDLE_SCHEMA, BundleError, BundleFile, BundleMetadata
from .platform_service import PlatformAPIError
from .platform_state import (
    PlatformAccessDenied, PlatformConflict, PlatformIdempotencyConflict,
    PlatformNotFound, PlatformSubmissionLimitExceeded, utc_iso,
)
from .privacy_file_guard import PrivacyFileBusy, privacy_file_guard
from .student_portal_data import _owned_query, validate_credential

API = re.compile(r'/student/api/course/([a-z0-9_-]{1,96})/assignments/([A-Za-z0-9_-]{1,256})/submissions')
MAX_SOURCE = 32 * 1024


def _source(form):
    if (set(form) != {'csrf', 'request_id', 'revision', 'source'}
            or not all(isinstance(value, str) for value in form.values())
            or not re.fullmatch('[0-9a-f]{32}', form['request_id'])
            or not re.fullmatch('[0-9a-f]{64}', form['revision'])):
        raise PlatformAPIError(400, 'invalid_request', '과제 화면에서 다시 제출하세요.')
    encoded = form['source']
    if len(encoded) > (MAX_SOURCE * 4 + 2) // 3:
        raise PlatformAPIError(413, 'payload_too_large', '32 KiB 이하의 .py 파일을 선택하세요.')
    try:
        if not re.fullmatch('[a-zA-Z0-9_-]+', encoded):
            raise ValueError()
        payload = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4))
        text = payload.decode('utf-8')
        if (base64.urlsafe_b64encode(payload).rstrip(b'=') != encoded.encode()
                or not text.strip() or text.startswith('\ufeff')
                or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', text)):
            raise ValueError()
        return payload
    except ValueError as exc:
        raise PlatformAPIError(422, 'invalid_source', '내용이 있는 UTF-8 Python 파일을 선택하세요. BOM과 제어 문자는 제외하세요.') from exc


def _archive(store, payload):
    """Use the IDE's bundle format without writing a loose student file on disk."""
    file = BundleFile(path='main.py', size=len(payload), executable=False,
                      sha256='sha256:' + hashlib.sha256(payload).hexdigest())
    meta = BundleMetadata(schema=BUNDLE_SCHEMA, kind='submission', directories=(), files=(file,),
                          file_count=1, member_count=1, expanded_bytes=len(payload), manifest_bytes=0)
    manifest = store._manifest_bytes(meta.manifest_dict())
    stream = io.BytesIO()
    with gzip.GzipFile(filename='', mode='wb', fileobj=stream, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w', format=tarfile.PAX_FORMAT) as archive:
            for name, data in (('main.py', payload), (BUNDLE_MANIFEST_NAME, manifest)):
                archive.addfile(store._tar_info(name, directory=False, size=len(data)), io.BytesIO(data))
    stream.seek(0)
    return stream


def _publish(store, stream):
    # A busy artifact must never block SQLite's sole writer.
    artifact = store.ingest(stream, expected_kind='submission', wait_for_digest=False)
    return str(artifact.path), artifact.archive_sha256, artifact.compressed_bytes


def _web_actor(db, course, student, now):
    """One inert FK anchor per student/course for the existing NOT NULL receipt schema.

    It is never an IDE login. All verifier columns contain a non-verifier namespace,
    the device is already expired, both session and family are born revoked, and
    there is no refresh token, claim, issuance count or download record.
    """
    found = db.execute("""SELECT session_id FROM platform_sessions WHERE course_key=?
        AND student_id=? AND access_token_hash GLOB 'web:*' AND revoked_at IS NOT NULL""",
                       (course, student)).fetchone()
    if found:
        return found['session_id']
    key = new_public_id('web')
    args = dict(key=key, marker='web:' + key, student=student, course=course, now=now)
    db.execute("""INSERT INTO device_authorizations
        (authorization_id,device_code_hash,user_code_hmac,course_key,device_label,state,
         poll_interval_seconds,expires_at,student_id,created_at,updated_at)
        VALUES (:key,:marker,:marker,:course,'학생 포털','expired',1,:now,:student,:now,:now)""", args)
    db.execute("""INSERT INTO platform_token_families
        (token_family_id,student_id,course_key,current_refresh_token_hash,refresh_token_expires_at,
         created_at,updated_at,revoked_at)
        VALUES (:key,:student,:course,:marker,:now,:now,:now,:now)""", args)
    db.execute("""INSERT INTO platform_sessions
        (session_id,student_id,course_key,token_family_id,device_authorization_id,device_label,
         access_token_hash,access_token_expires_at,refresh_token_expires_at,created_at,updated_at,revoked_at)
        VALUES (:key,:student,:course,:key,:key,'학생 포털',:marker,:now,:now,:now,:now,:now)""", args)
    return key


def _endpoint(course, assignment):
    return f'/student/api/course/{course}/assignments/{assignment}/submissions'


def _authorize(portal, course, cookies, form):
    """Authenticate the browser and return a recheck for the receipt's DB snapshot."""
    if portal.members is None or course not in portal.services:
        raise PlatformNotFound()
    service = portal.services[course]
    if service.bundle_store is None or service.course_key != course:
        raise PlatformNotFound()
    with portal.lock:
        try:
            login, member, account = portal.members.session(cookies)
        except PlatformAccessDenied as exc:
            raise PlatformAPIError(401, 'login_required', '로그인이 만료되었습니다. 다시 로그인하세요.') from exc
        _, session = portal._session(course, cookies)
        credential = session.credential
        if (not session.member_session or credential.course_key != course
                or credential.student_id != account['student_id'] or not account['verified']):
            raise PlatformAccessDenied()
        if not hmac.compare_digest(session.csrf.encode(), form['csrf'].encode()):
            raise PlatformAPIError(403, 'invalid_csrf', '과제 화면을 새로 열고 제출하세요.')

    def recheck(db):
        with portal.members.lock:
            if portal.members.sessions.get(login) is not member or member.expires <= portal.clock():
                raise PlatformAccessDenied()
        if '_course_credentials' in account:
            student_course_identity.validate_in_connection(db, account)
        else:
            portal.members.store._current(db, account)
            if not db.execute("SELECT 1 FROM student_accounts WHERE student_id=? AND student_key=? AND verified=1",
                              (credential.student_id, credential.student_key)).fetchone():
                raise PlatformAccessDenied()
        validate_credential(db, credential)
        if not db.execute("""SELECT 1 FROM admin_courses WHERE course_key=?
                AND auth_revision=? AND status='active'""", (course, session.course_revision)).fetchone():
            raise PlatformAccessDenied()

    return service, credential, recheck


def lookup(portal, course, assignment, cookies, form):
    """Recover a lost receipt without resending code, including after the deadline."""
    if (set(form) != {'csrf', 'request_id', 'action'} or form['action'] != 'lookup'
            or not all(isinstance(value, str) for value in form.values())
            or not re.fullmatch('[0-9a-f]{32}', form['request_id'])):
        raise PlatformAPIError(400, 'invalid_request', '과제 화면에서 접수 내역을 다시 확인하세요.')
    service, credential, recheck = _authorize(portal, course, cookies, form)
    with service.state._connection() as db:
        db.execute('BEGIN')
        recheck(db)
        # Apply the student portal's visibility rules, not a new submission's grant or deadline.
        now = utc_iso(service._aware_now())
        _, _, deletion_guard = _owned_query(db, credential, now, assignment)
        if not db.execute(f"""SELECT 1 FROM bundle_assignment_releases a
                WHERE a.course_key=? AND a.assignment_id=? AND a.active=1 AND a.ready=1
                  AND (a.opens_at IS NULL OR a.opens_at<=?) {deletion_guard}""",
                          (course, assignment, now)).fetchone():
            raise PlatformNotFound()
        receipt = db.execute("""SELECT t.submission_id, t.received_at
            FROM bundle_submission_idempotency_keys k
            JOIN bundle_submission_requests r ON r.submission_id=k.submission_id
              AND r.student_id=k.student_id AND r.assignment_id=k.assignment_id
              AND r.endpoint=k.endpoint AND r.idempotency_key=k.idempotency_key AND r.request_hash=k.request_hash
            JOIN bundle_submission_receipts t ON t.submission_id=r.submission_id
              AND t.student_id=r.student_id AND t.assignment_id=r.assignment_id
            WHERE k.student_id=? AND k.endpoint=? AND k.assignment_id=?
              AND k.idempotency_key=? AND t.course_key=?""",
            (credential.student_id, _endpoint(course, assignment), assignment, form['request_id'], course)).fetchone()
    if not receipt:
        raise PlatformAPIError(404, 'receipt_not_found', '일치하는 접수 내역을 찾을 수 없습니다.')
    return dict(schema_version=1, student_key=credential.student_key, course_key=course,
                assignment_id=assignment, submission_id=receipt['submission_id'],
                replayed=True, received_at=receipt['received_at'])


def _receive(portal, course, assignment, cookies, form, payload):
    service, credential, recheck = _authorize(portal, course, cookies, form)
    revision = form['revision']
    if python_web_policy.available_revisions(portal, course, [{'assignment_id': assignment}]).get(assignment) != revision:
        raise PlatformConflict()
    # A concurrent logout, roster change, grant revocation or deadline crossing
    # must take effect before the receipt. Never wait on the portal lock while writing.
    stream = _archive(service.bundle_store, payload)
    with privacy_file_guard(service.state.database.parent):
        with service.state._write() as db:
            now = utc_iso(service._aware_now())
            recheck(db)
            try:
                python_web_policy.require_revision(db, course, assignment, revision, now)
            except PlatformAccessDenied as exc:
                raise PlatformConflict() from exc
            outcome = service.state._admit_bundle_submission(
                db, student_id=credential.student_id, session_id=_web_actor(db, course, credential.student_id, now),
                submission_id=new_public_id('bsub'), receipt_id=new_public_id('brcp'),
                course_key=course, assignment_id=assignment,
                endpoint=_endpoint(course, assignment),
                idempotency_key=form['request_id'], request_hash=hashlib.sha256(revision.encode() + payload).hexdigest(),
                source=lambda: _publish(service.bundle_store, stream),
                max_outstanding_per_student=service.submission_policy.max_outstanding_per_student,
                max_daily_per_student=service.submission_policy.max_daily_per_student, now=now)
    receipt = outcome.request
    if not outcome.replayed:
        service._notify_accepted_bundle(receipt.submission_id)
    return dict(schema_version=1, student_key=credential.student_key, course_key=course,
                assignment_id=assignment, submission_id=receipt.submission_id,
                replayed=outcome.replayed, received_at=receipt.received_at)


def submit(portal, course, assignment, cookies, form):
    payload = _source(form)
    try:
        return _receive(portal, course, assignment, cookies, form, payload)
    except PlatformIdempotencyConflict as exc:
        raise PlatformAPIError(409, 'idempotency_conflict', '이 요청은 이미 다른 코드로 접수됐습니다. 내 점수를 확인하세요.') from exc
    except PlatformSubmissionLimitExceeded as exc:
        raise PlatformAPIError(429, 'submission_limit_exceeded', '채점 대기 또는 하루 제출 한도에 도달했습니다. 내 점수를 확인하세요.') from exc
    except sqlite3.OperationalError as exc:
        if getattr(exc, 'sqlite_errorcode', 0) & 255 not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise
        raise PlatformAPIError(503, 'submission_unavailable', '접수가 지연되고 있습니다. 같은 답안으로 다시 확인하세요.') from exc
    except (PrivacyFileBusy, BundleError, OSError) as exc:
        raise PlatformAPIError(503, 'submission_unavailable', '파일 저장이 지연되고 있습니다. 잠시 후 다시 시도하세요.') from exc
