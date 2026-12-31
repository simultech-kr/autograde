"""Private temporary storage shared by instructor downloads and the readiness check."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import errno
import os
from pathlib import Path
import re
import stat
import tempfile
import time
import zipfile

try:
    import fcntl
except ImportError:
    fcntl = None


class InstructorDownloadUnavailable(RuntimeError):
    """An unavailable original or a temporary export failure."""


class InstructorExportCacheError(InstructorDownloadUnavailable):
    """Messages are safe to include in a response without internal paths."""
    messages = {
        'export_cache_path': '제출물 임시 폴더의 경로를 사용할 수 없습니다. 관리자에게 폴더와 잠금 파일의 연결 경로 확인을 요청하세요.',
        'export_cache_permissions': '서버가 제출물 임시 폴더를 사용할 권한이 없습니다. 관리자에게 읽기·쓰기 권한 확인을 요청하세요.',
        'export_cache_space': '서버의 임시 저장 공간이 부족합니다. 관리자에게 공간 확보를 요청한 뒤 다시 시도하세요.',
        'export_cache_busy': '다른 다운로드나 파일 정리가 진행 중이거나 임시 보관 한도에 도달했습니다. 잠시 후 다시 시도하세요.',
        'export_cache_unavailable': '제출물 다운로드 파일을 준비하지 못했습니다. 다시 시도해도 계속되면 관리자에게 임시 저장소 점검을 요청하세요.',
    }

    def __init__(self, code):
        self.code = code if code in self.messages else 'export_cache_unavailable'
        super().__init__(self.messages[self.code])


_SPACE = {errno.ENOSPC, getattr(errno, 'EDQUOT', errno.ENOSPC)}
_BUSY = {errno.EAGAIN, errno.EWOULDBLOCK, errno.EBUSY}


def cache_error(exc):
    if exc.errno in _SPACE:
        return InstructorExportCacheError('export_cache_space')
    if exc.errno in {errno.EACCES, errno.EPERM, errno.EROFS}:
        return InstructorExportCacheError('export_cache_permissions')
    if exc.errno in {errno.ELOOP, errno.ENOTDIR, errno.ENAMETOOLONG, errno.EISDIR}:
        return InstructorExportCacheError('export_cache_path')
    if exc.errno in _BUSY:
        return InstructorExportCacheError('export_cache_busy')
    return InstructorExportCacheError('export_cache_unavailable')


@contextmanager
def cache_operation():
    """Wrap only cache I/O. An unreadable submission must keep its own error."""
    try:
        yield
    except OSError as exc:
        raise cache_error(exc) from None


@contextmanager
def export_privacy_guard(root):
    from .privacy_file_guard import privacy_file_guard
    with ExitStack() as stack:
        with cache_operation():
            stack.enter_context(privacy_file_guard(root))
        yield


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _regular(info):
    if _linked(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise InstructorExportCacheError('export_cache_path')
    return info


def _check_path(root):
    if '..' in root.parts:
        raise InstructorExportCacheError('export_cache_path')
    for directory in (*reversed(root.parents), root):
        try:
            info = directory.lstat()
        except FileNotFoundError:
            return False
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise InstructorExportCacheError('export_cache_path')
    return True


def _acquire(descriptor, *, probe, shared):
    until = time.monotonic() + (0 if probe else 3)
    if fcntl is None:
        import msvcrt
        if not probe and os.fstat(descriptor).st_size == 0:
            os.write(descriptor, b'0')
        os.lseek(descriptor, 0, os.SEEK_SET)
    while True:
        try:
            if fcntl is not None:
                mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
                fcntl.flock(descriptor, mode | fcntl.LOCK_NB)
            else:
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno not in _BUSY and not (fcntl is None and exc.errno == errno.EACCES):
                raise
            if time.monotonic() >= until:
                raise InstructorExportCacheError('export_cache_busy') from None
            time.sleep(0.025)


@contextmanager
def _lock(path, *, probe, shared=False):
    descriptor = None
    try:
        with cache_operation():
            try:
                _regular(path.lstat())
            except FileNotFoundError:
                exists = False
            else:
                exists = True
            if exists or not probe:
                flags = os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
                descriptor = os.open(path, flags if probe else flags | os.O_CREAT, 0o600)
                info = _regular(os.fstat(descriptor))
                if not os.path.samestat(info, path.lstat()):
                    raise InstructorExportCacheError('export_cache_path')
                if shared and hasattr(os, 'getuid') and info.st_uid != os.getuid():
                    raise InstructorExportCacheError('export_cache_permissions')
                _acquire(descriptor, probe=probe, shared=shared)
        yield
    finally:
        # Closing releases the advisory lock even after a failed cleanup.
        if descriptor is not None:
            with cache_operation():
                os.close(descriptor)


def cache_entries(root):
    for candidate in root.iterdir():
        if re.fullmatch(r'[0-9a-f]{64}\.(zip|bin)', candidate.name):
            info = _regular(candidate.lstat())
            yield info.st_mtime, info.st_size, candidate


def cached_file(path):
    try:
        _regular(path.lstat())
    except FileNotFoundError:
        return False
    return True


@contextmanager
def build_export(root, suffix):
    with cache_operation():
        if not _check_path(root):
            root.mkdir(parents=True, exist_ok=True, mode=0o700)
            _check_path(root)
        root.chmod(0o700)
    with _lock(root / '.lock', probe=False):
        with cache_operation():
            for leftover in root.glob('.building-*'):
                if leftover.is_symlink() or leftover.is_file():
                    leftover.unlink()
            handle, name = tempfile.mkstemp(prefix='.building-', suffix=suffix, dir=root)
            os.close(handle)
            temporary = Path(name)
        try:
            yield temporary
        except OSError as exc:
            if exc.errno in _SPACE or exc.filename in (name, temporary):
                raise cache_error(exc) from None
            raise
        finally:
            with cache_operation():
                temporary.unlink(missing_ok=True)


def probe_export(root, *, max_files, max_bytes, grace_seconds):
    """No student reads, cache creation, chmod of existing files, eviction or refresh."""
    root = Path(root).expanduser().absolute()
    with cache_operation():
        exists = _check_path(root)
        with (_lock(root.parent.parent / '.privacy-files.lock', probe=True, shared=True),
              _lock(root / '.lock', probe=True)):
            if exists and hasattr(os, 'getuid') and root.stat().st_uid != os.getuid():
                # Real downloads must be able to set the directory mode to 0700.
                raise InstructorExportCacheError('export_cache_permissions')
            protected = total = 0
            if exists:
                cutoff = time.time() - grace_seconds
                for modified, size, _ in cache_entries(root):
                    if modified > cutoff:
                        protected += 1
                        total += size
            if protected >= max_files:
                raise InstructorExportCacheError('export_cache_busy')
            # Use a private sibling when no export has been requested yet.
            with tempfile.TemporaryDirectory(prefix='.probe-export-', dir=root if exists else root.parent) as folder:
                temporary = Path(folder) / 'sample.tmp'
                published = temporary.with_suffix('.zip')
                with zipfile.ZipFile(temporary, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr('sample.txt', b'autograde')
                if total + temporary.stat().st_size > max_bytes:
                    raise InstructorExportCacheError('export_cache_busy')
                if os.name == 'posix':
                    temporary.chmod(0o400)
                os.replace(temporary, published)
                try:
                    with zipfile.ZipFile(published) as archive:
                        if archive.read('sample.txt') != b'autograde':
                            raise InstructorExportCacheError('export_cache_unavailable')
                except (zipfile.BadZipFile, KeyError):
                    raise InstructorExportCacheError('export_cache_unavailable') from None
