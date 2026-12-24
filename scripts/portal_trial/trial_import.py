"""Local evidence for the edited addition exercise in an authorized trial room."""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
import json


@lru_cache(maxsize=1)
def _addition():
    # The isolated launcher adds the verified backend to sys.path after startup.
    from autograde.assignment_admin import _draft_uploads, _private_archives
    from autograde.python_workshop import build_workshop

    template = build_workshop("python-addition")
    archives, _ = _private_archives(template["grading"], "python")
    archives["starter"] = template["starter"]
    return template["document"], _draft_uploads(archives, "python"), max(map(len, archives.values()))


def _fingerprint(db, key, document):
    template, uploads, limit = _addition()
    description = document.get("description")
    if not isinstance(description, str) or not description.strip():
        return None
    if "".join(description.split()) == "".join(template["description"].split()):
        return None
    # Changing the title and assigning a new deadline at import are optional.
    expected = template | {k: document[k] for k in ("title", "description", "due_at")}
    encoded = json.dumps(document, sort_keys=True)
    if encoded != json.dumps(expected, sort_keys=True):
        return None
    # Check the real bytes as well as the individual source hashes in metadata.
    # Never unpack an arbitrary teacher ZIP during the guide's periodic refresh.
    seen = set()
    for role, metadata, data in db.execute("""
            SELECT role, metadata_json, CASE WHEN length(archive)<=? THEN archive END
            FROM instructor_assignment_uploads WHERE draft_id=?""", (limit, key)):
        if (role not in uploads or not data or json.loads(metadata) != uploads[role]
                or sha256(data).hexdigest() != uploads[role]["sha256"]):
            return None
        seen.add(role)
    return sha256(encoded.encode()).digest() if seen == uploads.keys() else None


def find_import(room, scoped, draft_id=None) -> tuple[str, str | None] | None:
    """Discover one private import; only follow a publication by its original draft ID.

    The caller verifies the faculty session first. The import event proves use of
    the importer, not which file was selected or whether the app was restarted.
    """
    course = room["course"]
    pinned = room.get("_trial_imports", {})
    match = None
    with scoped.assignments.state._connection() as db:
        db.execute("BEGIN")
        rows = db.execute("""
            SELECT d.draft_id, d.published_assignment_id, d.revision, d.document_json
            FROM instructor_assignment_drafts d
            WHERE d.course_key=:course AND d.deleted_at IS NULL
              AND ((:key IS NULL AND d.published_assignment_id IS NULL) OR d.draft_id=:key)
              AND EXISTS (SELECT 1 FROM instructor_assignment_events e
                          WHERE e.course_key=d.course_key AND e.draft_id=d.draft_id
                            AND e.action='imported_assignment_archive')
              AND (d.published_assignment_id IS NULL OR EXISTS (
                  SELECT 1 FROM instructor_assignment_events p
                  JOIN bundle_assignment_releases r ON r.assignment_id=p.assignment_id
                  WHERE p.course_key=d.course_key AND p.draft_id=d.draft_id AND p.action='published'
                    AND p.assignment_id=d.published_assignment_id AND r.course_key=d.course_key
                    AND r.active=1 AND r.ready=1
                    AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x
                                    WHERE x.assignment_id=r.assignment_id)))""",
            {"course": course, "key": draft_id})
        for key, published, revision, raw in rows:
            # Only revision 1 attests to an edit made *before* import. Once
            # observed, identical re-saves may advance the revision counter.
            previous = pinned.get((course, key))
            if previous is None and revision != 1:
                continue
            try:
                digest = _fingerprint(db, key, json.loads(raw))
            except (ValueError, KeyError, TypeError, AttributeError):
                return None
            if digest is None or (previous is not None and previous != digest):
                continue
            if match is not None:
                return None
            match = (key, published, digest)
    if match is None:
        return None
    key, published, digest = match
    room.setdefault("_trial_imports", {})[course, key] = digest
    return key, published
