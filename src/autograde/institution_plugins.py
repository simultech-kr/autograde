"""Institution SES slice for the two optional Google capabilities.

An installation owns exactly one institution and one SQLite database. The
credential switch belongs to the operator. It never silently changes an
administrator's selections. Only code shipped by this server can be selected.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import sqlite3
import re
from types import MappingProxyType

from .platform_state import PlatformConflict, PlatformStateError, utc_iso

PLUGIN_IDS = MappingProxyType({
    'google_login': 'identity.google_oidc',
    'classroom': 'integration.google_classroom',
})
INSTITUTION_ID = re.compile(r'[a-z0-9][a-z0-9._-]{0,95}')


def plugin_ids(*, google_login: bool, classroom: bool) -> tuple[str, ...]:
    if type(google_login) is not bool or type(classroom) is not bool:
        raise ValueError('학생 로그인과 Classroom 선택 값을 확인하세요.')
    choices = {'google_login': google_login, 'classroom': classroom}
    return tuple(value for key, value in PLUGIN_IDS.items() if choices[key])


@dataclass(frozen=True)
class PluginFlags:
    google_login: bool
    classroom: bool
    revision: int
    login_generation: int = 0
    classroom_generation: int = 0

    @property
    def ids(self):
        return plugin_ids(google_login=self.google_login, classroom=self.classroom)


@dataclass(frozen=True)
class PluginSelection:
    institution_id: str
    configured: bool
    google_login: bool
    classroom: bool
    revision: int
    google_students: int
    linked_courses: int
    history: list[dict]


_POLICY = """CREATE TABLE IF NOT EXISTS institution_plugin_policy (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
    institution_id TEXT NOT NULL UNIQUE,
    configured INTEGER NOT NULL CHECK(configured IN (0,1)),
    google_login INTEGER NOT NULL CHECK(google_login IN (0,1)),
    classroom INTEGER NOT NULL CHECK(classroom IN (0,1)),
    revision INTEGER NOT NULL CHECK(revision>=0),
    login_generation INTEGER NOT NULL,
    classroom_generation INTEGER NOT NULL
)"""
_HISTORY = """CREATE TABLE IF NOT EXISTS institution_plugin_changes (
    revision INTEGER PRIMARY KEY,
    actor TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    google_login INTEGER NOT NULL,
    classroom INTEGER NOT NULL,
    configured INTEGER NOT NULL
)"""


def _effective(row):
    enabled = bool(row['configured'])
    return PluginFlags(enabled and bool(row['google_login']), enabled and bool(row['classroom']),
                       row['revision'], row['login_generation'], row['classroom_generation'])


def persisted_flags(db):
    """Use the same transaction as an enrollment or sync. Old DBs have no settings."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='institution_plugin_policy'").fetchone():
        return None
    row = db.execute('SELECT * FROM institution_plugin_policy WHERE singleton=1').fetchone()
    if row is None:
        raise PlatformStateError('기관 기능 설정을 찾을 수 없습니다.')
    return _effective(row)


def enabled_plugins(web):
    policy = getattr(web, 'plugins', None)
    if policy is not None:
        return policy.flags()
    # Embedded portal controllers without an institution policy use only the
    # explicitly injected adapter. The pilot/production launcher always binds a policy.
    present = getattr(web, 'google', None) is not None
    return PluginFlags(present, present, 0)


def _audit(db, actor):
    db.execute('''INSERT INTO institution_plugin_changes
        (revision,actor,changed_at,google_login,classroom,configured)
        SELECT revision,?,?,google_login,classroom,configured FROM institution_plugin_policy WHERE singleton=1''',
        (actor, utc_iso()))


def check_installation(config):
    """Read-only preflight. Startup also verifies the binding under the DB write lock."""
    from .pilot_config import InstitutionConfigError
    from .settings import AppPaths
    path = AppPaths.from_value(config.values['data_root']).database
    if not path.exists():
        return
    if path.is_symlink() or not path.is_file():
        raise InstitutionConfigError('기관 데이터베이스 파일을 확인하세요.')
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='institution_plugin_policy'").fetchone():
                return
            row = db.execute('SELECT institution_id FROM institution_plugin_policy WHERE singleton=1').fetchone()
    except sqlite3.Error:
        raise InstitutionConfigError('기관 데이터베이스의 설정을 확인할 수 없습니다.') from None
    if not row or row[0] != config.values.get('institution_id', 'default'):
        raise InstitutionConfigError('기관 식별자가 데이터베이스와 다릅니다. institution_id와 data_root를 확인하세요.')


