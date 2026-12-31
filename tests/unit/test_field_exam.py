"""Run the guest exam checks on disposable course data and the real HTTP routes."""
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import json
from pathlib import Path
import sys

import pytest

_original = sys.path[:]
try:
    _tests = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(_tests / "isolated/classroom_vm"), str(_tests / "integration")]
    import boot_lesson
    import field_exam
    import transfer_lesson
    from test_exam_paper_http import AUTH, COURSE, WEB, exam_http, register_member
finally:
    sys.path[:] = _original


@pytest.fixture
def trial(exam_http, monkeypatch):
    env = exam_http
    env.clock[0] = datetime.now(timezone.utc)
    register_member(env.state, "20260003", [COURSE])

    class LocalConnection(HTTPConnection):
        def __init__(self, host, port, *, timeout, context):
            assert (host, port) == ("127.0.0.1", 20010)
            super().__init__(*env.server.server_address[:2], timeout=timeout)

        def request(self, method, path, body, headers):
            if method == "POST":
                assert headers["Origin"] == "https://127.0.0.1:20010"
                headers["Origin"] = WEB
            return super().request(method, path, body, headers)

    class LocalClient(boot_lesson.Client):
        def __init__(self):
            self.headers, self.port, self.context = {}, 20010, None

    monkeypatch.setattr(boot_lesson, "HTTPSConnection", LocalConnection)
    monkeypatch.setattr(boot_lesson, "Client", LocalClient)

    def run(saved, before):
        teacher = LocalClient()
        teacher.headers["Authorization"] = AUTH
        students = transfer_lesson.students(boot_lesson, dict.fromkeys(("20260001", "20260003"), "student-pass-2026"))
        return field_exam.exercise(boot_lesson, teacher, COURSE, students, saved, before)

    return run


def test_exam_history_and_withdrawal_survive_new_logins(trial, exam_http):
    saved = {}
    assert trial(saved, True) is True
    raw = json.dumps(saved)
    assert len(raw.encode()) <= 600 and set(saved) == {"exam"}
    assert {k: revision for k, (_, revision) in saved["exam"].items()} == {"live": 3, "withdrawn": 4}
    # The backup probe publishes and withdraws a separate future paper between guests.
    papers = exam_http.papers
    now = exam_http.clock[0]
    draft = papers.create(COURSE, title="Backup probe", actor="probe", opens_at=now + timedelta(days=1),
                          closes_at=now + timedelta(days=2))
    key = draft["paper_id"]
    upload = papers.upload(COURSE, key, revision=draft["revision"], data=field_exam._pdf("probe"), actor="probe")
    paper = papers.publish(COURSE, key, revision=upload["revision"], actor="probe")
    papers.archive(COURSE, key, revision=paper["revision"], actor="probe")
    assert trial(json.loads(raw), False) is True


@pytest.mark.parametrize("label", ["live", "withdrawn"])
def test_exam_rejects_missing_history_before_incrementing_it(trial, exam_http, label):
    saved = {}
    assert trial(saved, True)
    with exam_http.state._write() as db:
        deleted = db.execute("DELETE FROM exam_paper_requests WHERE paper_id=? AND student_id="
                             "(SELECT MIN(student_id) FROM exam_paper_requests)", (saved["exam"][label][0],))
        assert deleted.rowcount == 1
    with pytest.raises(AssertionError):
        trial(saved, False)
