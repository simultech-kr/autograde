"""Opt-in Python main.py receipts for signed-in students, without an IDE token."""
import base64
import gzip
import hashlib
import hmac
import io
import os
import re
import sqlite3
import tarfile
import zlib

from . import python_lab_sharing, python_web_policy
from .platform_auth import new_public_id
from .platform_bundle import BUNDLE_MANIFEST_NAME, BUNDLE_SCHEMA, BundleError, BundleFile, BundleMetadata
from .platform_service import PlatformAPIError
from .student_deadlines import due_sql
from .platform_state import (
    BundleSubmissionCreateOutcome, PlatformAccessDenied, PlatformConflict, PlatformIdempotencyConflict,
    PlatformNotFound, PlatformSubmissionLimitExceeded, utc_iso,
)
from .privacy_file_guard import PrivacyFileBusy, privacy_file_guard
from .student_portal_data import _owned_query, validate_credential

API = re.compile(r'/student/api/course/([a-z0-9_-]{1,96})/assignments/([A-Za-z0-9_-]{1,256})/submissions')
MAX_SOURCE = 32 * 1024


def _validate_answer(payload):
    text = payload.decode('utf-8')
    if (len(payload) > MAX_SOURCE or not text.strip() or text.startswith('\ufeff')
            or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', text)):
        raise ValueError()


def _source(form):
    if (set(form) != {'csrf', 'request_id', 'revision', 'source'}
            or not all(isinstance(value, str) for value in form.values())
            or not re.fullmatch('[0-9a-f]{32}', form['request_id'])
            or not re.fullmatch('[0-9a-f]{64}', form['revision'])):
        raise PlatformAPIError(400, 'invalid_request', '과제 화면에서 다시 제출하세요.')
    return decode_source(form['source'])


def decode_source(encoded):
    """Use the same canonical main.py encoding for practice and official uploads."""
    if len(encoded) > (MAX_SOURCE * 4 + 2) // 3:
        raise PlatformAPIError(413, 'payload_too_large', '32 KiB 이하의 .py 파일을 선택하세요.')
    try:
        if not re.fullmatch('[a-zA-Z0-9_-]+', encoded):
            raise ValueError()
        payload = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4))
        _validate_answer(payload)
        if base64.urlsafe_b64encode(payload).rstrip(b'=') != encoded.encode():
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


def _publish(publish):
    artifact = publish()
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
        if (credential.course_key != course
                or credential.student_id != account['student_id'] or not account['verified']):
            raise PlatformAccessDenied()
        if not hmac.compare_digest(session.csrf.encode(), form['csrf'].encode()):
            raise PlatformAPIError(403, 'invalid_csrf', '과제 화면을 새로 열고 다시 시도하세요.')

    def recheck(db):
        with portal.members.lock:
            if portal.members.sessions.get(login) is not member or member.expires <= portal.clock():
                raise PlatformAccessDenied()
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


def _web_receipts(db, credential, ids, *, source=False):
    """Filter already-selected latest public receipts. Never substitute an older attempt."""
    fields = ', t.source_path, t.source_digest, t.source_size_bytes, t.due_at, r.request_hash' if source else ''
    return db.execute(f"""
        WITH grants AS (
            SELECT assignment_id, MAX(id) AS id FROM instructor_assignment_events
            WHERE course_key=? AND {python_web_policy._EVENTS} GROUP BY assignment_id
        )
        SELECT r.assignment_id {fields}
        FROM bundle_submission_requests r
        JOIN bundle_submission_receipts t ON t.submission_id=r.submission_id
          AND t.student_id=r.student_id AND t.assignment_id=r.assignment_id
          AND t.source_digest=r.source_digest AND t.source_size_bytes=r.source_size_bytes
          AND t.received_at=r.received_at
        JOIN bundle_submission_idempotency_keys k ON k.submission_id=r.submission_id
          AND k.student_id=r.student_id AND k.assignment_id=r.assignment_id
          AND k.endpoint=r.endpoint AND k.idempotency_key=r.idempotency_key AND k.request_hash=r.request_hash
        JOIN bundle_assignment_releases a ON a.assignment_id=t.assignment_id AND a.course_key=t.course_key
          AND a.release_id=t.release_id AND a.assignment_key=t.assignment_key
          AND a.starter_digest=t.starter_digest AND a.assessment_digest=t.assessment_digest
          AND a.dataset_digest=t.dataset_digest AND a.runner_image=t.runner_image
          AND a.opens_at IS t.opens_at
          AND ((a.due_at IS NULL AND t.due_at IS NULL) OR {due_sql("t.student_id")} >= t.due_at)
        JOIN grants l ON l.assignment_id=r.assignment_id
        JOIN instructor_assignment_events e ON e.id=l.id AND e.action=? AND e.created_at<=t.accepted_at
        WHERE r.student_id=? AND t.course_key=? AND r.endpoint=?||r.assignment_id||'/submissions'
          AND r.state='published' AND t.result_policy='immediate' AND a.result_policy='immediate'
          AND r.submission_id IN ({','.join('?' for _ in ids)})""",
        (credential.course_key, python_web_policy._ALLOW, credential.student_id, credential.course_key,
         f'/student/api/course/{credential.course_key}/assignments/', *ids))


