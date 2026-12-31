"""Offline checks over private staging files. Do not start a service or run uploaded code."""
from __future__ import annotations

import base64
from contextlib import closing
from dataclasses import replace
import hashlib
import hmac
import json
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


def _check_student_deadlines(db, tables):
    """Verify scope and the sequence of grants even without a live reference."""
    from .domain import utc_iso
    from .student_deadlines import _text, due_sql

    try:
        if "bundle_student_deadline_changes" not in tables:
            if "platform_schema_migrations" in tables and db.execute(
                    "SELECT 1 FROM platform_schema_migrations WHERE version>=29 LIMIT 1").fetchone():
                raise ValueError
            return
        # Enrollment can be suspended after a grant. It must still be the
        # correct student's enrollment in the course that owns the release.
        # A later class-wide extension may supersede an individual one.
        for old, new, at, actor, reason, due, enrolled, prior, was_class_due in db.execute("""
                SELECT d.old_due_at,d.new_due_at,d.created_at,d.actor,d.reason,a.due_at,e.id,
                       LAG(d.new_due_at) OVER (PARTITION BY d.assignment_id,d.student_id ORDER BY d.id),
                       EXISTS (SELECT 1 FROM bundle_deadline_changes c
                               WHERE c.assignment_id=d.assignment_id AND c.old_due_at=d.old_due_at)
                  FROM bundle_student_deadline_changes d
                  LEFT JOIN bundle_assignment_releases a ON a.assignment_id=d.assignment_id
                  LEFT JOIN platform_enrollments e ON e.student_id=d.student_id AND e.course_key=a.course_key"""):
            if (not enrolled or any(not isinstance(t, str) or utc_iso(t) != t for t in (old, new, at, due))
                    or old >= new or at >= new or (prior is not None and old < prior)
                    or (old != prior and old != due and not was_class_due)
                    or actor != _text(actor, 255, "담당자") or reason != _text(reason, 200, "연장 사유")):
                raise ValueError
        # A missing grant must not make a valid extended receipt late when
        # a backup is restored, even if the last audit row has disappeared.
        if db.execute(f"""SELECT 1 FROM bundle_submission_receipts r
                          JOIN bundle_assignment_releases a USING(assignment_id)
                          WHERE r.due_at>a.due_at AND r.due_at>{due_sql('r.student_id')}
                          LIMIT 1""").fetchone():
            raise ValueError
    except (sqlite3.Error, TypeError, ValueError, OverflowError):
        raise SnapshotCheckError("student_deadline_history_invalid",
                                 "학생별 마감 연장 이력과 수강·제출 기록의 연결을 확인할 수 없습니다. 원본을 점검하세요.") from None


def _check_guidance(db, tables):
    """Check the receipt binding even when no live installation survives.

    A foreign key to a submission alone does not prove which student and
    assignment owned its receipt. A valid pre-28 database has no table.
    """
    try:
        if "instructor_guidance_groups" in tables:
            # Edited or withdrawn notes can legitimately make an immutable
            # publication proof unusable. Check its own scope here. The live
            # reader must still establish exact membership before showing it.
            from .instructor_case_insights import parse_case_filter
            for row in db.execute("""
                    SELECT h.case_filter,h.course_key,a.course_key,h.actor,h.at,h.count,h.proof
                      FROM instructor_guidance_groups h
                      LEFT JOIN bundle_assignment_releases a ON a.assignment_id=h.assignment_id"""):
                case = parse_case_filter(row[0])
                if ("submission_guidance" not in tables or row[1] != row[2] or row[1] is None
                        or not case or case[0] == 'resolved'
                        or not isinstance(row[3], str) or not row[3].strip() or len(row[3]) > 128
                        or row[3] == 'shared-instructor'
                        or not isinstance(row[4], str) or len(row[4]) != 27
                        or type(row[5]) is not int or not 1 <= row[5] <= 100
                        or not isinstance(row[6], str) or len(row[6]) != 64
                        or any(c not in '0123456789abcdef' for c in row[6])):
                    raise ValueError
        if "submission_guidance" not in tables:
            if "platform_schema_migrations" in tables and db.execute(
                    "SELECT 1 FROM platform_schema_migrations WHERE version >= 28 LIMIT 1").fetchone():
                raise ValueError
            return
        if db.execute("""
                SELECT 1 FROM submission_guidance n
                LEFT JOIN bundle_submission_receipts c ON c.submission_id=n.submission_id
                LEFT JOIN bundle_submission_requests r ON r.submission_id=n.submission_id
                LEFT JOIN bundle_assignment_releases a ON a.assignment_id=n.assignment_id
                LEFT JOIN bundle_submission_results g ON g.submission_id=n.submission_id
                WHERE n.course_key IS NOT c.course_key OR n.course_key IS NOT a.course_key
                   OR n.assignment_id IS NOT c.assignment_id OR n.assignment_id IS NOT r.assignment_id
                   OR n.student_id IS NOT c.student_id OR n.student_id IS NOT r.student_id
                   OR n.student_id IS NOT g.student_id OR c.source_digest IS NOT r.source_digest
                   OR c.source_digest IS NOT g.source_digest OR c.release_id IS NOT a.release_id
                   OR c.result_policy='score_only' OR r.state IS NOT 'published'
                   OR g.published_at IS NULL OR g.published_at IS NOT r.updated_at
                   OR (n.message='' AND n.acknowledged_at IS NOT NULL)
                LIMIT 1""").fetchone():
            raise ValueError
    except (sqlite3.Error, ValueError):
        raise SnapshotCheckError("guidance_history_invalid",
                                 "제출 피드백과 원래의 학생·과제·채점 기록을 확인할 수 없습니다. 백업 및 비교 사본을 점검하세요.") from None


