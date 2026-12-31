"""Local trial boundaries. No real Docker, Chrome or student data."""
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from scripts import faculty_feedback_live as feedback
from scripts import faculty_live as live
from scripts import prepare_faculty_live as prepare


def row(student, attempts=0, score=None, **extra):
    return NS(student_key=student, assignment_id="exercise", latest_score=score,
              latest_published_at=extra.get("published_at", "now" if score is not None else None),
              latest_submission_id="receipt", submission_count=attempts)


def state(rows, best=None):
    return NS(list_bundle_dashboard_rows=lambda **kw: rows,
              get_bundle_previous_best=lambda _: None if best is None else {"score": best})


def test_empty_class_then_missing_zero_and_previous_highest():
    assert live.progress(state([]), "course")["teacher"] == "공개 과제 없음"
    result = live.progress(state([row("990001", 3, 0), row("990002")], 100), "course")
    assert result == {"a": "3차 0점 · 이전 최고 100점", "b": "미제출", "teacher": "제출 1명 · 미제출 1명"}
    result = live.progress(state([row("990001", 4, 60, published_at=None), row("990002")], 100), "course")
    assert result["a"].startswith("4차 접수") and "점" not in result["a"]


def test_never_blend_assignments_or_unknown_learners():
    second = row("990001", 2, 80)
    second.assignment_id = "other"
    assert "80" not in str(live.progress(state([row("990001"), second]), "course"))
    with pytest.raises(live.TrialError):
        live.progress(state([row("unknown"), row("990002")]), "course")


def test_scoped_progress_rejects_wrong_assignment_and_changed_roster():
    a, b, foreign = row("990001", 1, 60), row("990002"), row("990002", 3, 95)
    foreign.assignment_id = "other"
    store = state([])
    store.list_bundle_dashboard_rows = Mock(return_value=[a, b])
    assert live.progress(store, "course", "exercise")["a"] == "1차 60점"
    store.list_bundle_dashboard_rows.assert_called_once_with(course_key="course", assignment_id="exercise")
    for rows in ([a, foreign], [a, b, a], [a, row("unknown")], [a]):
        with pytest.raises(live.TrialError):
            live.progress(state(rows), "course", "exercise")


def test_feedback_lessons_project_open_python_only_and_require_both_web_permissions(monkeypatch):
    from autograde import instructor_assignment_catalog, python_lab_sharing, python_web_policy

    def item(key, origin="web", language="python"):
        return dict(assignment_id=key, origin=origin, language=language, title="실습", private="비공개")

    def catalog(course, *, visibility, page):
        assert (course, visibility) == ("course", "open")
        pages = {1: [item("a"), item("cpp", language="cpp"), item("file", origin="cli")],
                 2: [item("a"), item("b"), item("c"), item("seed"), item("../invalid")]}
        return dict(items=pages[page], pages=2)

    admin = NS(state=object(), course_status=lambda _: {"status": "active"})
    monkeypatch.setattr(instructor_assignment_catalog, "InstructorAssignmentCatalog", lambda _: NS(list=catalog))
    monkeypatch.setattr(python_lab_sharing, "shared_release_ids", lambda *_: {"seed", "a"})
    monkeypatch.setattr(python_web_policy, "release_revisions", lambda *_: {"seed": "1", "b": "1"})
    assert feedback.lessons(admin, "course", "seed") == [
        dict(id="seed", title="실습", seed=True, practice=True, submission=True, web=True),
        dict(id="a", title="실습", seed=False, practice=True, submission=False, web=False),
        dict(id="b", title="실습", seed=False, practice=False, submission=True, web=False),
        dict(id="c", title="실습", seed=False, practice=False, submission=False, web=False),
    ]
    admin.course_status = lambda _: "archived"
    assert feedback.lessons(admin, "course", "seed") == []


@pytest.mark.skipif(os.name != "posix", reason="macOS launcher uses POSIX file locks")
def test_single_session_prevents_duplicate_and_releases_on_error(tmp_path):
    marker = tmp_path / "class"
    marker.write_bytes(b"untouched")
    with pytest.raises(RuntimeError), live.single_session(marker):
        with pytest.raises(live.TrialError), live.single_session(marker):
            pytest.fail("duplicate")
        raise RuntimeError("ended")
    with live.single_session(marker):
        assert marker.read_bytes() == b"untouched"


