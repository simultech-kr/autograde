"""Recognize unchanged, currently usable café exercises inside the disposable Mac class."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re


@lru_cache(maxsize=3)
def _expected(preset, lesson_json):
    # Cache only the hash-checked built-in material, never a teacher's archives,
    # course/session data or an authorization decision.
    from autograde import assignment_admin as admin, assignment_documents, python_workshop

    lesson = json.loads(lesson_json)
    document = python_workshop._lesson_document(lesson)
    starter = {"main.py": lesson["starter.py"].encode(),
               "README.md": assignment_documents.starter_readme(document).encode()}
    archives = {role: admin._archive_files({"main.py": lesson[role + ".py"].encode()})
                for role in ("negative", "solution")}
    archives["starter"] = admin._archive_files(starter)
    metadata = admin._draft_uploads(archives, "python")
    examples = dict(preset=preset, starter=lesson["starter.py"], partial=lesson["negative.py"],
                    solution=lesson["solution.py"])
    return document, archives, metadata, starter, examples


def _matches(db, release, assignment, course, row):
    from autograde import assignment_documents as docs, python_workshop as bank

    # Compare the complete immutable grading document, including private tests,
    # as well as any separately amended public instructions. Only dates may
    # differ: the release gate checks live opening/closing times.
    actual = json.loads(row["document_json"], object_pairs_hook=docs.unique_document_fields)
    actual.update(opens_at=None, due_at=None)
    lessons = bank._cafe_lessons()
    for preset in bank.CAFE_PRESETS:
        expected = _expected(preset, json.dumps(lessons[preset]))
        document, archives, metadata, _, _ = expected
        if document["title"] == release["title"] and json.dumps(actual, sort_keys=True) == json.dumps(
                document, sort_keys=True):
            break
    else:
        return None
    current = docs.current(db, course, assignment, with_history=False)
    if (not current or current["content"] != document["description"]
            or current["sha256"] != docs.digest(document["description"])
            or release["result_policy"] != document["result_policy"] or release["max_score"] != 100):
        return None
    # Bound corrupt BLOBs before reading. Never decompress a live ZIP or use
    # its reported hash alone as proof of the original source.
    uploads = db.execute("""
        SELECT u.role, CASE WHEN length(u.archive)<=65536 THEN u.archive END,
               CASE WHEN length(u.metadata_json)<=4096 THEN u.metadata_json END
        FROM instructor_assignment_uploads u JOIN instructor_assignment_drafts d USING(draft_id)
        WHERE d.course_key=? AND d.published_assignment_id=? AND d.deleted_at IS NULL LIMIT 4
    """, (course, assignment)).fetchall()
    if len(uploads) != 3 or {role for role, _, _ in uploads} != archives.keys():
        return None
    for role, data, raw in uploads:
        if data != archives[role] or json.loads(raw, object_pairs_hook=docs.unique_document_fields) != metadata[role]:
            return None
    return expected


def _delivered(scoped, release, expected):
    from autograde import assignment_admin as admin, assignment_documents, fixed_stdio_grader as grader
    from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads

    document, _, _, starter, _ = expected
    store = scoped.bundle_store
    files = InstructorAssignmentDownloads(scoped.assignments, store)
    if release["starter_size_bytes"] > 65536:
        return False
    address = release["starter_digest"].removeprefix("sha256:")
    path = store.root / "sha256" / address[:2] / address / "bundle.tar.gz"
    if str(path) != release["starter_path"] or files._starter(release)[0] != starter:
        return False

    def registered(kind, digest):
        path = Path(release[kind + "_path"])
        root = scoped.assignments.paths.instructor_inputs
        if path.parent != root / kind or not re.fullmatch("[a-f0-9]{64}", path.name):
            raise ValueError()
        return files._registered_tree(root.resolve() / kind / path.name, release[digest])

    tests = registered("data", "dataset_digest")
    if set(tests) != {"tests.json"}:
        return False
    grading = json.loads(tests["tests.json"], object_pairs_hook=assignment_documents.unique_document_fields)
    return (grading == admin._grading_configuration(document)
            and registered("assessment", "assessment_digest") ==
            {grader.RECIPE_FILE: grader.RECIPE, "grade.py": grader.ENTRYPOINT})


def cafe_examples(shelf, cookies, assignment):
    """Only return code from the reviewed bank. Fail closed without interrupting the guide."""
    if not isinstance(assignment, str) or not re.fullmatch("[A-Za-z0-9_-]{1,256}", assignment):
        return None
    try:
        from autograde import python_lab_sharing, python_web_policy as web
        from autograde.platform_state import utc_iso

        course = shelf.room["course"]
        scoped = shelf._access(cookies)
        admin = scoped.assignments

        def snapshot():
            with admin.state._connection() as db:
                db.execute("BEGIN")
                row = web._eligible(db, course, utc_iso(), assignment=assignment).fetchone()
                grant, shared = python_lab_sharing._status(db, course, assignment)
                if not shared or not web._configured(admin, row):
                    return None
                release = admin._release(db, course, assignment)
                expected = _matches(db, release, assignment, course, row)
                if expected is None:
                    return None
                return grant, web._revision(row), dict(release), expected

        before = snapshot()
        if not before or not _delivered(scoped, before[2], before[3]):
            return None
        # Do not hold a DB transaction over disk I/O. A revocation, replacement,
        # deadline or edit while checking the delivery invalidates this attempt.
        if snapshot() != before:
            return None
        shelf._access(cookies)
        return dict(before[3][-1])
    except Exception:
        # No instructor data or exception details cross into the guide.
        return None
