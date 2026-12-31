"""Build one browser exercise from a teacher-authorized public release."""
from __future__ import annotations

import hashlib
import json

from . import assignment_documents
from .instructor_assignment_downloads import AssignmentDownloadUnavailable, InstructorAssignmentDownloads
from .instructor_assignment_handoff import _practice_snapshot
from .platform_bundle import BundleError, BundleStore
from .platform_state import PlatformNotFound


def _snapshot(admin, course_key, assignment_id, *, upcoming=False, student_id=None):
    # The visibility gate, examples, starter address and amended instructions
    # must describe the same course and instant, even during a replacement.
    with admin.state._connection() as db:
        db.execute("BEGIN")
        practice = _practice_snapshot(db, course_key, assignment_id, upcoming=upcoming, student_id=student_id)
        if not practice:
            raise PlatformNotFound("현재 수령할 수 있는 Python 과제와 공개 연습 예제를 확인하세요.")
        release = admin._release(db, course_key, assignment_id)
        # The original README identifies which examples were actually released.
        # A later correction to the instructions cannot add a new test.
        rows = db.execute("""
            SELECT CASE WHEN length(d.document_json)<=2097152 THEN d.document_json END,
                   CASE WHEN length(u.metadata_json)<=2097152 THEN u.metadata_json END
            FROM instructor_assignment_drafts d
            LEFT JOIN instructor_assignment_uploads u ON u.draft_id=d.draft_id AND u.role='starter'
            WHERE d.course_key=? AND d.published_assignment_id=? LIMIT 2
        """, (course_key, assignment_id)).fetchall()
        if len(rows) != 1:
            raise ValueError()
        original = json.loads(rows[0][0], object_pairs_hook=assignment_documents.unique_document_fields)
        metadata = json.loads(rows[0][1], object_pairs_hook=assignment_documents.unique_document_fields)
        current = assignment_documents.current(db, course_key, assignment_id, with_history=False)
        title, examples = practice
        if (not current or not isinstance(current["content"], str)
                or assignment_documents.digest(current["content"]) != current["sha256"]
                or (current["revision"] == 0 and current["content"] != original["description"])
                or title != original["title"].strip() or metadata["role"] != "starter"):
            raise ValueError()
        return (release, assignment_documents.starter_readme(original).encode(), metadata["source_sha256"],
                current["content"], examples)


def normalized_starter(source: bytes) -> str:
    """Match the text that students actually edit after ZIP import."""
    return source.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def public_lesson(admin, store, course_key, assignment_id, student_id=None):
    """Return only student-visible data. The caller must authorize the teacher or student."""
    return _lesson(admin, store, course_key, assignment_id, upcoming=False, student_id=student_id)


def _lesson(admin, store, course_key, assignment_id, *, upcoming, student_id=None):
    """Only the instructor's preflight may inspect a future release."""
    try:
        release, readme, source_hash, description, examples = _snapshot(
            admin, course_key, assignment_id, upcoming=upcoming, student_id=student_id)
        downloads = InstructorAssignmentDownloads(admin, store or BundleStore(admin.paths.bundles))
        files, _ = downloads._starter(release)
        if set(files) != {"README.md", "main.py"}:
            raise AssignmentDownloadUnavailable(
                "브라우저 연습은 README.md와 main.py만 있는 과제를 지원합니다. 학생 배포본 ZIP을 이용하세요.")
        source = files["main.py"]
        if (files["README.md"] != readme or len(source) > 512 * 1024
                or hashlib.sha256(source).hexdigest() != source_hash
                or b"\0" in source):
            raise ValueError()
        # Match the browser's source importer and textarea maxlength (UTF-16).
        starter = normalized_starter(source)
        if len(starter.encode("utf-16-le")) > 2 * 24_000:
            raise AssignmentDownloadUnavailable(
                "브라우저 연습은 시작 코드 24,000자까지 지원합니다. 학생 배포본 ZIP을 이용하세요.")
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError, BundleError, OSError):
        raise AssignmentDownloadUnavailable("공개된 과제 설명과 학생 배포본을 확인할 수 없습니다.") from None

    return practice_lesson(release["title"], description, starter, examples)


def practice_lesson(title, description, starter, examples):
    """One public file format for the live class and offline faculty catalog."""
    return {
        "id": "assigned", "topic": "수업 과제", "title": title,
        "task": description, "starter": starter,
        "cases": [{"name": example["title"], "input": example["input"], "output": example["output"]}
                  for example in examples],
    }