def test_desk_nonce_and_monotonic_limit(monkeypatch):
    monkeypatch.setattr(live, "HERE", Path(live.__file__).parent / "faculty_tryout")
    first, second = live.desk_response(67), live.desk_response(-1)
    for response in (first, second):
        body = response["body"]
        assert "DESK_NONCE" not in body and "REMAINING_SECONDS" not in body
        nonce, = set(re.findall(r"nonce='([^']+)'", body))
        assert response["headers"]["Content-Security-Policy"].count(f"'nonce-{nonce}'") == 2
        assert "default-src 'none'" in response["headers"]["Content-Security-Policy"]
        assert "http://" not in body and "https://" not in body
    assert first["headers"] != second["headers"]
    assert "67 - Math.floor" in first["body"] and "0 - Math.floor" in second["body"]


def controller(cls):
    desk = cls.__new__(cls)
    desk.address = "https://127.0.0.1:1111/__faculty_live"
    desk.control = NS(url=desk.address, main_frame=object(), is_closed=lambda: False)
    desk.browser = NS(is_connected=lambda: True)
    desk.deadline = desk.wall_limit = float("inf")
    desk.stopping = False
    desk.check = True
    source = {"page": desk.control, "frame": desk.control.main_frame}
    return desk, source


def test_controller_rejects_invalid_commands_wrong_view_and_expiry():
    desk, source = controller(live.Trial)
    for wrong in (dict(source, page=object()), dict(source, frame=object())):
        assert not desk.action(wrong, "end")["ok"]
    for arg in [None, {}, [], "shutdown", "open", "../file"]:
        assert not desk.action(source, arg)["ok"]
    assert desk.active()
    desk.deadline = 0
    assert not desk.active() and not desk.action(source, "kit")["ok"]
    desk.deadline, desk.wall_limit = float("inf"), 0
    assert not desk.active() and not desk.action(source, "teacher")["ok"]


@pytest.fixture
def feedback_controller(monkeypatch):
    monkeypatch.setitem(feedback.live.PEOPLE, "c", "학생 C")
    monkeypatch.setitem(feedback.live.SEATS, "c", "990003")
    desk, source = controller(feedback.FeedbackTrial)
    desk.origin, desk.course = "https://127.0.0.1:1111", "course"
    desk.assignment = desk.selected = "exercise"
    desk.views, desk.tabs, desk.contexts = {}, {}, {}
    items = [dict(id=key, title="실습", seed=key == "exercise", web=key == "exercise",
                  practice=key == "exercise", submission=key == "exercise")
             for key in ("exercise", "my_task")]
    monkeypatch.setattr(feedback, "lessons", Mock(return_value=items))
    desk.admin = NS(state=state([]))
    desk.admin.state.list_bundle_dashboard_rows = Mock(return_value=[])
    return desk, source, items


def test_feedback_refresh_clears_closed_lesson_and_never_switches_implicitly(feedback_controller):
    desk, source, items = feedback_controller
    query = desk.admin.state.list_bundle_dashboard_rows
    for key in ("", "private", "../other", "exercise&assignment=other"):
        assert not desk.action(source, "select:" + key)["ok"]
        assert desk.selected == "exercise"
    query.assert_not_called()
    assert desk.action(source, "select:my_task")["selected"] == "my_task"
    query.assert_called_once_with(course_key="course", assignment_id="my_task")
    items.pop()
    assert not desk.action(source, "a")["ok"]
    assert not desk.action(source, "select:my_task")["ok"]
    result = desk.action(source, "progress")
    assert result["selected"] is None and result["lessons"] == items
    assert result["status"] == {role: "과제를 선택하세요" for role in ("teacher", "a", "b", "c")}
    assert not desk.tabs and query.call_count == 1
    assert desk.action(source, "select:exercise")["selected"] == "exercise"


@pytest.mark.parametrize("command", ["import", "author", "prepared:stale", "select:my_task",
                                     "settings:exercise", "progress", "a"])
def test_feedback_commands_only_from_live_controller_main_frame(feedback_controller, command):
    desk, source, _ = feedback_controller
    for wrong in (dict(source, page=object()), dict(source, frame=object())):
        assert not desk.action(wrong, command)["ok"]
    desk.control.url = desk.origin + "/app/student"
    assert not desk.action(source, command)["ok"]
    desk.control.url, desk.deadline = desk.address, 0
    assert not desk.action(source, command)["ok"]
    feedback.lessons.assert_not_called()
    assert not desk.tabs and desk.selected == "exercise"


