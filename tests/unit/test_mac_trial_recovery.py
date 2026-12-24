"""A teacher opts into one local backup. No student or production data is used."""
from pathlib import Path
import queue
import sys
from types import SimpleNamespace as Namespace

import pytest

from autograde import assignment_admin, python_semester
from autograde.platform_state import PlatformStateStore, utc_iso
from autograde.settings import AppPaths

pytest.importorskip("fcntl")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial import trial, trial_recovery as recovery, trial_storage as storage
finally:
    sys.path.pop(0)


PW = "모의 수업용 암호-2026"
FIRST, NEXT, SAMPLE = "term-first", "term-next", "sample"


@pytest.fixture
def admin(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path.resolve() / "class").ensure()
    monkeypatch.setattr(assignment_admin.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    admin = assignment_admin.AssignmentAdminService(
        PlatformStateStore(paths.database), paths, grading_runtime="docker", languages=("python",),
        runner_image="registry.example.edu/autograde/python@sha256:" + "b" * 64)
    with admin.state._write() as db:
        db.executemany("INSERT INTO admin_courses(course_key,code,status,created_at,updated_at) "
                       "VALUES(?,?,'active',?,?)", [(course, course, utc_iso(), utc_iso())
                                                    for course in (FIRST, NEXT)])
    return admin


def session(folder, admin=None, course=FIRST):
    ui = trial.Portals.__new__(trial.Portals)
    ui.commands = queue.SimpleQueue()
    ui.display = dict(stage="ready")
    ui.guide_url = "https://127.0.0.1/local-class-guide"
    ui.guide = Namespace(main_frame=object(), url=ui.guide_url)
    ui.room = dict(course=course, assignment=SAMPLE, base="https://127.0.0.1/instructor")
    ui.faculty_context = lambda: ({"login": "teacher"}, [])
    ui.shelf = Namespace(_access=lambda cookies: Namespace(assignments=admin))
    ui.term = Namespace(pending="old transfer", restored=False)
    ui.recovery = recovery.Recovery(folder.resolve() / "Recovery")
    return ui


def send(ui, verb, password=""):
    controller = ui.recovery
    token = controller.token
    ui.action(dict(page=ui.guide, frame=ui.guide.main_frame), "recovery", [verb, token, password])
    item = ui.commands.get_nowait()
    assert item == ("recovery", token) and PW not in repr(controller.pending)
    state = controller.run(ui, item[1])
    assert state["token"] != token and controller.pending is None
    assert PW not in repr(state) and str(controller.vault.folder) not in repr(state)
    return state


@pytest.mark.parametrize("action,secret", [
    ("enable", " " * 12), ("enable", "x" * 9), ("enable", "x" * 129), ("enable", {}),
    ("restore", ""), ("unlock", PW), ("resume", ""), ("save", ""), ("delete", ""),
    ("pause", ""), ("lock", ""), ("retry", "anything"), ("other", "anything"),
])
def test_no_side_effects_on_invalid_commands(tmp_path, action, secret):
    ui = session(tmp_path)
    with pytest.raises(ValueError):
        send(ui, action, secret)
    assert ui.commands.empty() and not ui.recovery.vault.folder.exists()


def test_detach_invalidates_pending_credentials_and_foreign_frames_are_denied(tmp_path):
    ui = session(tmp_path)
    c = ui.recovery
    values = ["enable", c.token, PW]
    with pytest.raises(ValueError):
        ui.action(dict(page=ui.guide, frame=object()), "recovery", values)
    ui.display["stage"] = "closing"
    with pytest.raises(ValueError):
        ui.action(dict(page=ui.guide, frame=ui.guide.main_frame), "recovery", values)
    _, token = c.request(values)
    with pytest.raises(ValueError):
        c.request(values)
    c.detach()
    assert c.run(ui, token)["mode"] == "empty" and c.pending is None and not c.vault.folder.exists()
    with pytest.raises(ValueError):
        c.request(values)


def test_empty_and_unchanged_never_write_last_matching_backup(tmp_path, admin):
    ui = session(tmp_path, admin)
    c = ui.recovery
    assert c.poll(ui)["mode"] == "empty"
    assert send(ui, "enable", PW)["mode"] == "active"
    assert not c.vault.folder.exists()
    assert send(ui, "pause")["mode"] == "empty" and c.key is None
    draft = admin.create_draft(FIRST, title="incomplete")["draft_id"]
    assert not c.poll(ui)["current"] and not c.vault.folder.exists()
    state = send(ui, "enable", PW)
    first = c.stamp
    assert state["count"] == 1 and state["current"] and state["savedAt"]
    assert draft not in repr(state) and "incomplete" not in repr(state)
    admin.create_draft(NEXT, title="unrelated")
    assert c.poll(ui)["current"] and send(ui, "save")["current"] and c.stamp == first
    admin.delete_draft(FIRST, draft, 1)
    assert not c.poll(ui)["current"] and c.vault.status() == first
    c.detach()
    assert c.key is None and c.poll(ui)["mode"] == "available"
    unlocked = send(ui, "unlock", PW)
    assert unlocked["canEnable"] and unlocked["canRestore"]
    assert send(ui, "restore")["current"] and not c.enabled
    assert admin.list_drafts(FIRST)[0]["title"] == "incomplete"


def test_only_this_session_can_write_and_two_sessions_cannot_clobber(tmp_path, admin):
    old, other = session(tmp_path, admin), session(tmp_path, admin, NEXT)
    admin.create_draft(FIRST, title="학기 A")
    admin.create_draft(NEXT, title="학기 B")
    assert send(old, "enable", PW)["current"]
    stamp = old.recovery.stamp
    assert send(other, "enable", PW)["mode"] == "available"
    assert send(other, "unlock", "wrong-password")["danger"]
    view = send(other, "unlock", PW)
    assert not view["canEnable"] and not view["canRestore"]
    for action in ("resume", "save", "restore"):
        with pytest.raises(ValueError):
            send(other, action)
    assert other.recovery.vault.status() == stamp
    _, token = other.recovery.request(["delete", other.recovery.token, ""])
    admin.create_draft(FIRST, title="학기 A 두 번째")
    assert old.recovery.poll(old)["count"] == 2
    assert other.recovery.run(other, token)["mode"] == "available"
    assert other.recovery.key is None and other.recovery.vault.status() == old.recovery.stamp != stamp


def test_last_good_copy_on_failure_and_authentication_loss(tmp_path, monkeypatch, admin):
    ui = session(tmp_path, admin)
    c = ui.recovery
    admin.create_draft(FIRST, title="저장본")
    assert send(ui, "enable", PW)["current"]
    first = c.stamp
    admin.create_draft(FIRST, title="변경본")
    def fail(*_):
        raise PermissionError("not for display " + str(tmp_path))
    with monkeypatch.context() as m:
        m.setattr(c.vault, "save", fail)
        view = c.poll(ui)
        assert view["danger"] and not view["current"] and c.vault.status() == first
        assert str(tmp_path) not in repr(view)
    assert c.poll(ui)["danger"]  # throttle automatic retries only
    assert send(ui, "save")["current"] and c.stamp != first
    second = c.stamp
    with monkeypatch.context() as m:
        m.setattr(ui.shelf, "_access", fail)
        admin.create_draft(FIRST, title="재인증 후 저장")
        assert c.poll(ui)["danger"] and c.vault.status() == second
    assert send(ui, "save")["count"] == 3
    with monkeypatch.context() as m:
        m.setattr(c.vault, "status", lambda: (_ for _ in ()).throw(recovery.VaultError()))
        assert c.poll(ui)["mode"] == "blocked" and c.key is None
    assert send(ui, "retry")["mode"] == "available"
    assert send(ui, "unlock", PW)["count"] == 3
    assert send(ui, "lock")["mode"] == "available"


def test_ten_lesson_schedule_restore_fails_closed_then_commits_as_drafts(tmp_path, admin, monkeypatch):
    ui = session(tmp_path, admin)
    steps = list(python_semester.STEPS)
    dates = python_semester.weekly_plan(steps, "2090-03-01T09:00", "2090-03-07T13:50")
    token = python_semester.create(admin, FIRST, "teaching-library-1", steps, schedule=dates)
    receipt = python_semester.receipt(admin, FIRST, token, with_dates=True)
    assert send(ui, "enable", PW)["count"] == 10
    ui.recovery.detach()
    restored = session(tmp_path, admin, NEXT)
    c = restored.recovery
    assert send(restored, "unlock", PW)["canRestore"] and not admin.list_drafts(NEXT)
    assert not c.view()["canEnable"]
    with monkeypatch.context() as m:
        def changed():
            raise recovery.VaultError()
        m.setattr(c, "_assert_slot", changed)
        assert send(restored, "restore")["danger"]
        assert not admin.list_drafts(NEXT) and not restored.term.restored
    state = send(restored, "restore")
    assert state["mode"] == "unlocked" and state["canEnable"] and not state["canRestore"]
    assert restored.term.restored and restored.term.pending is None
    drafts = admin.list_drafts(NEXT)
    assert len(drafts) == 10 and all(d["visibility"] == "draft" and d["revision"] == 1 and
                                     not d["latest_check"] and not d["can_publish"] for d in drafts)
    with admin.state._connection() as db:
        lessons = python_semester.semester_members(db, NEXT)
    assert {(r["lesson"][:2], r["opens_at"], r["due_at"]) for r in lessons} == {
        (r["number"], r["opens_at"], r["due_at"]) for r in receipt}
    assert send(restored, "resume")["current"]
    assert send(restored, "pause")["mode"] == "unlocked"
    assert send(restored, "delete")["mode"] == "empty" and len(admin.list_drafts(NEXT)) == 10


def test_no_restore_over_concurrent_creation_or_from_corrupt_archive(tmp_path, admin):
    ui = session(tmp_path, admin)
    admin.create_draft(FIRST, title="학기 A")
    assert send(ui, "enable", PW)["current"]
    fresh = session(tmp_path, admin, NEXT)
    assert send(fresh, "unlock", PW)["canRestore"]
    admin.create_draft(NEXT, title="별도 작업")
    assert send(fresh, "restore")["danger"]
    assert [row["title"] for row in admin.list_drafts(NEXT)] == ["별도 작업"]
    assert not fresh.recovery.poll(fresh)["canRestore"]
    with pytest.raises(storage.LibraryError):
        storage.recovery_count(b"not a zip")
    with pytest.raises(storage.LibraryError):
        storage.recovery_snapshot(admin, FIRST, SAMPLE, (("unrelated",),))
