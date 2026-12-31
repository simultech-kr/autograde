"""Google student accounts and optional Classroom roster matching.

The provider verifies Google credentials. Here a stable sub identifies one
student account. A teacher's CSV authorizes a first binding, optionally gated
by the latest complete Classroom student list. No OAuth grant is persisted.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import secrets
import time

from .institution_plugins import persisted_flags
from .platform_state import PlatformNotFound, utc_iso
from .student_registration import RegistrationError, StudentRegistration, student_key


# The course closure routines select every course_key table and delete orphan
# student accounts. Cascade the global Google binding only on that last delete.
SCHEMA = """
CREATE TABLE IF NOT EXISTS google_student_links (
 student_key TEXT PRIMARY KEY REFERENCES student_accounts(student_key) ON DELETE CASCADE,
 sub TEXT NOT NULL UNIQUE, email TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS google_roster_students (
 course_key TEXT NOT NULL REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 student_key TEXT NOT NULL, email TEXT NOT NULL,
 PRIMARY KEY(course_key,student_key), UNIQUE(course_key,email)
);
CREATE INDEX IF NOT EXISTS google_roster_key ON google_roster_students(student_key);
CREATE INDEX IF NOT EXISTS google_roster_email ON google_roster_students(email);
CREATE TABLE IF NOT EXISTS google_classrooms (
 course_key TEXT PRIMARY KEY REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 classroom_id TEXT NOT NULL UNIQUE, classroom_name TEXT NOT NULL, synced_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS google_classroom_students (
 course_key TEXT NOT NULL REFERENCES google_classrooms(course_key) ON DELETE CASCADE,
 email TEXT NOT NULL, PRIMARY KEY(course_key,email)
);
CREATE TABLE IF NOT EXISTS google_roster_changes (
 change_id TEXT PRIMARY KEY, course_key TEXT NOT NULL REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 actor TEXT NOT NULL, entries_json TEXT NOT NULL, before_digest TEXT NOT NULL, expires_at REAL NOT NULL
);
CREATE VIEW IF NOT EXISTS student_effective_eligibility AS
 SELECT e.course_key,e.student_key FROM student_course_eligibility e
 WHERE NOT EXISTS (SELECT 1 FROM google_classrooms g WHERE g.course_key=e.course_key)
 AND NOT EXISTS (SELECT 1 FROM google_roster_students r WHERE r.course_key=e.course_key)
 AND NOT EXISTS (SELECT 1 FROM google_student_links l WHERE l.student_key=e.student_key)
 UNION ALL
 SELECT r.course_key,r.student_key FROM google_roster_students r
 JOIN google_student_links l ON l.student_key=r.student_key AND l.email=r.email
 LEFT JOIN google_classrooms g ON g.course_key=r.course_key
 LEFT JOIN google_classroom_students m ON m.course_key=r.course_key AND m.email=r.email
 WHERE g.course_key IS NULL OR m.email IS NOT NULL;

CREATE VIEW IF NOT EXISTS student_classroom_eligibility AS
 SELECT r.course_key, r.student_key
 FROM google_roster_students r
 JOIN google_classrooms g ON g.course_key=r.course_key
 JOIN google_classroom_students m ON m.course_key=r.course_key AND m.email=r.email
 LEFT JOIN student_accounts a ON a.student_key=r.student_key
 LEFT JOIN platform_students s ON s.student_key=r.student_key
 LEFT JOIN platform_enrollments e ON e.student_id=s.id AND e.course_key=r.course_key
 LEFT JOIN platform_student_passwords pw ON pw.enrollment_id=e.id
 LEFT JOIN student_course_registrations q ON q.student_key=r.student_key AND q.course_key=r.course_key
 WHERE NOT EXISTS (SELECT 1 FROM google_student_links l WHERE l.student_key=r.student_key OR l.email=r.email)
 AND NOT EXISTS (SELECT 1 FROM google_roster_students x WHERE x.email=r.email AND x.student_key<>r.student_key)
 AND NOT EXISTS (SELECT 1 FROM google_roster_students x WHERE x.student_key=r.student_key AND x.email<>r.email)
 AND (a.student_key IS NULL OR a.active=1)
 AND (s.id IS NULL OR (s.active=1 AND s.id=a.student_id))
 AND (e.id IS NULL OR (e.active=1 AND pw.password_hash=a.password_hash))
 AND NOT (e.id IS NULL AND COALESCE(q.status,'')='matched');
"""

_LIMIT = 10_000
_LOCAL_PART = re.compile(r"[a-z0-9][a-z0-9._%+\-]{0,63}")
_DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def _email(value):
    # Do not infer aliases by removing dots or a +suffix. Only match the
    # address returned by Google to the address explicitly listed by a teacher.
    if isinstance(value, str) and value.isascii() and len(value) <= 254:
        local, _, domain = value.strip().lower().partition('@')
        if (_LOCAL_PART.fullmatch(local) and not local.endswith('.') and '..' not in local
                and _DOMAIN.fullmatch(domain)):
            return local + '@' + domain
    raise RegistrationError('Google 계정 이메일 주소를 확인하세요.')


def parse_csv(content):
    if not isinstance(content, bytes) or len(content) > 1024 * 1024:
        raise RegistrationError('CSV는 1 MiB 이하로 등록하세요.')
    entries, emails = {}, set()
    try:
        reader = csv.reader(io.StringIO(content.decode('utf-8-sig'), newline=''), strict=True)
        header = [v.strip().lower() for v in next(reader)]
        if header not in (['student_key', 'email'], ['학번', '이메일']):
            raise RegistrationError('CSV 첫 행은 student_key,email 또는 학번,이메일이어야 합니다.')
        for number, row in enumerate(reader, 2):
            if len(row) != 2:
                raise RegistrationError(f'CSV {number}행에 학번과 이메일을 입력하세요.')
            try:
                key, email = student_key(row[0]), _email(row[1])
            except RegistrationError as exc:
                raise RegistrationError(f'CSV {number}행의 학번과 이메일을 확인하세요.') from exc
            if key in entries or email in emails:
                raise RegistrationError(f'CSV {number}행의 학번 또는 이메일이 중복되었습니다.')
            entries[key] = email
            emails.add(email)
            if len(entries) > _LIMIT:
                raise RegistrationError('CSV는 10,000명 이하로 등록하세요.')
    except (UnicodeError, StopIteration, csv.Error) as exc:
        raise RegistrationError('UTF-8 CSV 형식을 확인하세요.') from exc
    if not entries:
        raise RegistrationError('명단에 학번과 이메일을 한 쌍 이상 입력하세요.')
    return entries


def _classroom_emails(roster):
    if not isinstance(roster, (list, tuple)) or len(roster) > _LIMIT:
        raise RegistrationError('Classroom 학생 명단 크기를 확인하세요.')
    emails, ids = set(), set()
    for row in roster:
        if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id'].strip():
            raise RegistrationError('Classroom 학생 정보를 확인할 수 없습니다.')
        address = _email(row.get('email'))
        if row['id'] in ids or address in emails:
            raise RegistrationError('Classroom 학생 정보가 중복되었습니다. 다시 동기화하세요.')
        emails.add(address)
        ids.add(row['id'])
    return emails


def _course(db, course):
    if not db.execute("SELECT 1 FROM admin_courses WHERE course_key=? AND status<>'archived'", (course,)).fetchone():
        raise PlatformNotFound('준비 또는 운영 중인 수업이 아닙니다.')


def _snapshot(db, course):
    flags = persisted_flags(db)
    revision = flags.revision if flags else 0
    old = dict(db.execute('SELECT student_key,email FROM google_roster_students WHERE course_key=?', (course,)))
    # Opening a prepared section lets CSV confirmation enroll known Google accounts.
    # Require a fresh review whenever the section or its status changes.
    status, course_revision, synced_at = db.execute(
        'SELECT c.status,c.revision,g.synced_at FROM admin_courses c '
        'LEFT JOIN google_classrooms g USING(course_key) WHERE c.course_key=?', (course,)).fetchone()
    if flags:
        if not flags.google_login and not (flags.classroom and synced_at is not None):
            raise RegistrationError('먼저 Classroom 분반을 연결하세요. 연결한 수업의 명단과 CSV를 함께 대조합니다.', 403)
        if synced_at is not None and not flags.classroom:
            raise RegistrationError('Classroom 연결을 다시 켜야 이 분반의 명단을 변경할 수 있습니다.', 403)
    snapshot = [sorted(old.items()), synced_at, revision, status, course_revision]
    return old, hashlib.sha256(json.dumps(snapshot).encode()).hexdigest()


def _check_plugin(db, plugin, expected_revision):
    # Check after network work, inside the same write transaction as the grant.
    flags = persisted_flags(db)
    if flags and not getattr(flags, plugin):
        raise RegistrationError('기관에서 이 기능을 사용하지 않습니다.', 403)
    if expected_revision is not None and flags and expected_revision != flags.revision:
        raise RegistrationError('기관 기능 설정이 변경되었습니다. 다시 연결하세요.', 409)
    return flags


# One query drives synchronization, login, and the instructor's status table.
# Ambiguous first bindings are blocked even across different sections. A
# subsequent bad CSV in another section cannot lock out a previously bound sub.
_STATUS = """
SELECT r.course_key, r.student_key, r.email,
 CASE
  WHEN s.active=0 OR a.active=0 OR e.active=0 OR (e.id IS NULL AND q.status='matched') THEN 'blocked'
  WHEN (l.student_key IS NULL AND (a.student_key IS NOT NULL OR s.id IS NOT NULL
    OR EXISTS (SELECT 1 FROM google_student_links WHERE email=r.email)
    OR EXISTS (SELECT 1 FROM google_roster_students x WHERE x.email=r.email AND x.student_key<>r.student_key)
    OR EXISTS (SELECT 1 FROM google_roster_students x WHERE x.student_key=r.student_key AND x.email<>r.email)))
    OR (l.student_key IS NOT NULL AND (l.email<>r.email OR a.verified<>1 OR a.student_id IS NOT s.id))
    OR (e.id IS NOT NULL AND pw.password_hash IS NOT a.password_hash) THEN 'conflict'
  WHEN g.course_key IS NOT NULL AND m.email IS NULL THEN 'missing_classroom'
  WHEN l.student_key IS NULL OR c.status='preparation' THEN 'awaiting_login'
  WHEN e.id IS NOT NULL THEN 'matched'
  ELSE 'ready'
 END AS status, CASE WHEN e.active=1 AND s.active=1 THEN 1 ELSE 0 END AS enrolled
 FROM google_roster_students r
 JOIN admin_courses c ON c.course_key=r.course_key AND c.status<>'archived'
 LEFT JOIN google_classrooms g ON g.course_key=r.course_key
 LEFT JOIN google_classroom_students m ON m.course_key=r.course_key AND m.email=r.email
 LEFT JOIN google_student_links l ON l.student_key=r.student_key
 LEFT JOIN student_accounts a ON a.student_key=r.student_key
 LEFT JOIN platform_students s ON s.student_key=r.student_key
 LEFT JOIN platform_enrollments e ON e.student_id=s.id AND e.course_key=r.course_key
 LEFT JOIN platform_student_passwords pw ON pw.enrollment_id=e.id
 LEFT JOIN student_course_registrations q ON q.student_key=r.student_key AND q.course_key=r.course_key
"""


# In Classroom-only mode the teacher authorizes read access. Students use the
# normal portal verification and request flow. Only the matching intersection
# is eligible. A Classroom row by itself is never a verified portal identity.
_LOCAL_STATUS = """
SELECT r.course_key, r.student_key, r.email,
 CASE
  WHEN s.active=0 OR a.active=0 OR e.active=0 OR (e.id IS NULL AND q.status='matched') THEN 'blocked'
  WHEN m.email IS NULL THEN 'missing_classroom'
  WHEN x.student_key IS NULL THEN 'conflict'
  WHEN e.active=1 THEN 'matched'
  WHEN a.student_key IS NULL THEN 'awaiting_account'
  WHEN a.verified=0 THEN 'awaiting_activation'
  ELSE 'awaiting_request'
 END AS status, CASE WHEN e.active=1 AND s.active=1 THEN 1 ELSE 0 END AS enrolled
 FROM google_roster_students r
 LEFT JOIN google_classroom_students m ON m.course_key=r.course_key AND m.email=r.email
 LEFT JOIN student_classroom_eligibility x ON x.course_key=r.course_key AND x.student_key=r.student_key
 LEFT JOIN student_accounts a ON a.student_key=r.student_key
 LEFT JOIN platform_students s ON s.student_key=r.student_key
 LEFT JOIN platform_enrollments e ON e.student_id=s.id AND e.course_key=r.course_key
 LEFT JOIN student_course_registrations q ON q.student_key=r.student_key AND q.course_key=r.course_key
"""


class GoogleMembership:
    def __init__(self, state):
        self.state = state
        self.members = StudentRegistration(state)

    @staticmethod
    def _overview(db, course):
        _course(db, course)
        link = db.execute('SELECT classroom_id,classroom_name,synced_at FROM google_classrooms WHERE course_key=?',
                          (course,)).fetchone()
        flags = persisted_flags(db)
        local = flags and flags.classroom and not flags.google_login and link
        query = _LOCAL_STATUS if local else _STATUS
        rows = [dict(row) for row in db.execute(query + ' WHERE r.course_key=? ORDER BY r.student_key', (course,))]
        for row in rows:
            # A prepared section may have just been activated. The next
            # Google login or instructor sync will enroll known identities.
            if row['status'] == 'ready':
                row['status'] = 'awaiting_login'
        count, missing = db.execute('''SELECT COUNT(*),COUNT(*)-COUNT(r.email)
            FROM google_classroom_students m LEFT JOIN google_roster_students r USING(course_key,email)
            WHERE m.course_key=?''', (course,)).fetchone()
        matched = sum(r['status'] == 'matched' for r in rows)
        blocked = sum(r['status'] in ('blocked', 'conflict') for r in rows)
        return {
            'classroom_id': link['classroom_id'] if link else '',
            'classroom_name': link['classroom_name'] if link else '',
            'synced_at': link['synced_at'] if link else '',
            'rows': rows, 'total': len(rows), 'matched': matched, 'blocked': blocked,
            'pending': len(rows) - matched - blocked, 'classroom_count': count, 'classroom_only': missing,
        }

    def overview(self, course):
        with self.state._connection() as db:
            db.execute('BEGIN')
            return self._overview(db, course)

    def linked_courses(self, course_keys):
        visible = set(course_keys)
        with self.state._connection() as db:
            return {row['classroom_id']: row['course_key'] for row in
                    db.execute('SELECT classroom_id,course_key FROM google_classrooms')
                    if row['course_key'] in visible}

    def uses_google(self, course_key):
        with self.state._connection() as db:
            return self.members._google_section(db, course_key)

    def preview_csv(self, course, content, *, actor, reauthorize=lambda: None):
        entries = parse_csv(content)
        change_id = 'gr_' + secrets.token_hex(16)
        with self.state._write() as db:
            reauthorize()
            _course(db, course)
            old, digest = _snapshot(db, course)
            now = time.time()
            db.execute('DELETE FROM google_roster_changes WHERE expires_at<=?', (now,))
            db.execute('INSERT INTO google_roster_changes VALUES(?,?,?,?,?,?)',
                       (change_id, course, str(actor), json.dumps(entries), digest, now + 900))
        existing = len(entries.items() & old.items())
        return {'change_id': change_id, 'total': len(entries), 'added': len(entries)-existing,
                'existing': existing, 'removed': len(old)-existing,
                'sample': [{'student_key': k, 'email': v} for k, v in list(entries.items())[:20]]}

    def apply_csv(self, course, change_id, *, actor, reauthorize=lambda: None):
        with self.state._write() as db:
            reauthorize()
            _course(db, course)
            change = db.execute('SELECT * FROM google_roster_changes WHERE change_id=? AND course_key=? '
                                'AND actor=? AND expires_at>?', (change_id, course, str(actor), time.time())).fetchone()
            if not change or change['before_digest'] != _snapshot(db, course)[1]:
                raise RegistrationError('검토 화면이 만료되었거나 명단이 변경되었습니다. 파일을 다시 검토하세요.', 409)
            entries = json.loads(change['entries_json'])
            db.execute('DELETE FROM google_roster_students WHERE course_key=?', (course,))
            db.executemany('INSERT INTO google_roster_students VALUES(?,?,?)',
                           [(course, k, v) for k, v in entries.items()])
            db.execute('DELETE FROM google_roster_changes WHERE course_key=?', (course,))
            return self._reconcile(db, course, actor, 'google-roster')

    def sync_classroom(self, course, classroom_id, classroom_name, roster, *, actor, reauthorize=lambda: None,
                       expected_synced_at=None, expected_revision=None):
        if (not isinstance(classroom_id, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', classroom_id)
                or not isinstance(classroom_name, str) or not 1 <= len(classroom_name.strip()) <= 3553):
            raise RegistrationError('Classroom 수업 정보를 확인하세요.')
        emails = _classroom_emails(roster)
        with self.state._write() as db:
            reauthorize()
            _course(db, course)
            _check_plugin(db, 'classroom', expected_revision)
            old = db.execute('SELECT * FROM google_classrooms WHERE course_key=?', (course,)).fetchone()
            if expected_synced_at is not None and expected_synced_at != (old['synced_at'] if old else ''):
                raise RegistrationError('다른 작업에서 동기화했습니다. 새로 고침한 뒤 다시 확인하세요.', 409)
            if (old and old['classroom_id'] != classroom_id) or db.execute(
                    'SELECT 1 FROM google_classrooms WHERE classroom_id=? AND course_key<>?', (classroom_id, course)).fetchone():
                raise RegistrationError('이미 다른 수업에 연결되어 있습니다. 연결한 수업을 확인하세요.', 409)
            db.execute('INSERT INTO google_classrooms VALUES(?,?,?,?) ON CONFLICT(course_key) DO UPDATE SET '
                       'classroom_name=excluded.classroom_name,synced_at=excluded.synced_at',
                       (course, classroom_id, classroom_name.strip(), utc_iso()))
            db.execute('DELETE FROM google_classroom_students WHERE course_key=?', (course,))
            db.executemany('INSERT INTO google_classroom_students VALUES(?,?)', [(course, e) for e in emails])
            return self._reconcile(db, course, actor, 'google-classroom-sync')

    def _reconcile(self, db, course, actor, action):
        flags = persisted_flags(db)
        if flags and not flags.google_login:
            self.members._match_course(db, course)
        else:
            ready = [row['student_key'] for row in db.execute(_STATUS + ' WHERE r.course_key=?', (course,))
                     if row['status'] == 'ready']
            self._enroll(db, course, ready)
        result = self._overview(db, course)
        self.members._event(db, course, None, str(actor), action, json.dumps({
            'total': result['total'], 'matched': result['matched'], 'classroom_count': result['classroom_count'],
        }))
        return result

    def _enroll(self, db, course, keys):
        if not keys:
            return
        now = utc_iso()
        db.executemany("INSERT INTO student_course_registrations VALUES(?,?,?,'pending',?,?,NULL) "
                       "ON CONFLICT(student_key,course_key) DO NOTHING",
                       [('sr_' + secrets.token_hex(16), key, course, now, now) for key in keys])
        rows = [db.execute('SELECT * FROM student_course_registrations WHERE student_key=? AND course_key=?',
                           (key, course)).fetchone() for key in keys]
        if self.members._match_rows(db, course, rows, reviewer='google-roster') != len(rows):
            raise RegistrationError('수강 상태가 변경되었습니다. 수강 명단을 다시 확인하세요.', 409)

    @staticmethod
    def _verified_address(sub, email, email_verified, hd):
        address = _email(email)
        if (not isinstance(sub, str) or not re.fullmatch(r'[!-~]{1,255}', sub) or email_verified is not True
                or (not address.endswith('@gmail.com') and not (isinstance(hd, str) and _DOMAIN.fullmatch(hd.lower())))):
            raise RegistrationError('개인 Gmail 또는 본인 확인된 Google Workspace 계정을 사용하세요.', 403)
        return address

    def check_renewal(self, student_key, identity, *, expected_revision):
        # Renewal is read-only. A different account must never be registered
        # or matched to a new course just because it was picked in a second tab.
        address = self._verified_address(identity.sub, identity.email, identity.email_verified, identity.hd)
        with self.state._connection() as db:
            _check_plugin(db, 'google_login', expected_revision)
            if not db.execute('SELECT 1 FROM google_student_links WHERE student_key=? AND sub=? AND email=?',
                              (student_key, identity.sub, address)).fetchone():
                raise RegistrationError('실습 중인 계정과 다릅니다. 이 탭을 닫고 같은 Google 계정으로 다시 확인하세요.', 403)

    def authenticate(self, *, sub, email, email_verified, hd=None, expected_revision=None):
        """Accept only a verified identity from the provider, never form data."""
        address = self._verified_address(sub, email, email_verified, hd)
        error = 'Google 계정과 수강 명단이 일치하지 않습니다. 계정을 확인하거나 담당 교수자에게 문의하세요.'
        with self.state._connection() as db:
            _check_plugin(db, 'google_login', expected_revision)
            new = not db.execute('SELECT 1 FROM google_student_links WHERE sub=?', (sub,)).fetchone()
            if new and not db.execute('SELECT 1 FROM google_roster_students WHERE email=?', (address,)).fetchone():
                raise RegistrationError(error, 403)
        # Never store a Google credential. The portal/IDE session code needs a
        # per-member verifier, so generate one from a random, discarded secret.
        verifier = self.members._new_verifier(secrets.token_urlsafe(48)) if new else None
        with self.state._write() as db:
            flags = _check_plugin(db, 'google_login', expected_revision)
            linked = db.execute('SELECT * FROM google_student_links WHERE sub=?', (sub,)).fetchone()
            if linked and linked['email'] != address:
                raise RegistrationError(error, 403)
            # Never fall back to CSV-only matching for a previously linked
            # Classroom when its plugin is disabled. Keep existing enrollments.
            matches = db.execute(_STATUS + " WHERE r.email=? AND c.status='active' AND (? OR g.course_key IS NULL)",
                                 (address, flags is None or flags.classroom)).fetchall()
            if not linked:
                candidates = {r['student_key'] for r in matches if r['status'] == 'awaiting_login'}
                if len(candidates) != 1 or verifier is None:
                    raise RegistrationError(error, 403)
                key = candidates.pop()
                now = utc_iso()
                db.execute('INSERT INTO student_accounts(student_key,password_hash,student_id,active,created_at,updated_at,verified) '
                           'VALUES(?,?,NULL,1,?,?,1)', (key, verifier, now, now))
                db.execute('INSERT INTO google_student_links VALUES(?,?,?,?)', (key, sub, address, now))
            else:
                key = linked['student_key']
            for row in matches:
                if row['student_key'] == key and row['status'] in ('awaiting_login', 'ready'):
                    self._enroll(db, row['course_key'], [key])
            account = db.execute('''SELECT a.* FROM student_accounts a JOIN platform_students s ON s.id=a.student_id
                WHERE a.student_key=? AND s.student_key=a.student_key AND a.active=1 AND a.verified=1 AND s.active=1''',
                (key,)).fetchone()
            if not account:
                raise RegistrationError(error, 403)
            return dict(account, login_provider='google')
