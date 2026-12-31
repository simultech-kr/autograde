"""Read-only first-administrator state for a verified, locked, stopped installation.

The caller owns installation, upgrade and restore checks. This module does not
load the installed package or expose individual accounts, MFA or credentials.
"""
from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
import stat


_DB = 'instructor-identities.sqlite3'
_INITIAL_DIRS = {'cache', 'snapshots', 'workspaces', 'reports', 'bundles', 'instructor-inputs'}
_NGINX_DIRS = {'body', 'proxy', 'fastcgi', 'uwsgi', 'scgi'}
# SHA-256 of the normalized SQLite DDL created by InstructorIdentityStore.initialize.
# An empty database bearing only a matching application_id is not a resumable init.
_INITIAL_SCHEMA = '4f148a665274996ce0bc1a0d77d2d7ef5fd8198731d7bbd6bf80c2e1b863518b'
_ROLE_SCHEMA = 'e7d869f9ac4e2d19b9dfb115b2b05c0d4077e893597f63e96ed9f5d4a59a0c9f'
# InstructorBrowserAuth.prepare may run before or after the first assistant grant.
_BROWSER_SCHEMAS = {
    '76bfc78ae7b469d4ef4cf0a9ea236df44d0af7eec69999f5fbf5d00b8f7c9fb6',
    'c79c60208a32ccadf9d45bcc87d8d29ad092901ca2f14c44ad389f6d6dfceb24',
}


def _private(path, device, *, directory=True):
    info = path.lstat()
    if (info.st_uid != os.getuid() or info.st_dev != device or path.resolve(strict=True) != path
            or stat.S_IMODE(info.st_mode) != (0o700 if directory else 0o600)
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError
    return info.st_ino, info.st_size, info.st_ctime_ns, info.st_mtime_ns


def _startup_only(root, device, entries):
    # The initial CLI calls AppPaths.ensure() before opening the identity database.
    # A failed password prompt can therefore leave six empty directories.
    data = root / 'data'
    if not entries <= _INITIAL_DIRS:
        return False
    for name in entries:
        _private(data / name, device)
        if any((data / name).iterdir()):
            return False
    # A previous start leaves supervisor.lock and/or logs even if the DB was removed.
    for name, allowed in (('logs', set()), ('run', {'nginx'}), ('run/nginx', _NGINX_DIRS)):
        folder = root / name
        if not os.path.lexists(folder):
            continue
        _private(folder, device)
        for entry in folder.iterdir():
            if entry.name not in allowed:
                return False
            _private(entry, device)
            if name == 'run/nginx' and any(entry.iterdir()):
                return False
    return True


def _identity(path):
    # Only inspect a stationary main file. Immutable mode avoids creating WAL/SHM
    # files or replaying a journal in a database that must be preserved.
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True, timeout=0)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA temp_store=MEMORY')
        if (db.execute('PRAGMA application_id').fetchone() != (0x41474944,)
                or db.execute('PRAGMA user_version').fetchone() != (1,)):
            return 'review'
        rows = db.execute('SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY type,name LIMIT 10')
        ddl = '\n'.join(' '.join(sql.split()) for sql, in rows)
        schema = sha256(ddl.encode()).hexdigest()
        if (schema not in {_INITIAL_SCHEMA, _ROLE_SCHEMA, *_BROWSER_SCHEMAS}
                or db.execute('PRAGMA integrity_check(1)').fetchone() != ('ok',)
                or db.execute('PRAGMA foreign_key_check').fetchone()):
            return 'review'
        # Role overrides are reserved for assistants/evaluators. The application
        # honors them before the base role, so an overridden admin is inconsistent.
        if schema != _INITIAL_SCHEMA and db.execute("""
                SELECT 1 FROM instructor_access_roles JOIN instructors USING(user_id)
                WHERE instructors.role='admin' LIMIT 1""").fetchone():
            return 'review'
        if db.execute("""SELECT 1 FROM instructors i
                         WHERE role='admin' AND active=1 AND revision>=1
                         AND length(username)>=3 AND length(trim(display_name))>0
                         AND length(password_hash)>0
                         AND EXISTS (SELECT 1 FROM instructor_identity_audit a
                                     WHERE a.user_id=i.user_id AND a.action='created') LIMIT 1""").fetchone():
            return 'ready'
        if (schema == _INITIAL_SCHEMA and db.execute('PRAGMA freelist_count').fetchone() == (0,)
                and not db.execute("""SELECT 1 FROM instructors UNION ALL SELECT 1 FROM instructor_grants
                                      UNION ALL SELECT 1 FROM instructor_identity_audit LIMIT 1""").fetchone()):
            return 'resume'
        return 'review'


def check_admin(root: Path) -> str:
    """Return create, resume, ready or review. Only create/resume permit first setup."""
    try:
        data = root / 'data'
        database = data / _DB
        device = root.lstat().st_dev
        parent = _private(root, device)
        before = _private(data, device)
        entries = set(os.listdir(data))
        if any(name.startswith(_DB + '-') for name in entries):
            return 'review'
        if _DB in entries:
            stamp = _private(database, device, directory=False)
            state = _identity(database)
            if stamp != _private(database, device, directory=False):
                return 'review'
        else:
            state = 'create'
        if state in ('create', 'resume') and not _startup_only(root, device, entries - {_DB}):
            return 'review'
        if (before != _private(data, device) or parent != _private(root, device)
                or set(os.listdir(data)) != entries):
            return 'review'
        return state
    except (OSError, ValueError, RuntimeError, sqlite3.Error):
        return 'review'
