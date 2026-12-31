"""Verified submission archive reader. Callers own authorization and size limits."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import stat
import tarfile
import zipfile

from .platform_bundle import BundleStorageError

_CHUNK = 1024 * 1024


def _hash_stream(stream):
    digest, size = hashlib.sha256(), 0
    while chunk := stream.read(_CHUNK):
        digest.update(chunk)
        size += len(chunk)
    return 'sha256:' + digest.hexdigest(), size


def _open_regular(path):
    if Path(path).is_symlink():
        raise BundleStorageError('unsafe file link')
    descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
                         | getattr(os, 'O_CLOEXEC', 0) | getattr(os, 'O_NONBLOCK', 0))
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise BundleStorageError('not a regular file')
        return os.fdopen(descriptor, 'rb')
    except Exception:
        os.close(descriptor)
        raise


class SubmissionArchive:
    def __init__(self, store):
        self.store = store

    def _artifact(self, digest):
        if self.store is None:
            raise BundleStorageError('source storage unavailable')
        try:
            artifact = self.store.get(digest)
        except (ValueError, TypeError):
            raise BundleStorageError('invalid source digest') from None
        if artifact.digest != digest:
            raise BundleStorageError('submission digest mismatch')
        if artifact.metadata.kind != 'submission':
            raise BundleStorageError('not a student submission')
        # BundleStore rejects unsafe members and leaf symlinks. Also reject a
        # replaced intermediate store directory before reopening its archive.
        try:
            artifact.path.relative_to(self.store.root)
        except ValueError:
            raise BundleStorageError('source outside managed storage') from None
        for directory in (artifact.path.parent, *artifact.path.parents):
            if directory.is_symlink():
                raise BundleStorageError('unsafe source directory')
            if directory == self.store.root:
                break
        return artifact

    @contextmanager
    def _archive(self, artifact):
        # Verify the descriptor we actually consume; never extract archive paths.
        with _open_regular(artifact.path) as source:
            digest, size = _hash_stream(source)
            if digest != artifact.digest or size != artifact.compressed_bytes:
                raise BundleStorageError('source changed')
            source.seek(0)
            with tarfile.open(fileobj=source, mode='r:gz') as archive:
                yield archive

    @staticmethod
    def _copy_member(source, entry, target):
        member = source.getmember(entry.path)
        if not member.isfile() or member.size != entry.size:
            raise BundleStorageError('source member changed')
        digest, size = hashlib.sha256(), 0
        with source.extractfile(member) as stream:
            while chunk := stream.read(min(_CHUNK, entry.size - size + 1)):
                size += len(chunk)
                if size > entry.size:
                    raise BundleStorageError('source grew')
                digest.update(chunk)
                target.write(chunk)
        if size != entry.size or 'sha256:' + digest.hexdigest() != entry.sha256:
            raise BundleStorageError('source member changed')

    @staticmethod
    def _zip_info(path, *, directory=False, executable=False):
        info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
        info.create_system = 3
        info.external_attr = ((stat.S_IFDIR | 0o755) if directory else
                              (stat.S_IFREG | (0o755 if executable else 0o644))) << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        return info

    def _write_bundle(self, target, artifact, prefix=''):
        with self._archive(artifact) as source:
            for directory in artifact.metadata.directories:
                target.writestr(self._zip_info(prefix + directory + '/', directory=True), b'')
            for entry in artifact.metadata.files:
                with target.open(self._zip_info(prefix + entry.path, executable=entry.executable), 'w') as output:
                    self._copy_member(source, entry, output)
