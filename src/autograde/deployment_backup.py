"""Offline, verified institution snapshots. Never overwrite a running installation.

The lifecycle locks exclude HTTP/workers and IMMEDIATE transactions fence CLI
writes to every SQLite database. Restore preserves the original absolute root:
immutable submission receipts contain absolute artifact paths.
"""
from __future__ import annotations

from contextlib import ExitStack, closing
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import stat
import tarfile
import tempfile
import uuid

from .backup_integrity import SnapshotCheckError, inspect_snapshot, _offline
from .backup_health import closure_stamp, read_marker, submission_stamp
from .backup_ide_health import ide_stamp
from .backup_publication_health import publication_stamp
from .backup_report_health import report_stamp
from .backup_rubric_health import rubric_stamp
from .platform_cli import _exclusive_course_service_lock
from .settings import AppPaths

SCHEMA = "autograde-backup-v1"
MAX_FILES = 500_000
MAX_BYTES = 128 * 1024 ** 3


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("snapshot requires private regular files, without links")
    return info


def _directory(path):
    path = Path(path).absolute()
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError("snapshot paths must not contain symbolic links")
    if not path.is_dir():
        raise ValueError("existing snapshot directory required")
    return path


def _file_stamp(info):
    return info.st_size, info.st_mtime_ns, info.st_ino, info.st_dev, info.st_ctime_ns, info.st_mode


def _inventory(root, *, directories=None, staged=False):
    """A skipped subtree is a failed snapshot, even when it has no DB references."""
    def fail(error):
        raise error

    def identity(folder):
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("snapshot refuses symbolic links or changed directories")
        # SQLite may legitimately create or remove sidecars in a directory.
        return info.st_dev, info.st_ino

    root = Path(root)
    result = {}
    pending = {root: identity(root)}
    for directory, dirs, files in os.walk(root, onerror=fail, followlinks=False):
        folder = Path(directory)
        stamp = identity(folder)
        if pending.pop(folder, None) != stamp:
            raise ValueError("directory changed during snapshot")
        if directories is not None:
            directories[folder.relative_to(root).as_posix()] = stamp
        for name in dirs:
            child = folder / name
            pending[child] = identity(child)
        for name in sorted(files):
            path = folder / name
            info = _regular(path)
            rel = path.relative_to(root).as_posix()
            # Match upgrade_backup._compare. Student files can have lock-like names.
            if not staged and (rel == '.operations/backup-status.json' or
                               (not info.st_size and re.fullmatch(
                                   r'\.autograde-platform-service-[a-f0-9]{32}\.lock', rel))):
                continue
            result[rel] = _file_stamp(info)
    if pending:
        raise ValueError("directory missing during snapshot")
    return result


def _is_database(path):
    with path.open('rb') as source:
        return source.read(16) == b'SQLite format 3\x00'


def _bootstrap_files(root, config):
    # One-time import credentials are not operational state. Do not touch
    # files with the same name inside unrelated lesson/submission folders.
    excluded = {"student_roster.csv"}
    if config:
        config = Path(config).absolute()
        if config.name == 'student_roster.csv':
            raise ValueError("roster is not a server configuration")
        if config.is_relative_to(root):
            excluded.add((config.parent / 'student_roster.csv').relative_to(root).as_posix())
    return excluded


def _omit_legacy_roster(stage, manifest):
    """Remove a legacy import file only in a private, verified staging copy."""
    files = manifest["files"]
    omitted = False
    for name in ("config/student_roster.csv", "data/student_roster.csv"):
        if name in files:
            (stage / name).unlink()
            omitted = True
    # Older backups included both the original nested config folder and
    # config/pilot.csv. Match both records rather than guessing by basename.
    pilot = files.get("config/pilot.csv")
    roster = files.get("config/student_roster.csv")
    if pilot and roster:
        for rel, entry in files.items():
            if not rel.startswith("data/") or entry["sha256"] != pilot["sha256"]:
                continue
            adjacent = PurePosixPath(rel).with_name("student_roster.csv").as_posix()
            if adjacent != "data/student_roster.csv" and files.get(adjacent, {}).get("sha256") == roster["sha256"]:
                (stage / adjacent).unlink(missing_ok=True)
    return omitted


