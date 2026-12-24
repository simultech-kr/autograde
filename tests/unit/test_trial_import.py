"""Recognition of the instructor's restored exercise in a disposable classroom."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from autograde import assignment_admin
from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial.trial_import import find_import
finally:
    sys.path.pop(0)


COURSE = "come2201"
NOTE = "두 수의 합이 0인 예를 추가로 실행하세요."


@pytest.fixture
def classroom(tmp_path, monkeypatch):
    monkeypatch.setattr(assignment_admin.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    admin = assignment_admin.AssignmentAdminService(
        PlatformStateStore(paths.database), paths, grading_runtime="docker", languages=("python",),
        runner_image="registry.example.edu/autograde/python@sha256:" + "b" * 64)
    return dict(course=COURSE), SimpleNamespace(assignments=admin)


def exercise(admin, preset="python-addition", edit=lambda text: text + "\n\n" + NOTE, title=None):
    draft = admin.create_python_workshop(COURSE, creation_key="trial-request-" + preset, preset=preset)
    return admin.update_draft(COURSE, draft["draft_id"], 1, description=edit(draft["description"]),
                              title=title or draft["title"])


def restore(admin, original, request="restored-exercise-1"):
    artifact = InstructorAssignmentDownloads(admin).download(COURSE, "all", draft_id=original["draft_id"])
    return admin.import_assignment_archive(COURSE, artifact["path"].read_bytes(), creation_key=request)["draft_id"]


def test_private_import_is_unique_and_follows_only_the_observed_draft(classroom):
    room, scoped = classroom
    admin = scoped.assignments
    original = exercise(admin)
    assert find_import(room, scoped) is None  # Saved from the workshop, not imported.
    first = restore(admin, original)
    assert find_import(room, scoped) == (first, None)
    assert find_import(dict(course="come3105"), scoped, first) is None
    second = restore(admin, original, "restored-exercise-2")
    assert find_import(room, scoped) is None
    assert find_import(room, scoped, first) == (first, None)
    admin.delete_draft(COURSE, first, 1)
    assert find_import(room, scoped, first) is None
    assert find_import(room, scoped) == (second, None)


def test_follow_same_import_only_after_real_publication_event(classroom):
    room, scoped = classroom
    admin = scoped.assignments
    original = exercise(admin, title="부호를 확인하는 덧셈")
    key = restore(admin, original)
    assert find_import(room, scoped) == (key, None)
    admin.update_draft(COURSE, key, 1, description=original["description"])
    assert find_import(room, scoped, key) == (key, None)
    # Model the validation worker's immutable release without executing a grader.
    release = admin.state.register_bundle_assignment_release(
        assignment_id="visible", course_key=COURSE, assignment_key="addition", release_id="v1",
        title=original["title"], runner_image=admin.runner_image, rubric_version="v1", max_score=100,
        result_policy="immediate", ready=True, starter_path="starter", starter_digest="a" * 64,
        starter_size_bytes=10, assessment_path="grader", assessment_digest="b" * 64)
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                   (release.assignment_id, key))
    assert find_import(room, scoped, key) is None
    with admin.state._write() as db:
        admin._event(db, COURSE, key, "published", release.assignment_id)
    assert find_import(room, scoped) is None
    assert find_import(room, scoped, key) == (key, release.assignment_id)
    admin.archive_release(COURSE, release.assignment_id)
    assert find_import(room, scoped, key) is None


@pytest.mark.parametrize("fields", [
    {"preset": "python-bicycle"},
    {"edit": lambda text: text, "title": "새 제목"},
    {"edit": lambda text: "  " + text.replace(" ", "\n\t") + "\n"},
    {"edit": lambda text: ""},
])
def test_description_edit_on_addition_is_required(classroom, fields):
    room, scoped = classroom
    admin = scoped.assignments
    key = restore(admin, exercise(admin, **fields))
    assert find_import(room, scoped) is None
    admin.update_draft(COURSE, key, 1, description=NOTE)
    assert find_import(room, scoped) is None  # Only edited after importing.


@pytest.mark.parametrize("role", ["starter", "solution", "negative", "digest", "tests", "description"])
def test_substitutions_after_private_confirmation_lose_credit(classroom, role):
    room, scoped = classroom
    admin = scoped.assignments
    original = exercise(admin)
    key = restore(admin, original)
    assert find_import(room, scoped) == (key, None)
    if role == "description":
        admin.update_draft(COURSE, key, 1, description="설명을 다시 바꿨습니다.")
    elif role == "tests":
        tests = original["tests"]
        tests[0]["input"] = "0 5\n"
        admin.update_draft(COURSE, key, 1, tests=tests)
    elif role == "digest":
        with admin.state._write() as db:
            db.execute("UPDATE instructor_assignment_uploads SET archive=? WHERE role='starter' AND draft_id=?",
                       (b"corrupt", key))
    else:
        admin.upload_zip(COURSE, key, 1, role, assignment_admin._archive_files({"main.py": b"print(0)\n"}))
    assert find_import(room, scoped, key) is None
