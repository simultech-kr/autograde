"""Prevent a restore from reviving student access, consent or withdrawn publications."""
from __future__ import annotations

import hmac
from itertools import zip_longest
import sqlite3

from .backup_integrity import SnapshotCheckError, _assignment_uploads, _tables
from .platform_state import utc_iso


def _deny_authority():
    raise SnapshotCheckError(
        "student_authority_mismatch",
        "학생 계정·수강 권한 또는 인증 정보가 되돌아갈 수 있습니다. 마지막 변경 이후의 백업을 선택하세요.",
    )


def _deny_consent():
    raise SnapshotCheckError(
        "consent_history_mismatch",
        "학생의 정보 활용 동의가 되살아날 수 있습니다. 동의 변경 이후의 백업을 선택하세요.",
    )


def _deny_publication():
    raise SnapshotCheckError(
        "student_publication_mismatch",
        "과제·성적표·자료의 공개 범위가 바뀌거나 피드백과 학생 확인 기록이 되돌아갈 수 있습니다. 마지막 변경 이후의 백업을 선택하세요.",
    )


def check_students(staged_db: sqlite3.Connection, previous_db: sqlite3.Connection) -> None:
    """Compare returning access and the complete official submission history offline.

    The preserved installation can contain more students, courses and activity.
    A CLI-only installation need not have any portal or membership tables.
    Never print identifiers, verifiers or SQLite details on a failed comparison.
    """
    try:
        _compare(staged_db, previous_db)
    except (sqlite3.Error, KeyError, IndexError, TypeError, UnicodeError):
        raise SnapshotCheckError(
            "reference_incomplete", "학생 인증·수강·동의·공개 이력을 대조할 수 없습니다. 같은 설치의 정상 사본을 확인하세요.",
        ) from None


