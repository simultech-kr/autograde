"""SQLite student accounts and course-scoped enrollment roster matching.

Enrollment requires a personal account, an explicit course request, verified
identity and a matching instructor roster. Password changes revoke earlier
web and IDE authentication grants across active enrollments.
"""
from __future__ import annotations

import hmac
import hashlib
import json
import csv
import io
import math
import re
import secrets
import threading
import time

from .institution_plugins import persisted_flags
from .platform_auth import hash_member_password, verify_student_password
from .platform_state import PlatformAccessDenied, PlatformNotFound, _local_identity_columns, utc_iso

SCHEMA = '''
CREATE TABLE IF NOT EXISTS student_accounts (
 student_key TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
 student_id INTEGER UNIQUE REFERENCES platform_students(id) ON DELETE RESTRICT,
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS student_course_registrations (
 request_id TEXT PRIMARY KEY,
 student_key TEXT NOT NULL REFERENCES student_accounts(student_key) ON DELETE RESTRICT,
 course_key TEXT NOT NULL REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 status TEXT NOT NULL CHECK(status IN ('pending','matched')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, reviewed_by TEXT,
 UNIQUE(student_key,course_key)
);
CREATE TABLE IF NOT EXISTS student_course_eligibility (
 course_key TEXT NOT NULL REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 student_key TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(course_key,student_key)
);
CREATE TABLE IF NOT EXISTS student_account_attempts (
 scope TEXT NOT NULL, identity TEXT NOT NULL, count INTEGER NOT NULL,
 expires_at REAL NOT NULL, PRIMARY KEY(scope,identity)
);
CREATE TABLE IF NOT EXISTS student_membership_tokens (
 token_hash TEXT PRIMARY KEY, student_key TEXT NOT NULL,
 course_key TEXT NOT NULL REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 purpose TEXT NOT NULL CHECK(purpose IN ('activate','reset')),
 expires_at REAL NOT NULL, used_at TEXT, issued_by TEXT NOT NULL,
 reason TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS student_membership_events (
 id INTEGER PRIMARY KEY, course_key TEXT REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 student_key TEXT, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS student_roster_changes (
 change_id TEXT PRIMARY KEY, course_key TEXT NOT NULL REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 actor TEXT NOT NULL, mode TEXT NOT NULL, keys_json TEXT NOT NULL, before_digest TEXT NOT NULL,
 expires_at REAL NOT NULL, applied_at TEXT
);
'''
_SLOTS = threading.BoundedSemaphore(4)
# A full classroom can enter together. Keep the memory bound on password
# hashing and allow one short queue; no write transaction spans this wait.
_LOGIN_WAIT_SECONDS = 5
_DUMMY = hash_member_password('dummy-member-password', salt=b'\0' * 16)