def test_settings_opens_fresh_teacher_tab_for_current_open_assignment_only(feedback_controller):
    desk, source, items = feedback_controller
    prior = desk.tabs["teacher", "exercise"] = Mock()
    desk.open_role_page = Mock()
    for key in ("", "my_task", "hidden", "../exercise", "exercise?path=other", "exercise#other", "exercise\n"):
        assert not desk.action(source, "settings:" + key)["ok"]
    desk.open_role_page.assert_not_called()
    for count in (1, 2):
        assert desk.action(source, "settings:exercise") == {"ok": True}
        desk.open_role_page.assert_called_with("teacher", "/courses/course/instructor/assignments/exercise#browser-setup")
        assert desk.open_role_page.call_count == count
    assert not prior.mock_calls and desk.tabs["teacher", "exercise"] is prior
    assert desk.action(source, "select:my_task")["ok"]
    assert not desk.action(source, "settings:exercise")["ok"]
    assert desk.action(source, "settings:my_task")["ok"]
    desk.open_role_page.assert_called_with("teacher", "/courses/course/instructor/assignments/my_task#browser-setup")
    items.pop()
    assert not desk.action(source, "settings:my_task")["ok"]
    assert desk.selected is None and desk.open_role_page.call_count == 3


def note(student_key="990001", **changes):
    data = dict(student_key=student_key, submission_id="secret", message="private", version=1,
                status="waiting", acknowledged_at=None, latest_version=None, delta=None, resolved=[])
    data.update(changes)
    return data


def test_seed_followup_tracks_exact_audience_and_latest_attempt_only(feedback_controller, monkeypatch):
    from autograde import guidance_followup

    desk, source, items = feedback_controller
    rows = []
    read = Mock(return_value={"rows": rows})
    monkeypatch.setattr(guidance_followup, "read_followup", read)
    assert desk.action(source, "progress")["followup"] == dict(a=None, b=None, c=None)
    read.assert_called_once_with(desk.admin.state, desk.course, desk.assignment)
    rows.extend([note("990002"), note(acknowledged_at="2026-01-01T09:00:00.000000Z", latest_version=2,
                                     delta=40, status="improved", resolved=[3, 5])])
    snapshot = desk.action(source, "select:exercise")["followup"]
    assert snapshot == dict(
        a=dict(ack=True, status="improved", delta=40, version=1, latest=2, resolved3=True),
        b=dict(ack=False, status="waiting", delta=None, version=1, latest=None, resolved3=False),
        c=None)
    rows[1].update(delta=0, latest_version=3, status="same", resolved=[])
    rows.append(note("990003", status="pending", latest_version=2))
    current = desk.action(source, "progress")["followup"]
    assert current["a"] == dict(ack=True, status="same", delta=0, version=1, latest=3, resolved3=False)
    assert current["c"] == dict(ack=False, status="pending", delta=None, version=1, latest=2, resolved3=False)
    rows[1].update(version=3, delta=-20, latest_version=4, status="declined")
    rows[2].update(status="attention", latest_version=None)
    current = desk.action(source, "progress")["followup"]
    assert current["a"] == dict(ack=True, status="declined", delta=-20, version=3, latest=4, resolved3=False)
    assert current["c"]["status"] == "attention"
    read.reset_mock()
    assert desk.action(source, "select:my_task")["followup"] is None
    assert desk.action(source, "progress")["followup"] is None
    items.clear()
    assert desk.action(source, "progress")["followup"] is None
    read.assert_not_called()