def _compare(staged_db, previous_db):
    staged, previous = _tables(staged_db), _tables(previous_db)

    def pairs(table, *keys, deny=_deny_authority, where="1", params=()):
        # All names below are constants. Primary-key probes keep memory bounded
        # and avoid ATTACH or copying private rows into temporary tables.
        if table not in staged:
            return
        lookup = " AND ".join(f"{key}=?" for key in keys)
        for saved in staged_db.execute(f"SELECT * FROM {table} WHERE {where}", params):
            if table not in previous:
                deny()
            current = previous_db.execute(f"SELECT * FROM {table} WHERE {lookup}",
                                          tuple(saved[k] for k in keys)).fetchone()
            if current is None:
                deny()
            yield saved, current

    for saved, current in pairs("platform_students", "id"):
        if any(saved[k] != current[k] for k in ("student_key", "auth_subject", "github_user_id", "github_login")):
            _deny_authority()
        # Pre-migration identities are GitHub identities. Account verification
        # below likewise follows the application's migration default.
        if (dict(saved).get("identity_kind", "github") != dict(current).get("identity_kind", "github")
                or saved["active"] > current["active"]):
            _deny_authority()

    for saved, current in pairs("admin_student_profiles", "student_id"):
        if saved["name"] != current["name"]:
            _deny_authority()

    for saved, current in pairs("platform_enrollments", "id"):
        if (saved["student_id"] != current["student_id"] or saved["course_key"] != current["course_key"]
                or saved["active"] > current["active"]):
            _deny_authority()

    now = utc_iso()
    for saved, current in pairs("platform_student_passwords", "enrollment_id"):
        lock = current["locked_until"]
        if (not hmac.compare_digest(saved["password_hash"], current["password_hash"])
                or (lock and lock > now and (saved["locked_until"] or "") < lock)):
            _deny_authority()

    for saved, current in pairs("student_accounts", "student_key"):
        if (not hmac.compare_digest(saved["password_hash"], current["password_hash"])
                or saved["active"] > current["active"]
                or dict(saved).get("verified", 1) > dict(current).get("verified", 1)
                or (saved["student_id"] is not None and saved["student_id"] != current["student_id"])):
            _deny_authority()
        if saved["active"] and saved["student_id"] is None and current["student_id"] is not None:
            # Matching a previously unbound signup is fine unless the resulting
            # student was then suspended. Unbinding would allow login again.
            student = previous_db.execute("SELECT active FROM platform_students WHERE id=? AND student_key=?",
                                          (current["student_id"], current["student_key"])).fetchone()
            if not student or not student["active"]:
                _deny_authority()

    for saved, current in pairs("student_course_registrations", "request_id"):
        if (saved["student_key"] != current["student_key"] or saved["course_key"] != current["course_key"]
                or (saved["status"] == "matched" and current["status"] != "matched")):
            _deny_authority()

    for _ in pairs("student_course_eligibility", "course_key", "student_key"):
        pass  # Membership of the pair is itself the permission.

    # These are both grants and restrictions: losing a Classroom link
    # silently makes the CSV sufficient, and losing a subject link frees a
    # previously reserved student number. Compare both directions. Before
    # Google support, an absent table had the same meaning as an empty one.
    def authority(db, tables, table, columns):
        if table in tables:
            for row in db.execute(f"SELECT {columns} FROM {table} ORDER BY {columns}"):
                yield tuple(row)

    for table, columns in (
        ("institution_plugin_policy", "institution_id,revision,google_login,classroom,configured"),
        ("institution_plugin_changes", "revision,actor,changed_at,google_login,classroom,configured"),
        ("google_student_links", "student_key,sub,email"),
        ("google_roster_students", "course_key,student_key,email"),
        ("google_classrooms", "course_key,classroom_id"),
        ("google_classroom_students", "course_key,email"),
    ):
        saved_rows = authority(staged_db, staged, table, columns)
        live_rows = authority(previous_db, previous, table, columns)
        if any(saved != live for saved, live in zip_longest(saved_rows, live_rows)):
            _deny_authority()

    for saved, current in pairs("student_privacy_consents", "course_key", "student_id", deny=_deny_consent):
        # Never restore an older opt-in over a withdrawal, policy change or
        # subsequent opt-in. An opt-out cannot authorize research use.
        if saved["decision"] == "granted" and any(
                saved[k] != current[k] for k in ("decision", "policy_version", "revision")):
            _deny_consent()

    # An older backup could erase a student's confirmation or an entire
    # comment, even when nothing private would be re-published. Compare both
    # directions, including withdrawal revisions and the student's exact work.
    # Before schema 28, absence of this table means no comments at all.
    saved_history = _guidance(staged_db, staged)
    current_history = _guidance(previous_db, previous)
    if any(saved != live for saved, live in zip_longest(saved_history, current_history)):
        _deny_publication()
    _check_publications(pairs, staged)
    # An older snapshot can have no publication at all, or fewer rows under
    # the same pointer. Never drop grades merely because the backup lacks them.
    saved_grades = _published_gradebooks(staged_db, staged)
    live_grades = _published_gradebooks(previous_db, previous)
    if any(saved != live for saved, live in zip_longest(saved_grades, live_grades)):
        _deny_publication()
    saved_work = _submission_history(staged_db, staged)
    live_work = _submission_history(previous_db, previous)
    if any(saved != live for saved, live in zip_longest(saved_work, live_work)):
        from .restore_counts import mismatch_error
        raise mismatch_error(staged_db, staged, previous_db, previous)
    # A private working copy is replaceable and can be explicitly deleted.
    # Check both directions so restoring cannot undo a save or revive a copy.
    drafts = _practice_drafts(staged_db, staged)
    current = _practice_drafts(previous_db, previous)
    if any(saved != live for saved, live in zip_longest(drafts, current)):
        raise SnapshotCheckError(
            "practice_draft_mismatch",
            "학생의 Python 실습 임시본이 다릅니다. 마지막 저장·삭제 이후의 백업을 확인하세요.",
        )
    # A partial order on student-visible releases cannot detect lost drafts,
    # deleted assignments or revoked browser permissions. Check both directions.
    _compare_assignments(staged_db, staged, previous_db, previous)
    from .backup_reports import compare_reports
    compare_reports(staged_db, staged, previous_db, previous)


def _compare_assignments(staged_db, staged, previous_db, previous):
    saved = _assignment_history(staged_db, staged)
    current = _assignment_history(previous_db, previous)
    try:
        if any(left != right for left, right in zip_longest(saved, current)):
            raise ValueError
    except (sqlite3.Error, ValueError, TypeError, IndexError):
        raise SnapshotCheckError(
            "assignment_history_mismatch",
            "교수자 과제의 초안·파일·검증·공개 또는 마감 연장 기록이 다릅니다. 마지막 변경 이후의 백업과 최신 사본을 확인하세요.",
        ) from None


def _assignment_history(db, tables):
    """Compare logical records in primary-key order, never by SQLite file layout."""
    # Older schemas predate nullable fields and some entire features. A missing
    # optional table has no records. Only the specified fields default to NULL.
    for table, order, added in (
        ("instructor_assignment_drafts", "draft_id", "deleted_at"),
        ("instructor_assignment_create_requests", "course_key,request_key", None),
        ("instructor_assignment_origins", "draft_id", None),
        ("instructor_assignment_jobs", "job_id", None),
        ("instructor_assignment_events", "id", "assignment_id"),
        ("instructor_assignment_deletions", "assignment_id", None),
        ("bundle_assignment_releases", "assignment_id", "environment_package"),
        ("bundle_release_checks", "id", None),
        ("bundle_deadline_changes", "id", None),
        ("bundle_student_deadline_changes", "id", None),
        ("assignment_document_revisions", "assignment_id,revision", None),
    ):
        if table in tables:
            for row in db.execute(f"SELECT * FROM {table} ORDER BY {order}"):
                record = dict(row)
                if added:
                    record.setdefault(added, None)
                if table == "bundle_assignment_releases":
                    # _check_publications has already rejected re-opening an
                    # unavailable release. A more restricted state is allowed.
                    # Explicit deletion and browser grants have separate logs.
                    for name in ("active", "ready", "updated_at"):
                        record.pop(name)
                yield table, record
    for item in _assignment_uploads(db, tables):
        yield "instructor_assignment_uploads", item


