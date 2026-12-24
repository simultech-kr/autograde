"""Only pristine, live, teacher-authorized café releases can open answer examples."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from autograde import assignment_admin as service, assignment_documents, fixed_stdio_grader
from autograde import python_workshop as bank
from autograde.assignment_admin_operations import _add_bundle_assignment_guarded
from autograde.course_admin import initialize_course_admin
from autograde.platform_bundle import BundleStore
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial import trial_examples as samples
    from scripts.portal_trial.trial_drafts import DraftShelf
finally:
    sys.path.pop(0)


COURSE, KEY = "come2201", "exercise-two"
DEMO = bank.CAFE_PRESETS[1]


@pytest.fixture
def publish(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path.resolve() / "app").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    monkeypatch.setattr(service.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    admin = service.AssignmentAdminService(
        state, paths, grading_runtime="docker", languages=("python",),
        runner_image="registry.example.edu/grading@sha256:" + "a" * 64)
    controller = Mock()
    controller._scoped.return_value = SimpleNamespace(
        principal=SimpleNamespace(username="faculty", role="instructor"), courses=Mock(),
        assignments=admin, bundle_store=BundleStore(paths.bundles))
    shelf = DraftShelf(dict(course=COURSE, instructor=controller))

    def create(preset=DEMO, *, bad_tests=False, **overrides):
        draft = admin.create_python_workshop(COURSE, creation_key="synthetic-creation-key", preset=preset)
        dirs = {name: tmp_path.resolve() / name for name in ("starter", "assessment", "data")}
        for root in dirs.values():
            root.mkdir()
        workshop = bank.build_workshop(preset)
        for name, data in service._zip_files(workshop["starter"], "python").items():
            (dirs["starter"] / name).write_bytes(data)
        fixed_stdio_grader.write_recipe(dirs["assessment"])
        config = service._grading_configuration(draft)
        if bad_tests:
            config["tests"][-1]["output"] = "foreign private data"
        (dirs["data"] / "tests.json").write_text(json.dumps(config))
        options = dict(assignment_id=KEY, assignment_key=draft["draft_id"], release_id="v1",
                       environment_package="python-3.12", runner_image=admin.runner_image, grading_runtime="docker",
                       title=draft["title"], rubric_version="fixed-stdio-oci-v1", result_policy="immediate",
                       max_score=100, opens_at=None, due_at=None, **dirs)
        _add_bundle_assignment_guarded(SimpleNamespace(**(options | overrides)), paths, state, COURSE)
        with state._write() as db:
            db.execute("UPDATE bundle_assignment_releases SET ready=1 WHERE assignment_id=?", (KEY,))
            db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                       (KEY, draft["draft_id"]))
            assignment_documents.ensure_original(db, COURSE, KEY)
            for grant in ("student_practice_zip_on", "student_python_submit_on"):
                admin._event(db, COURSE, None, grant, KEY)
        return shelf, admin
    return create


@pytest.mark.parametrize("preset", bank.CAFE_PRESETS)
def test_examples_are_only_fresh_copies_of_bundled_code(publish, preset):
    shelf, _ = publish(preset, opens_at="2020-01-01T00:00:00Z", due_at="2099-12-31T00:00:00Z")
    expected = bank._cafe_lessons()[preset]
    result = samples.cafe_examples(shelf, {}, KEY)
    assert result == dict(preset=preset, partial=expected["negative.py"],
                          solution=expected["solution.py"], starter=expected["starter.py"])
    result["solution"] = "replaced"
    assert samples.cafe_examples(shelf, {}, KEY)["solution"] == expected["solution.py"]
    controller = shelf.room["instructor"]
    assert all(call.kwargs["touch_session"] is False for call in controller._scoped.call_args_list)
    controller.request.assert_not_called()


@pytest.mark.parametrize("bad", [
    {"due_at": "2020-01-01T00:00:00Z"}, {"opens_at": "2099-12-31T00:00:00Z"},
    {"title": "same code with a different title"}, {"max_score": 90}, {"result_policy": "score_only"},
    {"bad_tests": True}, {"preset": bank.QUICK_START},
])
def test_unrelated_or_ineligible_releases_are_manual_only(publish, bad):
    shelf, _ = publish(**bad)
    assert samples.cafe_examples(shelf, {}, KEY) is None


@pytest.mark.parametrize("role", ["negative", "solution", "starter"])
@pytest.mark.parametrize("mode", ["bytes", "both", "metadata", "missing"])
def test_neither_a_zip_nor_its_metadata_can_supply_a_sample(publish, role, mode):
    shelf, admin = publish()
    changed = service._archive_files({"main.py": b"# PRIVATE teacher code\n"})
    with admin.state._write() as db:
        if mode in ("bytes", "both"):
            db.execute("UPDATE instructor_assignment_uploads SET archive=? WHERE role=?", (changed, role))
        if mode in ("metadata", "both"):
            metadata = service._upload_metadata(role, changed, "python")
            db.execute("UPDATE instructor_assignment_uploads SET metadata_json=? WHERE role=?", (json.dumps(metadata), role))
        if mode == "missing":
            db.execute("DELETE FROM instructor_assignment_uploads WHERE role=?", (role,))
    assert samples.cafe_examples(shelf, {}, KEY) is None


@pytest.mark.parametrize("problem", ["course", "changed", "description", "duplicate", "role", "expired", "archive",
                                     "starter", "practice", "submission", "resource"])
def test_new_access_checks_even_after_a_previous_match(publish, monkeypatch, problem):
    shelf, admin = publish()
    assert samples.cafe_examples(shelf, {}, KEY)
    if problem == "course":
        shelf.room["course"] = "other"
    elif problem == "description":
        admin.update_assignment_document(COURSE, KEY, 0, "Altered instructions", "test")
    elif problem == "role":
        shelf.room["instructor"]._scoped.return_value.principal.role = "assistant"
    elif problem == "expired":
        shelf.room["instructor"]._scoped.side_effect = ValueError("sensitive body")
    elif problem == "resource":
        monkeypatch.setattr(bank, "_CAFE_SHA256", "0" * 64)
    elif problem == "archive":
        admin.archive_release(COURSE, KEY)
    elif problem == "starter":
        path = Path(admin.state.get_bundle_assignment(KEY).starter_path)
        path.chmod(0o600)
        path.write_bytes(b"corrupt")
    else:
        with admin.state._write() as db:
            if problem == "changed":
                doc = json.loads(db.execute("SELECT document_json FROM instructor_assignment_drafts").fetchone()[0])
                doc["tests"][-1]["hint"] = "private"
                db.execute("UPDATE instructor_assignment_drafts SET document_json=?", (json.dumps(doc),))
            elif problem == "duplicate":
                db.execute("INSERT INTO instructor_assignment_drafts SELECT 'other',course_key,revision,document_json,"
                           "published_assignment_id,created_at,updated_at,deleted_at FROM instructor_assignment_drafts")
            else:
                event = "student_practice_zip_off" if problem == "practice" else "student_python_submit_off"
                admin._event(db, COURSE, None, event, KEY)
    assert samples.cafe_examples(shelf, {}, KEY) is None


def test_revocation_while_checking_files_does_not_leave_a_stale_decision(publish, monkeypatch):
    shelf, admin = publish()
    original = samples._delivered

    def revoke(*args):
        assert original(*args)
        with admin.state._write() as db:
            admin._event(db, COURSE, None, "student_python_submit_off", KEY)
        return True

    monkeypatch.setattr(samples, "_delivered", revoke)
    assert samples.cafe_examples(shelf, {}, KEY) is None