@pytest.mark.parametrize("rows", [
    None, {}, [None], [note("outside")], [note(), note()], [note(), {}], [note(version=True)],
    [note(version=0)], [note(latest_version=2)], [note(latest_version=1, status="pending")],
    [note(status="private")], [note(acknowledged_at="private")], [note(status="waiting", resolved=[3])],
    [note(status="improved", latest_version=2, delta=float("nan"))],
    [note(status="improved", latest_version=2, delta=False)],
    [note(status="declined", latest_version=2, delta=40)],
    [note(status="improved", latest_version=2, delta=40, resolved=[True])],
    [note(status="improved", latest_version=2, delta=40, resolved="secret")],
])
def test_bad_followup_never_overrides_scores(feedback_controller, monkeypatch, rows):
    from autograde import guidance_followup

    desk, source, _ = feedback_controller
    desk.admin.state = state([row("990001", 2, 100), row("990002"), row("990003")], best=60)
    read = Mock(side_effect=[{"rows": rows}, RuntimeError("private")])
    monkeypatch.setattr(guidance_followup, "read_followup", read)
    for command in ("progress", "select:exercise"):
        result = desk.action(source, command)
        assert result["ok"] and result["followup"] is None
        assert result["selected"] == "exercise" and result["status"]["a"] == "2차 100점 · 이전 최고 60점"
        assert "private" not in str(result)


def test_observations_require_a_current_snapshot_and_save_once(feedback_controller, monkeypatch):
    from autograde import guidance_followup

    desk, source, _ = feedback_controller
    rows = [note(), note("990002")]
    monkeypatch.setattr(guidance_followup, "read_followup", lambda *_: {"rows": rows})
    desk.materials = object()
    store = Mock()
    monkeypatch.setattr(feedback.review, "save_record", store)
    def token():
        return desk.action(source, "progress")["reviewId"]
    def submit(tag, choices="assisted,unanswered,unanswered,unanswered", origin=source):
        return desk.action(origin, "review:" + tag + ":" + choices)

    first = token()
    assert token() == first
    assert not submit(first, origin=dict(source, page=object()))["ok"]
    assert not submit(first, "assisted,assisted,assisted,assisted")["ok"]
    assert not submit(first, "independent,unanswered,unanswered,unanswered,unexpected")["ok"]
    rows.append(note("990003"))
    assert not submit(first)["ok"] and token() != first
    rows.pop()
    retry = token()
    assert retry != first
    desk.action(source, "select:my_task")
    assert not submit(retry)["ok"] and token() is None
    desk.action(source, "select:exercise")
    store.assert_not_called()
    current = token()
    store.side_effect = OSError("sensitive path")
    assert submit(current) == {"ok": False, "reason": "write"}
    store.side_effect = None
    assert submit(current) == {"ok": True, "files": {"downloads": 0, "failed": 0, "reviews": 1}}
    assert not submit(current)["ok"] and store.call_count == 2
    saved = store.call_args.args[1]
    assert "private" not in str(saved) and "99000" not in str(saved)
    assert saved["counts"]["assisted"] == 1 and saved["counts"]["unanswered"] == 3


def test_file_counters_do_not_expose_names_or_locations(feedback_controller, monkeypatch):
    desk, source, _ = feedback_controller
    monkeypatch.setattr(feedback.live.Trial, "download", Mock(side_effect=["private.zip", None]))
    desk.download("teacher", object())
    desk.download("a", object())
    assert desk.action(source, "file-counts") == {
        "ok": True, "files": {"downloads": 1, "failed": 1, "reviews": 0}}
    assert desk.action(dict(source, frame=object()), "file-counts") == {"ok": False}


def prepared_editor(desk, body=b"zip"):
    pin = sha256(body).hexdigest()
    desk.editor = NS(url=desk.origin + "/__faculty_author", is_closed=lambda: False,
                     evaluate=Mock(return_value=[2, "새 과제", pin]))
    desk.prepared = feedback.PreparedLesson("current", "Autograde-Instructor-test.zip", body, 2, "새 과제", pin)
    desk.open_role_page = Mock()
    page = desk.open_role_page.return_value
    page.url = desk.origin + "/courses/course/instructor/assignments/import"
    page.locator.return_value.count.return_value = 1
    return page


def test_editor_transfer_is_one_time_only_and_never_passes_a_filesystem_path(feedback_controller):
    desk, source, _ = feedback_controller
    prepared_editor(desk)
    for cmd in ("prepared:prior", "prepared:/tmp/other.zip", "prepared:"):
        assert not desk.action(source, cmd)["ok"]
    desk.open_role_page.assert_not_called()
    assert desk.action(source, "prepared:current")["ok"]
    desk.open_role_page.assert_called_once_with("teacher", "/courses/course/instructor/assignments/import")
    page = desk.open_role_page.return_value
    page.locator.return_value.set_input_files.assert_called_once_with(
        {"name": "Autograde-Instructor-test.zip", "mimeType": "application/zip", "buffer": b"zip"})
    assert not desk.action(source, "prepared:current")["ok"]
    assert desk.prepared is None
    assert not desk.lesson_action("progress")["prepared"]