class InstitutionPlugins:
    """Bind the installation once at startup. Use snapshots, never form IDs, to scope changes."""

    def __init__(self, state, *, institution_id='default', configured=False,
                 default_login=False, default_classroom=False):
        if not isinstance(institution_id, str) or not INSTITUTION_ID.fullmatch(institution_id):
            raise ValueError('기관 식별자를 확인하세요.')
        if type(configured) is not bool:
            raise ValueError('Google 연결 설정을 확인하세요.')
        plugin_ids(google_login=default_login, classroom=default_classroom)
        self.state = state
        self.institution_id = institution_id
        with state._write() as db:
            db.execute(_POLICY)
            db.execute(_HISTORY)
            current = db.execute('SELECT * FROM institution_plugin_policy WHERE singleton=1').fetchone()
            if current is None:
                db.execute('INSERT INTO institution_plugin_policy VALUES(1,?,?,?,?,0,0,0)',
                           (institution_id, configured, default_login, default_classroom))
                _audit(db, 'system.install')
            elif current['institution_id'] != institution_id:
                raise PlatformConflict('현재 데이터베이스의 기관과 설정의 institution_id가 다릅니다.')
            elif bool(current['configured']) != configured:
                # Old temporary grants never become live again after re-provisioning.
                db.execute('''UPDATE institution_plugin_policy SET configured=?, revision=revision+1,
                    login_generation=login_generation+1, classroom_generation=classroom_generation+1
                    WHERE singleton=1''', (configured,))
                _audit(db, 'system.configuration')

    def _policy(self, db):
        row = db.execute('SELECT * FROM institution_plugin_policy WHERE singleton=1 AND institution_id=?',
                         (self.institution_id,)).fetchone()
        if row is None:
            raise PlatformStateError('설치된 기관의 기능 설정을 확인할 수 없습니다.')
        return row

    def protected_course(self, course_key):
        from .student_registration import StudentRegistration
        with self.state._connection() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='google_classrooms'").fetchone():
                return False
            return StudentRegistration._google_section(db, course_key)

    def flags(self) -> PluginFlags:
        with self.state._connection() as db:
            return _effective(self._policy(db))

    def _snapshot(self, db, row):
        tables = {t[0] for t in db.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                         "AND name IN ('google_student_links','google_classrooms')")}
        students = db.execute('SELECT COUNT(*) FROM google_student_links').fetchone()[0] if 'google_student_links' in tables else 0
        courses = db.execute('SELECT COUNT(*) FROM google_classrooms').fetchone()[0] if 'google_classrooms' in tables else 0
        history = [dict(item, google_login=bool(item['google_login']), classroom=bool(item['classroom']),
                        configured=bool(item['configured']))
                   for item in db.execute('SELECT * FROM institution_plugin_changes ORDER BY revision DESC LIMIT 10')]
        return PluginSelection(self.institution_id, bool(row['configured']), bool(row['google_login']),
                               bool(row['classroom']), row['revision'], students, courses, history)

    def snapshot(self) -> PluginSelection:
        with self.state._connection() as db:
            db.execute('BEGIN')
            try:
                return self._snapshot(db, self._policy(db))
            finally:
                db.rollback()

    def update(self, *, google_login: bool, classroom: bool, revision: int, actor: str, reauthorize):
        plugin_ids(google_login=google_login, classroom=classroom)
        if type(revision) is not int or revision < 0 or not callable(reauthorize):
            raise ValueError('기관 설정 버전을 확인하세요.')
        if not isinstance(actor, str) or not actor.strip() or not actor.isprintable() or len(actor) > 256:
            raise ValueError('관리자 계정을 확인하세요.')
        with self.state._write() as db:
            reauthorize()
            current = self._policy(db)
            if revision != current['revision']:
                raise PlatformConflict('기관 설정이 변경되었습니다. 최신 설정에서 다시 검토하세요.')
            login_changed = current['google_login'] != google_login
            classroom_changed = current['classroom'] != classroom
            if not (login_changed or classroom_changed):
                raise ValueError('현재 설정과 같습니다. 변경할 기능을 선택하세요.')
            if not current['configured'] and ((login_changed and google_login) or (classroom_changed and classroom)):
                raise ValueError('Google 웹 클라이언트를 먼저 설정하세요.')
            db.execute('''UPDATE institution_plugin_policy SET google_login=?, classroom=?, revision=revision+1,
                login_generation=login_generation+?, classroom_generation=classroom_generation+?
                WHERE singleton=1 AND revision=?''',
                (google_login, classroom, login_changed, classroom_changed, revision))
            _audit(db, actor)
            return self._snapshot(db, self._policy(db))
