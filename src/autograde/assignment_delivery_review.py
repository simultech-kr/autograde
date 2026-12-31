"""Opt-in instructor review of the original materials and the latest instructions.

Do not execute code, alter past publications, or expose grading inputs. The
caller supplies a single authorized catalog page, never a user-selected ID list.
"""
from __future__ import annotations

import json

from .assignment_documents import current, unique_document_fields
from .platform_state import PlatformNotFound

REVIEWABLE = frozenset({"open", "scheduled", "closed", "hidden"})
INCOMPLETE = "확인 불가 · 과제 원본과 등록 파일을 확인하세요."
CLEAR = "자동 점검에서 발견된 항목 없음"


def eligible(item):
    return (item["origin"] == "web" and item["language"] == "python"
            and item["visibility"] in REVIEWABLE and item["assignment_id"] and item["draft_id"])


def _check(admin, connection, course, item):
    assignment = item["assignment_id"]
    row = connection.execute("""
        SELECT CASE WHEN length(d.document_json) <= 2097152 THEN d.document_json END
          FROM instructor_assignment_drafts d
          JOIN bundle_assignment_releases r
            ON r.assignment_id=d.published_assignment_id AND r.course_key=d.course_key
         WHERE d.course_key=? AND d.draft_id=? AND d.published_assignment_id=?
           AND d.deleted_at IS NULL AND r.active=1 AND d.revision=?
           AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x
                            WHERE x.assignment_id=r.assignment_id AND x.course_key=r.course_key)
        """, (course, item["draft_id"], assignment, item["revision"])).fetchone()
    if not row or not row[0]:
        return INCOMPLETE
    source = json.loads(row[0], object_pairs_hook=unique_document_fields)
    if (source.get("language") != "python" or source.get("mode") != "direct"
            or not source.get("tests")):
        return INCOMPLETE
    latest = current(connection, course, assignment, with_history=False)
    if not latest:
        return INCOMPLETE
    try:
        admin._check_python_starter(connection, item["draft_id"], source, revised=latest)
    except ValueError as exc:
        # Never return the text of a validation or archive exception.
        text = str(exc)
        if "정답 코드 전체" in text or "정답 코드와 같습니다" in text:
            return "정답 노출 의심 · 설명, 학생용 코드와 힌트를 확인하세요."
        if "비공개 테스트 입력" in text or "연습 예제 제공 여부" in text:
            return "입력 노출 의심 · 공개·비공개 테스트와 연습 예제를 확인하세요."
        if "케이스" in text or "배점" in text or "오답 기대 점수" in text:
            return "채점 기준 확인 · 테스트 입력과 예상 출력, 배점을 비교하세요."
        return INCOMPLETE
    return CLEAR


def review_page(admin, course, items):
    if len(items) > 20:
        raise ValueError("한 번에 현재 과제 목록 한 페이지만 점검하세요.")
    findings = {}
    with admin.state._connection() as db:
        db.execute("BEGIN")
        for item in items:
            if not eligible(item):
                continue
            try:
                findings[item["assignment_id"]] = _check(admin, db, course, item)
            except (ValueError, KeyError, OSError, TypeError, AttributeError, OverflowError,
                    RecursionError, PlatformNotFound):
                findings[item["assignment_id"]] = INCOMPLETE
    return findings
