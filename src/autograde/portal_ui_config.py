"""Read and edit the per-section Next.js results opt-in for this installation.

Return paths to the local CLI for recovery only. Web callers must authorize
their section, pass the reviewed revision and return only public status fields.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
import csv
import hashlib
import io
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile

from .pilot_config import MAX_PILOT_CONFIG_BYTES, PilotConfig, load_pilot_config


_CHANGED = "설정 파일이 변경되었습니다. 다시 확인하고 실행하세요."


def _read(stream, info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_PILOT_CONFIG_BYTES:
        raise ValueError("설정 파일은 64 KiB 이하의 단일 일반 파일이어야 합니다.")
    stream.seek(0)
    raw = stream.read(MAX_PILOT_CONFIG_BYTES + 1)
    if len(raw) != info.st_size:
        raise ValueError(_CHANGED)
    return raw


def _check(source, stream, info, raw):
    """Detect replacement, in-place edits, hard links and changed permissions."""
    try:
        current = source.lstat()
    except OSError as exc:
        raise ValueError(_CHANGED) from exc
    if (not os.path.samestat(info, current) or any(parent.is_symlink() for parent in source.parents)
            or info.st_mode != current.st_mode
            or info.st_mtime_ns != current.st_mtime_ns or info.st_ctime_ns != current.st_ctime_ns
            or info.st_size != current.st_size or current.st_nlink != 1
            or _read(stream, current) != raw):
        raise ValueError(_CHANGED)


@contextmanager
def _open_config(path, *, writing=False, expected_revision=None):
    # Check before opening so that a FIFO or linked file is never read.
    source = Path(os.path.abspath(Path(path).expanduser()))
    try:
        before = source.lstat()
    except OSError as exc:
        raise ValueError("설정 파일을 열 수 없습니다.") from exc
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or any(parent.is_symlink() for parent in source.parents)):
        raise ValueError("설정 파일에는 심볼릭 링크나 하드 링크를 사용할 수 없습니다.")
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_BINARY", 0))
    # No persistent lock file. Fail promptly if another operator is editing
    # the same file, especially while an instructor holds a DB transaction.
    with os.fdopen(os.open(source, flags), "rb", buffering=0) as stream:
        if writing and os.name == "posix":
            import fcntl
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError(_CHANGED) from exc
        info = os.fstat(stream.fileno())
        if not os.path.samestat(before, info):
            raise ValueError(_CHANGED)
        raw = _read(stream, info)
        revision = hashlib.sha256(raw).hexdigest()
        if expected_revision is not None and expected_revision != revision:
            raise ValueError(_CHANGED)
        original = load_pilot_config(source)
        _check(source, stream, info, raw)
        yield original, revision, stream, info, raw


def snapshot(path: str | Path) -> tuple[PilotConfig, str]:
    """Return the validated installation config and SHA-256 of its exact CSV."""
    with _open_config(path) as (config, revision, *_):
        return config, revision


def catalog(config):
    """Read only course metadata from this installation. Never bootstrap an empty database."""
    from autograde.settings import AppPaths
    path = AppPaths.from_value(config.values['data_root']).database
    if path.is_symlink() or not path.is_file() or path.parent.is_symlink():
        raise ValueError('수업 DB가 없습니다. 서버를 시작한 뒤 교수자 화면에서 분반을 등록하세요.')
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            return {row['course_key']: dict(row) for row in db.execute(
                'SELECT course_key,code,name,year,semester,section,status FROM admin_courses '
                'ORDER BY year DESC,semester DESC,code,section,course_key')}
    except sqlite3.Error as exc:
        raise ValueError('수업 목록을 읽지 못했습니다. 설치 경로와 서버 초기화 상태를 확인하세요.') from exc


def list_courses(path, *, catalog_reader=None):
    config, _ = snapshot(path)
    current = config.values['instructor_next_course_keys']
    enabled = config.values['instructor_next_results_enabled']
    courses = (catalog if catalog_reader is None else catalog_reader)(config)
    return {'applied': False, 'enabled': enabled,
            'courses': [{**row, 'next_results': enabled and key in current} for key, row in courses.items()],
            'unknown_keys': [key for key in current if key not in courses],
            'note': '수업이 없으면 /instructor에서 수업을 먼저 만드세요. --enable에는 course_key를 사용하세요.'}


def _selection(original, courses, action, catalog_reader):
    source = original.source
    requested = () if isinstance(courses, str) else tuple(courses)
    if not 1 <= len(requested) <= 100 or any(
        not isinstance(key, str) or not re.fullmatch(r'[a-z0-9_-]{1,96}', key) for key in requested
    ) or len(set(requested)) != len(requested):
        raise ValueError('실제 course_key를 중복 없이 지정하세요 (최대 100개).')
    active = original.values['instructor_next_results_enabled']
    previous = original.values['instructor_next_course_keys']
    if action == 'enable':
        rows = catalog_reader(original)
        if any(key not in rows or rows[key]['status'] != 'active' for key in requested):
            raise ValueError('--list로 분반 키와 운영 상태를 확인하세요. 운영 중인 분반만 추가할 수 있습니다.')
        # Explicitly disabled configurations sometimes retain dormant keys. Do not reactivate them.
        courses = tuple(dict.fromkeys((previous if active else ()) + requested))
    elif action == 'disable':
        if not set(requested) <= set(previous):
            raise ValueError('설정에 없는 분반 키입니다. --list로 확인하세요.')
        courses = tuple(key for key in previous if key not in requested)
    elif action == 'replace':
        courses = requested
    else:
        raise ValueError('알 수 없는 분반 설정 작업입니다.')
    if len(courses) > 100:
        raise ValueError('허용할 분반은 최대 100개입니다.')
    if not original.values['instructor_assignment_web_enabled'] or not {'web_port', 'web_public_base_url'} <= original.values.keys():
        raise ValueError('교수자 웹과 web_port·web_public_base_url을 먼저 설정하세요.')
    enabled = bool(courses) and (active or action != 'disable')
    changes = {'instructor_next_results_enabled': 'true' if enabled else 'false',
               'instructor_next_course_keys': ';'.join(courses) or None}
    result = {'applied': False, 'config': str(source), 'changes': changes,
              'previous': list(previous), 'action': action,
              'note': '담당 수업 권한은 유지됩니다. Next.js 실행과 Nginx /app 연결은 별도입니다.'}
    return result, enabled, courses


def _render(raw, changes):
    # Preserve unrelated rows byte-for-byte, including UTF-8 BOM and quoting.
    lines = io.StringIO(raw.decode("utf-8-sig"), newline="").readlines()
    reader = csv.reader(lines, strict=True)
    endings = lines[0][len(lines[0].rstrip("\r\n")):]
    pending = changes.copy()
    parts = []
    start = 0
    for key, _ in reader:
        if key not in pending:
            parts.extend(lines[start:reader.line_num])
        else:
            value = pending.pop(key)
            if value is not None:
                # Only validated [a-z0-9_-] keys, semicolons and booleans.
                parts.append(f"{key},{value}{endings}")
        start = reader.line_num
    for key, value in pending.items():
        if value is not None:
            if not parts[-1].endswith(("\n", "\r")):
                parts.append(endings)
            parts.append(f"{key},{value}{endings}")
    return "".join(parts).encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")


def _persist(stream, data):
    stream.write(data)
    stream.flush()
    os.fsync(stream.fileno())


def _backup(source, raw):
    with tempfile.NamedTemporaryFile(dir=source.parent, prefix=source.name + ".ui-backup-", delete=False) as backup:
        try:
            _persist(backup, raw)
        except OSError:
            backup.close()
            Path(backup.name).unlink(missing_ok=True)
            raise
        return backup.name


def configure(path, courses, *, apply=False, action="replace", expected_revision=None, catalog_reader=None):
    """Preview or apply a reviewed change. The web can supply its locked catalog."""
    with _open_config(path, writing=apply, expected_revision=expected_revision) as opened:
        original, _, stream, info, raw = opened
        source = original.source
        reader = catalog if catalog_reader is None else catalog_reader
        result, enabled, keys = _selection(original, courses, action, reader)
        _check(source, stream, info, raw)
        expected = dict(original.values, instructor_next_results_enabled=enabled, instructor_next_course_keys=keys)
        if original.values == expected:
            return {**result, "unchanged": True}
        payload = _render(raw, result["changes"])
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=source.parent, prefix=".portal-ui-", suffix=".csv", delete=False
            ) as candidate:
                temporary = Path(candidate.name)
                _persist(candidate, payload)
                staged = os.fstat(candidate.fileno())
                # The same parent resolves relative data paths identically.
                # Validate the full set of settings, including both intended changes.
                if load_pilot_config(temporary).values != expected:
                    raise ValueError("새 화면 외의 설정이 변경되어 적용하지 않았습니다.")
                _check(source, stream, info, raw)
                if not apply:
                    return result
                result["backup"] = _backup(source, raw)
                _check(temporary, candidate, staged, payload)
                _check(source, stream, info, raw)
                if os.name == "posix":
                    os.fchmod(candidate.fileno(), stat.S_IMODE(info.st_mode) & 0o777)
                if os.name == "nt":
                    # Windows disallows replacing files held open by this process.
                    candidate.close()
                    stream.close()
                os.replace(temporary, source)
                temporary = None
                return {**result, "applied": True}
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