def restorable_ids(service, credential, latest, enabled):
    """One metadata query for a course. GET never opens student artifacts."""
    ids = [row['submission_id'] for row in latest if row['assignment_id'] in enabled
           and row['published_at'] and row['feedback_policy'] == 'details_allowed']
    if not ids or service.bundle_store is None:
        return set()
    with service.state._connection() as db:
        return {row['assignment_id'] for row in _web_receipts(db, credential, ids)}


def _unavailable():
    return PlatformAPIError(404, 'restore_not_available', '현재 이어서 실습할 수 있는 제출본이 없습니다. 과제를 다시 확인하세요.')


def _read_answer(store, row, revision):
    """Read one bounded, verified main.py in memory, never the receipt's path directly."""
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', row['source_digest']) or not 0 < row['source_size_bytes'] <= 65536:
        raise ValueError()
    artifact = store.get(row['source_digest'])
    meta = artifact.metadata
    if (artifact.digest != row['source_digest'] or str(artifact.path) != row['source_path']
            or artifact.compressed_bytes != row['source_size_bytes'] or meta.kind != 'submission'
            or meta.directories or len(meta.files) != 1):
        raise ValueError()
    entry, = meta.files
    if entry.path != 'main.py' or entry.executable or not 0 < entry.size <= MAX_SOURCE:
        raise ValueError()
    with store._open_input_path(artifact.path) as stream:
        if os.fstat(stream.fileno()).st_nlink != 1:
            raise ValueError()
        data = stream.read(artifact.compressed_bytes + 1)
    if len(data) != artifact.compressed_bytes or 'sha256:' + hashlib.sha256(data).hexdigest() != artifact.digest:
        raise ValueError()
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
        member = archive.getmember('main.py')
        if not member.isfile() or member.size != entry.size:
            raise ValueError()
        with archive.extractfile(member) as answer:
            raw = answer.read(MAX_SOURCE + 1)
    if len(raw) != entry.size or 'sha256:' + hashlib.sha256(raw).hexdigest() != entry.sha256:
        raise ValueError()
    _validate_answer(raw)
    if hashlib.sha256(revision.encode() + raw).hexdigest() != row['request_hash']:
        raise _unavailable()
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def restore(portal, course, assignment, cookies, form):
    """Explicitly reopen the latest published web answer while both grants remain live."""
    if (set(form) != {'action', 'csrf', 'submission_id', 'revision'} or form['action'] != 'restore'
            or not all(isinstance(value, str) for value in form.values())
            or not re.fullmatch(r'bsub_[a-zA-Z0-9_-]{1,251}', form['submission_id'])
            or not re.fullmatch(r'[0-9a-f]{64}', form['revision'])):
        raise PlatformAPIError(400, 'invalid_request', '과제 화면에서 제출본을 다시 선택하세요.')
    service, credential, recheck = _authorize(portal, course, cookies, form)
    revision, sid = form['revision'], form['submission_id']
    admin = getattr(getattr(portal, 'instructor', None), 'assignments', None)
    if admin is None:
        raise _unavailable()

    def snapshot():
        with service.state._connection() as db:
            db.execute('BEGIN')
            recheck(db)
            now = utc_iso(service._aware_now())
            practice, allowed = python_lab_sharing._status(db, course, assignment)
            release = python_web_policy._eligible(
                db, course, now, assignment=assignment, student_id=credential.student_id).fetchone()
            if (not allowed or not python_web_policy._configured(admin, release)
                    or python_web_policy._revision(release) != revision):
                raise _unavailable()
            base, scope, _ = _owned_query(db, credential, now, assignment)
            if not db.execute(base + """SELECT 1 FROM owned WHERE newest_order=1
                    AND submission_id=? AND published_at IS NOT NULL AND feedback_policy='details_allowed'""",
                              (*scope, sid)).fetchone():
                raise _unavailable()
            row = _web_receipts(db, credential, [sid], source=True).fetchone()
            if row is None or row['assignment_id'] != assignment:
                raise _unavailable()
            # The release trigger only permits audited deadline extensions.
            # Authorize the current form above, but verify the immutable request
            # hash with the deadline in effect when this code was submitted.
            submitted_revision = python_web_policy._revision(dict(release, due_at=row['due_at']))
            return row, practice, submitted_revision

    try:
        with privacy_file_guard(service.state.database.parent):
            row, practice, submitted_revision = snapshot()
            source = _read_answer(service.bundle_store, row, submitted_revision)
            # Release the first DB snapshot before storage I/O. A new receipt,
            # grant change, logout or deadline crossing invalidates the read.
            if snapshot() != (row, practice, submitted_revision):
                raise _unavailable()
    except (PrivacyFileBusy, BundleError, OSError, EOFError, KeyError, ValueError, tarfile.TarError,
            zlib.error, sqlite3.OperationalError) as exc:
        raise PlatformAPIError(503, 'restore_unavailable', '제출본을 확인하지 못했습니다. 잠시 후 다시 시도하세요.') from exc
    return dict(schema_version=1, student_key=credential.student_key, course_key=course,
                assignment_id=assignment, submission_id=sid, revision=revision, source=source)


