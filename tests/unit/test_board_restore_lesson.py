"""Simulate incomplete or cross-course responses without starting a VM or a server."""
from pathlib import Path
import sys
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
try:
    import board_restore_lesson as check
finally:
    sys.path.pop(0)


BASE = "/courses/test-course/instructor"
ASSIGNMENT = "draft_bicycle"
TITLE = "캠퍼스 자전거 대여료 계산하기"


class Instructor:
    def __init__(self, *, repeat=1, fault=""):
        self.repeat = repeat
        self.fault = fault
        self.headers = {"Cookie": "previous"}
        self.calls = []
        self.revoked = False

    def request(self, url, *, status=200, form=None):
        self.calls.append(url)
        path = urlsplit(url).path
        query = parse_qs(urlsplit(url).query)
        if path == "/instructor/logout":
            assert status == 303 and form == {"csrf": "csrf"}
            self.headers.clear()
            self.revoked = True
            return "/instructor/login"
        if self.revoked:
            assert self.headers["Cookie"] == "previous" and status == 401
            return {"error": "unauthorized", "rows": []} if self.fault == "revoked" else {"error": "unauthorized"}
        if path == BASE and not query:
            return f'<a href="{BASE}?view=board">board</a>'.encode()
        if path.startswith(BASE + "/semester-results"):
            policy, = query["policy"]
            target = BASE + "/semester-results/grades.csv"
            if path == target:
                assert query == dict(policy=[policy], scope=["all"], snapshot=["d"])
                score = "60" if self.fault == policy else "100"
                peer = "0,0" if self.fault == "peer" else ","
                return (f"학번,이름,{TITLE},총점\n990001,,{score},{score}\n990002,,{peer}\n").encode("utf-8-sig")
            return f'<a href="{target}?scope=all&amp;policy={policy}&amp;snapshot=d">CSV</a>'.encode()
        selected = query.get("assignment_id", [None])[0]
        assert selected in (None, ASSIGNMENT)
        scope = "pinned" if selected and self.fault != "scope" else "all"
        counts = dict(accepted=1 if self.fault == "missing-acceptance" else 2,
                      resubmitted=self.repeat, waiting=0, published=1, errors=0)
        if path == BASE:
            assert query["view"] == ["board"]
            labels = "".join(f'<dd data-count="{key}">{n}명</dd>' for key, n in counts.items())
            missing = 0 if self.fault == "html" and selected else 1
            return (f'<div data-board-scope="{scope}" data-course="test-course" data-selected="{selected or ""}">'
                    f'<div data-board-list><article data-assignment="{ASSIGNMENT}">{TITLE}'
                    f'전체 제출 1명 / 2명 미제출 {missing}명{labels}</article></div></div>').encode()
        assert path == BASE + "/overview/live"
        row = dict(assignment=ASSIGNMENT, title=TITLE, due="", submitted=1, enrolled=2, **counts)
        if self.fault == "private":
            row["student_key"] = "990001"
        if self.fault == "count":
            row["submitted"] = True
        course = "other" if self.fault == "course" else "test-course"
        return dict(schema="autograde.course-board.v1", course=course, scope=scope, selected=selected,
                    total=1, rows=[row], as_of="2026-12-29 12:00:00")


@pytest.mark.parametrize("phase", ["before", "after", "resubmitted"])
def test_both_scopes_and_student_counts(phase):
    client = Instructor(repeat=int(phase == "resubmitted"))
    assert check.watch(client, BASE, ASSIGNMENT, phase)
    assert client.calls == [BASE, BASE + "?view=board", BASE + "/overview/live",
                            BASE + "?view=board&assignment_id=" + ASSIGNMENT,
                            BASE + "/overview/live?assignment_id=" + ASSIGNMENT]


@pytest.mark.parametrize("fault", ["html", "scope", "course", "count", "private", "old-count", "missing-acceptance"])
def test_rejects_stale_mismatched_or_private_board(fault):
    teacher = Instructor(repeat=int(fault != "old-count"), fault=fault)
    with pytest.raises(AssertionError):
        check.watch(teacher, BASE, ASSIGNMENT, "resubmitted")


@pytest.mark.parametrize("fault", ["", "latest", "best", "peer", "revoked"])
def test_after_resubmit_uses_fresh_login_and_requires_both_exports(monkeypatch, fault):
    client = Instructor(fault=fault)
    lesson = SimpleNamespace(guard=lambda: "new", field=lambda _: "csrf")
    saved = dict(course="test-course", assignment=ASSIGNMENT, transfer={"counter": 28}, boot="original",
                 first=["version", 60, "digest"])

    def instructor(vm, credentials, before):
        assert vm is lesson and not before and credentials["counter"] == 45
        return client

    def load(path):
        assert path == "transfer_lesson.py"
        return dict(load_lesson=lambda: lesson, instructor=instructor,
                    OWNER="990001", OTHER="990002", NOTE="not-for-publication")

    monkeypatch.setattr(check, "runpy", SimpleNamespace(run_path=load))
    monkeypatch.setattr(check, "time", SimpleNamespace(time=lambda: 1355))
    if fault:
        with pytest.raises(AssertionError):
            check.resubmitted(saved)
    else:
        assert check.resubmitted(saved)
        for policy in ("latest", "best"):
            assert BASE + "/semester-results/grades.csv?scope=all&policy=" + policy + "&snapshot=d" in client.calls
    assert saved["transfer"]["counter"] == 28 and client.revoked
