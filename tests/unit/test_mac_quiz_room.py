"""Boundaries of the private Mac presenter. No real accounts or services."""
import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from scripts import build_bicycle_mac
from scripts.bicycle_mac import quiz_room as room


@pytest.fixture
def portal(monkeypatch):
    from autograde import python_lab_sharing, python_web_policy

    web = set()
    practice = set()
    monkeypatch.setattr(python_lab_sharing, "shared_release_ids", lambda *_: practice)
    monkeypatch.setattr(python_web_policy, "release_revisions", lambda *_: web)
    private = dict(title="미공개 초안", visibility="draft", published_assignment_id=None)
    drafts = [private] + [dict(title=f"문제 {n}", visibility=v, published_assignment_id=f"release_{n}")
                          for n, v in enumerate(("open", "open", "closed", "hidden", "scheduled", "inactive"))]
    state = Mock()
    state.list_bundle_dashboard_rows.return_value = []
    desk = object.__new__(room.QuizDesk)
    desk.keys, desk.seats, desk.course = {}, {"a": "one", "b": "two"}, "py"
    desk.admin = NS(state=state, list_drafts=lambda _: drafts)
    desk.closed, desk.checking = False, True
    desk.address = "https://127.0.0.1:30000/__quiz_desk"
    desk.control = NS(url=desk.address, is_closed=lambda: False, main_frame=object())
    desk.deadline, desk.wall = room.time.monotonic() + 20, room.time.time() + 20
    desk.open_role = Mock()
    source = dict(page=desk.control, frame=desk.control.main_frame)
    return NS(desk=desk, drafts=drafts, state=state, web=web, practice=practice, source=source,
              send=lambda command: desk.action(source, command))


def test_only_current_permissions_can_open_a_student_never_a_draft_or_old_key(portal):
    p = portal
    p.practice.add("release_0")
    info = p.send("progress")
    assert info["drafts"] == 1 and [s["title"] for s in info["lessons"]] == ["문제 0", "문제 1"]
    assert "release_" not in json.dumps(info) and "미공개 초안" not in str(info)
    first = info["lessons"][0]
    assert first["practice"] and not first["web"]
    command = "a:" + first["key"]
    assert not p.send(command)["ok"]
    p.web.add("release_0")
    assert p.send(command)["ok"]
    p.desk.open_role.assert_called_once_with("a", "release_0")
    p.web.clear()
    assert not p.send(command)["ok"]
    p.web.add("release_0")
    p.drafts[1]["visibility"] = "hidden"
    assert not p.send(command)["ok"]
    p.drafts[1]["visibility"] = "open"
    assert not p.send(command)["ok"]
    assert p.send("progress")["lessons"][0]["key"] != first["key"]
    assert p.desk.open_role.call_count == 1


def test_previous_score_is_scoped_to_role_and_assignment_and_unpublished_marks_are_hidden(portal):
    p = portal
    row = NS(student_key="one", assignment_id="release_1", latest_submission_id="one-second",
             submission_count=2, latest_state="graded", latest_score=0, latest_published_at=None)
    p.state.list_bundle_dashboard_rows.return_value = [row]
    p.state.get_bundle_previous_best.return_value = dict(score=60)
    assert p.send("progress")["lessons"][1]["a"] == "2차 접수 · 결과 대기"
    p.state.get_bundle_previous_best.assert_not_called()
    row.latest_published_at = "now"
    one, two = p.send("progress")["lessons"]
    assert one["a"] == one["b"] == two["b"] == "미제출"
    assert two["a"] == "2차 0점 · 이전 최고 60점"
    p.state.get_bundle_previous_best.assert_called_once_with("one-second")
    row.latest_state = "infra_failed"
    assert p.send("progress")["lessons"][1]["a"] == "접수·채점 확인 필요"


@pytest.mark.parametrize("override", ["page", "frame", "url", "wall", "deadline", "closed"])
def test_no_control_from_embedded_frames_another_document_or_after_expiry(portal, override):
    p = portal
    if override in ("page", "frame"):
        p.source[override] = object()
    elif override == "url":
        p.desk.control.url += "?other"
    elif override == "closed":
        p.desk.finish()
    else:
        setattr(p.desk, override, 0)
    for action in ("teacher", "results", "progress", "end"):
        assert not p.send(action)["ok"]
    p.desk.open_role.assert_not_called()


def test_no_external_actions_and_fresh_script_nonce(portal):
    for command in ("a:../instructor", "https://example.org", "a:release_0", "login", "a:" + "a" * 200, {}, None):
        assert not portal.send(command)["ok"]
    portal.desk.open_role.assert_not_called()
    first, second = room._controller(), room._controller()
    assert first["headers"]["Cache-Control"] == "no-store" and first["body"] != second["body"]
    assert "DESK_NONCE" not in first["body"]
    assert "frame-ancestors 'none'" in first["headers"]["Content-Security-Policy"]


@pytest.mark.parametrize("status,output", [(1, b"QUIZ_BROWSER_PASS"), (0, b""), (0, b"PASS"),
                                           (0, b"QUIZ_BROWSER_PASS\nFAIL")])
def test_packaging_requires_successful_quiz_browser_exercise(monkeypatch, tmp_path, status, output):
    monkeypatch.setattr(build_bicycle_mac.subprocess, "run", lambda *a, **kw: NS(returncode=status, stdout=output))
    with pytest.raises(ValueError, match="학생 포털"):
        build_bicycle_mac._quiz_trial(tmp_path, tmp_path, {})