def _receive(portal, course, assignment, cookies, form, payload):
    service, credential, recheck = _authorize(portal, course, cookies, form)
    revision = form['revision']
    available = python_web_policy.available_revisions(
        portal, course, [{'assignment_id': assignment}], student_id=credential.student_id)
    if available.get(assignment) != revision:
        raise PlatformConflict()
    request_hash = hashlib.sha256(revision.encode() + payload).hexdigest()

    def checked_parameters(db):
        # Never carry a session, permissions, time or quota decision across staging.
        now = utc_iso(service._aware_now())
        recheck(db)
        try:
            python_web_policy.require_revision(db, course, assignment, revision, now, student_id=credential.student_id)
        except PlatformAccessDenied as exc:
            raise PlatformConflict() from exc
        return dict(student_id=credential.student_id, course_key=course, assignment_id=assignment,
                    endpoint=_endpoint(course, assignment), idempotency_key=form['request_id'],
                    request_hash=request_hash, max_outstanding_per_student=service.submission_policy.max_outstanding_per_student,
                    max_daily_per_student=service.submission_policy.max_daily_per_student, now=now)

    with privacy_file_guard(service.state.database.parent):
        # Skip disk writes for known retries, invalid requests and exhausted quotas.
        # End this read snapshot before writing the private files or waiting for SQLite.
        with service.state._connection() as db:
            db.execute('BEGIN')
            outcome = service.state._check_bundle_admission(db, **checked_parameters(db))
        if not isinstance(outcome, BundleSubmissionCreateOutcome):
            store = service.bundle_store
            with store.stage_ingest(_archive(store, payload), expected_kind='submission',
                                    wait_for_digest=False) as publish:
                # Only the atomic publication and receipt require the single writer.
                # _admit_bundle_submission repeats admission and detects racing retries.
                with service.state._write() as db:
                    params = checked_parameters(db)
                    outcome = service.state._admit_bundle_submission(
                        db, session_id=_web_actor(db, course, credential.student_id, params['now']),
                        submission_id=new_public_id('bsub'), receipt_id=new_public_id('brcp'),
                        source=lambda: _publish(publish), **params)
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
