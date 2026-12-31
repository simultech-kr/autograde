"""Non-destructive export checks and the actual download staging lifecycle."""
import errno
import os
from pathlib import Path
import time
import zipfile

import pytest

from autograde import instructor_export_cache as cache
from autograde.instructor_submission_downloads import (
    InstructorExportCacheError, InstructorSubmissionDownloads as Downloads,
)


@pytest.fixture
def root(tmp_path):
    folder = tmp_path.resolve() / 'store' / 'cache' / 'instructor-submission-downloads'
    folder.parent.mkdir(parents=True)
    return folder


def check_error(root, code):
    with pytest.raises(InstructorExportCacheError) as failure:
        Downloads.check_cache(root)
    assert failure.value.code == 'export_cache_' + code
    assert str(root.parent) not in str(failure.value)


def test_new_install_probe_reopens_zip_and_does_not_create_cache(root, monkeypatch):
    read = zipfile.ZipFile.read
    observed = []

    def observe(self, *args, **kwargs):
        content = read(self, *args, **kwargs)
        observed.append((Path(self.filename), content))
        return content

    monkeypatch.setattr(zipfile.ZipFile, 'read', observe)
    Downloads.check_cache(root)
    assert len(observed) == 1
    name, body = observed[0]
    assert name.parent.parent == root.parent and name.suffix == '.zip' and body == b'autograde'
    assert not list(root.parent.iterdir())
    assert not (root.parent.parent / '.privacy-files.lock').exists()


def test_probe_never_refreshes_reads_or_evicts_files_even_when_full(root, monkeypatch):
    root.mkdir(mode=0o750)
    monkeypatch.setattr(Downloads, 'MAX_CACHE_FILES', 1)
    entry = root / ('f' * 64 + '.zip')
    entry.write_bytes(b'private code')
    (root / '.building-something').touch()
    (root / '.lock').touch()
    original = root.stat().st_mode
    before = {p: p.stat() for p in root.iterdir()}
    check_error(root, 'busy')
    old = time.time() - Downloads.CACHE_GRACE_SECONDS - 1
    os.utime(entry, (old, old))
    before[entry] = entry.stat()
    Downloads.check_cache(root)
    assert set(before) == set(root.iterdir())
    for path, info in before.items():
        assert (path.stat().st_mtime_ns, path.stat().st_atime_ns) == (info.st_mtime_ns, info.st_atime_ns)
    assert root.stat().st_mode == original and entry.read_bytes() == b'private code'
    monkeypatch.setattr(Downloads, 'MAX_CACHE_BYTES', 5)
    check_error(root, 'busy')


@pytest.mark.parametrize('where', ['ancestor', 'root', 'lock', 'privacy', 'cached', 'hardlink', 'file'])
def test_probe_rejects_links_and_non_directory_without_touching_target(root, tmp_path, where):
    outside = tmp_path / 'not-a-cache'
    outside.mkdir()
    data = outside / 'secret'
    data.write_bytes(b'private')
    if where == 'ancestor':
        alias = tmp_path / 'alias'
        alias.symlink_to(root.parent.parent, target_is_directory=True)
        root = alias / 'cache' / root.name
    elif where == 'root':
        root.symlink_to(outside, target_is_directory=True)
    elif where == 'file':
        root.touch()
    else:
        root.mkdir()
        if where == 'hardlink':
            (root / '.lock').hardlink_to(data)
        else:
            path = {'lock': root / '.lock', 'privacy': root.parent.parent / '.privacy-files.lock',
                    'cached': root / ('a' * 64 + '.bin')}[where]
            path.symlink_to(data)
    check_error(root, 'path')
    assert list(outside.iterdir()) == [data] and data.read_bytes() == b'private'


@pytest.mark.parametrize('number, code', [(errno.EROFS, 'permissions'), (errno.EACCES, 'permissions'),
                                          (errno.ENOSPC, 'space'), (errno.EDQUOT, 'space'),
                                          (errno.EIO, 'unavailable')])
def test_failed_probe_removes_scratch_and_truncates_internal_details(root, number, code, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError(number, 'internal-error', str(root.parent))

    with monkeypatch.context() as m:
        m.setattr(cache.os, 'replace', fail)
        check_error(root, code)
    assert not list(root.parent.iterdir())
    Downloads.check_cache(root)


def test_busy_probe_does_not_block_or_remove_staged_files(root):
    with cache.build_export(root, '.zip') as path:
        path.write_bytes(b'working')
        check_error(root, 'busy')
        assert path.read_bytes() == b'working'
    Downloads.check_cache(root)


def test_busy_privacy_lease_does_not_stall_probe(root):
    from autograde.privacy_file_guard import privacy_file_guard
    with privacy_file_guard(root.parent.parent, exclusive=True):
        check_error(root, 'busy')
    Downloads.check_cache(root)


def test_real_download_lock_has_bounded_retry(root, monkeypatch):
    with cache.build_export(root, '.zip'):
        values = iter((1., 1.2, 4.1))
        monkeypatch.setattr(cache, 'time', type('Clock', (), {'monotonic': lambda: next(values),
                                                            'sleep': lambda seconds: None}))
        with pytest.raises(InstructorExportCacheError) as failure, cache.build_export(root, '.zip'):
            pytest.fail('concurrent export entered critical section')
        assert failure.value.code == 'export_cache_busy'


def test_failed_cleanup_releases_lock_and_next_export_reclaims_leftover(root, monkeypatch):
    def fail(*args, **kwargs):
        raise PermissionError(errno.EACCES, 'do not echo this')

    with monkeypatch.context() as m:
        with pytest.raises(InstructorExportCacheError) as failure, cache.build_export(root, '.zip') as staged:
            m.setattr(Path, 'unlink', fail)
        assert failure.value.code == 'export_cache_permissions'
    assert staged.exists()
    Downloads.check_cache(root)
    assert staged.exists()
    with cache.build_export(root, '.zip') as current:
        assert not staged.exists() and current.exists()


def test_submission_read_error_is_not_labeled_storage_failure(root):
    with pytest.raises(PermissionError), cache.build_export(root, '.bin'):
        raise PermissionError(errno.EACCES, 'private', 'source.bin')
    with pytest.raises(InstructorExportCacheError) as failure, cache.build_export(root, '.bin'):
        raise OSError(errno.ENOSPC, 'failed write')
    assert failure.value.code == 'export_cache_space'
    assert not list(root.glob('.building-*'))
