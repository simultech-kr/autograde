"""Prevent a restore from reviving student access, consent or withdrawn publications."""
from __future__ import annotations

import hmac
from itertools import zip_longest
import sqlite3

from .backup_integrity import SnapshotCheckError, _tables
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
        "비공개·수정된 과제, 성적표 또는 배포 자료가 다시 공개될 수 있습니다. 마지막 공개 설정 변경 이후의 백업을 선택하세요.",
    )


def check_students(staged_db: sqlite3.Connection, previous_db: sqlite3.Connection) -> None:
    """Compare only rows that would return, using the two offline connections.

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

    _check_publications(pairs, staged)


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

    if "course_gradebook_state" in staged:
        for state, current in releases("course_gradebook_state", "course_key", where="publication_id IS NOT NULL"):
            if state["publication_id"] != current["publication_id"]:
                _deny_publication()
            draft = (state["publication_id"],)
            books = releases("course_gradebooks", "draft_id", where="draft_id=?", params=draft)
            book, active = next(books, (None, None))
            if (not book or book["course_key"] != state["course_key"] or book["status"] != "published"
                    or any(book[k] != active[k] for k in ("course_key", "status", "title", "version",
                                                           "published_at", "columns_json", "selected_json"))):
                _deny_publication()
            for row, live in releases("course_gradebook_rows", "draft_id", "student_key",
                                      where="draft_id=?", params=draft):
                if any(row[k] != live[k] for k in ("course_key", "student_id", "values_json")):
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
