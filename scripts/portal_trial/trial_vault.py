"""One encrypted, opt-in instructor archive. No credentials, settings or recovery key on disk."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import stat
from struct import Struct
from typing import NamedTuple


class VaultError(RuntimeError):
    """A fixed-text error. Never include the path, key or contents."""


_SLOT = "current.agrec"
_STAGE = ".current.agrec.writing"
_MAX = 64 << 20
_MAGIC = b"AGREC\x00\x01\x00"
_HEADER = Struct(">8s16s12s")  # version, random scrypt salt, AES-GCM nonce
_TAG = 16
_LIMIT = _HEADER.size + _MAX + _TAG


def _check(ok):
    if not ok:
        raise VaultError("교수자 복구본과 저장 폴더를 확인하세요.")


@contextmanager
def _guard():
    try:
        yield
    except VaultError:
        raise
    except Exception:
        raise VaultError("복구 암호, 저장 공간과 파일 상태를 확인하세요.") from None


class _Stamp(NamedTuple):
    device: int
    inode: int
    size: int
    mtime_ns: int
    ctime_ns: int


class _Key:
    __slots__ = ("salt", "cipher", "stamp")

    def __init__(self, password, salt, stamp):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

        _check(type(password) is str and 10 <= len(password) <= 128 and password.strip())
        # Version 1 has fixed parameters. Never take memory or CPU limits from a file.
        kdf = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1)
        self.cipher = AESGCM(kdf.derive(password.encode("utf-8")))
        self.salt = salt
        self.stamp = stamp


def _stamp(info, *, staging=False):
    _check(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_nlink == 1
           and stat.S_IMODE(info.st_mode) == 0o600 and info.st_size <= _LIMIT)
    _check(staging or info.st_size > _HEADER.size + _TAG)
    return _Stamp(info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _status(directory, name=_SLOT):
    try:
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return None
    return _stamp(info, staging=name == _STAGE)


@contextmanager
def _read(directory, name, stamp):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        _check(_stamp(os.fstat(fd), staging=name == _STAGE) == stamp)
        yield stream


def _clear_interrupted(directory):
    # Only our exact reserved name, under the exclusive directory lock. Do
    # not unlink an arbitrary file, link, or a replacement seen during cleanup.
    stamp = _status(directory, _STAGE)
    if stamp is None:
        return
    with _read(directory, _STAGE, stamp) as stream:
        _check(stream.read(len(_MAGIC)) == _MAGIC[:stamp.size])
    _check(_status(directory, _STAGE) == stamp)
    os.unlink(_STAGE, dir_fd=directory)


def _write(directory, parts):
    fd = os.open(_STAGE, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600, dir_fd=directory)
    with os.fdopen(fd, "wb") as stream:
        _stamp(os.fstat(fd), staging=True)
        for part in parts:
            _check(stream.write(part) == len(part))
        stream.flush()
        os.fsync(fd)
        stamp = _stamp(os.fstat(fd))
    _check(_status(directory, _STAGE) == stamp)
    return stamp


def _replace(directory, staged, previous):
    _check(_status(directory) == previous)
    _check(_status(directory, _STAGE) == staged)
    os.replace(_STAGE, _SLOT, src_dir_fd=directory, dst_dir_fd=directory)


def _publish(directory, staged, previous, old):
    # Keep the old encrypted inode open until the directory change is durable.
    _replace(directory, staged, previous)
    current = _status(directory)
    _check(current and current[:3] == staged[:3])
    try:
        os.fsync(directory)
    except OSError:
        # On a late directory sync failure restore the previous ciphertext
        # from its descriptor. Do not clobber an intervening replacement.
        if old is None:
            _check(_status(directory) == current)
            os.unlink(_SLOT, dir_fd=directory)
        else:
            old.seek(0)
            backup = _write(directory, iter(lambda: old.read(1 << 20), b""))
            _check(backup.size == previous.size)
            _replace(directory, backup, current)
        raise
    return current


class Vault:
    """File operations serialize across instances. Only the controller decides when to persist."""

    def __init__(self, folder: Path):
        _check(isinstance(folder, Path) and folder.is_absolute() and len(folder.parts) > 1
               and ".." not in folder.parts)
        self.folder = folder

    def _same_directory(self, fd):
        info = os.fstat(fd)
        _check(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700
               and self.folder.resolve(strict=True) == self.folder
               and os.path.samestat(info, self.folder.lstat()))

    @contextmanager
    def _locked(self, *, create=False):
        import fcntl

        # Open every directory without following links, including ancestors.
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open(self.folder.anchor, flags)
        try:
            for part in self.folder.parts[1:-1]:
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
            if create:
                try:
                    os.mkdir(self.folder.name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                else:
                    os.fsync(fd)
            try:
                child = os.open(self.folder.name, flags, dir_fd=fd)
            except FileNotFoundError:
                _check(not create)
                yield None
                return
            os.close(fd)
            fd = child
            self._same_directory(fd)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._same_directory(fd)
            yield fd
        finally:
            os.close(fd)

    def status(self):
        with _guard(), self._locked() as directory:
            return None if directory is None else _status(directory)

    @staticmethod
    def create(password: str):
        with _guard():
            return _Key(password, os.urandom(16), None)

    def unlock(self, password: str, stamp):
        return self._decrypt(stamp, lambda salt: _Key(password, salt, stamp))

    def read(self, key, stamp):
        """Authenticate a confirmed preview once more without caching plaintext."""
        return self._decrypt(stamp, lambda salt: key)[1]

    def _decrypt(self, stamp, key_for):
        with _guard(), self._locked() as directory:
            _check(directory is not None and type(stamp) is _Stamp and _status(directory) == stamp)
            with _read(directory, _SLOT, stamp) as stream:
                header = stream.read(_HEADER.size)
                magic, salt, nonce = _HEADER.unpack(header)
                _check(magic == _MAGIC)
                key = key_for(salt)
                _check(type(key) is _Key and key.stamp == stamp and key.salt == salt)
                data = stream.read(stamp.size - len(header) + 1)
                _check(len(data) == stamp.size - len(header))
                plaintext = key.cipher.decrypt(nonce, data, header)
                self._same_directory(directory)
                _check(_status(directory) == stamp)
                return key, plaintext

    def save(self, key, plaintext_zip: bytes, expected_stamp):
        with _guard():
            _check(type(key) is _Key and (expected_stamp is None or type(expected_stamp) is _Stamp)
                   and key.stamp == expected_stamp and type(plaintext_zip) is bytes and 0 < len(plaintext_zip) <= _MAX)
            nonce = os.urandom(12)
            header = _HEADER.pack(_MAGIC, key.salt, nonce)
            ciphertext = key.cipher.encrypt(nonce, plaintext_zip, header)
            with self._locked(create=expected_stamp is None) as directory:
                _check(directory is not None and _status(directory) == expected_stamp)
                _clear_interrupted(directory)
                try:
                    staged = _write(directory, (header, ciphertext))
                    self._same_directory(directory)
                    if expected_stamp is None:
                        current = _publish(directory, staged, None, None)
                    else:
                        with _read(directory, _SLOT, expected_stamp) as old:
                            current = _publish(directory, staged, expected_stamp, old)
                except Exception:
                    _clear_interrupted(directory)
                    raise
                key.stamp = current
                return current

    def delete(self, expected_stamp):
        """Call only after authenticating this exact version in the controller."""
        with _guard(), self._locked() as directory:
            _check(directory is not None and type(expected_stamp) is _Stamp and _status(directory) == expected_stamp)
            _clear_interrupted(directory)
            self._same_directory(directory)
            _check(_status(directory) == expected_stamp)
            os.unlink(_SLOT, dir_fd=directory)
            os.fsync(directory)
