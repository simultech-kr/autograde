"""Exercise save_submit in a synthetic HTTPS classroom with the installed VS Code extension.

Only the instructor session is used here. The extension polls and acknowledges
the command itself. The caller handles the separate save and submission dialogs.
"""
from contextlib import closing
from dataclasses import dataclass, field
from http.client import HTTPSConnection
import json
import re
import secrets
import time


_API = "/instructor/api/v1"
_MESSAGE = "자전거 요금 과제의 답안을 확인하고 제출해 주세요."


def _receipts(detail):
    return [item["submission_id"] for item in detail["submissions"]]


@dataclass(repr=False)
class _SaveSubmit:
    teacher: object
    course: str
    student: str
    assignment: str
    before: list[str] = field(init=False)
    queued: dict = field(init=False)

    @property
    def path(self):
        return f"{_API}/courses/{self.course}/classroom/students/{self.student}"

    def detail(self):
        data = self.teacher.request(f"{self.path}?assignment_id={self.assignment}")
        assert data["course_key"] == self.course and data["selected_assignment_id"] == self.assignment
        assert data["student"]["student_key"] == self.student
        return data["student"]

    def _wait(self, *statuses):
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            detail = self.detail()
            command, = [row for row in detail["commands"] if row["command_id"] == self.queued["command_id"]]
            for field in ("kind", "assignment_id", "created_by", "message", "created_at", "expires_at"):
                assert command[field] == self.queued[field]
            if command["status"] in statuses:
                return command, detail
            assert command["status"] in ("queued", "received", "accepted"), "Unexpected command outcome"
            time.sleep(.25)
        raise TimeoutError("Instructor did not observe the expected classroom command state")

    def respond(self, page, *, accept=True):
        """Answer only the instructor Quick Pick. Leave submission consent to the student."""
        picker = page.locator(".quick-input-widget:visible").filter(has_text="교수자 요청")
        rows = picker.locator(".monaco-list-row:visible")
        approve = rows.filter(has_text="수락").filter(has_text=_MESSAGE)
        decline = rows.filter(has_text="거절")
        approve.wait_for(timeout=35_000)
        assert decline.is_visible() and "현재 과제 저장·제출" in picker.inner_text()
        command, detail = self._wait("received")
        assert detail["connection"]["environment"]["ide"] == "vscode"
        assert command["received_at"]
        assert all(command[key] is None for key in ("accepted_at", "finished_at", "result_code", "result"))
        assert _receipts(detail) == self.before and not page.locator(".monaco-dialog-box:visible").count()
        (approve if accept else decline).click()
        picker.wait_for(state="hidden")
        if accept:
            # A previously unresolved upload may finish the command immediately.
            command, detail = self._wait("accepted", "failed", "completed")
            assert command["accepted_at"]
            if command["status"] == "accepted":
                assert all(command[key] is None for key in ("finished_at", "result_code", "result"))
                assert _receipts(detail) == self.before
        else:
            self.check("declined", "student_declined")

    def check(self, status, result_code, receipt=None):
        """Validate the terminal instructor record and return only non-identifying evidence."""
        assert status in ("completed", "declined", "failed")
        command, detail = self._wait(status)
        assert command["result_code"] == result_code
        accepted = status != "declined"
        assert (command["accepted_at"] is not None) is accepted
        times = [command["created_at"], command["received_at"]]
        if accepted:
            times.append(command["accepted_at"])
        times.append(command["finished_at"])
        assert all(times) and times == sorted(times) and times[-1] < command["expires_at"]
        if status == "completed":
            assert result_code == "submission_received" and receipt and receipt not in self.before
            assert command["result"] == {"submission_id": receipt}
            assert _receipts(detail) == [receipt, *self.before][:20]
            latest = detail["submission"]["latest"]
            assert detail["submission"]["submitted"] and latest["submission_id"] == receipt
            assert latest["assignment_id"] == self.assignment and latest["code_version"]
            assert command["accepted_at"] <= latest["received_at"] <= command["finished_at"]
        else:
            assert receipt is None and command["result"] is None
            if status == "declined" or result_code == "cancelled":
                assert _receipts(detail) == self.before
        return dict(kind="save_submit", status=status, result_code=result_code,
                    accepted=accepted, receipt_matched=receipt is not None)


def issue_save_submit(teacher, course, student, assignment):
    """Use the faculty Browser from check_vscode_recovery and its temporary loopback CA."""
    web = teacher.server
    match = re.fullmatch(r"https://127\.0\.0\.1:([1-9][0-9]{3,4})", web.public_base_url)
    if (not __debug__ or not match or not 1024 <= int(match[1]) <= 65535
            or not re.fullmatch(r"py101-[0-9]{4}-2-[a-f0-9]{8}", course)
            or student not in ("990001", "990002") or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", assignment)):
        raise ValueError("A synthetic local VS Code classroom is required")
    bootstrap = teacher.request(_API + "/classroom/bootstrap")
    actor = bootstrap["principal"]
    assert actor["mode"] == "personal" and actor["display_name"] == "시험 교수자"
    assert "classroom.control" in bootstrap["capabilities"]
    request = _SaveSubmit(teacher, course, student, assignment)
    detail = request.detail()
    assert detail["controls"]["supported"] and "save_submit" in detail["controls"]["actions"]
    request.before = _receipts(detail)
    payload = dict(csrf=bootstrap["csrf"], request_key=secrets.token_hex(16),
                   kind="save_submit", assignment_id=assignment, message=_MESSAGE)
    # The demo Browser sets Origin for form posts only. The command endpoint
    # requires JSON and checks the exact web origin as well as the session CSRF.
    with closing(HTTPSConnection("127.0.0.1", int(match[1]), timeout=10, context=web.demo_tls_context)) as conn:
        conn.request("POST", request.path + "/commands", json.dumps(payload).encode(),
                     {"Cookie": teacher.cookie, "Origin": web.public_base_url, "Content-Type": "application/json"})
        with conn.getresponse() as response:
            assert response.status == 201, response.status
            data = json.loads(response.read(65536))
    request.queued = command = data["command"]
    assert data["duplicate"] is False and command["status"] == "queued"
    assert re.fullmatch(r"cmd_[a-f0-9]{32}", command["command_id"])
    assert command["created_by"] == actor["id"] and command["kind"] == "save_submit"
    assert command["assignment_id"] == assignment and command["message"] == _MESSAGE
    assert all(command[field] is None for field in ("received_at", "accepted_at", "finished_at", "result", "result_code"))
    return request
