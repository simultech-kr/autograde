"""Local SQLite/Git plus the real CMS web and API adapters; no guest or network."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import runpy
from types import SimpleNamespace

import pytest

from autograde import content_api, instructor_content
from autograde.content_store import ContentService
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformStateStore

SCRIPT = Path(__file__).resolve().parents[1] / "isolated/classroom_vm/field_content.py"
COURSE = "come2201"
BASE = f"/courses/{COURSE}/instructor"


class Client:
    def __init__(self, api, student):
        self.api, self.student = api, student
        self.headers = {}
        self.closed = False

    def request(self, path, *, status=200, method=None, payload=None):
        assert not self.closed
        if path == "/v1/sessions/current":
            assert method == "DELETE" and status == 204 and not self.headers
            self.closed = True
            return
        try:
            if path == "/v1/content/collections":
                result = content_api.collections(self.api, self.student)
            else:
                rid, action, *args = path.removeprefix("/v1/content/releases/").split("/")
                if action == "manifest":
                    result = content_api.manifest(self.api, self.student, rid)
                elif action == "verify":
                    result = content_api.verify(self.api, self.student, rid, payload)
                else:
                    assert action == "objects"
                    pin = self.headers["X-Autograde-Manifest-SHA256"]
                    result = content_api.download(self.api, self.student, rid, args[0], pin).path.read_bytes()
        except PlatformAPIError as exc:
            assert status == exc.status
            return
        assert status == 200
        return result


@pytest.fixture
def trial(tmp_path):
    state = PlatformStateStore(tmp_path / "state.sqlite3")
    service = ContentService(state, tmp_path / "content")
    portals = {}
    for key in ("990001", "990002"):
        student = state.upsert_local_student(student_key=key, auth_subject="local:" + key)
        state.upsert_enrollment(student_id=student.id, course_key=COURSE)
        portals[key] = (student, None)
    students = SimpleNamespace(list_students=lambda _: [
        dict(student_id=item.id, student_key=key) for key, (item, _) in portals.items()])
    ui = SimpleNamespace(content_service=service, principal=SimpleNamespace(user_id="transferteacher"),
                         _base=lambda _: BASE, _redirect=lambda path: path, students=students,
                         _form=lambda path, session, fields, **kw: '<input name="csrf" value="ok">' + fields)
    course = dict(course_key=COURSE, status="active")

    def request(path, *, form=None, status=200):
        route = path.removeprefix(BASE + "/")
        if form is None:
            return instructor_content.request(ui, "GET", course, route, {}, None)[1].encode()
        assert form["csrf"] == "ok" and status == 303
        fields = {key: str(value) for key, value in form.items()}
        return instructor_content.request(ui, "POST", course, route, fields, None)

    sessions = SimpleNamespace(course_key=COURSE, _authorize=lambda token, **kw: (None, token),
                               _aware_now=lambda: datetime.now(timezone.utc))
    api = SimpleNamespace(content_service=service, secret=b"local-test", _service=lambda *args: sessions)
    clients = []

    def connect(student, course, assignment):
        assert assignment == "synthetic" and course == COURSE
        clients.append(Client(api, student))
        return clients[-1]

    def field(page, name="csrf"):
        return re.search('name="' + name + '" value="([^"]+)"', page.decode())[1]

    handover = tmp_path / "handover.json"
    handover.write_text('{"assignment":"synthetic"}')
    lesson = SimpleNamespace(DATA=tmp_path, HANDOVER=handover, STUDENT="990001", field=field, connect=connect)
    exercise = runpy.run_path(str(SCRIPT))["exercise"]
    saved = {}

    def run(before):
        try:
            assert exercise(lesson, SimpleNamespace(request=request), COURSE, portals, saved, before)
        finally:
            assert all(client.closed for client in clients)

    run(True)
    return saved, service, run


def test_private_release_recheck(trial):
    saved, _, run = trial
    raw = json.dumps(saved["content"])
    assert len(raw) <= 650 and set(saved["content"]) == {"ids", "refs"}
    assert len(saved["content"]["refs"]) == 3
    run(False)


def test_changed_history_ref_fails_even_if_current_blob_exists(trial):
    saved, service, run = trial
    first, second, _ = saved["content"]["refs"]
    service._git(service.git_repository_path(COURSE), "update-ref", "refs/releases/" + first[0], second[1])
    with pytest.raises(AssertionError):
        run(False)
