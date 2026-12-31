"""Current direct-upload interruptions. Keep this independent of the receipt date window."""
from __future__ import annotations

from contextlib import closing
import sqlite3
import time

_KEYS = frozenset(("total", "worker", "sandbox", "budget", "repeated"))
PAGE_SIZE = 25
PATH = "/instructor/operations/interruptions"
_TOTALS = """
    COUNT(*) AS total,
    COUNT(*) FILTER (WHERE r.failure_code='worker_interrupted') AS worker,
    COUNT(*) FILTER (WHERE r.failure_code='sandbox_execution_failed' AND r.failure_message=?) AS budget,
    COUNT(*) FILTER (WHERE EXISTS (
        SELECT 1 FROM bundle_grading_retries h WHERE h.submission_id=r.submission_id)) AS repeated
"""


def checked_counts(value):
    """Return a closed aggregate. Booleans, unknown fields and partial counts are not measurements."""
    if not isinstance(value, dict) or value.keys() != _KEYS:
        return None
    if not all(type(n) is int and 0 <= n < 2**63 for n in value.values()):
        return None
    if (value["worker"] + value["sandbox"] != value["total"]
            or value["budget"] > value["sandbox"] or value["repeated"] > value["total"]):
        return None
    return value.copy()


def interrupted_counts(db, states):
    # Same WAL snapshot and progress budget as OperationsService. The partial
    # index from schema 27 covers these states. A retry is not a new receipt.
    if not states.get("infra_failed"):
        return dict(total=0, worker=0, sandbox=0, budget=0, repeated=0)
    from .grading_recovery import INTERRUPTED_SQL
    from .platform_bundle_worker import GRADING_BUDGET_MESSAGE
    total, worker, budget, repeated = db.execute(f"""
        SELECT {_TOTALS}
        FROM bundle_submission_requests r
        WHERE {INTERRUPTED_SQL}
    """, (GRADING_BUDGET_MESSAGE,)).fetchone()
    return dict(total=total, worker=worker, sandbox=total-worker, budget=budget, repeated=repeated)


def by_course(path, page):
    """An explicit admin read. Never put course names into shared snapshots or support exports."""
    from .grading_recovery import INTERRUPTED_SQL
    from .platform_bundle_worker import GRADING_BUDGET_MESSAGE
    if type(page) is not int or not 1 <= page <= 999999 or path.is_symlink() or not path.is_file():
        raise ValueError("invalid interruption report")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        deadline = time.monotonic() + 2
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        # Keep unassigned rows visible as one review group, never as a link.
        rows = db.execute(f"""
            WITH grouped AS (
                SELECT c.course_key, c.code, c.name, c.year, c.semester, c.section, c.status,
                       MAX(r.updated_at) AS last_failure, {_TOTALS}
                FROM bundle_submission_requests r
                LEFT JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id
                LEFT JOIN admin_courses c ON c.course_key=a.course_key
                WHERE {INTERRUPTED_SQL}
                GROUP BY c.course_key
            )
            SELECT *, total-worker AS sandbox, COUNT(*) OVER () AS groups,
                   SUM(total) OVER () AS unresolved FROM grouped
            ORDER BY last_failure DESC, course_key ASC LIMIT ? OFFSET ?
        """, (GRADING_BUDGET_MESSAGE, PAGE_SIZE, (page - 1) * PAGE_SIZE))
        return [dict(row) for row in rows]


def readiness(report, warnings, details, actions):
    """Guide the operator, without changing the server-wide signal sent to other courses."""
    grade = report.get("grading")
    if not isinstance(grade, dict):
        return []
    alerts = report.get("alerts")
    marked = isinstance(alerts, (list, tuple)) and "grading_interrupted" in alerts
    if not marked and "interruptions" not in grade:
        return []  # Earlier observations cannot confirm an all-time zero.
    record = checked_counts(grade.get("interruptions"))
    if record is None or bool(record["total"]) != marked:
        warnings.append("채점 중단 집계를 확인할 수 없습니다.")
        actions.append("운영 현황을 새로고침하고 중단된 채점 목록과 대조하세요.")
        return ["interruption_unknown"]
    if not record["total"]:
        details.append("미해결 채점 중단 없음")
        return []
    warnings.append(f'전체 기간에 아직 해결되지 않은 채점 중단이 {record["total"]:,}건 있습니다.')
    details.append(f'작업자 중단 {record["worker"]:,}건 · 격리 실행 오류 {record["sandbox"]:,}건')
    if record["budget"]:
        details.append(f'격리 실행 오류 중 전체 채점 시간 부족 {record["budget"]:,}건')
        actions.append("학생 코드의 개별 시간 제한과 구분하세요. 대기열과 서버 부하를 먼저 확인하세요.")
    if record["repeated"]:
        details.append(f'중단된 접수 중 이전 복구 요청이 있는 건 {record["repeated"]:,}건')
    actions.extend(("이전 작업 종료와 채점 환경을 확인하고 기준 답안으로 시험하세요.",
                    "담당 교수자가 수업 개요 → 중단된 채점 확인에서 기존 접수 한 건을 먼저 복구하세요."))
    return ["interruption"]