def _assignment_uploads(db, tables):
    """Verify stored ZIP bytes without unpacking or running any instructor code."""
    if "instructor_assignment_uploads" not in tables:
        return
    from .assignment_admin import MAX_ZIP_BYTES

    try:
        # Bound the BLOB before copying it into Python. Metadata size_bytes
        # measures expanded files and cannot authenticate the original ZIP.
        for draft, role, raw, archive, owner in db.execute("""
                SELECT u.draft_id, u.role, u.metadata_json,
                       CASE WHEN typeof(u.archive)='blob' AND length(u.archive) BETWEEN 1 AND ?
                            THEN u.archive END, d.draft_id
                  FROM instructor_assignment_uploads u
                  LEFT JOIN instructor_assignment_drafts d ON d.draft_id=u.draft_id
                 ORDER BY u.draft_id,u.role""", (MAX_ZIP_BYTES,)):
            metadata = json.loads(raw)
            if (not owner or not archive or role not in ("starter", "solution", "negative")
                    or not isinstance(metadata, dict) or metadata.get("role") != role
                    or metadata.get("sha256") != hashlib.sha256(archive).hexdigest()):
                raise ValueError
            # Same metadata implies the same authenticated BLOB on both sides.
            yield draft, role, raw
    except (sqlite3.Error, ValueError, TypeError, RecursionError):
        raise SnapshotCheckError("assignment_upload_invalid",
                                 "교수자 과제의 학생용·정답·오답 ZIP과 등록 기록이 다릅니다. 원본을 점검하세요.") from None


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
        _check_student_deadlines(db, tables)
        _check_guidance(db, tables)
        from .restore_seats import check_seats
        from .restore_students import check_students
        from .backup_extensions import compare_extensions
        check_students(staged, db)
        compare_extensions(staged, _tables(staged), db, tables)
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


def _check_distribution_files(db, tables, files):
    """Verify retained downloads against the already hashed staging inventory.

    Published replacements and removals leave instructor-readable history.
    Purged courses and discarded drafts no longer have rows to restore.
    """
    from .exam_papers import ExamPaperService, MAX_PDF_BYTES
    from .platform_state import PlatformConflict
    from .student_materials import MAX_MATERIAL_BYTES, StudentMaterialService

    def check(path, digest, size, limit):
        entry = files.get(path)
        if not entry or not 0 < size <= limit or entry["size"] != size or entry["sha256"] != digest:
            raise ValueError

    try:
        # Older installations can predate either service or file revision history.
        for table in ("student_material_files", "student_material_file_history"):
            if table not in tables:
                continue
            for row in db.execute(f"SELECT material_id, student_id, format, sha256, size_bytes FROM {table}"):
                name = StudentMaterialService._filename(row)
                check(f"data/student-materials/{name}", row["sha256"], row["size_bytes"], MAX_MATERIAL_BYTES)
        if "exam_papers" in tables:
            for row in db.execute("""
                    SELECT paper_id, pdf_sha256, pdf_size_bytes FROM exam_papers
                    WHERE pdf_sha256 IS NOT NULL OR pdf_size_bytes IS NOT NULL OR status='published'"""):
                name = ExamPaperService._filename(row)
                check(f"data/exam-papers/{name}", row["pdf_sha256"], row["pdf_size_bytes"], MAX_PDF_BYTES)
    except (PlatformConflict, sqlite3.Error, TypeError, ValueError):
        raise SnapshotCheckError("distribution_mismatch",
                                 "학생별 자료·이전 버전 또는 시험지 원본이 등록 기록과 다릅니다. 배포 파일 저장소를 확인하세요.") from None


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
        _check_student_deadlines(db, tables)
        _check_guidance(db, tables)
        from .backup_extensions import inspect_extensions
        extensions = inspect_extensions(db, tables, paths, manifest["files"], previous is not None)
        # With a reference, check_students already inspects each side once.
        if previous is None:
            for _ in _assignment_uploads(db, tables):
                pass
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
        _check_distribution_files(db, tables, manifest["files"])
        from .backup_reports import inspect_reports
        reports = inspect_reports(db, tables, paths, previous is not None)
        from .restore_rubrics import inspect_rubrics
        rubrics = inspect_rubrics(paths, db, closed, manifest, previous)
    from .backup_checkpoints import inspect_checkpoints
    checkpoints = inspect_checkpoints(paths, previous)
    return {"assignments": assignments, "submission_receipts": receipts, "material_objects": materials,
            **reports, **checkpoints, **extensions, **rubrics,
            "assignment_history_compared": previous is not None,
            "submission_history_compared": previous is not None,
            "seat_history_compared": previous is not None,
            "closure_history_compared": comparison is not None, "reference_closures": comparison,
            "closure_history_source": "installation" if previous is not None else
                                      ("record" if closure_history is not None else "none")}