@pytest.mark.parametrize("fault", ["edited", "renamed", "regenerated", "navigated", "remote", "closed",
                                   "unavailable", "malformed", "no_consent"])
def test_prepared_download_must_still_match_the_offline_editor(feedback_controller, fault):
    desk, source, _ = feedback_controller
    prepared_editor(desk)
    first = desk.action(source, "progress")
    assert first["prepared"] == "current" and first["preparedTitle"] == "새 과제"
    assert desk.prepared.digest not in str(first) and desk.prepared.name not in str(first)
    if fault == "edited":
        desk.editor.evaluate.return_value[0] += 1
    elif fault == "renamed":
        desk.editor.evaluate.return_value[1] = "다른 과제"
    elif fault == "regenerated":
        desk.editor.evaluate.return_value[2] = "0" * 64
    elif fault == "navigated":
        desk.editor.url += "?copy"
    elif fault == "remote":
        desk.origin = "https://example.edu"
        desk.editor.url = desk.origin + "/__faculty_author"
    elif fault == "closed":
        desk.editor.is_closed = lambda: True
    elif fault == "unavailable":
        desk.editor.evaluate.side_effect = RuntimeError("private content")
    elif fault == "malformed":
        desk.editor.evaluate.return_value[1] = "line\nline"
    else:
        desk.editor.evaluate.return_value = None
    desk.editor.evaluate.reset_mock()
    result = desk.action(source, "prepared:current")
    assert result == dict(ok=False, reason="archive")
    assert desk.prepared is None
    desk.open_role_page.assert_not_called()
    if fault in ("navigated", "remote", "closed"):
        desk.editor.evaluate.assert_not_called()
    assert desk.action(source, "progress")["preparedTitle"] is None


@pytest.mark.parametrize("fault", ["version", "wrong_origin", "missing_form", "download", "expired"])
def test_new_import_tab_rechecks_download_before_attaching(feedback_controller, fault):
    desk, source, _ = feedback_controller
    page = prepared_editor(desk)
    previous = desk.views["teacher"] = desk.tabs["teacher", None] = object()

    def open_tab(*_):
        desk.views["teacher"] = page
        if fault == "version":
            desk.editor.evaluate.return_value[0] += 1
        elif fault == "wrong_origin":
            page.url = "https://example.edu/courses/course/instructor/assignments/import"
        elif fault == "missing_form":
            page.locator.return_value.count.return_value = 0
        elif fault == "download":
            desk.discard_prepared(desk.editor)
        else:
            desk.deadline = 0
        return page

    desk.open_role_page.side_effect = open_tab
    assert not desk.action(source, "prepared:current")["ok"]
    page.locator.return_value.set_input_files.assert_not_called()
    page.close.assert_called_once()
    assert desk.views["teacher"] is desk.tabs["teacher", None] is previous
    assert desk.prepared is None


@pytest.mark.parametrize("fault", ["none", "student", "failed", "wrong_bytes", "too_large", "gone", "nested"])
def test_editor_download_reads_only_the_bounded_browser_copy(feedback_controller, tmp_path, fault):
    desk, source, _ = feedback_controller
    prepared_editor(desk)
    old = desk.prepared
    item = Mock(suggested_filename=old.name if fault != "student" else "Autograde-Student-example.zip")
    item.path.return_value = tmp_path / "browser.zip"
    if fault != "gone":
        item.path.return_value.write_bytes({"wrong_bytes": b"other", "too_large": b"x" * (4 * 2**20 + 1)}.get(fault, b"zip"))
    disk = tmp_path / item.suggested_filename
    disk.write_bytes(b"untrusted local edit")
    desk.download = Mock(return_value=None if fault == "failed" else disk)
    if fault == "nested":
        def download(*_):
            desk.discard_prepared(desk.editor)
            return disk
        desk.download.side_effect = download
    desk.editor_download(desk.editor, item)
    if fault == "none":
        assert desk.prepared.data == b"zip" and desk.prepared.token != old.token
        assert desk.action(source, "progress")["preparedTitle"] == "새 과제"
    elif fault == "student":
        assert desk.prepared is old
        item.path.assert_not_called()
    else:
        assert desk.prepared is None