class RegistrationError(ValueError):
    def __init__(self, message, status=400, *, retry_after=None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class StudentAuthBusy(RegistrationError):
    def __init__(self):
        super().__init__('인증 요청이 많아 비밀번호 확인을 시작하지 못했습니다. 2초 후 다시 시도하세요.',
                         503, retry_after=2)


class InvalidMembershipCode(RegistrationError):
    def __init__(self):
        super().__init__('코드와 학번을 확인하거나 새 코드를 요청하세요.', 403)


class MembershipEligibilityChanged(RegistrationError):
    def __init__(self):
        super().__init__('코드와 학번을 확인하거나 새 코드를 요청하세요.', 403)


class InvalidStudentCredentials(RegistrationError):
    def __init__(self):
        super().__init__('학번과 비밀번호를 확인하세요.', 403)


def initialize(state):
    from .google_membership import SCHEMA as GOOGLE_SCHEMA
    with state._write() as db:
        for statement in (SCHEMA + GOOGLE_SCHEMA).split(';'):
            if statement.strip():
                db.execute(statement)
        columns = {row['name'] for row in db.execute('PRAGMA table_info(student_accounts)')}
        if 'verified' not in columns:
            # Existing pilot accounts remain usable. Newly created accounts
            # explicitly insert 0 until a teacher-issued code is redeemed.
            db.execute('ALTER TABLE student_accounts ADD COLUMN verified INTEGER NOT NULL DEFAULT 1 CHECK(verified IN (0,1))')


def student_key(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4,20}', value.strip()):
        raise RegistrationError('학번은 숫자 4~20자리로 입력하세요.')
    return value.strip()


def confirm_password(password, confirmation):
    """Check the second entry without putting either secret into an error."""
    if (not isinstance(password, str) or not isinstance(confirmation, str)
            or len(password) > 128 or len(confirmation) > 128
            or not hmac.compare_digest(password.encode('utf-8'), confirmation.encode('utf-8'))):
        raise RegistrationError('새 비밀번호와 확인 입력이 일치하지 않습니다.')


def _classroom_only(db):
    flags = persisted_flags(db)
    return bool(flags and flags.classroom and not flags.google_login)


def _classroom_allows(db, course, key):
    return _classroom_only(db) and bool(db.execute(
        'SELECT 1 FROM student_classroom_eligibility WHERE course_key=? AND student_key=?',
        (course, key)).fetchone())


def _token_eligible(db, course, key):
    # A teacher's old ID-only CSV must not activate a student when the
    # section is now governed by a Classroom intersection.
    if persisted_flags(db) and StudentRegistration._google_section(db, course):
        return _classroom_allows(db, course, key)
    return db.execute('SELECT 1 FROM student_course_eligibility WHERE course_key=? AND student_key=?',
                      (course, key)).fetchone()


# A local instructor needs to know whether the ID-only invitation can work,
# never which other course, email or account caused the conflict. Use the
# same rule for signup, preview and live roster reads (r = candidate IDs).
_RESERVED_SIGNUP = """
    EXISTS (SELECT 1 FROM google_roster_students g WHERE g.student_key=r.student_key)
    AND NOT (:classroom_only AND EXISTS (
        SELECT 1 FROM student_classroom_eligibility x WHERE x.student_key=r.student_key))
"""
_LOCAL_METHOD_UNAVAILABLE = """
    (EXISTS (SELECT 1 FROM google_student_links l WHERE l.student_key=r.student_key)
     OR (NOT EXISTS (SELECT 1 FROM student_accounts a WHERE a.student_key=r.student_key)
         AND """ + _RESERVED_SIGNUP + """))
"""
# Existing grants have their own readiness, lock and suspension diagnostics.
_LOCAL_METHOD_CONFLICT = _LOCAL_METHOD_UNAVAILABLE + """
    AND NOT EXISTS (
        SELECT 1 FROM platform_students s JOIN platform_enrollments e ON e.student_id=s.id
        WHERE e.course_key=:course AND s.student_key=r.student_key)
"""


def course_roster_query(*, managed, classroom_only, include_external):
    """Return only roster keys and admission state, scoped by the caller's :course.

    The external list is an instructor-only surface. Never fall back to a
    superseded local CSV when its replacement is unavailable or restricted.
    """
    if not managed:
        return ("SELECT r.student_key, CASE WHEN " + _LOCAL_METHOD_CONFLICT +
                " THEN 'account_method' END AS admission FROM student_course_eligibility r "
                "WHERE r.course_key=:course")
    if not include_external:
        return 'SELECT NULL AS student_key, NULL AS admission WHERE 0'
    from .google_membership import _LOCAL_STATUS, _STATUS
    query = _LOCAL_STATUS if classroom_only else _STATUS
    return 'SELECT student_key, status AS admission FROM (' + query + ' WHERE r.course_key=:course)'


class StudentRegistration:
    def __init__(self, state):
        self.state = state
        initialize(state)

    def _attempt(self, scope, identity, *, limit=5, seconds=900):
        now = time.time()
        with self.state._write() as db:
            db.execute('DELETE FROM student_account_attempts WHERE expires_at<=?', (now,))
            row = db.execute('SELECT count, expires_at FROM student_account_attempts WHERE scope=? AND identity=?',
                             (scope, identity)).fetchone()
            if row and row['count'] >= limit:
                retry = max(1, min(seconds, math.ceil(row['expires_at'] - now)))
                raise RegistrationError(f'요청이 반복되었습니다. {retry}초 후 다시 시도하세요.',
                                        429, retry_after=retry)
            db.execute('INSERT INTO student_account_attempts VALUES(?,?,1,?) '
                       'ON CONFLICT(scope,identity) DO UPDATE SET count=count+1', (scope, identity, now + seconds))

    def _new_verifier(self, password, *, attempt=None):
        if not _SLOTS.acquire(timeout=2):
            raise StudentAuthBusy()
        try:
            if attempt:
                self._attempt(*attempt)
            try:
                return hash_member_password(password)
            except (ValueError, TypeError) as exc:
                raise RegistrationError(str(exc)) from exc
        finally:
            _SLOTS.release()

    def register(self, key, password, *, course=None):
        key = student_key(key)
        self._attempt('signup-global', '*', limit=60, seconds=60)
        verifier = self._new_verifier(password, attempt=('signup', key))
        with self.state._write() as db:
            reserved = db.execute('SELECT 1 FROM (SELECT :key AS student_key) r WHERE ' + _RESERVED_SIGNUP,
                                  dict(key=key, classroom_only=_classroom_only(db))).fetchone()
            if (reserved or db.execute('SELECT 1 FROM student_accounts WHERE student_key=?', (key,)).fetchone()
                    or db.execute('SELECT 1 FROM platform_students WHERE student_key=?', (key,)).fetchone()):
                raise RegistrationError('이미 등록되었거나 등록을 진행할 수 없는 학번입니다. 로그인하거나 담당 교수자에게 문의하세요.', 409)
            if course is not None:
                self._check_manual_request(db, key, course)
                if not db.execute("SELECT 1 FROM admin_courses WHERE course_key=? AND status='active'", (course,)).fetchone():
                    raise PlatformNotFound('신청할 수 있는 수업이 아닙니다.')
            now = utc_iso()
            db.execute('INSERT INTO student_accounts(student_key,password_hash,student_id,active,created_at,updated_at,verified) VALUES(?,?,NULL,1,?,?,0)',
                       (key, verifier, now, now))
            if course:
                db.execute("INSERT INTO student_course_registrations VALUES(?,?,?,'pending',?,?,NULL)", ('sr_' + secrets.token_hex(16), key, course, now, now))
                self._match_course(db, course)
        return self.account(key)

    def _sync_course_passwords(self, db, student_id, verifier, now):
        if student_id is None:
            return
        courses = db.execute('SELECT e.course_key FROM platform_enrollments e JOIN admin_courses c ON c.course_key=e.course_key '
                             "WHERE e.student_id=? AND e.active=1 AND c.status='active'",
                             (student_id,)).fetchall()
        for row in courses:
            self.state._set_student_password_hash_in_connection(db, student_id=student_id,
                course_key=row['course_key'], password_hash=verifier, now=now)
            # Also invalidate outstanding claims if an imported credential was
            # missing or happened to equal this verifier.
            self.state._revoke_course_credentials(db, student_id=student_id,
                course_key=row['course_key'], now=now, delete_password=False)

    def account(self, key):
        with self.state._connection() as db:
            row = db.execute('SELECT a.*,g.student_key IS NOT NULL AS google_linked FROM student_accounts a '
                'LEFT JOIN google_student_links g ON g.student_key=a.student_key '
                'LEFT JOIN platform_students s ON s.id=a.student_id '
                'WHERE a.student_key=? AND a.active=1 AND (a.student_id IS NULL OR s.active=1)', (key,)).fetchone()
        if not row:
            raise PlatformAccessDenied('회원 인증이 만료되었습니다. 다시 로그인하세요.')
        account = dict(row)
        if account.pop('google_linked'):
            account['login_provider'] = 'google'
        return account

    def authenticate(self, key, password):
        key = student_key(key)
        self._attempt('login-global', '*', limit=180, seconds=60)
        if not _SLOTS.acquire(timeout=_LOGIN_WAIT_SECONDS):
            raise StudentAuthBusy()
        try:
            # Only charge the student when the server has capacity to verify.
            # Reserve atomically before doing any password work, even if the
            # account does not exist. Keep the global admission limit above.
            self._attempt('login', key)
            try:
                account = self.account(key)
            except PlatformAccessDenied:
                account = None
            matched = verify_student_password(password, account['password_hash'] if account else _DUMMY)
        finally:
            _SLOTS.release()
        if (not account or not matched or account.get('login_provider') == 'google'
                or not isinstance(password, str) or not 8 <= len(password) <= 128):
            raise InvalidStudentCredentials()
        with self.state._write() as db:
            current = db.execute('SELECT active,password_hash FROM student_accounts WHERE student_key=?', (key,)).fetchone()
            if not current or not current['active'] or current['password_hash'] != account['password_hash']:
                raise RegistrationError('학번과 비밀번호를 확인하세요.', 403)
            db.execute("DELETE FROM student_account_attempts WHERE scope='login' AND identity=?", (key,))
        return account

    @staticmethod
    def _check_manual_request(db, key, course):
        # A Google identity proved against one instructor's CSV must not grant
        # access to another section via its local ID-only roster.
        if db.execute("SELECT 1 FROM student_course_registrations "
                      "WHERE student_key=? AND course_key=? AND status='matched'", (key, course)).fetchone():
            return
        if db.execute('SELECT 1 FROM google_student_links WHERE student_key=?', (key,)).fetchone():
            raise RegistrationError('Google 계정은 교수자의 이메일 명단과 일치할 때 자동으로 수강 연결됩니다.', 403)
        if StudentRegistration._google_section(db, course) and not _classroom_allows(db, course, key):
            raise RegistrationError('교수자에게 학번과 Google 명단의 이메일을 확인하세요. 현재 이 분반에 수강 신청할 수 없습니다.', 403)

    def request_course(self, account, course):
        with self.state._write() as db:
            self._current(db, account)
            row = db.execute('SELECT status FROM admin_courses WHERE course_key=?', (course,)).fetchone()
            if not row or row['status'] != 'active':
                raise PlatformNotFound('신청할 수 있는 수업이 아닙니다.')
            self._check_manual_request(db, account['student_key'], course)
            old = db.execute('SELECT * FROM student_course_registrations WHERE student_key=? AND course_key=?',
                (account['student_key'], course)).fetchone()
            if old:
                self._match_course(db, course)
                return dict(db.execute('SELECT * FROM student_course_registrations WHERE request_id=?', (old['request_id'],)).fetchone())
            now = utc_iso()
            request_id = 'sr_' + secrets.token_hex(16)
            db.execute('INSERT INTO student_course_registrations VALUES(?,?,?,\'pending\',?,?,NULL)',
                (request_id, account['student_key'], course, now, now))
            self._match_course(db, course)
            return dict(db.execute('SELECT * FROM student_course_registrations WHERE request_id=?', (request_id,)).fetchone())

    def request_courses(self, account, courses):
        if not isinstance(courses, list) or not 1 <= len(courses) <= 20 or any(not isinstance(k, str) for k in courses) or len(set(courses)) != len(courses):
            raise RegistrationError('수강할 수업을 1~20개 선택하세요.')
        with self.state._write() as db:
            self._current(db, account)
            for course in courses:
                self._check_manual_request(db, account['student_key'], course)
                if not db.execute("SELECT 1 FROM admin_courses WHERE course_key=? AND status='active'", (course,)).fetchone():
                    raise PlatformNotFound('신청할 수 있는 수업이 아닙니다.')
            now = utc_iso()
            for course in courses:
                db.execute("INSERT OR IGNORE INTO student_course_registrations VALUES(?,?,?,'pending',?,?,NULL)",
                           ('sr_' + secrets.token_hex(16), account['student_key'], course, now, now))
                self._match_course(db, course)
                self._event(db, course, account['student_key'], 'student', 'enroll', '수강 선택')

    def withdraw_course(self, account, course):
        with self.state._write() as db:
            self._current(db, account)
            row = db.execute('SELECT status FROM student_course_registrations WHERE student_key=? AND course_key=?', (account['student_key'], course)).fetchone()
            enrolled = db.execute('SELECT 1 FROM platform_enrollments WHERE student_id=? AND course_key=? AND active=1', (account['student_id'], course)).fetchone()
            if not row or row['status'] != 'pending' or enrolled:
                raise RegistrationError('확인 대기 중인 수강 신청만 취소할 수 있습니다. 수강 중지는 교수자에게 문의하세요.', 409)
            db.execute('DELETE FROM student_course_registrations WHERE student_key=? AND course_key=?', (account['student_key'], course))
            self._event(db, course, account['student_key'], 'student', 'withdraw', '확인 대기 신청 취소')

    @staticmethod
    def _event(db, course, key, actor, action, detail):
        db.execute('INSERT INTO student_membership_events(course_key,student_key,actor,action,detail,created_at) VALUES(?,?,?,?,?,?)',
                   (course, key, actor, action, detail, utc_iso()))

    def issue_token(self, course, key, purpose, *, actor, reason, reauthorize=lambda: None):
        key = student_key(key)
        if purpose not in {'activate', 'reset'} or not isinstance(reason, str) or not 3 <= len(reason.strip()) <= 500:
            raise RegistrationError('발급 목적과 본인 확인 사유(3~500자)를 입력하세요.')
        self._attempt('issue-global', '*', limit=120, seconds=60)
        self._attempt('issue-' + purpose, key, limit=5, seconds=900)
        raw = ('ACT1-' if purpose == 'activate' else 'RST1-') + secrets.token_urlsafe(24)
        expires = time.time() + 900
        with self.state._write() as db:
            reauthorize()
            if not db.execute("SELECT 1 FROM admin_courses WHERE course_key=? AND status='active'", (course,)).fetchone():
                raise PlatformNotFound()
            eligible = _token_eligible(db, course, key)
            enrolled = db.execute('SELECT 1 FROM platform_enrollments e JOIN platform_students s ON s.id=e.student_id WHERE e.course_key=? AND s.student_key=? AND e.active=1 AND s.active=1', (course,key)).fetchone()
            account = db.execute('SELECT * FROM student_accounts WHERE student_key=? AND active=1', (key,)).fetchone()
            # Admin-confirmed recovery also repairs a pre-activation account
            # registered by the wrong person. Recovery never activates it.
            if not (eligible or enrolled) or (purpose == 'reset' and not account):
                raise RegistrationError('수강 명단과 회원 상태를 확인하세요.', 409)
            if not self._google_section(db, course) and db.execute(
                    'SELECT 1 FROM (SELECT :key AS student_key) r WHERE ' + _LOCAL_METHOD_UNAVAILABLE,
                    dict(key=key, classroom_only=_classroom_only(db))).fetchone():
                raise RegistrationError('계정 방식 확인이 필요합니다. 학번과 수업의 로그인 방식을 기관 관리자와 확인하세요.', 409)
            if db.execute('SELECT 1 FROM google_student_links WHERE student_key=?', (key,)).fetchone():
                raise RegistrationError('Google 계정으로 가입한 학생은 Google에서 계정을 복구하세요.', 409)
            db.execute('DELETE FROM student_membership_tokens WHERE expires_at<=? OR (student_key=? AND purpose=? AND used_at IS NULL)', (time.time(), key, purpose))
            db.execute('INSERT INTO student_membership_tokens VALUES(?,?,?,?,?,NULL,?,?,?)',
                       (hashlib.sha256(raw.encode()).hexdigest(), key, course, purpose, expires, str(actor), reason.strip(), utc_iso()))
            self._event(db, course, key, str(actor), 'issue-' + purpose, reason.strip())
        return {'token': raw, 'expires_at': expires, 'purpose': purpose, 'student_key': key}

    def _token(self, db, key, token, purpose):
        if not isinstance(token, str) or not 16 <= len(token) <= 128:
            raise InvalidMembershipCode()
        row = db.execute('SELECT t.* FROM student_membership_tokens t JOIN admin_courses c ON c.course_key=t.course_key WHERE token_hash=? AND student_key=? AND purpose=? AND used_at IS NULL AND expires_at>? AND c.status=\'active\'',
                         (hashlib.sha256(token.encode()).hexdigest(), key, purpose, time.time())).fetchone()
        if not row or db.execute('SELECT 1 FROM google_student_links WHERE student_key=?', (key,)).fetchone():
            raise InvalidMembershipCode()
        eligible = _token_eligible(db, row['course_key'], key)
        enrolled = db.execute('SELECT 1 FROM platform_enrollments e JOIN platform_students s ON s.id=e.student_id WHERE e.course_key=? AND s.student_key=? AND e.active=1 AND s.active=1', (row['course_key'],key)).fetchone()
        if not (eligible or enrolled):
            # The code matched the account but no longer authorizes the action.
            # Another attempt must recheck eligibility before confirming it.
            raise MembershipEligibilityChanged()
        return row

    def activate_token(self, account, token):
        self._attempt('activate', account['student_key'])
        with self.state._write() as db:
            self._current(db, account)
            row = self._token(db, account['student_key'], token, 'activate')
            if account['verified']:
                raise RegistrationError('이미 본인 확인이 완료된 계정입니다.', 409)
            db.execute('UPDATE student_accounts SET verified=1,updated_at=? WHERE student_key=?', (utc_iso(), account['student_key']))
            db.execute('UPDATE student_membership_tokens SET used_at=? WHERE token_hash=?', (utc_iso(), row['token_hash']))
            for course in db.execute('SELECT course_key FROM student_course_registrations WHERE student_key=? AND status=\'pending\'', (account['student_key'],)).fetchall():
                self._match_course(db, course['course_key'])
            self._event(db, row['course_key'], account['student_key'], 'student', 'activate', '일회용 코드 본인 확인')
        return self.account(account['student_key'])

    def change_password(self, account, current_password, new_password):
        authenticated = self.authenticate(account['student_key'], current_password)
        if not hmac.compare_digest(authenticated['password_hash'], account['password_hash']):
            raise PlatformAccessDenied()
        if isinstance(new_password, str) and hmac.compare_digest(current_password.encode('utf-8'), new_password.encode('utf-8')):
            raise RegistrationError('현재 비밀번호와 다른 새 비밀번호를 입력하세요.')
        return self._replace_password(account['student_key'], new_password, account=account)

    def reset_password(self, key, token, new_password):
        key = student_key(key)
        self._attempt('reset-global', '*', limit=60, seconds=60)
        return self._replace_password(key, new_password, token=token)

    def _replace_password(self, key, password, *, account=None, token=None):
        verifier = self._new_verifier(password, attempt=('reset', key) if account is None else None)
        with self.state._write() as db:
            current = db.execute('SELECT * FROM student_accounts WHERE student_key=? AND active=1', (key,)).fetchone()
            if not current:
                raise RegistrationError('코드와 학번을 확인하거나 새 코드를 요청하세요.', 403)
            if account is not None:
                self._current(db, account)
            else:
                row = self._token(db, key, token, 'reset')
                db.execute('UPDATE student_membership_tokens SET used_at=? WHERE token_hash=?', (utc_iso(), row['token_hash']))
            now = utc_iso()
            db.execute('UPDATE student_accounts SET password_hash=?,updated_at=? WHERE student_key=?', (verifier, now, key))
            self._sync_course_passwords(db, current['student_id'], verifier, now)
            db.execute('UPDATE student_membership_tokens SET used_at=? WHERE student_key=? AND used_at IS NULL', (now, key))
            self._event(db, None, key, 'student', 'password-change', '회원 비밀번호 변경 · 기존 웹·IDE 인증 만료')
        return self.account(key)

    def _current(self, db, account):
        current = db.execute('SELECT * FROM student_accounts WHERE student_key=?', (account['student_key'],)).fetchone()
        if (not current or not current['active'] or current['student_id'] != account['student_id']
                or not hmac.compare_digest(current['password_hash'], account['password_hash'])):
            raise PlatformAccessDenied('회원 인증 상태가 변경되었습니다.')
        if current['student_id'] is not None and not db.execute('SELECT 1 FROM platform_students WHERE id=? AND active=1', (current['student_id'],)).fetchone():
            raise PlatformAccessDenied('학생 이용 상태가 변경되었습니다.')

    def requests(self, course):
        with self.state._connection() as db:
            return [dict(row) for row in db.execute('SELECT r.request_id,r.student_key,r.status,r.created_at,r.updated_at,a.verified,a.active AS account_active '
                'FROM student_course_registrations r JOIN student_accounts a ON a.student_key=r.student_key WHERE r.course_key=? ORDER BY CASE r.status WHEN \'pending\' THEN 0 ELSE 1 END,r.created_at DESC LIMIT 1000', (course,))]

    def roster_overview(self, course, *, include_external=False, google_login=True):
        """Read membership and enrollment facts for this course's students only.

        Callers must authorize the course before and after this read. A global
        account alone does not make a student visible to a course instructor.
        Passwords, password hashes and other courses' enrollments are excluded.
        """
        with self.state._connection() as db:
            db.execute('BEGIN')
            if not db.execute('SELECT 1 FROM admin_courses WHERE course_key=?', (course,)).fetchone():
                raise PlatformNotFound()
            policy = persisted_flags(db)
            if policy is not None:
                google_login = policy.google_login
            managed = self._google_section(db, course)
            linked = managed and bool(db.execute(
                'SELECT 1 FROM google_classrooms WHERE course_key=?', (course,)).fetchone())
            classroom_only = bool(policy and policy.classroom and not google_login and (linked or not managed))
            paused = managed and not (policy.classroom if linked and policy else google_login)
            roster = course_roster_query(managed=managed, classroom_only=classroom_only,
                                         include_external=include_external and not paused)
            # An external CSV can introduce keys that have never participated
            # in this course. Show admission state only for those rows.
            return [dict(row) for row in db.execute('''
                WITH roster AS (''' + roster + '''), allowed AS (
                    SELECT student_key FROM student_effective_eligibility WHERE course_key=:course
                    UNION SELECT student_key FROM student_classroom_eligibility
                    WHERE course_key=:course AND :classroom_only
                ), associated(student_key) AS (
                    SELECT student_key FROM allowed
                    UNION SELECT student_key FROM student_course_registrations WHERE course_key=:course
                    UNION SELECT s.student_key FROM platform_enrollments e
                        JOIN platform_students s ON s.id=e.student_id WHERE e.course_key=:course
                ), outstanding(student_key) AS (
                    SELECT DISTINCT student_key FROM student_membership_tokens
                    WHERE course_key=:course AND purpose='activate' AND used_at IS NULL AND expires_at>:now
                ), scoped(student_key) AS (
                    SELECT student_key FROM roster UNION SELECT student_key FROM associated
                )
                SELECT scoped.student_key,COALESCE(p.name,'') AS name,
                    a.active AS account_active,a.verified,a.student_id AS account_student_id,
                    s.id AS student_id,s.active AS student_active,
                    e.id AS enrollment_id,e.active AS enrollment_active,
                    CASE WHEN pw.password_hash=a.password_hash THEN 1 ELSE 0 END AS has_password,
                    pw.locked_until,r.status AS request_status,r.created_at AS requested_at,
                    outstanding.student_key IS NOT NULL AS activation_pending,
                    CASE WHEN allowed.student_key IS NULL OR roster.admission='account_method' THEN 0 ELSE 1 END AS eligible,
                    roster.student_key IS NOT NULL AS roster_listed, roster.admission,
                    NOT :login AND EXISTS (SELECT 1 FROM google_student_links l
                        WHERE l.student_key=a.student_key) AS login_disabled, :paused AS roster_paused
                FROM scoped
                LEFT JOIN associated ON associated.student_key=scoped.student_key
                LEFT JOIN roster ON roster.student_key=scoped.student_key
                LEFT JOIN student_accounts a ON a.student_key=scoped.student_key
                    AND roster.admission IS NOT 'account_method'
                    AND (NOT :managed OR associated.student_key IS NOT NULL)
                LEFT JOIN platform_students s ON s.student_key=scoped.student_key
                    AND roster.admission IS NOT 'account_method'
                    AND (NOT :managed OR associated.student_key IS NOT NULL)
                LEFT JOIN platform_enrollments e ON e.student_id=s.id AND e.course_key=:course
                LEFT JOIN admin_student_profiles p ON p.student_id=s.id AND (NOT :managed OR e.id IS NOT NULL)
                LEFT JOIN platform_student_passwords pw ON pw.enrollment_id=e.id
                LEFT JOIN student_course_registrations r ON r.student_key=scoped.student_key AND r.course_key=:course
                LEFT JOIN outstanding ON outstanding.student_key=a.student_key AND a.active=1 AND a.verified=0
                LEFT JOIN allowed ON allowed.student_key=scoped.student_key
                ORDER BY scoped.student_key
                ''', {'course': course, 'classroom_only': classroom_only, 'login': google_login,
                      'managed': managed, 'paused': paused, 'now': time.time()})]

    @staticmethod
    def parse_roster(content):
        if not isinstance(content, bytes) or len(content) > 1024 * 1024:
            raise ValueError('CSV는 1 MiB 이하로 등록하세요.')
        try:
            rows = csv.reader(io.StringIO(content.decode('utf-8-sig')))
            header = next(rows)
            if header not in [['student_key'], ['학번'], ['student_key', 'name'], ['학번', '이름']]:
                raise ValueError('CSV 첫 행은 student_key 또는 학번이어야 합니다. 이름 열은 선택입니다.')
            keys = set()
            duplicates = 0
            for index, row in enumerate(rows, 2):
                if len(row) != len(header):
                    raise ValueError(f'CSV {index}행의 열 개수를 확인하세요.')
                key = student_key(row[0])
                duplicates += int(key in keys)
                keys.add(key)
                if index > 10001:
                    raise ValueError('CSV는 10,000명 이하로 등록하세요.')
            if not keys:
                raise ValueError('명단에 학번을 한 개 이상 넣으세요.')
        except (UnicodeError, StopIteration, csv.Error) as exc:
            raise ValueError('UTF-8 CSV 형식을 확인하세요.') from exc
        return keys, duplicates

    @staticmethod
    def _roster_course(db, course):
        # A roster can be staged before opening a section. It is not an
        # enrollment and never suffices for identity verification.
        return db.execute("SELECT status,revision FROM admin_courses WHERE course_key=? "
                          "AND status IN ('preparation','active')", (course,)).fetchone()

    def upload_eligibility(self, course, content, *, reauthorize=lambda: None):
        keys, _ = self.parse_roster(content)
        with self.state._write() as db:
            reauthorize()
            if not self._roster_course(db, course):
                raise PlatformNotFound('준비 또는 운영 중인 수업이 아닙니다.')
            now = utc_iso()
            db.executemany('INSERT OR IGNORE INTO student_course_eligibility VALUES(?,?,?)', [(course,key,now) for key in sorted(keys)])
            matched = self._match_course(db, course)
        return {'uploaded': len(keys), 'matched': matched}

    def preview_eligibility(self, course, content, mode, *, actor, reauthorize=lambda: None):
        if mode not in {'add', 'replace'}:
            raise RegistrationError('명단 추가 또는 교체를 선택하세요.')
        keys, duplicates = self.parse_roster(content)
        with self.state._write() as db:
            reauthorize()
            offering = self._roster_course(db, course)
            if not offering:
                raise PlatformNotFound('준비 또는 운영 중인 수업이 아닙니다.')
            if self._google_section(db, course):
                raise RegistrationError('Google 수강 명단에서 학번과 이메일을 등록하세요.', 409)
            old = {r['student_key'] for r in db.execute('SELECT student_key FROM student_course_eligibility WHERE course_key=?', (course,))}
            encoded_keys = json.dumps(sorted(keys))
            account_checks = db.execute(
                'SELECT COUNT(*) FROM (SELECT value AS student_key FROM json_each(:keys)) r WHERE ' +
                _LOCAL_METHOD_CONFLICT, dict(keys=encoded_keys, course=course, classroom_only=_classroom_only(db))
            ).fetchone()[0]
            pending = {r['student_key'] for r in db.execute("SELECT r.student_key FROM student_course_registrations r JOIN student_accounts a ON a.student_key=r.student_key WHERE r.course_key=? AND r.status='pending' AND a.verified=1 AND a.active=1", (course,))}
            change_id = 'rc_' + secrets.token_hex(16)
            db.execute('DELETE FROM student_roster_changes WHERE expires_at<=?', (time.time(),))
            db.execute('INSERT INTO student_roster_changes VALUES(?,?,?,?,?,?,?,NULL)',
                       (change_id, course, str(actor), mode, encoded_keys, self._roster_digest(old, offering), time.time()+900))
        return {'change_id': change_id, 'mode': mode, 'total': len(keys), 'added': len(keys-old),
                'existing': len(keys&old), 'removed': len(old-keys) if mode == 'replace' else 0,
                'duplicates': duplicates, 'pending_verified': len(keys&pending), 'sample': sorted(keys)[:20],
                'account_checks': account_checks}

    @staticmethod
    def _roster_digest(keys, offering):
        # A preparation preview must never acquire the power to enroll
        # students if another instructor opens the course before confirmation.
        snapshot = (offering['status'], offering['revision'], sorted(keys))
        return hashlib.sha256(json.dumps(snapshot).encode()).hexdigest()

    def apply_eligibility(self, course, change_id, *, actor, reauthorize=lambda: None):
        with self.state._write() as db:
            reauthorize()
            row = db.execute('SELECT * FROM student_roster_changes WHERE change_id=? AND course_key=? AND actor=? AND expires_at>? AND applied_at IS NULL', (change_id, course, str(actor), time.time())).fetchone()
            offering = self._roster_course(db, course)
            if not row or not offering:
                raise RegistrationError('검토 화면이 만료되었거나 이미 처리되었습니다. 파일을 다시 확인하세요.', 409)
            if self._google_section(db, course):
                raise RegistrationError('Google 수강 명단에서 학번과 이메일을 등록하세요.', 409)
            old = {r['student_key'] for r in db.execute('SELECT student_key FROM student_course_eligibility WHERE course_key=?', (course,))}
            if not hmac.compare_digest(self._roster_digest(old, offering), row['before_digest']):
                raise RegistrationError('수업 정보나 명단이 변경되었습니다. 파일을 다시 검토하세요.', 409)
            keys = set(json.loads(row['keys_json']))
            if row['mode'] == 'replace':
                db.execute('DELETE FROM student_course_eligibility WHERE course_key=?', (course,))
            now = utc_iso()
            db.executemany('INSERT OR IGNORE INTO student_course_eligibility VALUES(?,?,?)', [(course,key,now) for key in sorted(keys)])
            matched = self._match_course(db, course)
            result = {'added': len(keys-old), 'removed': len(old-keys) if row['mode'] == 'replace' else 0, 'matched': matched}
            db.execute('UPDATE student_roster_changes SET applied_at=? WHERE change_id=?', (now, change_id))
            self._event(db, course, None, str(actor), 'roster-' + row['mode'], json.dumps(result))
        return result

    def eligibility(self, course):
        with self.state._connection() as db:
            return [row['student_key'] for row in db.execute('SELECT student_key FROM student_course_eligibility WHERE course_key=? ORDER BY student_key LIMIT 10000', (course,))]

    @staticmethod
    def _google_section(db, course):
        return bool(db.execute('SELECT 1 FROM google_classrooms WHERE course_key=?', (course,)).fetchone()
                    or db.execute('SELECT 1 FROM google_roster_students WHERE course_key=?', (course,)).fetchone())

    def _match_course(self, db, course):
        # Also covers a pending request revisited when an account is
        # activated in a different course.
        if not db.execute("SELECT 1 FROM admin_courses WHERE course_key=? AND status='active'", (course,)).fetchone():
            return 0
        # Old ID-only lists are never sufficient in an imported section.
        # A teacher's Classroom grant alone cannot authenticate any student.
        if self._google_section(db, course):
            if not _classroom_only(db):
                return 0
            rows = db.execute("""SELECT r.* FROM student_course_registrations r
                JOIN student_classroom_eligibility x USING(course_key, student_key)
                WHERE r.course_key=? AND r.status='pending'""", (course,)).fetchall()
            return self._match_rows(db, course, rows, reviewer='classroom-roster')
        rows = db.execute("SELECT r.* FROM student_course_registrations r JOIN student_course_eligibility e ON e.course_key=r.course_key AND e.student_key=r.student_key WHERE r.course_key=? AND r.status='pending' "
                          "AND NOT EXISTS (SELECT 1 FROM google_student_links l WHERE l.student_key=r.student_key)",
                          (course,)).fetchall()
        return self._match_rows(db, course, rows)

    def _match_rows(self, db, course, rows, *, reviewer='roster-match'):
        matched = 0
        for row in rows:
            account = db.execute('SELECT * FROM student_accounts WHERE student_key=? AND active=1', (row['student_key'],)).fetchone()
            if not account or not account['verified']:
                continue
            existing = db.execute('SELECT * FROM platform_students WHERE student_key=?', (row['student_key'],)).fetchone()
            # A concurrently imported or blocked identity is never adopted.
            if existing and (existing['id'] != account['student_id'] or not existing['active']):
                continue
            now = utc_iso()
            if not existing:
                if account['student_id'] is not None:
                    continue
                github_id, github_login = _local_identity_columns(row['student_key'])
                cursor = db.execute("INSERT INTO platform_students(student_key,auth_subject,identity_kind,github_user_id,github_login,active,created_at,updated_at) VALUES(?,?,'local',?,?,1,?,?)", (row['student_key'], 'member:' + secrets.token_hex(24), github_id, github_login, now, now))
                student_id = cursor.lastrowid
                db.execute('UPDATE student_accounts SET student_id=?,updated_at=? WHERE student_key=?', (student_id, now, row['student_key']))
            else:
                student_id = existing['id']
            previous = db.execute('SELECT * FROM platform_enrollments WHERE student_id=? AND course_key=?', (student_id, course)).fetchone()
            if previous and not previous['active']:
                continue
            if not previous:
                db.execute('INSERT INTO platform_enrollments(student_id,course_key,active,created_at,updated_at) VALUES(?,?,1,?,?)', (student_id, course, now, now))
            if not previous or not db.execute('SELECT 1 FROM platform_student_passwords WHERE enrollment_id=?', (previous['id'],)).fetchone():
                self.state._set_student_password_hash_in_connection(db, student_id=student_id, course_key=course, password_hash=account['password_hash'], now=now)
            db.execute("UPDATE student_course_registrations SET status='matched',updated_at=?,reviewed_by=? WHERE request_id=?", (now, reviewer, row['request_id']))
            matched += 1
        return matched

    def summary(self, account):
        with self.state._connection() as db:
            self._current(db, account)
            rows = db.execute('''WITH classroom AS (
                    SELECT course_key FROM student_classroom_eligibility
                    WHERE student_key=:key AND :classroom_only)
                SELECT c.*,r.status AS request_status,
                CASE WHEN x.course_key IS NOT NULL OR EXISTS (SELECT 1 FROM student_effective_eligibility z
                    WHERE z.course_key=c.course_key AND z.student_key=:key) THEN 1 ELSE 0 END AS eligible,
                CASE WHEN e.active=1 AND pw.password_hash=:verifier THEN 1 ELSE 0 END AS enrolled
                FROM admin_courses c
                LEFT JOIN classroom x ON x.course_key=c.course_key
                LEFT JOIN student_course_registrations r ON r.course_key=c.course_key AND r.student_key=:key
                LEFT JOIN platform_enrollments e ON e.course_key=c.course_key AND e.student_id=:student_id
                LEFT JOIN platform_student_passwords pw ON pw.enrollment_id=e.id
                WHERE c.status='active' AND (x.course_key IS NOT NULL OR r.status IS NOT NULL OR e.id IS NOT NULL OR (
                    NOT EXISTS (SELECT 1 FROM google_student_links g WHERE g.student_key=:key)
                    AND NOT EXISTS (SELECT 1 FROM google_classrooms g WHERE g.course_key=c.course_key)
                    AND NOT EXISTS (SELECT 1 FROM google_roster_students g WHERE g.course_key=c.course_key)))
                ORDER BY c.code,c.year,c.semester,c.section''',
                {'key': account['student_key'], 'verifier': account['password_hash'],
                 'student_id': account['student_id'], 'classroom_only': _classroom_only(db)}).fetchall()
            return [dict(row) for row in rows]
