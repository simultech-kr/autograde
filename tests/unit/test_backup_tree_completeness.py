"""A successful offline backup must include unreferenced classroom data and empty folders."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tarfile

import pytest

from autograde import deployment_backup as backups
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


@pytest.fixture
def campus(tmp_path):
    home = tmp_path.resolve()
    paths = AppPaths(home / "data").ensure()
    PlatformStateStore(paths.database)
    paths.platform_auth_secret.write_bytes(b"synthetic-key")
    paths.platform_auth_secret.chmod(0o600)
    lesson = paths.root / "content" / "course"
    (lesson / "empty").mkdir(parents=True)
    (lesson / "notes.md").write_bytes(b"notes")
    output = home / "snapshots"
    output.mkdir(mode=0o700)
    config = home / "pilot.csv"
    config.write_text("key,value\ndata_root,data\n")
    return paths, lesson, output, config


def blocked(campus, error=ValueError):
    paths, _, output, config = campus
    with pytest.raises(error):
        backups.create_snapshot(paths, output, config=config)
    assert not list(output.iterdir())
    status = json.loads((paths.root / ".operations/backup-status.json").read_text())
    assert status["status"] == "failed"


def test_only_real_empty_root_locks_are_omitted(campus):
    paths, lesson, output, config = campus
    lock = ".autograde-platform-service-" + "a" * 32 + ".lock"
    nonempty = lock.replace("a" * 32, "b" * 32)
    (paths.root / lock).touch()
    (paths.root / nonempty).write_bytes(b"keep")
    (paths.root / ".autograde-platform-lesson.lock").touch()
    (lesson / lock).touch()
    (lesson / nonempty).write_bytes(b"student")
    (lesson / "student_roster.csv").write_bytes(b"example")
    (paths.root / "student_roster.csv").write_bytes(b"bootstrap")
    record = backups.create_snapshot(paths, output, config=config)
    with tarfile.open(record["archive"]) as tar:
        names = tar.getnames()
        assert "data/" + lock not in names
        assert "data/student_roster.csv" not in names
        assert "data/.operations/backup-status.json" not in names
        assert tar.extractfile("data/.autograde-platform-lesson.lock").read() == b""
        assert tar.extractfile("data/" + nonempty).read() == b"keep"
        assert tar.extractfile("data/content/course/" + lock).read() == b""
        assert tar.extractfile("data/content/course/" + nonempty).read() == b"student"
        assert tar.extractfile("data/content/course/student_roster.csv").read() == b"example"
        assert tar.getmember("data/content/course/empty").isdir()


@pytest.mark.parametrize("stage", [False, True], ids=["source", "staging"])
@pytest.mark.parametrize("name", ["course", "empty"])
def test_directory_scan_error_is_not_a_partial_success(campus, monkeypatch, stage, name):
    paths, lesson, output, _ = campus
    original = os.scandir
    failed = []

    def denied(folder):
        if not isinstance(folder, int):
            folder = Path(folder)
            if (folder.name == name and folder.is_relative_to(output if stage else paths.root)
                    and not failed):
                failed.append(True)
                raise PermissionError("synthetic blocked subtree")
        return original(folder)

    monkeypatch.setattr(os, "scandir", denied)
    blocked(campus, PermissionError)
    assert failed and (lesson / "notes.md").read_bytes() == b"notes"


@pytest.mark.parametrize("stage", [False, True], ids=["source", "staging"])
def test_silently_skipped_walk_entry_cannot_be_accepted(campus, monkeypatch, stage):
    paths, _, output, _ = campus
    original = os.walk

    def skip(root, **options):
        for folder, dirs, files in original(root, **options):
            if Path(folder).name == "empty" and Path(folder).is_relative_to(output if stage else paths.root):
                continue
            yield folder, dirs, files

    monkeypatch.setattr(os, "walk", skip)
    blocked(campus)


@pytest.mark.parametrize("change", ["add", "remove", "rename", "config", "chmod", "rewrite", "staged-empty",
                                    "staged-file", "staged-extra", "truncated", "config-truncated", "staged-mode"])
def test_changed_trees_or_config_during_copy_refuse_publication(campus, monkeypatch, change):
    _, lesson, _, config = campus
    original = backups.shutil.copyfile

    def change_after_copy(src, dest):
        result = original(src, dest)
        if Path(src) != config:
            return result
        staged = Path(dest).parents[1] / "data/content/course"
        notes = lesson / "notes.md"
        if change == "add":
            (lesson / "later").mkdir()
        elif change == "remove":
            (lesson / "empty").rmdir()
        elif change == "rename":
            (lesson / "empty").rename(lesson / "later")
        elif change == "config":
            config.write_bytes(b"updated")
        elif change == "chmod":
            notes.chmod(0o700)
        elif change == "rewrite":
            before = notes.stat()
            notes.write_bytes(b"edits")
            os.utime(notes, ns=(before.st_atime_ns, before.st_mtime_ns))
        elif change == "staged-empty":
            (staged / "empty").rmdir()
        elif change == "staged-file":
            (staged / "notes.md").unlink()
        elif change == "staged-extra":
            (staged / ".autograde-platform-extra.lock").touch()
        elif change == "truncated":
            (staged / "notes.md").write_bytes(b"")
        elif change == "config-truncated":
            Path(dest).write_bytes(b"")
        elif change == "staged-mode":
            (staged / "notes.md").chmod(0o700)
        return result

    monkeypatch.setattr(backups.shutil, "copyfile", change_after_copy)
    blocked(campus)


def test_directory_change_while_fencing_databases_is_detected(campus, monkeypatch):
    _, lesson, _, _ = campus
    check = backups._database_check

    def change_after_fence(connection):
        check(connection)
        (lesson / "empty").rmdir()

    monkeypatch.setattr(backups, "_database_check", change_after_fence)
    blocked(campus)


def test_online_sidecars_are_captured_in_database_and_unrelated_names_survive(campus):
    paths, lesson, output, config = campus
    example = lesson / "state.sqlite3-wal"
    example.write_bytes(b"lesson")
    with closing(sqlite3.connect(paths.root / "other.sqlite3")) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        db.execute("CREATE TABLE results (score INTEGER)")
        db.execute("INSERT INTO results VALUES (91)")
        db.commit()
        assert (paths.root / "other.sqlite3-wal").stat().st_size > 0
        record = backups.create_snapshot(paths, output, config=config)
    with tarfile.open(record["archive"]) as tar:
        assert tar.extractfile("data/content/course/state.sqlite3-wal").read() == b"lesson"
        assert "data/other.sqlite3-wal" not in tar.getnames()
        assert "data/other.sqlite3-shm" not in tar.getnames()
        copy = output / "copy.sqlite3"
        copy.write_bytes(tar.extractfile("data/other.sqlite3").read())
    with closing(sqlite3.connect(copy)) as saved:
        assert saved.execute("SELECT score FROM results").fetchone() == (91,)
