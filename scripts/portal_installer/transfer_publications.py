"""Read-only publication fingerprints for a planned Ubuntu classroom transfer.

The caller checks the stopped tree with relocation.index before and after this
operation. Unlike general disaster recovery, a planned move requires equality
in both directions, including private, scheduled, withdrawn and superseded rows.
Only opaque group digests are returned. No installed application is imported.
"""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat


# Both supported Python releases use platform schema 28. Each entry lists
# the primary key (in order), then the remaining expected columns. Never
# accept a partial table, or use an identifier supplied by a database in SQL.
_GROUPS = {
    "grades": {
        "course_gradebooks": ("draft_id", "course_key title filename sheet_name status revision base_revision "
                             "version columns_json selected_json created_at published_at"),
        "course_gradebook_rows": ("draft_id student_key", "course_key student_id source_row values_json"),
        "course_gradebook_state": ("course_key", "publication_id revision version"),
    },
    "materials": {
        "student_materials": ("material_id", "course_key title instructions opens_at closes_at status revision "
                              "published_at created_at updated_at"),
        "student_material_versions": ("material_id", "series_id edition previous_material_id change_note"),
        "student_material_files": ("material_id student_id", "filename format size_bytes sha256 file_revision"),
        "student_material_file_history": ("material_id student_id file_revision", "filename format size_bytes "
                                           "sha256 first_requested_at last_requested_at request_count changed_at "
                                           "change_type actor"),
        "student_material_requests": ("material_id student_id", "first_requested_at last_requested_at request_count"),
        "student_material_audit": ("id", "material_id revision action actor created_at"),
        "student_material_batch_reviews": ("review_id", "course_key material_id actor revision created_at "
                                             "expires_at summary_json data"),
    },
    "exams": {
        "exam_papers": ("paper_id", "course_key title instructions opens_at closes_at status revision "
                        "pdf_sha256 pdf_size_bytes published_at created_at updated_at"),
        "exam_paper_requests": ("paper_id student_id", "first_requested_at last_requested_at request_count"),
        "exam_paper_audit": ("id", "paper_id revision action actor created_at"),
    },
    "results": {
        "platform_assignments": ("assignment_id", "student_id enrollment_id course_key assignment_key release_id "
                                 "github_repository_id repository_owner repository_name clone_url submission_mode "
                                 "target_ref allowed_base_ref assignment_path assessment_path data_path "
                                 "assessment_digest dataset_digest runner_image rubric_version max_score result_policy "
                                 "opens_at due_at active ready created_at updated_at"),
        "bundle_assignment_releases": ("assignment_id", "course_key assignment_key release_id title starter_path "
                                       "starter_digest starter_size_bytes assessment_path assessment_digest data_path "
                                       "dataset_digest runner_image rubric_version max_score result_policy opens_at "
                                       "due_at active ready created_at updated_at environment_package"),
        "bundle_deadline_changes": ("id", "assignment_id old_due_at new_due_at actor reason created_at"),
        "bundle_release_checks": ("id", "assignment_id status details_json created_at completed_at"),
        "submission_requests": ("submission_id", "student_id session_id assignment_id endpoint idempotency_key "
                                 "request_hash github_repository_id pull_request_number requested_sha state "
                                 "received_at updated_at failure_code failure_message"),
        "submission_receipts": ("receipt_id", "submission_id student_id assignment_id course_key assignment_key "
                                "release_id github_repository_id commit_sha source_path source_digest assessment_path "
                                "data_path assessment_digest dataset_digest runner_image rubric_version max_score "
                                "snapshot_key received_at accepted_at"),
        "submission_results": ("result_id", "submission_id student_id commit_sha score max_score rubric_json "
                               "diagnostics_json created_at published_at"),
        "bundle_submission_requests": ("submission_id", "student_id session_id assignment_id endpoint "
                                        "idempotency_key request_hash source_digest source_size_bytes state "
                                        "received_at updated_at failure_code failure_message"),
        "bundle_submission_receipts": ("receipt_id", "submission_id student_id assignment_id course_key "
                                        "assignment_key release_id source_path source_digest source_size_bytes "
                                        "starter_path starter_digest starter_size_bytes assessment_path data_path "
                                        "assessment_digest dataset_digest runner_image rubric_version max_score "
                                        "result_policy opens_at due_at received_at accepted_at"),
        "bundle_submission_results": ("result_id", "submission_id student_id source_digest score max_score "
                                       "rubric_json diagnostics_json created_at published_at"),
        "bundle_submission_documents": ("submission_id", "assignment_id revision sha256 recorded_at"),
        "bundle_grading_retries": ("retry_id", "submission_id course_key failure_at failure_code actor_id requested_at"),
        "submission_guidance": ("submission_id", "course_key assignment_id student_id actor revision message "
                                "updated_at acknowledged_at"),
        "instructor_guidance_groups": ("group_id", "course_key assignment_id actor case_filter at proof count"),
    },
    "content": {
        "content_collections": ("collection_id", "course_key title instructions change_note opens_at closes_at "
                                "student_ids_json revision generation current_release_id status created_at updated_at"),
        "content_draft_files": ("collection_id path", "sha256 size_bytes media_type"),
        "content_releases": ("release_id", "collection_id generation policy_revision source_revision title "
                             "instructions change_note opens_at closes_at student_ids_json git_commit tree_sha256 "
                             "actor published_at"),
        "content_release_files": ("release_id path", "sha256 size_bytes media_type"),
        "content_publish_jobs": ("collection_id idempotency_key", "request_sha256 release_id state created_at updated_at"),
        "content_audit": ("id", "collection_id release_id revision action actor created_at"),
    },
}


