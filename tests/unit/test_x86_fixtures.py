"""Only discard synthetic disks created by these tests after their checks pass."""
from contextlib import contextmanager
import os
import stat

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu VM disk fixtures use POSIX", allow_module_level=True)


@contextmanager
def checked_artifact(path):
    """Keep failures for diagnosis and never unlink a replacement or an alias."""
    original = path.lstat()
    if not stat.S_ISREG(original.st_mode) or original.st_nlink != 1:
        raise ValueError("Expected a private test file")
    # Pin the inode across validation, even if a failing test replaces the file.
    with path.open("rb") as stream:
        if not os.path.samestat(original, os.fstat(stream.fileno())):
            raise ValueError("Test file changed")
        yield
        current = path.lstat()
        if not os.path.samestat(original, current) or current.st_nlink != 1:
            raise ValueError("Test file changed")
        path.unlink()


@contextmanager
def report_disk(home, payloads):
    """Match the VM's 4 MiB block layout, leaving unused blocks sparse."""
    path = home / "report.raw"
    with path.open("xb") as disk:
        disk.truncate(4 << 20)
        disk.write(b"1798312299\n")
        for slot, payload in enumerate(payloads, 1):
            disk.seek(slot << 20)
            disk.write(payload)
    with checked_artifact(path):
        yield


def test_only_the_verified_disk_is_removed(tmp_path):
    other = tmp_path / "guest.log"
    other.write_bytes(b"log")
    disk = tmp_path / "report.raw"
    with report_disk(tmp_path, [b"one", b"two"]):
        assert disk.stat().st_size == 4 << 20
        with disk.open("rb") as stream:
            assert stream.read(12) == b"1798312299\n\0"
            for slot, expected in enumerate((b"one", b"two"), 1):
                stream.seek((slot << 20) - 1)
                assert stream.read(5) == b"\0" + expected + b"\0"
    assert not disk.exists() and other.read_bytes() == b"log"


def test_failed_check_and_replaced_file_are_preserved(tmp_path):
    path = tmp_path / "fixture"
    path.write_bytes(b"first")
    with pytest.raises(ValueError):
        with checked_artifact(path):
            raise ValueError("test failed")
    assert path.read_bytes() == b"first"
    with pytest.raises(ValueError, match="Test file changed"):
        with checked_artifact(path):
            path.rename(tmp_path / "original")
            path.write_bytes(b"second")
    assert path.read_bytes() == b"second"


def test_never_unlink_an_alias(tmp_path):
    path = tmp_path / "fixture"
    path.write_bytes(b"synthetic")
    alias = tmp_path / "alias"
    alias.symlink_to(path)
    with pytest.raises(ValueError, match="private test file"):
        with checked_artifact(alias):
            pytest.fail("unexpected alias")
    with pytest.raises(ValueError, match="Test file changed"):
        with checked_artifact(path):
            (tmp_path / "hardlink").hardlink_to(path)
    assert alias.is_symlink() and path.read_bytes() == b"synthetic"
