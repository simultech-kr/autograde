"""Exercise real directory descriptors and no-replace publication on temporary files."""
import errno
import os
from types import SimpleNamespace

import pytest

pytest.importorskip("fcntl", reason="Ubuntu uses POSIX descriptor-based operations")
from scripts.portal_installer import vault_storage as s


e = s.e
ID = "a" * 32
SID = "20240102T030405Z-012345abcdef"


def write(path, data):
    path.write_bytes(data)
    path.chmod(0o600)
    return e.digest(data)


def private(parent, name):
    child = parent / name
    child.mkdir(mode=0o700)
    return child


def reject(code="copy"):
    return pytest.raises(e.base.Stop, match="^" + code + "$")


class Sample:
    def __init__(self, tmp):
        self.volume = private(tmp, "mounted")
        self.root = private(tmp, "server")
        self.storage = private(self.volume, "storage")
        self.vault = private(tmp, "local")
        self.archive = self.vault / "generated.tar.gz"
        self.args = self.storage, self.root, ID
        self.snapshot = self.storage / SID
        pin = write(self.archive, b"backup")
        cfg = dict(release=e.RELEASE, edition="standard", cpu="arm64", rubrics=False, configuration="2"*64)
        public = dict.fromkeys(e.review.GROUPS, "1"*64)
        self.doc = dict(version=2, publications=public, transfer=dict(
            schema=1, phase="source", installation=cfg, archive=pin, source_check="3"*64, content="4"*64,
            machine="5"*64, origin="5"*64, counts=dict(receipts=3, results=3, published=1),
            production_approved=False))
        self.ledger = dict(schema="autograde-closure-history-v1", tag="f"*64, events={"a"*64: ["deleted", "c"*64]})
        self.issue()

    def issue(self):
        source = write(self.vault / "source.json", e.reports.encode(self.doc))
        closure = write(self.vault / "closure.json", e.reports.encode(self.ledger))
        data = dict(snapshot_id=SID, created_at="2024-01-02T03:04:05.106Z")
        self.record = e.record("reserve", self.doc, data, source, closure, "5"*64, source)
        self.seal()

    def seal(self):
        self.pin = write(self.vault / "reserve.json", e.reports.encode(self.record))
        self.reserve = dict(ok=True, phase="reserve", report_sha256=self.pin, snapshot_id=SID,
                            archive_sha256=self.record["archive_sha256"], source_sha256=self.record["source_sha256"],
                            closure_sha256=self.record["closure_sha256"])

    def publish(self):
        s.publish(*self.args, self.archive, self.vault, self.reserve)

    def verify(self):
        return s.verify(*self.args, SID, self.pin)


@pytest.fixture
def sample(tmp_path, monkeypatch):
    case = Sample(tmp_path.resolve())
    # Only the synthetic mount is simulated. The VM tests run on different devices.
    monkeypatch.setattr(s, "_separate", lambda root, device: True)
    s.initialize(*case.args)
    return case


def test_missing_mount_never_initializes_on_installation_filesystem(tmp_path):
    sample = Sample(tmp_path.resolve())
    with reject("storage"):
        s.initialize(*sample.args)
    assert not list(sample.storage.iterdir())


def test_initialization_does_not_claim_old_data_or_wrong_media(sample):
    marker = sample.storage / s.MARKER
    assert marker.read_bytes() == f"autograde.vault.v1 {ID}\n".encode("ascii")
    with reject("storage"):
        s.initialize(*sample.args)
    with reject("storage"):
        s.validate(sample.storage, sample.root, "b"*32)
    for value in (None, "a"*31, "a"*33, "A"*32, "../"):
        with reject("storage"):
            s.validate(sample.storage, sample.root, value)
    marker.unlink()
    write(sample.storage / "unrelated", b"leave alone")
    with reject("storage"):
        s.initialize(*sample.args)
    with reject("storage"):
        sample.publish()
    assert {p.name for p in sample.storage.iterdir()} == {"unrelated"}


@pytest.mark.parametrize("mode", ["marker", "open", "directory", "alias", "child", "hardlink", "removed"])
def test_storage_identity_and_rights(sample, mode):
    marker = sample.storage / s.MARKER
    directory = sample.storage
    if mode == "marker":
        marker.chmod(0o644)
    if mode == "open":
        directory.chmod(0o750)
    if mode == "alias":
        directory = sample.root.parent / "alias"
        directory.symlink_to(sample.volume, target_is_directory=True)
        directory /= "storage"
    if mode == "child":
        directory = sample.root / "storage"
        sample.storage.rename(directory)
    if mode == "hardlink":
        os.link(marker, sample.volume / "second")
    if mode == "directory":
        marker.unlink()
        marker.mkdir()
    if mode == "removed":
        marker.unlink()
    with reject("storage"):
        s.validate(directory, sample.root, ID)


def test_marker_replaced_with_identical_copy_and_consumer_errors(sample):
    with reject("storage"), s.mounted(*sample.args):
        marker = sample.storage / s.MARKER
        marker.rename(sample.volume / "old")
        write(marker, (sample.volume / "old").read_bytes())
    with pytest.raises(e.base.Stop, match="^ledger$"), s.mounted(*sample.args):
        raise e.base.Stop("ledger")