def test_feedback_tabs_preserve_input_per_role_and_lesson(feedback_controller):
    desk, source, _ = feedback_controller

    def open_page(role, path):
        page = NS(url=desk.origin + path, is_closed=lambda: False, bring_to_front=Mock())
        desk.views[role] = page
        return page

    desk.open_role_page = open_page
    assert desk.action(source, "a")["ok"]
    first = desk.views["a"]
    assert first.url.endswith("/app/student?course_key=course&assignment=exercise&view=scores")
    first.url = desk.origin + "/app/student/edit"
    assert desk.action(source, "select:my_task")["ok"]
    for role in ("a", "c", "teacher"):
        assert desk.action(source, role)["ok"]
    assert desk.views["a"] is not desk.views["c"] and desk.views["a"] is not first
    assert desk.views["c"].url.endswith("/app/student?course_key=course&assignment=my_task")
    assert desk.views["teacher"].url.endswith("/app?course_key=course&assignment_id=my_task")
    assert desk.action(source, "select:exercise")["ok"] and desk.action(source, "a")["ok"]
    assert desk.views["a"] is first and first.url.endswith("/edit")
    first.bring_to_front.assert_called_once()
    first.is_closed = lambda: True
    assert desk.action(source, "a")["ok"] and desk.views["a"] is not first
    assert desk.action(source, "import")["ok"]
    draft = desk.views["teacher"]
    assert draft.url.endswith("/courses/course/instructor/assignments/import")
    draft.url = desk.origin + "/draft"
    assert desk.action(source, "import")["ok"] and desk.views["teacher"] is not draft
    assert draft.url.endswith("/draft")


@pytest.mark.parametrize("name", ["../leak.py", ".file.zip", "file.command", "file\\x.csv", "/tmp/test.py", "a.zip\n.py"])
def test_download_outside_temporary_folder_is_never_attempted(name, tmp_path):
    desk = live.Trial.__new__(live.Trial)
    desk.materials, desk.errors = tmp_path, []
    desk.download("teacher", NS(suggested_filename=name, save_as=lambda target: pytest.fail(str(target))))
    assert desk.errors == ["파일 받기"] and not list(tmp_path.iterdir())


def test_staging_pins_size_and_symlink(tmp_path):
    archive = tmp_path / "input.zip"
    pin = sha256(b"ok").hexdigest()
    archive.write_bytes(b"ok")
    assert prepare.checked(archive, pin, 2) == b"ok"
    if os.name != "nt":
        alias = tmp_path / "alias"
        alias.symlink_to(archive)
        with pytest.raises(ValueError):
            prepare.checked(alias, pin, 2)
    with pytest.raises(ValueError):
        prepare.checked(archive, pin, 1)
    archive.write_bytes(b"no")
    with pytest.raises(ValueError):
        prepare.checked(archive, pin, 2)


def test_setup_timeout_requests_graceful_exit(monkeypatch, tmp_path):
    class Probe:
        stopped = False
        def wait(self, timeout):
            if not self.stopped:
                raise subprocess.TimeoutExpired("check", timeout)
            return 1
        def poll(self):
            return None
        def terminate(self):
            self.stopped = True
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    proc = Probe()
    monkeypatch.setattr(prepare.subprocess, "Popen", lambda *a, **kw: proc)
    with pytest.raises(subprocess.TimeoutExpired):
        prepare.check_start(tmp_path / "start")
    assert proc.stopped


def test_rejects_other_docker_hosts_before_invoking_commands(monkeypatch, tmp_path):
    build = tmp_path / "web/.next"
    build.mkdir(parents=True)
    (build / "BUILD_ID").touch()
    monkeypatch.setattr(live, "ROOT", tmp_path)
    monkeypatch.setattr(live.shutil, "which", lambda _: "tool")
    monkeypatch.setattr(live.os, "geteuid", lambda: 502, raising=False)
    monkeypatch.setattr(sys, "version_info", (3, 12))
    monkeypatch.setenv("DOCKER_HOST", "tcp://example.invalid")
    monkeypatch.setattr(live.subprocess, "check_output", lambda *a, **kw: pytest.fail("unexpected command"))
    with pytest.raises(live.TrialError, match="로컬"):
        live.preflight()

