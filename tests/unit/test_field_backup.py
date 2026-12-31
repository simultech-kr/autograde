"""Exercise the guest helper on temporary synthetic records without booting a VM."""
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

from autograde.backup_health import read_marker
from autograde.course_gradebook import CourseGradebook
from autograde.deployment_backup import create_snapshot, restore_snapshot
from autograde.exam_papers import ExamPaperService
from autograde.student_materials import StudentMaterialService
from test_restore_students_publications import COURSE, NOW, _grades, _release, portal  # noqa: F401


exercise = runpy.run_path(str(Path(__file__).parents[1] / "isolated/classroom_vm/field_backup.py"))["exercise"]


def test_verified_download_change_and_replacement(portal, capsys):
    paths, state, student, backups = portal
    lesson = SimpleNamespace(DATA=paths.root, ROOT=paths.root.parent, guard=lambda: True)
    _grades(CourseGradebook(state), 87)
    files = StudentMaterialService(state, paths.root / "student-materials", clock=lambda: NOW)
    material = _release(files)
    exams = ExamPaperService(state, paths.root / "exam-papers", clock=lambda: NOW)
    paper = _release(exams, exam=True)
    create_snapshot(paths, backups)
    before = read_marker(paths.root)
    assert exercise(lesson, "baseline")
    files.download(COURSE, material["material_id"], student.student_id)
    with pytest.raises(AssertionError):
        exercise(lesson, "download")
    exams.download(COURSE, paper["paper_id"], student.student_id)
    assert exercise(lesson, "download")
    run = lesson.ROOT / "run"
    run.mkdir()
    lock = run / "supervisor.lock"
    fcntl = pytest.importorskip("fcntl")
    lock.touch()
    inode = lock.stat().st_ino
    with lock.open("rb") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            exercise(lesson, "change")
    socket = run / "control.sock"
    socket.touch()
    with pytest.raises(AssertionError):
        exercise(lesson, "change")
    socket.unlink()
    assert exercise(lesson, "change")
    assert lock.stat().st_ino == inode
    assert read_marker(paths.root) == before
    assert exams.get(COURSE, paper["paper_id"]) == paper
    with pytest.raises(AssertionError):
        exercise(lesson, "change")
    snapshot = create_snapshot(paths, backups)
    assert exercise(lesson, "saved")
    old = paths.root.rename(paths.root.with_name("previous"))
    restore_snapshot(snapshot["archive"], paths.root, sha256=snapshot["sha256"], compare_data_root=old)
    with pytest.raises(AssertionError):
        exercise(lesson, "replacement")
    create_snapshot(paths, backups)
    assert exercise(lesson, "replacement")
    assert capsys.readouterr() == ("", "")


def test_unknown_phase_and_guard_failure_never_access_data():
    def deny():
        raise PermissionError

    lesson = SimpleNamespace(guard=deny)
    with pytest.raises(ValueError):
        exercise(lesson, "invalid")
    with pytest.raises(PermissionError):
        exercise(lesson, "change")