def test_complete_readback_survives_loss_of_original_and_rejects_second_copy(sample):
    sample.doc["transfer"]["archive"] = write(sample.archive, b"z" * ((2 << 20) + 3))
    sample.issue()
    sample.publish()
    first = sample.snapshot.stat()
    assert {f.name for f in sample.snapshot.iterdir()} == set(s.LIMITS)
    assert sample.snapshot.stat().st_mode & 0o777 == 0o700
    for file in sample.snapshot.iterdir():
        assert file.stat().st_mode & 0o777 == 0o600 and file.stat().st_nlink == 1
    assert (sample.snapshot / s.ARCHIVE).read_bytes() == sample.archive.read_bytes()
    with reject():
        sample.publish()
    sample.vault.rename(sample.volume / "unavailable")
    assert os.path.samestat(first, sample.snapshot.stat())
    assert sample.verify() == sample.record
    with reject():
        s.verify(*sample.args, SID, "0"*64)
    for name in (None, ".", "../", ".pending-123", SID + "/../" + SID, "20241302T030405Z-012345abcdef"):
        with reject():
            s.verify(*sample.args, name, sample.pin)


@pytest.mark.parametrize("name", s.LIMITS)
@pytest.mark.parametrize("change", ["modified", "symlink", "extra-link", "public", "missing"])
def test_each_input_and_saved_file_is_checked(sample, name, change):
    sample.publish()

    def corrupt(path):
        if change == "modified":
            write(path, b"same receipt?")
        elif change == "symlink":
            target = path.with_suffix(".bak")
            path.rename(target)
            path.symlink_to(target)
        elif change == "extra-link":
            os.link(path, sample.root / path.name)
        elif change == "public":
            path.chmod(0o644)
        else:
            path.unlink()

    corrupt(sample.snapshot / name)
    with reject():
        sample.verify()
    sample.snapshot.rename(sample.volume / "old")
    if change == "extra-link":
        (sample.root / name).unlink()
    corrupt(sample.archive if name == s.ARCHIVE else sample.vault / name)
    with reject():
        sample.publish()
    assert not sample.snapshot.exists()


@pytest.mark.parametrize("field,bad", [
    ("schema", 3), ("release", "wrong"), ("edition", "google"), ("cpu", "amd64"), ("machine", "1"*64),
    ("previous_sha256", "0"*64), ("origin", "1"*64), ("counts", {}), ("phase", "restore"), ("extra", True),
    ("production_approved", 0), ("access_review_confirmed", True), ("snapshot_id", "other"),
    ("created_at", "2024-01-02T03:04:04Z"), ("created_at", "2024-01-02"), ("created_at", "2999-01-01T00:00:00Z")
])
def test_even_a_pinned_receipt_needs_consistent_fields(sample, field, bad):
    sample.record[field] = bad
    sample.seal()
    with reject():
        sample.publish()
    assert not sample.snapshot.exists()


@pytest.mark.parametrize("kind", ["closure", "source", "release", "publications"])
def test_pinned_payload_shape(sample, kind):
    if kind == "closure":
        sample.ledger["events"]["a"*64][0] = "edited"
    elif kind == "source":
        sample.doc["version"] = 2.0
    elif kind == "release":
        sample.doc["transfer"]["installation"]["release"] = "other"
    else:
        sample.doc["publications"].pop("grades")
    sample.issue()
    with reject():
        sample.publish()
    assert not sample.snapshot.exists()


def test_no_replace_even_if_empty_directory_appears_at_commit(sample, monkeypatch):
    commit = s._commit
    original = []

    def race(fd, stage, name):
        original.append(private(sample.storage, name).stat())
        commit(fd, stage, name)

    monkeypatch.setattr(s, "_commit", race)
    with reject():
        sample.publish()
    assert os.path.samestat(original[0], sample.snapshot.stat()) and not list(sample.snapshot.iterdir())
    assert sample.archive.exists()


def test_missing_space_stops_before_staging(sample, monkeypatch):
    monkeypatch.setattr(s.os, "fstatvfs", lambda fd: SimpleNamespace(f_bavail=0, f_frsize=4096))
    with reject("capacity"):
        sample.publish()
    assert {p.name for p in sample.storage.iterdir()} == {s.MARKER}


@pytest.mark.parametrize("issue", ["full", "readback", "input", "media", "partial"])
def test_interruption_and_mutation_never_commit(sample, monkeypatch, issue):
    stream = s._stream

    def race(fd, name, pin, output=None):
        if name == sample.archive.name and issue == "full":
            raise OSError(errno.ENOSPC, "private input name")
        stream(fd, name, pin, output)
        if name == sample.archive.name:
            if issue == "readback":
                output.write(b"incomplete")
            if issue == "input":
                sample.archive.touch()
            if issue == "media":
                (sample.storage / s.MARKER).unlink()
            if issue == "partial":
                raise OSError(errno.EIO, "private input name")

    monkeypatch.setattr(s, "_stream", race)
    with reject({"full": "capacity", "media": "storage"}.get(issue, "copy")):
        sample.publish()
    assert not sample.snapshot.exists() and sample.archive.exists()
    assert len(list(sample.storage.glob(".pending-*"))) == 1
