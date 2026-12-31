"""Student-owned immutable receipts. Neither client may name an owner or a path."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import re

from .platform_bundle import BundleError, BundleStorageError
from .platform_service import PlatformAPIError, PlatformFileResponse
from .platform_state import PlatformAccessDenied, PlatformNotFound, PlatformStateError, utc_iso
from .submission_archive import SubmissionArchive
from .submission_presentation import active_release_guard

LIMIT = 100
# Both the IDE and the browser can submit. Their request hashes describe
# different envelopes. A source is always bound to the immutable receipt.
_MATCH = """
    FROM bundle_submission_requests r
    LEFT JOIN bundle_submission_receipts t
      ON t.submission_id=r.submission_id AND t.student_id=r.student_id
      AND t.assignment_id=r.assignment_id AND t.course_key=:course
      AND t.source_digest=r.source_digest AND t.source_size_bytes=r.source_size_bytes
      AND t.received_at=r.received_at
    WHERE r.student_id=:student AND r.assignment_id=:assignment
"""


@dataclass(frozen=True)
class Source:
    digest: str
    size: int
    version: int
    receipt_id: str


@contextmanager
def _owned(service, assignment, *, session=None, token=None, credential=None):
    """Re-evaluate the grant, enrollment and visible release in the same snapshot."""
    state = service.state
    now = utc_iso(service._aware_now())
    with state._connection() as db:
        db.execute("BEGIN")
        if credential is None:
            if not state._active_bundle_session_row(db, session_id=session.session_id,
                    student_id=session.student_id, course_key=service.course_key,
                    access_token_hash=service._access_verifier(token), now=now):
                raise PlatformAccessDenied("session unavailable")
            student = session.student_id
        else:
            from .student_portal_data import validate_credential
            if credential.course_key != service.course_key:
                raise PlatformAccessDenied("enrollment unavailable")
            validate_credential(db, credential)
            student = credential.student_id
        params = dict(student=student, course=service.course_key, assignment=assignment, now=now)
        # Closing an assignment stops new submissions. It does not hide
        # a student's existing work. Archival and withdrawal do hide it.
        if not db.execute(f"""SELECT 1 FROM bundle_assignment_releases a
                WHERE a.assignment_id=:assignment AND a.course_key=:course
                  AND a.ready=1 AND a.active=1 AND (a.opens_at IS NULL OR a.opens_at<=:now)
                  {active_release_guard(db)}""", params).fetchone():
            raise PlatformNotFound("assignment unavailable")
        yield db, params


def source_record(service, assignment, submission_id, **grant):
    with _owned(service, assignment, **grant) as (db, params):
        row = db.execute("""
            SELECT t.receipt_id, r.source_digest, r.source_size_bytes,
                (SELECT COUNT(*) FROM bundle_submission_requests p
                 WHERE p.student_id=r.student_id AND p.assignment_id=r.assignment_id
                   AND (p.received_at, p.rowid) <= (r.received_at, r.rowid)) AS version
            """ + _MATCH + " AND r.submission_id=:sid", dict(params, sid=submission_id)).fetchone()
        if not row or not row["receipt_id"]:
            raise PlatformNotFound("accepted source unavailable")
        return Source(row["source_digest"], row["source_size_bytes"], row["version"], row["receipt_id"])


def _options(query):
    if not query:
        return 1, None
    if (set(query) <= {"page", "version"} and isinstance(query.get("page"), str)
            and re.fullmatch(r"[1-9][0-9]{0,8}", query["page"])
            and (("version" not in query and query["page"] == "1")
                 or (isinstance(query.get("version"), str) and re.fullmatch(r"[0-9a-f]{64}", query["version"])))):
        return int(query["page"]), query.get("version")
    raise PlatformAPIError(400, "invalid_query", "invalid history page or version")


def _page(service, assignment, session, token, page):
    start = (page - 1) * LIMIT
    # A new grade does not reorder code versions. A changed membership,
    # receipt or source must never silently renumber another page.
    digest = hashlib.sha256(b"autograde.ide.history.v1\n")
    digest.update(json.dumps([service.course_key, session.student_id, assignment]).encode())
    items = []
    total = 0
    with _owned(service, assignment, session=session, token=token) as (db, params):
        cursor = db.execute("""SELECT t.receipt_id, r.submission_id, r.received_at,
                             r.source_digest, r.source_size_bytes"""
                            + _MATCH + " ORDER BY r.received_at DESC, r.rowid DESC", params)
        for total, row in enumerate(cursor, 1):
            if not row["receipt_id"]:
                raise PlatformStateError("inconsistent submission receipt")
            digest.update(json.dumps(tuple(row), separators=(",", ":")).encode())
        if total > start:
            rows = db.execute("SELECT r.* " + _MATCH +
                              " ORDER BY r.received_at DESC, r.rowid DESC LIMIT :limit OFFSET :start",
                              dict(params, limit=LIMIT, start=start))
            for row in rows:
                item = service._bundle_submission_projection(service.state._bundle_submission(row))
                # The IDE needs only public recovery hints, not worker diagnostics.
                failure = item.pop("failure", None)
                if failure and failure["code"] in {"worker_interrupted", "sandbox_execution_failed"}:
                    item["failure"] = {"code": failure["code"], "message": "grading interrupted"}
                items.append(item)
    return dict(submissions=items, has_more=total > start + LIMIT, limit=LIMIT, total=total,
                page=page, version=digest.hexdigest())


def history(service, token, assignment, query):
    page, expected = _options(query)
    session, _ = service._authorize(token)
    assignment = service._safe_identifier(assignment, "assignment_id")
    service._enforce_session_assignment_scope(session, "bundle", assignment)
    try:
        result = _page(service, assignment, session, token, page)
        if expected and expected != result["version"]:
            raise PlatformAPIError(409, "history_changed", "submission history changed")
        if page > 1 and not result["submissions"]:
            raise PlatformAPIError(400, "invalid_query", "history page is out of range")
        # Recheck any withdrawal while projecting a long history.
        with _owned(service, assignment, session=session, token=token):
            return result
    except PlatformAccessDenied as exc:
        raise PlatformAPIError(403, "access_denied", "history unavailable") from exc
    except PlatformNotFound as exc:
        raise PlatformAPIError(404, "not_found", "assignment unavailable") from exc
    except PlatformStateError as exc:
        raise PlatformAPIError(503, "history_unavailable", "history unavailable") from exc


def source_download(service, token, submission_id):
    session, _ = service._authorize(token)
    sid = service._safe_identifier(submission_id, "submission_id")
    if not sid.startswith("bsub_"):
        raise PlatformAPIError(404, "not_found", "submission source unavailable")
    try:
        request = service.state.get_owned_bundle_submission(
            access_token_hash=service._access_verifier(token), course_key=service.course_key,
            submission_id=sid, at=service._aware_now())
        assignment = request.assignment_id
        service._enforce_session_assignment_scope(session, "bundle", assignment)
        record = source_record(service, assignment, sid, session=session, token=token)
        artifact = SubmissionArchive(service.bundle_store)._artifact(record.digest)
        if artifact.compressed_bytes != record.size:
            raise BundleStorageError("incorrect size")
        if record != source_record(service, assignment, sid, session=session, token=token):
            raise PlatformNotFound("receipt changed")
    except PlatformNotFound as exc:
        raise PlatformAPIError(404, "not_found", "accepted source unavailable") from exc
    except PlatformAccessDenied as exc:
        raise PlatformAPIError(403, "access_denied", "source unavailable") from exc
    except (BundleError, OSError, PlatformStateError) as exc:
        raise PlatformAPIError(503, "bundle_delivery_unavailable", "submission source unavailable") from exc
    return PlatformFileResponse(200, artifact.path, "application/gzip", {
        "Content-Disposition": f'attachment; filename="{sid}.tar.gz"',
        "ETag": f'"{artifact.archive_sha256}"', "X-Autograde-SHA256": artifact.archive_sha256,
    }, expected_sha256=record.digest)
