"""Offline checks over private staging files. Do not start a service or run uploaded code."""
from __future__ import annotations

import base64
from contextlib import closing
from dataclasses import replace
import hashlib
import hmac
import os
from pathlib import Path
import sqlite3
import stat

from .settings import AppPaths


class SnapshotCheckError(ValueError):
    """Only constant, operator-safe messages may cross the command boundary."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _tables(db):
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _offline(path):
    # Sidecars must never be silently ignored. A preserved instance must be quiescent.
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError
        for suffix in ("-wal", "-journal"):
            sidecar = path.with_name(path.name + suffix)
            if os.path.lexists(sidecar) and (sidecar.is_symlink() or sidecar.stat().st_size):
                raise ValueError
    except (OSError, ValueError):
        raise SnapshotCheckError("offline_database_required",
                                 "서비스 중지 후 미반영 WAL이나 저널이 없는 정상 DB 사본을 사용하세요.") from None
    db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.row_factory = sqlite3.Row
        return closing(db)
    except Exception:
        db.close()
        raise


def _closures(db, tables):
    closed = {}
    for table, operation in (("admin_course_privacy_archives", "archived"),
                             ("admin_course_deletions", "deleted")):
        if table in tables:
            for key, status, job in db.execute(f"SELECT course_key, cleanup_status, job_id FROM {table}"):
                if status != "complete":
                    raise SnapshotCheckError("cleanup_pending", "수업 자료 파기를 완료한 후 백업과 복구 검사를 다시 진행하세요.")
                closed[key] = (operation, job)
    return closed


def _compare(paths, previous, closed, staged):
    # Compare only the explicitly supplied offline installation, never an archive-provided host path.
    old = AppPaths(previous)
    try:
        for key in (old.platform_auth_secret, paths.platform_auth_secret):
            info = key.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != 32:
                raise ValueError
        if not hmac.compare_digest(old.platform_auth_secret.read_bytes(), paths.platform_auth_secret.read_bytes()):
            raise ValueError
    except (OSError, ValueError):
        raise SnapshotCheckError("reference_mismatch", "동일한 설치의 인증 키를 포함한 기존 데이터 사본을 지정하세요.") from None
    with _offline(old.database) as db:
        tables = _tables(db)
        if not {"admin_courses", "admin_course_privacy_archives", "admin_course_deletions"} <= tables:
            raise SnapshotCheckError("reference_incomplete", "기존 설치의 수업 보관·삭제 이력을 확인할 수 없습니다.")
        required = _closures(db, tables)
        matched = compare_closures(required, closed)
        from .restore_seats import check_seats
        from .restore_students import check_students
        check_students(staged, db)
        check_seats(paths.root, previous)
        return matched


def compare_closures(required, closed):
    """A final deletion supersedes an archive, never the other way round."""
    for key, event in required.items():
        if closed.get(key) != event and not (event[0] == "archived" and closed.get(key, ("",))[0] == "deleted"):
            raise SnapshotCheckError("restore_would_revive_data",
                                     "보관·삭제된 수업의 정보가 되살아날 수 있습니다. 파기 완료 이후의 백업을 선택하세요.")
    return len(required)


def _assignments(db, tables, paths, original):
    from .assignment_admin_operations import _validate_bundle_assignment
    from .platform_bundle import BundleStore
    from .platform_state import PlatformStateStore

    def staged(value):
        path = Path(value)
        if ".." in path.parts or not path.is_relative_to(original):
            raise ValueError("artifact outside snapshot")
        return paths.root / path.relative_to(original)

    assignments = receipts = 0
    if "bundle_assignment_releases" not in tables:
        return assignments, receipts
    store = None
    for row in db.execute("SELECT * FROM bundle_assignment_releases"):
        store = store or BundleStore(paths.bundles)
        release = PlatformStateStore._bundle_assignment(row)
        local = replace(release, starter_path=str(staged(release.starter_path)),
                        assessment_path=str(staged(release.assessment_path)),
                        data_path=str(staged(release.data_path)) if release.data_path else None)
        _validate_bundle_assignment(paths, local, store=store)
        assignments += 1
    if "bundle_submission_receipts" in tables:
        for path, digest, size, count in db.execute(
            "SELECT source_path, source_digest, source_size_bytes, count(*) FROM bundle_submission_receipts "
            "GROUP BY source_path, source_digest, source_size_bytes"
        ):
            if store is None:
                raise ValueError("missing assignment")
            artifact = store.get(digest)
            if artifact.path != staged(path) or artifact.metadata.kind != "submission" or artifact.compressed_bytes != size:
                raise ValueError("receipt metadata")
            receipts += count
    return assignments, receipts


def _materials(db, tables, files):
    if "content_collections" not in tables:
        return 0
    count = 0
    for course, digest, size in db.execute("""
        SELECT course_key, sha256, size_bytes FROM content_collections JOIN content_draft_files USING(collection_id)
        UNION
        SELECT course_key, sha256, size_bytes FROM content_collections JOIN content_releases USING(collection_id)
        JOIN content_release_files USING(release_id)"""):
        namespace = hashlib.sha256(course.encode("utf-8")).hexdigest()
        entry = files.get(f"data/content/objects/{namespace}/{digest}")
        if not entry or entry["sha256"] != digest or entry["size"] != size:
            raise SnapshotCheckError("material_mismatch", "강의자료 원본과 등록 기록이 일치하지 않습니다. 자료 저장소를 확인하세요.")
        count += 1
    return count


def _check_mfa(root, manifest):
    database = root / "instructor-identities.sqlite3"
    if not database.exists():
        return
    if "data/" + database.name not in manifest["databases"]:
        raise SnapshotCheckError("identity_database_invalid", "교수자 계정 DB를 확인하세요.")
    with _offline(database) as db:
        if "instructor_mfa" not in _tables(db):
            return
        from cryptography.fernet import Fernet, InvalidToken

        try:
            cipher = None
            for row in db.execute("SELECT secret, pending FROM instructor_mfa"):
                for token in row:
                    if token is not None:
                        if cipher is None:
                            key = root / "instructor-mfa.key"
                            if key.stat().st_size != 32:
                                raise ValueError
                            cipher = Fernet(base64.urlsafe_b64encode(key.read_bytes()))
                        cipher.decrypt(token.encode("ascii")).decode("ascii")
        except (InvalidToken, OSError, ValueError, AttributeError):
            raise SnapshotCheckError("mfa_key_mismatch", "교수자 2단계 인증 키와 계정 DB가 일치하는지 확인하세요.") from None


def inspect_snapshot(root, manifest, previous=None, *, closure_history=None, closure_sha256=None):
    original = Path(manifest["source_root"])
    if not original.is_absolute() or ".." in original.parts:
        raise ValueError("invalid snapshot root")
    paths = AppPaths(root)
    _check_mfa(root, manifest)
    with _offline(paths.database) as db:
        tables = _tables(db)
        closed = _closures(db, tables)
        comparison = _compare(paths, previous, closed, db) if previous else None
        if closure_history is not None:
            from .closure_history import compare_history
            comparison = compare_history(paths, closed, closure_history, closure_sha256)
        try:
            assignments, receipts = _assignments(db, tables, paths, original)
        except (RuntimeError, ValueError, OSError, TypeError, KeyError, IndexError):
            raise SnapshotCheckError("class_artifact_mismatch",
                                     "과제·채점 파일 또는 제출물이 등록 기록과 다릅니다. 원본 저장소를 확인하세요.") from None
        materials = _materials(db, tables, manifest["files"])
    return {"assignments": assignments, "submission_receipts": receipts, "material_objects": materials,
            "seat_history_compared": previous is not None,
            "closure_history_compared": comparison is not None, "reference_closures": comparison,
            "closure_history_source": "installation" if previous is not None else
                                      ("record" if closure_history is not None else "none")}