def _database_check(connection):
    if connection.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise ValueError('snapshot database integrity check failed')
    if connection.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('snapshot database foreign key check failed')


def _check_artifact_roots(connection, root):
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in ('bundle_assignment_releases', 'bundle_submission_receipts', 'platform_assignments', 'submission_receipts'):
        if table not in tables:
            continue
        columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')
                   if row[1].endswith('_path')]
        for column in columns:
            if column == 'assignment_path':
                continue  # Repository-relative student source selection, not a host artifact.
            for (value,) in connection.execute(f'SELECT DISTINCT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL'):
                path = Path(value)
                if not value or '..' in path.parts or not path.is_absolute() or not path.is_relative_to(root) or not path.exists():
                    raise ValueError('artifact outside data_root or missing; consolidate assets before backup')


def record_backup_status(root, status, *, snapshot_id=None, error_code=None, snapshot_time=None,
                         verified_closures=None, verified_submissions=None, verified_ide=None, verified_rubrics=None,
                         verified_publications=None, verified_reports=None):
    directory = Path(root) / '.operations'
    if directory.is_symlink():
        raise ValueError('unsafe operations directory')
    directory.mkdir(mode=0o700, exist_ok=True)
    destination = directory / 'backup-status.json'
    try:
        previous = read_marker(root).get('last_success_at')
    except (ValueError, OSError, RecursionError):
        previous = None
    payload = {'status': status, 'attempted_at': _now(), 'error_code': error_code,
               'snapshot_id': snapshot_id,
               'last_success_at': previous if isinstance(previous, str) and len(previous) <= 40 else None}
    if status in ('verified', 'restored'):
        payload['last_success_at'] = snapshot_time or payload['attempted_at']
    if status == 'verified':
        payload['closure_stamp'] = verified_closures
        if verified_submissions is not None:
            payload['submission_stamp'] = verified_submissions
        if verified_ide is not None:
            payload['ide_stamp'] = verified_ide
        if verified_rubrics is not None:
            payload['rubric_stamp'] = verified_rubrics
        if verified_publications is not None:
            payload['publication_stamp'] = verified_publications
        if verified_reports is not None:
            payload['report_stamp'] = verified_reports
    fd, name = tempfile.mkstemp(prefix='.backup-status-', dir=directory)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(payload, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, destination)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def create_snapshot(paths, destination, *, config=None, release_id='unrecorded'):
    root = _directory(paths.root)
    problem = 'backup_destination'
    try:
        destination = _directory(destination)
        if destination.resolve(strict=True) != destination or destination.is_relative_to(root.resolve(strict=True)):
            raise ValueError('backups must be outside data_root')
        problem = 'backup_failed'
        if not isinstance(release_id, str) or not 1 <= len(release_id) <= 128 or any(ord(c) < 32 for c in release_id):
            raise ValueError('invalid release identifier')
        snapshot_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:12]
        final = destination / f'autograde-backup-{snapshot_id}.tar.gz'
        with ExitStack() as stack:
            stack.enter_context(_exclusive_course_service_lock(paths, 'portal-runtime'))
            # A terminated backup must not leave yesterday's success as the latest attempt.
            record_backup_status(root, 'running', snapshot_id=snapshot_id)
            with closing(sqlite3.connect(paths.database.as_uri() + '?mode=ro', uri=True)) as probe:
                tables = {row[0] for row in probe.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                courses = set()
                for table in ('admin_courses', 'platform_enrollments', 'platform_assignments', 'bundle_assignment_releases'):
                    if table in tables:
                        courses.update(row[0] for row in probe.execute(f'SELECT DISTINCT course_key FROM {table}'))
            for course in sorted(courses):
                stack.enter_context(_exclusive_course_service_lock(paths, course))
            directories = {}
            before = _inventory(root, directories=directories)
            excluded = _bootstrap_files(root, config)
            config_stamp = None
            if config:
                config = Path(config).absolute()
                config_stamp = _file_stamp(_regular(config))
            databases = {rel for rel in before if rel not in excluded and _is_database(root / rel)}
            if 'state.sqlite3' not in databases:
                raise ValueError('platform database missing')
            for rel in sorted(databases):
                conn = stack.enter_context(closing(sqlite3.connect((root / rel).as_uri() + '?mode=rw', uri=True, timeout=2, isolation_level=None)))
                conn.execute('BEGIN IMMEDIATE')
                _database_check(conn)
                _check_artifact_roots(conn, root)
            sidecars = {rel + suffix for rel in databases for suffix in ('-wal', '-shm', '-journal')}
            # SQLite may create sidecars when the write fence is acquired. All
            # other files and directories must still match the initial discovery.
            expected = {name: info for name, info in before.items() if name not in sidecars}
            del before

            def unchanged():
                current = {}
                actual = _inventory(root, directories=current)
                if (current != directories or {k: v for k, v in actual.items() if k not in sidecars} != expected
                        or (config and _file_stamp(_regular(config)) != config_stamp)):
                    raise ValueError('data changed during snapshot; stop all writers and retry')

            unchanged()
            with tempfile.TemporaryDirectory(prefix='.snapshot-', dir=destination) as temporary:
                stage = Path(temporary)
                data = stage / 'data'
                for directory in directories:
                    (data / directory).mkdir(mode=0o700)
                selected = expected.keys() - excluded
                for rel in sorted(selected):
                    target = data / rel
                    if rel in databases:
                        with closing(sqlite3.connect((root / rel).as_uri() + '?mode=ro', uri=True)) as reader:
                            with closing(sqlite3.connect(target)) as saved:
                                reader.backup(saved)
                                _database_check(saved)
                    else:
                        shutil.copyfile(root / rel, target)
                    target.chmod(0o700 if expected[rel][-1] & 0o111 else 0o600)
                required_dirs = {(Path("data") / name).as_posix() for name in directories}
                required_files = {"data/" + name for name in selected}
                if config:
                    (stage / 'config').mkdir(mode=0o700)
                    shutil.copyfile(config, stage / 'config/pilot.csv')
                    (stage / 'config/pilot.csv').chmod(0o600)
                    required_dirs.add("config")
                    required_files.add("config/pilot.csv")
                staged_dirs = {}
                staged_files = _inventory(stage, directories=staged_dirs, staged=True)
                if (staged_files.keys() != required_files or staged_dirs.keys() - {"."} != required_dirs
                        or (config and staged_files["config/pilot.csv"][0] != config_stamp[0])):
                    raise ValueError("snapshot staging inventory mismatch")
                for name in selected:
                    # SQLite backup merges outstanding WAL pages, so its size can change.
                    copied = staged_files["data/" + name]
                    original = expected[name]
                    if ((name not in databases and copied[0] != original[0]) or
                            bool(copied[-1] & 0o111) != bool(original[-1] & 0o111)):
                        raise ValueError("snapshot staging file mismatch")
                files = {}
                for rel, info in staged_files.items():
                    path = stage / rel
                    files[rel] = {'sha256': _hash(path), 'size': info[0], 'executable': bool(info[-1] & 0o111)}
                unchanged()
                if len(files) > MAX_FILES or sum(item['size'] for item in files.values()) > MAX_BYTES:
                    raise ValueError('snapshot exceeds supported size')
                manifest = {'schema': SCHEMA, 'snapshot_id': snapshot_id, 'created_at': _now(),
                    'source_root': str(root), 'release_id': release_id, 'files': files,
                    'databases': sorted('data/' + rel for rel in databases),
                    'directories': sorted(required_dirs)}
                (stage / 'manifest.json').write_text(json.dumps(manifest, sort_keys=True))
                packed = stage / 'snapshot.tar.gz'
                with tarfile.open(packed, 'w:gz', compresslevel=6) as archive:
                    for rel in ['manifest.json', *manifest['directories'], *sorted(files)]:
                        archive.add(stage / rel, arcname=rel, recursive=False)
                packed.chmod(0o600)
                verify_snapshot(packed)
                with _offline(data / 'state.sqlite3') as staged:
                    history = closure_stamp(staged)
                    submissions = submission_stamp(staged, expected['state.sqlite3'][2:4],
                                                   snapshot_id, manifest['created_at'])
                    ide = ide_stamp(staged, data, expected['state.sqlite3'][2:4],
                                    snapshot_id, manifest['created_at'])
                    rubrics = rubric_stamp(data, expected['state.sqlite3'][2:4], snapshot_id, manifest['created_at'])
                    publications = publication_stamp(staged, expected['state.sqlite3'][2:4],
                                                     snapshot_id, manifest['created_at'])
                    reports = report_stamp(staged, expected['state.sqlite3'][2:4],
                                           snapshot_id, manifest['created_at'])
                with packed.open('rb') as stream:
                    os.fsync(stream.fileno())
                os.rename(packed, final)
                receipt = {'snapshot_id': snapshot_id, 'archive': str(final), 'sha256': _hash(final),
                           'files': len(files), 'databases': len(databases), 'size_bytes': final.stat().st_size}
            record_backup_status(root, 'verified', snapshot_id=snapshot_id, verified_closures=history,
                                 snapshot_time=manifest['created_at'], verified_submissions=submissions, verified_ide=ide,
                                 verified_rubrics=rubrics, verified_publications=publications,
                                 verified_reports=reports)
        return receipt
    except Exception:
        record_backup_status(root, 'failed', error_code=problem)
        raise


def _unpack(archive, destination, *, sha256=None, compare_data_root=None,
            closure_history=None, closure_sha256=None):
    if (closure_history is None) != (closure_sha256 is None) or (
            compare_data_root is not None and closure_history is not None):
        raise SnapshotCheckError('closure_history_arguments', '기존 데이터 사본 또는 파기 이력 파일과 SHA-256 쌍을 지정하세요.')
    _directory(archive.parent)
    expected = _regular(archive)
    previous = _directory(compare_data_root) if compare_data_root is not None else None
    with ExitStack() as stack:
        stream = stack.enter_context(archive.open("rb"))
        if not os.path.samestat(expected, os.fstat(stream.fileno())):
            raise ValueError("snapshot changed while opening")
        if sha256 is not None:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
            if not re.fullmatch('[a-fA-F0-9]{64}', sha256) or digest.hexdigest() != sha256.lower():
                raise SnapshotCheckError('backup_digest_mismatch', '별도로 보관한 SHA-256과 백업 파일이 일치하지 않습니다.')
            stream.seek(0)
        source = stack.enter_context(tarfile.open(fileobj=stream, mode='r:gz'))
        seen = set()
        total = 0
        for item in source:
            name = PurePosixPath(item.name)
            if (not (item.isfile() or item.isdir()) or name.is_absolute() or '..' in name.parts or '\\' in item.name
                    or str(name) != item.name or not name.parts or item.name in seen or item.size < 0):
                raise ValueError('unsafe or duplicate snapshot entry')
            seen.add(item.name)
            total += item.size
            if len(seen) > MAX_FILES + 1 or total > MAX_BYTES or (item.name == 'manifest.json' and item.size > 128 * 1024 ** 2):
                raise ValueError('snapshot exceeds supported size')
            target = destination / item.name
            if item.isdir():
                target.mkdir(parents=True, exist_ok=True, mode=0o700)
                continue
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with source.extractfile(item) as incoming, target.open('xb') as output:
                shutil.copyfileobj(incoming, output)
            target.chmod(0o600)
    manifest = json.loads((destination / 'manifest.json').read_text())
    if not isinstance(manifest, dict) or manifest.get('schema') != SCHEMA or not isinstance(manifest.get('files'), dict):
        raise ValueError('unsupported snapshot manifest')
    if not isinstance(manifest.get('snapshot_id'), str) or not re.fullmatch(r'\d{8}T\d{6}Z-[0-9a-f]{12}', manifest['snapshot_id']):
        raise ValueError('invalid snapshot identifier')
    if not isinstance(manifest.get('created_at'), str) or not isinstance(manifest.get('release_id'), str):
        raise ValueError('invalid snapshot metadata')
    created = datetime.fromisoformat(manifest['created_at'].replace('Z', '+00:00'))
    if created.tzinfo is None or created > datetime.now(timezone.utc):
        raise ValueError('invalid snapshot creation time')
    directories = manifest.get('directories', [])
    if not isinstance(directories, list) or any(not isinstance(d, str) or not (d in {'data','config'} or d.startswith(('data/','config/'))) for d in directories):
        raise ValueError('invalid directory inventory')
    if seen != {'manifest.json', *manifest['files'], *directories}:
        raise ValueError('snapshot inventory mismatch')
    for rel, expected in manifest['files'].items():
        if not rel.startswith(('data/', 'config/')):
            raise ValueError('unsupported snapshot path')
        path = destination / rel
        if (not isinstance(expected, dict) or set(expected) != {'sha256','size','executable'}
                or not isinstance(expected['executable'], bool) or not isinstance(expected['size'], int)
                or not isinstance(expected['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', expected['sha256'])):
            raise ValueError('invalid file manifest')
        if path.stat().st_size != expected['size'] or _hash(path) != expected['sha256']:
            raise ValueError('snapshot content checksum mismatch')
        if expected.get('executable') is True:
            path.chmod(0o700)
    databases = manifest.get('databases')
    if not isinstance(databases, list) or 'data/state.sqlite3' not in databases:
        raise ValueError('snapshot platform database missing')
    for rel in databases:
        if rel not in manifest['files'] or not rel.startswith('data/'):
            raise ValueError('snapshot database inventory mismatch')
        with closing(sqlite3.connect((destination / rel).as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            _database_check(db)
    checks = inspect_snapshot(destination / 'data', manifest, previous,
                              closure_history=closure_history, closure_sha256=closure_sha256)
    checks['external_digest_checked'] = sha256 is not None
    return manifest, checks


def verify_snapshot(archive, *, sha256=None):
    archive = Path(archive).absolute()
    with tempfile.TemporaryDirectory(prefix='.verify-', dir=archive.parent) as temporary:
        manifest, checks = _unpack(archive, Path(temporary), sha256=sha256)
    return {**{key: manifest[key] for key in ('schema', 'snapshot_id', 'created_at', 'source_root', 'release_id')},
            'checks': checks}


def _prepare_restore(archive, stage, **options):
    from .restore_identity import check_identities

    manifest, checks = _unpack(archive, stage, **options)
    previous = options.get('compare_data_root')
    counters = check_identities(stage / 'data', _directory(previous) if previous is not None else None)
    checks['identity_history_compared'] = previous is not None
    checks['legacy_roster_omitted'] = _omit_legacy_roster(stage, manifest)
    _expire_restored_sessions(stage / 'data', counters)
    return manifest, checks


def rehearse_restore(archive, *, sha256, compare_data_root=None, closure_history=None, closure_sha256=None):
    """Inspect a private throwaway restore without running services or returning user data."""
    if not sha256:
        raise ValueError('expected archive SHA-256 required')
    archive = Path(archive).absolute()
    with tempfile.TemporaryDirectory(prefix='.rehearse-') as temporary:
        stage = Path(temporary).resolve()
        manifest, checks = _prepare_restore(archive, stage, sha256=sha256, compare_data_root=compare_data_root,
                                            closure_history=closure_history, closure_sha256=closure_sha256)
        counts = None
        if checks['submission_history_compared']:
            from .restore_counts import matching_counts
            with _offline(stage / 'data' / 'state.sqlite3') as db:
                counts = matching_counts(db)
    return {'offline_checks_passed': True, 'restored': False, 'services_started': False, 'checks': checks,
            'submission_comparison': counts,
            'snapshot_id': manifest['snapshot_id'], 'access_review_required': compare_data_root is None,
            'access_review_confirmed': False}


def _expire_restored_sessions(root, counters):
    """Invalidate transient access only in the private copy before it can be served."""
    now = _now()
    for database in (root / 'state.sqlite3', root / 'instructor-identities.sqlite3'):
        if not database.exists():
            continue
        with closing(sqlite3.connect(database.as_uri() + '?mode=rw', uri=True)) as db, db:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA foreign_keys=ON')
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if database.name == 'instructor-identities.sqlite3':
                from .restore_identity import expire_pending
                expire_pending(db, counters)
                if 'instructor_browser_sessions' in tables:
                    db.execute('DELETE FROM instructor_browser_sessions')
            else:
                for table in ('platform_sessions', 'platform_token_families'):
                    if table in tables:
                        db.execute(f'UPDATE {table} SET revoked_at=?, updated_at=? WHERE revoked_at IS NULL', (now, now))
                if 'platform_refresh_tokens' in tables:
                    db.execute("UPDATE platform_refresh_tokens SET state='revoked' WHERE state='active'")
                if 'device_authorizations' in tables:
                    db.execute("UPDATE device_authorizations SET state='denied', denied_at=?, updated_at=? "
                               "WHERE state IN ('pending', 'approved')", (now, now))
                for table in ('platform_student_activations', 'platform_assignment_grants'):
                    if table in tables:
                        db.execute(f"UPDATE {table} SET state='revoked', revoked_at=?, updated_at=? WHERE state='issued'",
                                   (now, now))
                if 'student_membership_tokens' in tables:
                    db.execute("UPDATE student_membership_tokens SET used_at=? WHERE used_at IS NULL", (now,))
            _database_check(db)


def _replacement_portal(stage, target):
    """Carry over only explicitly enabled, active classes. Keep the new host's settings."""
    from .pilot_config import load_pilot_config

    pilot = target.parent / 'pilot.csv'
    original = _regular(pilot)
    current = load_pilot_config(pilot).values
    if Path(current['data_root']) != target:
        raise SnapshotCheckError('restore_config_root', '새 서버의 데이터 경로와 복원 대상이 다릅니다.')
    previous = load_pilot_config(stage / 'config/pilot.csv').values
    if previous['instructor_rubric_web_enabled'] != current['instructor_rubric_web_enabled']:
        raise SnapshotCheckError('restore_config_changed',
            '이전 서버와 새 서버의 교수자 루브릭 설정이 다릅니다. 같은 옵션으로 설치한 서버에서 복원하세요.')
    allowed = current['instructor_next_course_keys']
    selected = previous['instructor_next_course_keys'] if previous['instructor_next_results_enabled'] else ()
    with closing(sqlite3.connect((stage / 'data/state.sqlite3').as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        active = {key for key, in db.execute("SELECT course_key FROM admin_courses WHERE status='active'")}
    courses = [key for key in selected if key in active and (not allowed or key in allowed)]
    scope = {'instructor_next_results_enabled', 'instructor_next_course_keys'}
    candidate = stage / 'portal.csv'
    with pilot.open(encoding='utf-8-sig', newline='') as src, candidate.open('x', encoding='utf-8', newline='') as out:
        writer = csv.writer(out, lineterminator='\n')
        writer.writerows(row for row in csv.reader(src) if not row or row[0].strip() not in scope)
        writer.writerow(('instructor_next_results_enabled', 'true' if courses else 'false'))
        if courses:
            writer.writerow(('instructor_next_course_keys', ';'.join(courses)))
    candidate.chmod(0o600)
    updated = dict(load_pilot_config(candidate).values)
    # The candidate is validated in the private stage, where data_root is relative.
    if Path(updated['data_root']) != stage / 'data':
        raise SnapshotCheckError('restore_config_root', '새 서버의 설치 설정을 확인하세요.')
    updated['data_root'] = current['data_root']
    if updated != {**current, 'instructor_next_results_enabled': bool(courses),
                   'instructor_next_course_keys': tuple(courses)}:
        raise SnapshotCheckError('restore_config_changed', '분반 허용 범위를 제외한 변경은 적용할 수 없습니다.')
    return pilot, original, candidate, len(courses)


def restore_snapshot(archive, target, *, sha256=None, compare_data_root=None, closure_history=None, closure_sha256=None,
                     installation_release=None, confirm_external_closure_review=False, confirm_access_review=None):
    """Restore on a replacement host at the original path; never edit receipts."""
    archive = Path(archive).absolute()
    target = Path(target).absolute()
    _directory(target.parent)
    if installation_release is not None:
        if not installation_release or not sha256 or (compare_data_root is None and closure_history is None):
            raise ValueError('replacement installation requires a verified release, digest and closure comparison')
        _directory(target)
        if any(target.iterdir()):
            raise ValueError('replacement installation requires an empty data directory')
    elif os.path.lexists(target):
        raise ValueError('restore target must not exist; preserve the previous installation first')
    with tempfile.TemporaryDirectory(prefix='.restore-', dir=target.parent) as temporary:
        stage = Path(temporary)
        manifest, checks = _prepare_restore(archive, stage, sha256=sha256, compare_data_root=compare_data_root,
                                            closure_history=closure_history, closure_sha256=closure_sha256)
        # Bind a manual attestation to this exact verified stage. Do not count it
        # as a successful automated comparison or let it skip any prior check.
        if str(target) != manifest.get('source_root'):
            raise ValueError('immutable receipts require restoring the original absolute data_root')
        manual = compare_data_root is None
        if (type(confirm_external_closure_review) is not bool
                or confirm_external_closure_review and (not manual or closure_history is not None)
                or not manual and confirm_access_review is not None):
            raise SnapshotCheckError('access_review_arguments',
                                     '최신 데이터 사본과 대조할 때는 수동 확인 옵션을 사용하지 마세요.')
        if not checks['external_digest_checked']:
            raise SnapshotCheckError('backup_digest_required', '복원 전에 별도 보관한 백업 SHA-256을 대조하세요.')
        if manual:
            if closure_history is None and not confirm_external_closure_review:
                raise SnapshotCheckError('closure_history_required',
                                         '최신 데이터 사본 또는 수업 파기 이력 검토가 필요합니다.')
            if not confirm_access_review:
                raise SnapshotCheckError('access_review_required',
                    '백업 검사값으로 rehearse-restore를 실행하세요. 최신 별도 기록으로 교수자 권한·인증 수단, '
                    '수강·동의, 공식 제출 이력·점수, 루브릭 기준·승인·평가 기록, 공개를 철회한 성적과 학생별 자료, 좌석 토큰·정리 정책, '
                    'IDE 작업 저장본과 확장 승인·철회 이력을 직접 대조한 뒤 '
                    '--confirm-access-review에 '
                    '해당 시험 결과의 snapshot_id를 지정하세요. 대조할 수 없으면 복원을 중지하세요.')
            if confirm_access_review != manifest['snapshot_id']:
                raise SnapshotCheckError('access_review_mismatch',
                    '확인한 백업과 복원할 백업이 다릅니다. 같은 백업으로 복원 시험과 권한 검토를 다시 진행하세요.')
        if installation_release is not None:
            if installation_release != manifest['release_id']:
                raise SnapshotCheckError('restore_release_mismatch', '백업을 생성한 서버와 동일한 설치본과 기관 ID를 사용하세요.')
            pilot, original, candidate, count = _replacement_portal(stage, target)
        config_target = target.parent / (target.name + '.restored-config-' + manifest['snapshot_id'])
        has_config = (stage / 'config').exists()
        if has_config and os.path.lexists(config_target):
            raise ValueError('restored configuration destination already exists')
        # Restored credentials and sessions have changed. Require the new installation's own backup.
        record_backup_status(stage / 'data', 'restored', snapshot_id=manifest['snapshot_id'], snapshot_time=manifest['created_at'])
        # Directory rename is on the same filesystem and leaves no half-restored root.
        if has_config:
            os.rename(stage / 'config', config_target)
        try:
            os.rename(stage / 'data', target)
            if installation_release is not None:
                try:
                    # Replace only after both trees are ready. A concurrent operator
                    # edit or a failed write leaves the empty installation retryable.
                    now = _regular(pilot)
                    if not os.path.samestat(original, now) or original.st_mtime_ns != now.st_mtime_ns:
                        raise SnapshotCheckError('restore_config_changed', '복원 중 설치 설정이 변경되었습니다.')
                    os.replace(candidate, pilot)
                except (OSError, ValueError):
                    os.rename(target, stage / 'data')
                    target.mkdir(mode=0o700)
                    raise
        except (OSError, ValueError):
            if has_config:
                os.rename(config_target, stage / 'config')
            raise
    return {'restored': True, 'snapshot_id': manifest['snapshot_id'], 'data_root': str(target),
            'access_review_required': compare_data_root is None, 'access_review_confirmed': manual,
            **({'warning': '권한 검토는 담당자가 직접 확인했습니다. 최신 데이터 사본과 자동 대조하지 않았습니다. '
                           '서비스 재개 전 공식 제출·점수, 성적·학생별 자료 공개 철회, 권한 회수와 인증 수단 교체가 '
                           '모두 반영됐는지 확인하세요.'} if manual else {}),
            **({'restored_course_count': count} if installation_release is not None else {}),
            'release_id': manifest['release_id'], 'checks': checks,
            'configuration': str(config_target) if has_config else None,
            'activation': 'stopped; verify release, runtime image digests and representative grading before serving'}


def _backup_inventory(directory):
    # Do not silently skip an inaccessible entry. Retained copies count too.
    return {path: _file_stamp(_regular(path)) for path in directory.iterdir()
            if path.name.startswith('autograde-backup-') and path.name.endswith('.tar.gz')}


def prune_snapshots(directory, *, keep=7, apply=False, expect_plan_sha256=None):
    """Retain the newest verified snapshots, including every tie at the cutoff."""
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 2:
        raise ValueError('retain at least two verified snapshots')
    directory = _directory(directory)
    inventory = _backup_inventory(directory)
    candidates = []
    roots = set()
    for path in sorted(inventory):
        result = verify_snapshot(path)
        if path.name != 'autograde-backup-' + result['snapshot_id'] + '.tar.gz':
            raise ValueError('snapshot filename mismatch')
        roots.add(result['source_root'])
        # Filenames only have second resolution and a random suffix. Use the
        # verified, timezone-aware manifest instant, including microseconds.
        created = datetime.fromisoformat(result['created_at'].replace('Z', '+00:00'))
        candidates.append((created, path))
    if len(roots) > 1:
        raise ValueError('retention requires a dedicated backup directory per installation')
    candidates.sort()
    cutoff = candidates[-keep][0] if len(candidates) >= keep else None
    removed = [p for created, p in candidates if cutoff is not None and created < cutoff]
    # A local plan token ties a preview to this set of files and policy. It is
    # not a substitute for the independently stored digest of each backup.
    plan = [keep, [(p.name, created.isoformat(), inventory[p]) for created, p in candidates]]
    digest = hashlib.sha256(json.dumps(plan, separators=(',', ':')).encode()).hexdigest()
    if expect_plan_sha256 is not None and digest != expect_plan_sha256:
        raise SnapshotCheckError('retention_plan_changed', '백업 목록이나 보관 정책이 바뀌었습니다. 삭제 예정 목록을 다시 확인하세요.')
    if _backup_inventory(_directory(directory)) != inventory:
        raise SnapshotCheckError('retention_plan_changed', '검증 중 백업 목록이 바뀌었습니다. 삭제 예정 목록을 다시 확인하세요.')
    if apply:
        for path in removed:
            if _file_stamp(_regular(path)) != inventory[path]:
                raise SnapshotCheckError('retention_plan_changed', '삭제 직전에 백업 파일이 바뀌었습니다. 남은 목록을 다시 확인하세요.')
            path.unlink()
    retained = len(candidates) - len(removed)
    return {'apply': apply, 'retained': retained, 'eligible': [p.name for p in removed],
            'plan_sha256': digest, 'extra_retained_at_cutoff': max(0, retained - keep)}