def _record(digest, *fields):
    # Each record ends in a literal LF; JSON strings escape every embedded LF.
    digest.update(json.dumps(fields, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii"))
    digest.update(b"\n")


def _pending_zip(db, rowid):
    # A private review can hold a 100 MiB ZIP. Avoid materializing it in Python.
    with db.blobopen("student_material_batch_reviews", "data", rowid, readonly=True) as blob:
        if not 0 < len(blob) <= 100 << 20:
            raise ValueError
        fingerprint = sha256()
        while chunk := blob.read(128 << 10):
            fingerprint.update(chunk)
        return len(blob), fingerprint.hexdigest()


def _table(db, digest, name, key, remaining):
    columns = key.split() + remaining.split()
    metadata = list(db.execute(f"PRAGMA main.table_xinfo({name})"))
    primary = [c[1] for c in sorted(metadata, key=lambda c: c[5]) if c[5]]
    if (key.split() != primary or set(columns) != {c[1] for c in metadata}
            or any(c[6] or c[2] not in ("INTEGER", "REAL", "TEXT", "BLOB") for c in metadata)):
        raise ValueError
    _record(digest, "schema", name, metadata)
    pending = name == "student_material_batch_reviews"
    if pending:
        columns[-1] = "rowid,typeof(data)"
    order = ",".join(key.split())
    for row in db.execute(f"SELECT {','.join(columns)} FROM {name} ORDER BY {order}"):
        if None in row[:len(primary)]:
            raise ValueError
        if pending:
            if row[-1] != "blob":
                raise ValueError
            row = row[:-2] + _pending_zip(db, row[-2])
        _record(digest, "row", *row)

    if name in ("submission_requests", "bundle_submission_requests"):
        # For equal timestamps the portal breaks ties by rowid. Preserve the
        # relative order, not absolute SQLite rowids after maintenance.
        for (submission,) in db.execute(f"SELECT submission_id FROM {name} "
                                        "ORDER BY student_id,assignment_id,received_at,rowid"):
            _record(digest, "order", submission)


def _scan(db):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    tables = {row[1]: row[2] for row in db.execute("PRAGMA main.table_list") if row[0] == "main"}
    if tables.get("platform_schema_migrations") != "table":
        raise ValueError
    versions = db.execute("SELECT version FROM platform_schema_migrations ORDER BY version LIMIT 29")
    if [row[0] for row in versions] != list(range(1, 29)):
        raise ValueError
    output = {}
    for group, entries in _GROUPS.items():
        digest = sha256(b"autograde-transfer-publications-v1\n")
        _record(digest, group)
        # All three gradebook tables are initialized together on first use.
        if group != "grades" or entries.keys() & tables.keys():
            for name, (key, fields) in entries.items():
                if tables.get(name) != "table":
                    raise ValueError
                _table(db, digest, name, key, fields)
        output[group] = digest.hexdigest()
    return output


def audit(reference: Path) -> dict[str, str]:
    """Compare these five digests before accepting a move. Do not expose rows."""
    try:
        if not reference.is_absolute() or reference.resolve(strict=True) != reference:
            raise ValueError
        path = reference / "state.sqlite3"
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_size:
            raise ValueError
        for suffix in ("-wal", "-journal"):
            sidecar = path.with_name(path.name + suffix)
            if os.path.lexists(sidecar):
                entry = sidecar.lstat()
                if not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1 or entry.st_size:
                    raise ValueError
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            return _scan(db)
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError, RuntimeError, AttributeError):
        raise ValueError("transfer_publications") from None
