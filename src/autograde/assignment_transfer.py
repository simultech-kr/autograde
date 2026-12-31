"""Copy instructor materials between two authorized courses on this server.

The web controller authorizes both courses before calling this module. Review
is read-only. No download, export cache, grading job or release is created.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import NamedTuple

from . import assignment_admin as assignments, assignment_documents
from .instructor_assignment_downloads import _ARCHIVE_ERRORS
from .platform_auth import new_public_id
from .platform_state import PlatformAccessDenied, PlatformNotFound, utc_iso


_INVALID = "원본 과제의 설명, 학생용 코드, 정답·오답 파일과 테스트를 확인한 뒤 다시 시도하세요."
_STALE = "확인한 과제 또는 수업이 변경되었습니다. 원본을 다시 선택하고 내용을 확인하세요."


class _Snapshot(NamedTuple):
    sha256: str
    raw: str
    description: str | None
    archives: dict[str, bytes]
    stored: dict[str, str]


def _digest(fields):
    return hashlib.sha256(json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _course_identity(course):
    # A course key survives a section rename or a correction to the term.
    return (course["status"], course["revision"], course["created_at"], course["code"],
            course["name"], course["year"], course["semester"], course["section"])


def _scope(admin, connection, source, target, draft_id):
    """Archived courses are valid *sources*. A deleted assignment never is."""
    if source == target:
        raise ValueError("다른 수업에서 가져올 과제를 선택하세요.")
    admin._course_transaction(connection, target)
    courses = {row["course_key"]: _course_identity(row) for row in connection.execute(
        "SELECT * FROM admin_courses WHERE course_key IN (?,?)", (source, target))}
    if len(courses) != 2:
        raise PlatformNotFound("수업을 찾을 수 없습니다.")
    row = admin._row(connection, source, draft_id)
    release = (admin._release(connection, source, row["published_assignment_id"])
               if row["published_assignment_id"] else None)
    return courses, row, release


def _snapshot(connection, source, target, scope):
    """Fingerprint actual bytes as well as metadata. Never unzip under a write lock."""
    courses, row, release = scope
    draft_id, raw = row["draft_id"], row["document_json"]
    if not isinstance(raw, str) or len(raw) > 2 * 1024 * 1024:
        raise ValueError(_INVALID)
    correction = state = None
    if release:
        state = {key: release[key] for key in (
            "assignment_id", "ready", "active", "opens_at", "due_at", "updated_at", "result_policy")}
        try:
            latest = assignment_documents.current(connection, source, state["assignment_id"], with_history=False)
            if not latest or assignment_documents.digest(latest["content"]) != latest["sha256"]:
                raise ValueError()
            correction = (latest["revision"], latest["content"])
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise ValueError(_INVALID) from None
    archives, stored = {}, {}
    for role, data, metadata in connection.execute(
            """SELECT role, CASE WHEN length(archive) BETWEEN 1 AND ? THEN archive END,
                      CASE WHEN length(metadata_json)<=262144 THEN metadata_json END
               FROM instructor_assignment_uploads WHERE draft_id=? AND role IN ('starter','solution','negative')""",
            (assignments.MAX_ZIP_BYTES, draft_id)):
        if not isinstance(data, bytes) or not isinstance(metadata, str):
            raise ValueError(_INVALID)
        archives[role], stored[role] = data, metadata
    if archives.keys() != {"starter", "negative", "solution"}:
        raise ValueError(_INVALID)
    hashes = {role: hashlib.sha256(data).hexdigest() for role, data in archives.items()}
    digest = _digest(["assignment-transfer-v1", source, target, courses, draft_id, row["revision"],
                      raw, state, correction, stored, hashes])
    return _Snapshot(digest, raw, correction[1] if correction else None, archives, stored)


def _read_snapshot(admin, source, target, draft_id, *, shown_courses=None):
    with admin.state._connection() as connection:
        connection.execute("BEGIN")
        scope = _scope(admin, connection, source, target, draft_id)
        if shown_courses is not None and scope[0] != {
                row["course_key"]: _course_identity(row) for row in shown_courses}:
            raise ValueError(_STALE)
        return _snapshot(connection, source, target, scope)


def _validate(admin, snapshot: _Snapshot):
    """Use the same file and disclosure rules as direct authoring, outside the transaction."""
    archives = snapshot.archives
    try:
        original = assignments._export_json(snapshot.raw.encode())
        document = assignments._document(original)
        if document != original or document["mode"] != "direct" or not document["tests"]:
            raise ValueError()
        if snapshot.description is not None:
            document = assignments._document(document | {"description": snapshot.description})
        language = document["language"]
        main = assignments._source_filename(language)
        sources = {role: assignments._export_members(data, {main: 1024 * 1024}, role=True,
                                                     allow_repack=True)[main] for role, data in archives.items()}
        metadata = assignments._draft_uploads(archives, language)
        for role, saved in snapshot.stored.items():
            if metadata[role] != assignments._export_json(saved.encode()):
                raise ValueError()
        if language == "python":
            answer = assignments._python_answer(sources["solution"])
            if any(answer == assignments._python_answer(sources[role]) for role in ("starter", "negative")):
                raise ValueError()
            starter = assignments._zip_files(archives["starter"], language)
            assignments._check_python_disclosure(
                document, sources["solution"], assignments._public_python_fields(document, starter))
    except _ARCHIVE_ERRORS:
        # Storage or parser errors may contain private case data and filenames.
        raise ValueError(_INVALID) from None
    admin._require_runtime(language)
    return document, archives, metadata


def preview(admin, source: str, target: str, draft_id: str, *, shown_courses=None):
    admin._course(target)
    snapshot = _read_snapshot(admin, source, target, draft_id, shown_courses=shown_courses)
    document, _, _ = _validate(admin, snapshot)
    tests = document["tests"]
    blocker = (assignments.case_review(document) or {}).get("blocker")
    return dict(title=document["title"], description=document["description"],
                language=document["language"], platform=document["platform"],
                test_count=len(tests), public_count=sum(t["public"] for t in tests),
                practice_count=sum(bool(t.get("practice")) for t in tests),
                max_score=sum(t["weight"] for t in tests), negative_score=document["negative_score"],
                result_policy=document["result_policy"], requires_deadline=document["result_policy"] == "after_deadline",
                sha256=snapshot.sha256, **({"review_blocker": blocker} if blocker else {}))


def copy_draft(admin, source: str, target: str, draft_id: str, *, creation_key, review_sha256,
               due_at=None, reauthorize=None):
    """Create a private independent draft, or return the first successful request's receipt."""
    admin._course(target)
    admin._validate_creation_key(creation_key)
    if not isinstance(review_sha256, str) or not re.fullmatch("[a-f0-9]{64}", review_sha256):
        raise ValueError(_STALE)
    try:
        due_at = utc_iso(due_at) if due_at is not None else None
    except (ValueError, TypeError, OverflowError):
        raise ValueError("새 마감 시각을 확인하세요.") from None
    request = _digest(["copy-draft-v1", source, target, draft_id, review_sha256, due_at])
    # A lost response may be retried after an edit, even when the original is
    # now incomplete. Never use this early lookup to bypass authorization.
    prepared = None
    if admin.created_draft_id(target, creation_key) is None:
        snapshot = _read_snapshot(admin, source, target, draft_id)
        if snapshot.sha256 == review_sha256:
            prepared = _validate(admin, snapshot)

    with admin.state._write() as connection:
        if reauthorize is not None and reauthorize() is False:
            raise PlatformAccessDenied("두 수업의 과제 관리 권한을 확인하세요.")
        scope = _scope(admin, connection, source, target, draft_id)
        previous = admin._previous_creation(connection, target, creation_key, request)
        if previous:
            return previous
        if not prepared or _snapshot(connection, source, target, scope).sha256 != review_sha256:
            raise ValueError(_STALE)
        document, archives, metadata = prepared
        if document["result_policy"] == "after_deadline" and not due_at:
            raise ValueError("마감 후 공개 방식에는 새 마감 시각이 필요합니다.")
        now = utc_iso()
        if due_at and due_at <= now:
            raise ValueError("새 마감은 현재 시각 이후로 지정하세요.")
        document.update(opens_at=None, due_at=due_at)
        new_id = new_public_id("draft")
        admin._insert_draft(connection, target, new_id, now, creation_key, request,
                            document, archives, metadata, imported=True)
    return admin.get_draft(target, new_id)
