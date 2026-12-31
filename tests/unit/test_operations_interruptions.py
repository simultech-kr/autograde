"""Regression for an interrupted submission even after the intake window closes."""
from datetime import timedelta
import json
import sqlite3
from types import SimpleNamespace

import pytest

from autograde import grading_recovery as recovery, operations, operations_interruptions as stops
from autograde.domain import utc_iso
from autograde.instructor_web import InstructorWeb
from autograde.operations_web import matches, request
from autograde.platform_bundle_worker import GRADING_BUDGET_MESSAGE
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformAccessDenied
from test_bundle_platform_state import COURSE, NOW
from test_operations_queue import _classroom, worker_card


def setup(tmp_path, monkeypatch):
    ops, store, submit, now = _classroom(tmp_path, monkeypatch, NOW + timedelta(days=3))
    with store._write() as db:
        db.execute("""INSERT INTO admin_courses(course_key,code,name,year,semester,section,status,created_at,updated_at)
                      VALUES (?,?,?,2026,'fall','분반 1','active','now','now')""",
                   (COURSE, "CSE101", "알고리즘 <과제>"))
    web = SimpleNamespace(principal=SimpleNamespace(role="admin"), operations=ops, _base=InstructorWeb._base,
                          submission_review=object(), assignments=object())
    return web, store, submit, now


def stop(store, sid, at, kind="worker_interrupted", message="private-message"):
    return store.transition_bundle_submission(sid, "infra_failed", failure_code=kind, failure_message=message, at=at)


def retry(store, failed):
    recovery.retry_interrupted(store, course_key=COURSE, submission_id=failed.submission_id,
                               failure_at=failed.updated_at, actor_id="private-operator")


@pytest.mark.parametrize("feature", ["assignments", "submission_review"])
def test_missing_course_review_has_guidance_instead_of_dead_link(tmp_path, monkeypatch, feature):
    web, store, submit, now = setup(tmp_path, monkeypatch)
    stop(store, submit(1, "running", NOW + timedelta(minutes=1)), now)
    setattr(web, feature, None)
    html = request(web, "GET", stops.PATH, {}, {})[1]
    assert "미해결 1건" in html and "제출 코드 검토 기능 연결" in html
    assert "/submissions/interrupted" not in html


def test_old_disruption_recovery_and_another_failure(tmp_path, monkeypatch):
    web, store, submit, now = setup(tmp_path, monkeypatch)
    path = web.operations.paths.database
    at = NOW + timedelta(minutes=1)
    sid = submit(1, "running", at)
    receipt = store.get_bundle_receipt(sid)
    first = stop(store, sid, at + timedelta(seconds=1))
    report = web.operations.snapshot()
    assert "grading_interrupted" in report["alerts"] and "grading_failures" not in report["alerts"]
    assert report["grading"]["failed_24h"] == 0
    assert report["grading"]["interruptions"] == dict(total=1, worker=1, budget=0, sandbox=0, repeated=0)
    card = worker_card(report)
    assert report["readiness"]["state"] == "not_checked" and "reasons" not in card
    assert card["state"] == "warning"
    verified = web.operations.readiness._workers(report, None, False, None)
    assert "interruption" in verified["reasons"]
    assert "미해결" in card["summary"] or "해결되지" in card["summary"]
    for view in (report, web.operations.diagnostics()):
        body = json.dumps(view, ensure_ascii=False)
        assert not any(key in body for key in ("private-", COURSE, "CSE101", "알고리즘"))
    title, html = request(web, "GET", stops.PATH, {}, {})
    assert "중단" in title and "미해결 1건" in html
    assert "알고리즘 &lt;과제&gt;" in html and '<과제>' not in html and "분반 1" in html
    assert f'/courses/{COURSE}/instructor/submissions/interrupted' in html
    assert "private-" not in html and "<form" not in html
    monkeypatch.setattr(recovery, "utc_iso", lambda: utc_iso(now - timedelta(seconds=20)))
    retry(store, first)
    alive = web.operations.snapshot()
    assert alive["grading"]["queued"] == 1 and not alive["grading"]["interruptions"]["total"]
    assert "grading_interrupted" not in alive["alerts"] and worker_card(alive)["state"] == "ok"
    assert "처리 중" in request(web, "GET", stops.PATH, {}, {})[1]
    assert stops.by_course(path, 1) == []
    store.transition_bundle_submission(sid, "running", at=now - timedelta(seconds=10))
    stop(store, sid, now, "sandbox_execution_failed", GRADING_BUDGET_MESSAGE)
    after = web.operations.snapshot()
    expected = dict(total=1, worker=0, budget=1, sandbox=1, repeated=1)
    assert after["grading"]["interruptions"] == expected
    assert after["grading"]["failed_24h"] == 0
    group, = stops.by_course(path, 1)
    assert {k: group[k] for k in expected} == expected and group["last_failure"] == utc_iso(now)
    page = request(web, "GET", stops.PATH, {}, {})[1]
    assert "격리 실행 오류 1건" in page and "전체 시간 부족 1건" in page
    assert "개별 시간 제한" in " ".join(worker_card(after)["actions"])
    assert store.get_bundle_receipt(sid) == receipt


