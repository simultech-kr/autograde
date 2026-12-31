"""Produce the portal's private assignment transfer and its public starter."""
from __future__ import annotations

from hashlib import sha256
import json

from autograde import assignment_admin as admin, python_semester
from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads


def make_archives(material: dict) -> tuple[bytes, bytes]:
    """Return (instructor.zip, starter.zip) without opening a course or executing code."""
    document, uploads, metadata = python_semester._original(material, {})
    blocker = (admin.case_review(document) or {}).get("blocker")
    if blocker:
        raise ValueError(blocker)
    starter = admin._zip_files(uploads["starter"], "python")
    if set(starter) != {"README.md", "main.py"} or not admin.practice_examples(document):
        raise ValueError("학생용 ZIP에는 제출 전 연습 예제가 있는 README.md와 main.py가 필요합니다.")
    admin._check_python_disclosure(
        document, material["solution.py"].encode(), admin._public_python_fields(document, starter)
    )

    # The portal requires a source draft ID but always allocates a new one on import.
    digest = sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()
    snapshot = dict(
        document=document, document_intact=True, origin="web", release=None,
        assignment_id=None, draft_id="draft_score_" + digest[:24],
        uploads={role: (data, json.dumps(metadata[role])) for role, data in uploads.items()},
    )
    # check_transfer uses the real importer to reject partial or incompatible exports.
    contents, _, transfer = InstructorAssignmentDownloads(None)._contents(snapshot, check_transfer=True)
    if transfer != "all":
        raise ValueError("교수자용 ZIP의 과제 설정과 채점 자료를 확인하세요.")
    return contents["all"], uploads["starter"]
