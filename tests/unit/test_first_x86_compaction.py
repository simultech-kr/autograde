"""Synthetic failed AMD64 trials. No live builder, VM, user media or real workspace is touched."""
import json
import os
from pathlib import Path
import stat
import sys
from types import SimpleNamespace

import pytest

fcntl = pytest.importorskip("fcntl", reason="POSIX-only classroom VM host")
old = sys.path[:]
try:
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "tests/isolated/classroom_vm")]
    import check_first_class_x86 as trial
    import first_x86_compaction as compact
    from scripts.maintenance import stable_run
finally:
    sys.path[:] = old


FILES = ("ag-init", "assemble", "classroom-test.service", "guest.log", "input.tar",
         "node.tgz", "report.raw", "seed/report.raw", "verify-guest.py")
KEY = "e" * 64
ERRORS = (ValueError, OSError, RuntimeError)


def tree(folder):
    # Capture trees without opening symlinks, special files or external paths.
    result = {}
    for path in folder.rglob("*"):
        info = path.lstat()
        result[path.relative_to(folder)] = (
            info.st_ino, info.st_mode, info.st_mtime_ns,
            path.read_bytes() if stat.S_ISREG(info.st_mode) else None,
        )
    return result


@pytest.fixture
def site(tmp_path, monkeypatch):
    base = tmp_path.resolve() / "build"
    base.mkdir(mode=0o700)
    monkeypatch.setattr(trial, "HERE", base.parent / "tests/isolated/classroom_vm")
    output, media, work = (base / name for name in ("guests", "media", "builder"))
    archive = base / "guests-failures"
    for folder in (output, work, media):
        folder.mkdir(mode=0o700)
    node = base / "node.tgz"
    node.write_bytes(b"synthetic node")
    node.chmod(0o600)
    edition = output / "standard"
    catalog, records, checks = {}, {}, []

    def failed(*, before_marker=None, key=KEY):
        with pytest.raises(RuntimeError, match="synthetic failure"):
            with stable_run.attempt(edition, media, retry_key=key) as (scratch, _):
                source = scratch / "source"
                source.mkdir(mode=0o700)
                (source / "seed").mkdir(mode=0o700)
                body = ("synthetic-" + scratch.name).encode("ascii")
                catalog[source] = body
                records[body] = {}
                for name in FILES:
                    p = source / name
                    data = (body + name.encode()) * 32
                    p.write_bytes(data)
                    p.chmod(0o600)
                    records[body][name] = data
                if before_marker:
                    before_marker(scratch)
                raise RuntimeError("synthetic failure")
        assert (edition / stable_run._marker(scratch.name)).is_file()
        return scratch

    def encode(source, origin, runtime):
        assert origin == media and runtime == node
        return catalog[source]

    def restore(data, origin, runtime):
        assert origin == media and runtime == node
        if data not in records:
            raise ValueError("unrecognized source")
        checks.append(("restore", data))
        return records[data].copy()

    def check(root, target):
        assert target.is_relative_to(base)
        checks.append(("protected", target))

    def idle(path):
        assert path.is_relative_to(base)
        checks.append(("idle", path))

    monkeypatch.setattr(compact, "key_for", lambda builder, store, ed: KEY)
    monkeypatch.setattr(compact.codec, "encode", encode)
    monkeypatch.setattr(compact.codec, "read_restore", restore)
    monkeypatch.setattr(compact.builds, "protected_check", check)
    monkeypatch.setattr(compact.builds, "idle", idle)

    def run(*, apply=False, ed="standard"):
        return compact.compact(output, media, work, node, ed, apply=apply)

    fd = os.open(output, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield SimpleNamespace(base=base, output=output, media=media, work=work, node=node, fd=fd,
                              edition=edition, archive=archive, failed=failed, run=run, checks=checks,
                              records=records, catalog=catalog, verify=lambda: compact.verify(output, media, node))
    finally:
        os.close(fd)


@pytest.mark.parametrize("count", [1, 2])
def test_dry_run_then_compact_and_read_only_replay(site, count):
    original = [site.failed() for _ in range(count)]
    before = tree(site.base)
    preview = site.run()
    assert len(preview) == count
    assert tree(site.base) == before and not site.archive.exists()
    site.checks.clear()
    report = site.run(apply=True)
    assert len(report) == count
    for estimate, saved in zip(preview, report, strict=True):
        assert estimate["original_bytes"] == saved["original_bytes"] > saved["retained_bytes"] > 0
        assert estimate["retained_bytes"] == saved["retained_bytes"]
        assert saved["recovered_files"] == len(FILES)
    assert not site.edition.exists() and site.output.is_dir()
    assert stat.S_IMODE(site.archive.stat().st_mode) == 0o700
    assert set(site.archive.iterdir()) == {site.archive / (p.name + ".json") for p in original}
    for path in site.archive.iterdir():
        assert stat.S_IMODE(path.stat().st_mode) == 0o600 and isinstance(json.loads(path.read_bytes()), dict)
    assert {"restore", "idle", "protected"} <= {kind for kind, _ in site.checks}
    site.checks.clear()
    after = tree(site.base)
    assert site.verify() == report
    assert tree(site.base) == after
    assert {value for key, value in site.checks if key == "restore"} == set(site.records)


@pytest.mark.parametrize("change", ["earlier", "latest", "marker", "wrong-key", "malformed", "unrelated",
                                    "waiting", "success", "marker-missing"])
def test_unknown_or_changed_trial_never_deletes_another(site, change):
    first = site.failed(key="a" * 64 if change == "wrong-key" else KEY)
    last = site.failed(key="a" * 64 if change == "wrong-key" else KEY)
    marker = site.edition / stable_run._marker(first.name)
    if change in ("earlier", "latest"):
        path = first if change == "earlier" else last
        (path / "source/guest.log").write_bytes(b"changed after snapshot")
    elif change == "marker":
        marker.write_bytes(b"{}")
    elif change == "marker-missing":
        marker.unlink()
    elif change == "malformed":
        (site.edition / "work-invalid").mkdir(mode=0o700)
    elif change == "unrelated":
        (site.edition / "keep.txt").write_bytes(b"not a trial")
    elif change in ("waiting", "success"):
        (site.edition / ("waiting.json" if change == "waiting" else "verified.json")).write_bytes(b"{}")
    before = tree(site.edition)
    with pytest.raises(ERRORS):
        site.run(apply=True)
    assert tree(site.edition) == before and first.exists() and last.exists()


@pytest.mark.parametrize("change", ["outside", "extra", "missing", "extra-dir", "alias", "hardlink", "source-alias"])
def test_bad_layout_even_if_original_failed_snapshot_matched(site, change):
    external = site.base / "outside"
    external.write_bytes(b"private")

    def alter(scratch):
        source = scratch / "source"
        path = source / "guest.log"
        if change == "outside":
            (scratch / "extra").write_bytes(b"retain")
        elif change == "extra":
            (source / "other").write_bytes(b"retain")
        elif change == "missing":
            path.unlink()
        elif change == "extra-dir":
            (source / "other").mkdir()
        elif change == "source-alias":
            actual = site.base / "renamed"
            source.rename(actual)
            source.symlink_to(actual, target_is_directory=True)
        elif change == "alias":
            path.unlink()
            path.symlink_to(external)
        elif change == "hardlink":
            path.unlink()
            path.hardlink_to(external)

    site.failed(before_marker=alter)
    before = tree(site.edition)
    with pytest.raises(ERRORS):
        site.run(apply=True)
    assert tree(site.edition) == before and external.read_bytes() == b"private"


@pytest.mark.parametrize("name", FILES)
def test_every_original_byte_must_be_restorable_even_for_last_trial(site, name):
    first, second = sorted((site.failed(), site.failed()))
    site.records[site.catalog[second / "source"]][name] += b"unexpected"
    before = tree(site.edition)
    with pytest.raises(ERRORS):
        site.run(apply=True)
    assert first.exists() and second.exists() and tree(site.edition) == before


@pytest.mark.parametrize("change", ["open", "protected", "changed-during-check"])
def test_protected_or_busy_or_changed_after_scan_keeps_source(site, monkeypatch, change):
    scratch = site.failed()
    stage = scratch / "source/guest.log"
    original = stage.read_bytes()

    def block(*_args):
        if change == "changed-during-check":
            stage.write_bytes(b"retain")
        elif change == "open":
            raise compact.builds.StillOpen("busy")
        else:
            raise ValueError("protected")

    monkeypatch.setattr(compact.builds, "protected_check" if change == "protected" else "idle", block)
    with pytest.raises(ERRORS):
        site.run(apply=True)
    assert stage.read_bytes() == (b"retain" if change == "changed-during-check" else original)


@pytest.mark.parametrize("scope", ["output", "edition", "work", "archive"])
def test_nonprivate_directory_is_never_compacted(site, scope):
    def alter(scratch):
        if scope == "work":
            scratch.chmod(0o755)

    scratch = site.failed(before_marker=alter)
    if scope != "work":
        folder = getattr(site, scope)
        if not folder.exists():
            folder.mkdir()
        folder.chmod(0o755)
    with pytest.raises(ERRORS):
        site.run(apply=True)
    assert (scratch / "source/input.tar").is_file()


@pytest.mark.parametrize("change", ["archive-symlink", "record-symlink", "record-corrupt", "record-hardlink", "extra"])
def test_bad_previous_record_blocks_verification_and_later_retirement(site, change):
    old = site.failed()
    site.run(apply=True)
    previous = site.archive / (old.name + ".json")
    if change == "archive-symlink":
        target = site.base / "moved"
        site.archive.rename(target)
        site.archive.symlink_to(target, target_is_directory=True)
    elif change == "record-symlink":
        target = site.base / "copied"
        previous.rename(target)
        previous.symlink_to(target)
    elif change == "record-corrupt":
        previous.write_bytes(b"{}")
    elif change == "record-hardlink":
        (site.base / "alias").hardlink_to(previous)
    else:
        (site.archive / "unknown.json").write_bytes(b"{}")
    with pytest.raises(ERRORS):
        site.verify()
    latest = site.failed()
    before = tree(site.edition)
    with pytest.raises(ERRORS):
        site.run(apply=True)
    assert latest.is_dir() and before == tree(site.edition)


def test_cannot_compact_unapproved_edition_or_empty_directory(site):
    other = site.output / "google"
    other.mkdir(mode=0o700)
    (other / "retain").write_bytes(b"foreign")
    with pytest.raises(ERRORS):
        site.run(apply=True, ed="google")
    with pytest.raises(ERRORS):
        site.run(apply=True)
    assert (other / "retain").read_bytes() == b"foreign"
    assert not site.archive.exists()


@pytest.mark.parametrize("key", ["packet", "original_bytes", "source_files", "successful_trial",
                                 "recovered", "ticket", "schema"])
def test_canonical_but_inconsistent_archived_record_is_rejected(site, key):
    scratch = site.failed()
    site.run(apply=True)
    path = site.archive / (scratch.name + ".json")
    doc = json.loads(path.read_bytes())
    if key == "source_files":
        doc[key]["input.tar"] = "a" * 64
    elif key == "ticket":
        doc[key]["scratch"] = "work-" + "0" * 16
    else:
        doc[key] = dict(packet="YWJj", original_bytes=1, successful_trial=True, recovered=False, schema="new")[key]
    path.write_bytes(stable_run._encoded(doc))
    snapshot = tree(site.archive)
    with pytest.raises(ERRORS):
        site.verify()
    assert tree(site.archive) == snapshot


def test_existing_good_records_preserved_when_compacting_a_new_failed_run(site):
    previous = site.failed()
    site.run(apply=True)
    before = tree(site.archive)
    latest = site.failed()
    assert len(site.run(apply=True)) == 1
    assert not latest.exists() and not site.edition.exists()
    assert set(site.archive.iterdir()) == {site.archive / (p.name + ".json") for p in (previous, latest)}
    assert before.items() <= tree(site.archive).items()
    assert len(site.verify()) == 2


def test_late_open_after_archive_creation_is_recoverable(site, monkeypatch):
    scratch = site.failed()
    target = site.archive / (scratch.name + ".json")
    initial = tree(site.edition)
    idle = compact.builds.idle

    def late_open(path):
        if target.exists() and path == scratch:
            raise compact.builds.StillOpen("read-only file handle appeared")
        idle(path)

    monkeypatch.setattr(compact.builds, "idle", late_open)
    with pytest.raises(compact.builds.StillOpen):
        site.run(apply=True)
    previous = tree(site.archive)
    assert target.exists() and tree(site.edition) == initial
    monkeypatch.setattr(compact.builds, "idle", idle)
    assert len(site.run(apply=True)) == 1
    assert tree(site.archive) == previous and not site.edition.exists()


@pytest.mark.parametrize("state", ["new", "new-after-old", "no-ticket", "only-old", "two-new",
                                   "outside-build", "google", "open", "changed"])
def test_automatic_compaction_only_on_one_new_build_failure_preserves_error(site, monkeypatch, state):
    error = ValueError("original trial failure")
    expected = "google" if state == "google" else "standard"
    if state == "outside-build":
        monkeypatch.setattr(trial, "HERE", site.base.parent / "other/tests/isolated/classroom_vm")
    if state in ("new-after-old", "only-old"):
        site.failed()
    attempted, before = [], {}
    original_compact = compact.compact

    def record(*args, **kwargs):
        attempted.append((args, kwargs))
        return original_compact(*args, **kwargs)

    def fail(folder, media, work, node, edition):
        assert folder == site.output / expected and edition == expected
        if state == "google":
            folder.mkdir(mode=0o700)
            (folder / "failed-0000000000000000.json").write_bytes(b"{}")
        elif state not in ("no-ticket", "only-old"):
            scratch = site.failed()
            if state == "two-new":
                site.failed()
            if state == "changed":
                (scratch / "source/guest.log").write_bytes(b"keep me")
        before.update(tree(site.output))
        raise error

    def busy(path):
        raise compact.builds.StillOpen("busy")

    if state == "open":
        monkeypatch.setattr(compact.builds, "idle", busy)
    monkeypatch.setattr(compact, "compact", record)
    monkeypatch.setattr(trial, "run_one", fail)
    with pytest.raises(ValueError) as caught:
        trial.finish_edition(site.media, site.output, site.work, site.node, expected, site.fd)
    assert caught.value is error
    if state in ("new", "new-after-old", "open", "changed"):
        assert attempted == [((site.output, site.media, site.work, site.node, expected), {"apply": True})]
    else:
        assert not attempted
    if state in ("new", "new-after-old"):
        assert not site.edition.exists()
        assert len(site.verify()) == (2 if state == "new-after-old" else 1)
    else:
        assert tree(site.output) == before and not site.archive.exists()