def test_read_consistency_across_retry(tmp_path, monkeypatch):
    web, store, submit, now = setup(tmp_path, monkeypatch)
    sid = submit(1, "running", NOW + timedelta(minutes=1))
    first = stop(store, sid, now - timedelta(minutes=2))
    normal = operations.interrupted_counts

    def concurrent(db, states):
        assert db.in_transaction
        retry(store, first)
        return normal(db, states)

    monkeypatch.setattr(recovery, "utc_iso", lambda: utc_iso(now))
    with monkeypatch.context() as hooks:
        hooks.setattr(operations, "interrupted_counts", concurrent)
        before = web.operations.snapshot()
    after = web.operations.snapshot()
    assert before["grading"]["interruptions"]["total"] == 1 and before["grading"]["queued"] == 0
    assert after["grading"]["interruptions"]["total"] == 0 and after["grading"]["queued"] == 1


def test_non_recoverable_failures_not_in_interruption_count(tmp_path, monkeypatch):
    web, store, submit, now = setup(tmp_path, monkeypatch)
    for index, kind in enumerate(("submission_receipt_missing", "grading_worker_failed"), 1):
        stop(store, submit(index, "running", NOW + timedelta(minutes=index)), now, kind)
    report = web.operations.snapshot()
    assert not report["grading"]["interruptions"]["total"]
    assert "grading_interrupted" not in report["alerts"]
    assert not stops.by_course(web.operations.paths.database, 1)


@pytest.mark.parametrize("role", [None, "instructor", "assistant", "evaluator"])
def test_personal_admin_required_before_db_access(role):
    principal = SimpleNamespace(role=role) if role else None
    with pytest.raises(PlatformAccessDenied):
        request(SimpleNamespace(principal=principal), "GET", stops.PATH, {}, {})


def test_route_method_and_offline_error_handling(tmp_path, monkeypatch):
    web, _, _, _ = setup(tmp_path, monkeypatch)
    assert matches(stops.PATH) and matches(stops.PATH + "/page/2")
    for suffix in ("/page/0", "/page/-1", "/page/0001", "/page/1000000", "/extra"):
        assert not matches(stops.PATH + suffix)
    assert request(web, "GET", stops.PATH + "/page/2", {}, {}).status == 303
    with pytest.raises(PlatformAPIError) as error:
        request(web, "POST", stops.PATH, {}, {})
    assert error.value.status == 405
    with pytest.raises(PlatformAPIError) as error:
        request(web, "GET", stops.PATH, {"page": "2"}, {})
    assert error.value.status == 400
    web.operations.paths = SimpleNamespace(database=tmp_path / "private-new.sqlite3")
    with pytest.raises(PlatformAPIError) as error:
        request(web, "GET", stops.PATH, {}, {})
    assert error.value.status == 503 and not web.operations.paths.database.exists()


def test_unmapped_course_kept_out_of_links(tmp_path, monkeypatch):
    web, store, submit, now = setup(tmp_path, monkeypatch)
    sid = submit(1, "running", NOW + timedelta(minutes=1))
    stop(store, sid, now)
    with store._write() as db:
        db.execute("DELETE FROM admin_courses WHERE course_key=?", (COURSE,))
    _, html = request(web, "GET", stops.PATH, {}, {})
    assert "미해결 1건" in html and "수업 연결 확인 필요" in html and "/submissions/interrupted" not in html


def test_paginated_groups_totals_and_stable_order(tmp_path):
    path = tmp_path / "db.sqlite3"
    db = sqlite3.connect(path)
    try:
        db.executescript("""
          CREATE TABLE admin_courses (course_key TEXT PRIMARY KEY,code,name,year,semester,section,status);
          CREATE TABLE bundle_assignment_releases (assignment_id TEXT PRIMARY KEY,course_key);
          CREATE TABLE bundle_submission_requests (submission_id TEXT PRIMARY KEY,assignment_id,updated_at,
             state,failure_code,failure_message);
          CREATE TABLE bundle_grading_retries (submission_id TEXT);
        """)
        for i in range(26):
            code = f"class-{i:02}"
            db.execute("INSERT INTO admin_courses VALUES (?,?,?,2026,'fall','A','active')",(code,code,code))
            db.execute("INSERT INTO bundle_assignment_releases VALUES (?,?)",(code,code))
            db.execute("INSERT INTO bundle_submission_requests VALUES (?,?,1,'infra_failed','worker_interrupted','')",
                       (code,code))
        db.commit()
    finally:
        db.close()
    first, second = stops.by_course(path, 1), stops.by_course(path, 2)
    assert len(first) == 25 and len(second) == 1 and second[0]["course_key"] == "class-25"
    assert all(r["unresolved"] == r["groups"] == 26 for r in first + second)
    assert not stops.by_course(path, 3)
