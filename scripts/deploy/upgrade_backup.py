"""Offline maintenance check, run by the deployment tool using the installed Python.

The caller holds the installation, configuration and service locks. Never open a
live database for writing or invoke the application's initialization/migrations.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from autograde import deployment_backup as snapshots
from autograde.backup_integrity import SnapshotCheckError, _offline


class CheckFailed(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _changed():
    raise CheckFailed("backup_not_current", "백업 이후 수업 자료나 설정이 달라졌습니다. 쓰기 작업 중지 후 다시 백업하세요.")


def _stamp(path):
    info = snapshots._regular(path)
    return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size, info.st_mode


def _tree(data):
    """Reject aliases, unmapped directories and unreadable subtrees, including empty ones."""
    def fail(error):
        raise error

    files, directories = {}, set()
    for directory, children, names in os.walk(data, onerror=fail, followlinks=False):
        base = Path(directory)
        if any((base / child).is_symlink() for child in children):
            _changed()
        directories.add(base.relative_to(data.parent).as_posix())
        for name in names:
            path = base / name
            files[path.relative_to(data.parent).as_posix()] = _stamp(path)
    return files, directories


def _database_hash(path, stage):
    # A raw hash of the source is not a backup hash. SQLite rewrites the
    # destination header. Reproduce create_snapshot's copy into a fresh file.
    # _offline forbids uncheckpointed WAL/journals and uses mode=ro&immutable=1.
    with tempfile.TemporaryDirectory(dir=stage) as work:
        copy = Path(work) / "check.sqlite3"
        with _offline(path) as source, closing(sqlite3.connect(copy)) as saved:
            source.backup(saved)
        return snapshots._hash(copy)


def _compare(root, stage, manifest, files, directories):
    expected = manifest["files"]
    databases = set(manifest["databases"])
    # Initial backup creates this directory *after* packing its contents.
    if directories != (set(manifest["directories"]) - {"config"}) | {"data/.operations"}:
        _changed()
    sidecars = {name + suffix for name in databases for suffix in ("-journal", "-shm", "-wal")}
    omitted = {"data/.operations/backup-status.json", "data/student_roster.csv"} | sidecars
    for name, info in files.items():
        # Only the service's own empty locks are exempt. A similarly named
        # student file in another directory must not disappear from a backup.
        if not info[4] and re.fullmatch(r"data/\.autograde-platform-service-[a-f0-9]{32}\.lock", name):
            omitted.add(name)
    if set(expected) != (files.keys() - omitted) | {"config/pilot.csv"}:
        _changed()
    if snapshots._hash(root / "pilot.csv") != expected["config/pilot.csv"]["sha256"]:
        _changed()
    for name, entry in expected.items():
        if name == "config/pilot.csv":
            continue
        path = root / name
        if bool(files[name][5] & 0o111) != entry["executable"]:
            _changed()
        actual = _database_hash(path, stage) if name in databases else snapshots._hash(path)
        if actual != entry["sha256"]:
            _changed()


def verify(root, backup, backup_sha256, release_id):
    root = snapshots._directory(root)
    data = snapshots._directory(root / "data")
    backup = Path(backup).absolute()
    if (root.resolve(strict=True) != root or backup.resolve(strict=True) != backup
            or backup.is_relative_to(data) or not release_id or not re.fullmatch("[a-fA-F0-9]{64}", backup_sha256)):
        raise CheckFailed("invalid_arguments", "설치 폴더, 백업 경로, 별도 SHA-256과 설치 버전을 확인하세요.")
    pilot = root / "pilot.csv"
    before = _stamp(pilot), _stamp(backup), _tree(data)
    status = data / ".operations/backup-status.json"
    if snapshots._regular(status).st_size > 8192:
        _changed()
    record = json.loads(status.read_bytes())
    # Use the same checks as the recovery drill. Revocation of tokens/sessions
    # happens only on the private extracted copy. Compare the untouched manifest.
    with tempfile.TemporaryDirectory(prefix=".verify-upgrade-", dir=root) as temporary:
        stage = Path(temporary)
        manifest, checks = snapshots._prepare_restore(
            backup, stage, sha256=backup_sha256, compare_data_root=data)
        if not all(checks.get(key) is True for key in ("external_digest_checked", "closure_history_compared",
                                                       "identity_history_compared", "seat_history_compared")):
            raise CheckFailed("backup_incomplete", "백업의 무결성, 파기 이력과 계정 권한을 대조할 수 없습니다.")
        if manifest["release_id"] != release_id or manifest["source_root"] != str(data):
            raise CheckFailed("backup_installation_mismatch", "현재 설치 버전과 원래 데이터 경로에서 만든 백업을 지정하세요.")
        if record.get("status") != "verified" or record.get("snapshot_id") != manifest["snapshot_id"]:
            raise CheckFailed("backup_not_latest", "현재 설치에서 마지막으로 검증한 백업을 사용하세요.")
        _compare(root, stage, manifest, *before[2])
    if before != (_stamp(pilot), _stamp(backup), _tree(data)):
        _changed()
    return {"verified": True, "snapshot_id": manifest["snapshot_id"],
            "files": len(manifest["files"]), "databases": len(manifest["databases"])}


class _Arguments(argparse.ArgumentParser):
    def error(self, message):
        raise CheckFailed("invalid_arguments", "설치 폴더, 백업 파일, SHA-256과 설치 버전을 지정하세요.")


def main(argv=None):
    parser = _Arguments(allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--backup-sha256", required=True)
    parser.add_argument("--release-id", required=True)
    try:
        result = verify(**vars(parser.parse_args(argv)))
    except (CheckFailed, SnapshotCheckError) as exc:
        # Only operator-safe messages cross this CLI boundary.
        result = {"verified": False, "code": exc.code, "message": str(exc)}
    except Exception:
        result = {"verified": False, "code": "backup_check_failed",
                  "message": "백업을 확인할 수 없습니다. 원본 상태, 파일 권한과 임시 공간을 확인하세요."}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