def _practice_drafts(db, tables):
    if 'python_practice_drafts' not in tables:
        return ()
    # The PK provides ordering without sorting private source text.
    return db.execute("""SELECT course_key,student_id,assignment_id,revision,version,saved_at,checksum,source
                         FROM python_practice_drafts ORDER BY course_key,student_id,assignment_id""")


def _submission_history(db, tables):
    """Stream both submission formats, including attempts without instructor feedback.

    The student portal and instructor results break ties on received_at using
    request rowid. Compare the resulting order, not absolute rowids, which can
    change during SQLite maintenance. Never sort private result JSON or code.
    """
    for prefix, identity in (("", "github_repository_id,pull_request_number,requested_sha"),
                             ("bundle_", "source_digest,source_size_bytes")):
        requests = prefix + "submission_requests"
        if requests in tables:
            for row in db.execute(f"""
                    SELECT submission_id,student_id,assignment_id,{identity},
                           state,received_at,updated_at,failure_code,failure_message
                      FROM {requests}
                     ORDER BY student_id,assignment_id,received_at,rowid"""):
                yield requests, tuple(row)

        # Receipts pin the source, assignment version and grading inputs.
        # The result includes both the private grade and publication time.
        # Each table has a unique submission_id index. Compare independently
        # so a missing receipt or a pending grade cannot disappear in a join.
        for table in (prefix + "submission_receipts", prefix + "submission_results"):
            if table in tables:
                for row in db.execute(f"SELECT * FROM {table} ORDER BY submission_id"):
                    yield table, tuple(row)

    # No records exist before document snapshots (v14) or grading retries (v27).
    if "bundle_submission_documents" in tables:
        for row in db.execute("""
                SELECT s.submission_id,s.assignment_id,s.revision,s.sha256,s.recorded_at,
                       d.sha256,d.content
                  FROM bundle_submission_documents s
                  LEFT JOIN assignment_document_revisions d USING (assignment_id,revision)
                 ORDER BY s.submission_id"""):
            yield "bundle_submission_documents", tuple(row)
    if "bundle_grading_retries" in tables:
        for row in db.execute("SELECT * FROM bundle_grading_retries ORDER BY retry_id"):
            yield "bundle_grading_retries", tuple(row)


def _guidance(db, tables):
    # A publication proof is tied to an individual instructor and the exact
    # criterion. Restoring earlier proofs must not expose or lose a cohort.
    if 'instructor_guidance_groups' in tables:
        for row in db.execute("""SELECT group_id,course_key,assignment_id,actor,case_filter,at,proof,count
                                 FROM instructor_guidance_groups ORDER BY group_id"""):
            yield 'instructor_guidance_groups', tuple(row)
    if "submission_guidance" not in tables:
        return
    # submission_id is indexed. Stream one record at a time without sorting
    # the private text or retaining it in the operator's report.
    for row in db.execute("""
        SELECT n.submission_id,n.course_key,n.assignment_id,n.student_id,
               n.revision,n.actor,n.message,n.updated_at,n.acknowledged_at,
               c.receipt_id,c.source_digest,c.received_at,c.release_id,
               g.result_id,g.score,g.max_score,g.published_at
          FROM submission_guidance n
          LEFT JOIN bundle_submission_receipts c ON c.submission_id=n.submission_id
          LEFT JOIN bundle_submission_results g ON g.submission_id=n.submission_id
         ORDER BY n.submission_id"""):
        yield tuple(row)


def _published_gradebooks(db, tables):
    """Stream only active gradebooks, in primary-key order on each side."""
    required = {"course_gradebook_state", "course_gradebooks", "course_gradebook_rows"}
    if not required.intersection(tables):
        return  # A deployment before gradebook initialization has no public grades.
    if not required.issubset(tables):
        raise SnapshotCheckError("reference_incomplete", "성적표 공개 이력이 불완전합니다.")
    for book in db.execute("""
            SELECT s.course_key,s.publication_id,b.status,b.title,b.version,
                   b.published_at,b.columns_json,b.selected_json
              FROM course_gradebook_state s
              LEFT JOIN course_gradebooks b ON b.course_key=s.course_key AND b.draft_id=s.publication_id
             WHERE s.publication_id IS NOT NULL ORDER BY s.course_key"""):
        if book["status"] != "published":
            _deny_publication()
        yield "book", tuple(book)
        for row in db.execute("""
                SELECT course_key,student_key,student_id,values_json FROM course_gradebook_rows
                 WHERE draft_id=? ORDER BY student_key""", (book["publication_id"],)):
            if row["course_key"] != book["course_key"]:
                _deny_publication()
            yield "row", tuple(row)


def _check_publications(pairs, staged):
    """The restored student-visible subset must still be authorized today.

    Ignore drafts, file history, download counters and newly added recipients.
    Compare scheduled releases too, as they can open without another approval.
    """
    def releases(table, *keys, where="status='published'", params=()):
        if table not in staged:
            raise SnapshotCheckError("reference_incomplete", "백업의 성적표·자료 공개 이력이 불완전합니다.")
        return pairs(table, *keys, deny=_deny_publication, where=where, params=params)

    # Taking a course out of service also suspends classroom downloads.
    for _, live in pairs("admin_courses", "course_key", where="status='active'"):
        if live["status"] != "active":
            _deny_authority()

    if "content_collections" in staged:
        _check_cms_publications(releases)

    for table in ("bundle_assignment_releases", "platform_assignments"):
        if table not in staged:
            continue
        # An extended deadline controls result publication even when an assignment
        # no longer accepts submissions. Restoring the original date could release
        # a queued grade early or close the student's submission window too soon.
        fields = ("course_key", "assignment_key", "release_id", "result_policy", "opens_at", "due_at",
                  "assessment_digest", "dataset_digest")
        fields += (("starter_digest",) if table == "bundle_assignment_releases"
                   else ("student_id", "enrollment_id", "github_repository_id"))
        visible = "(active=1 AND ready=1) OR result_policy='after_deadline'"
        for saved, live in releases(table, "assignment_id", where=visible):
            if ((saved["active"] and saved["ready"] and not (live["active"] and live["ready"]))
                    or any(saved[k] != live[k] for k in fields)):
                _deny_publication()

    for table, key in (("exam_papers", "paper_id"), ("student_materials", "material_id")):
        if table not in staged:
            continue  # Optional in older platform schemas.
        for saved, current in releases(table, key):
            # Both services persist normalized UTC dates. A narrower restored
            # interval is safe, even if the instructor extended a deadline.
            if (current["status"] != "published" or saved["opens_at"] < current["opens_at"]
                    or saved["closes_at"] > current["closes_at"]
                    or any(saved[k] != current[k] for k in ("course_key", "title", "instructions", "published_at"))):
                _deny_publication()
            if table == "exam_papers":
                if any(saved[k] != current[k] for k in ("pdf_sha256", "pdf_size_bytes")):
                    _deny_publication()
                continue
            if "student_material_versions" in staged:
                # A student's listing also exposes the edition and correction note.
                editions = releases("student_material_versions", "material_id",
                                    where="material_id=?", params=(saved[key],))
                edition, active = next(editions, (None, None))
                if not edition or any(edition[k] != active[k] for k in ("series_id", "edition", "change_note")):
                    _deny_publication()
            for file, live in releases("student_material_files", "material_id", "student_id",
                                       where="material_id=?", params=(saved[key],)):
                # Before editable releases, all recipient files had revision 1.
                fields = ("filename", "format", "size_bytes", "sha256")
                if "file_revision" in file.keys():
                    fields += ("file_revision",)
                elif dict(live).get("file_revision", 1) != 1:
                    _deny_publication()
                if any(file[k] != live[k] for k in fields):
                    _deny_publication()


def _check_cms_publications(releases):
    # The collection's editable title, audience and files belong to its draft.
    # Only the pointed-to immutable release can authorize student downloads.
    for group, current in releases("content_collections", "collection_id",
                                   where="current_release_id IS NOT NULL OR status='published'"):
        release_id = group["current_release_id"]
        if (not release_id or group["status"] != "published" or current["status"] != "published"
                or current["current_release_id"] != release_id or group["course_key"] != current["course_key"]):
            _deny_publication()
        scope = dict(where="release_id=?", params=(release_id,))
        saved, live = next(releases("content_releases", "release_id", **scope), (None, None))
        if (not saved or saved["collection_id"] != group["collection_id"]
                or any(saved[k] != live[k] for k in ("collection_id", "generation", "policy_revision",
                       "title", "instructions", "change_note", "opens_at", "closes_at", "student_ids_json",
                       "git_commit", "tree_sha256", "published_at"))):
            _deny_publication()
        found = False
        for file, latest in releases("content_release_files", "release_id", "path", **scope):
            found = True
            if any(file[k] != latest[k] for k in ("sha256", "size_bytes", "media_type")):
                _deny_publication()
        if not found:
            _deny_publication()
