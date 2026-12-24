"""Authoring retries and import failures must leave the last good example intact."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3

import pytest

from autograde import assignment_admin as service
from autograde.platform_state import PlatformConflict, PlatformStateStore
from autograde.settings import AppPaths


COURSE = "come2201"
KEY = "workshop-request-0001"


@pytest.fixture
def admin(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    monkeypatch.setattr(service.RunnerImageAvailabilityChecker, "check", lambda self, image: None)
    return service.AssignmentAdminService(
        PlatformStateStore(paths.database), paths, grading_runtime="docker",
        runner_image="registry.example.edu/autograde/fixed-stdio@sha256:" + "a" * 64)


def create(admin):
    return admin.create_python_workshop(COURSE, creation_key=KEY)


def scoped(admin, languages):
    return service.AssignmentAdminService(
        admin.state, admin.paths, grading_runtime="docker", runner_image=admin.runner_image,
        languages=languages)


@pytest.mark.parametrize("languages", [(), "python", ("python", "python"), ("java",), ("cpp",)])
def test_reject_unrecognized_language_selection_before_checking_docker(admin, languages, monkeypatch):
    monkeypatch.setattr(service.RunnerImageAvailabilityChecker, "check", lambda *_: pytest.fail("unexpected Docker call"))
    with pytest.raises(ValueError, match="instructor_assignment_languages"):
        scoped(admin, languages)
    with pytest.raises(ValueError, match="Docker"):
        service.AssignmentAdminService(admin.state, admin.paths, languages=("python",))


def test_python_only_cannot_create_or_switch_to_native_and_native_cannot_import_python(admin):
    assert admin.languages == ("c", "cpp", "python")
    only = scoped(admin, ("python",))
    assert only.python_enabled
    draft = only.create_draft(COURSE)
    assert draft["language"] == "python"
    for operation in (lambda: only.create_draft(COURSE, language="c"),
                      lambda: only.update_draft(COURSE, draft["draft_id"], 1, language="cpp"),
                      lambda: only.default_grading_template("cpp", "linux"),
                      lambda: only.default_starter_template("c", "windows")):
        with pytest.raises(service.AssignmentLanguageUnavailable):
            operation()
    assert only.get_draft(COURSE, draft["draft_id"]) == draft
    native = scoped(admin, ("c", "cpp"))
    assert not native.python_enabled
    with pytest.raises(service.AssignmentLanguageUnavailable):
        create(native)
    assert native.list_drafts(COURSE)[0]["draft_id"] == draft["draft_id"]


def test_language_change_preserves_old_material_and_stops_queued_validation(admin):
    draft = create(admin)
    key = draft["draft_id"]
    native = scoped(admin, ("c", "cpp"))
    for operation in (lambda: native.update_draft(COURSE, key, 1, language="cpp"),
                      lambda: native.draft_starter_template(COURSE, key),
                      lambda: native.draft_grading_template(COURSE, key),
                      lambda: native.queue_check(COURSE, key, 1, True),
                      lambda: native.publish(COURSE, key, 1)):
        with pytest.raises(service.AssignmentLanguageUnavailable):
            operation()
    assert native.get_draft(COURSE, key) == draft
    job = admin.queue_check(COURSE, key, 1, True)
    assert native.run_one()
    result = native.get_check(COURSE, job["job_id"])
    assert result["status"] == "failed" and result["assignment_id"] is None
    assert result["details"]["error_type"] == "authoring_language_disabled"
    assert native.get_draft(COURSE, key)["uploads"] == draft["uploads"]


def test_double_click_and_retry_never_duplicate_or_revert_workshop(admin):
    with ThreadPoolExecutor(max_workers=4) as pool:
        drafts = list(pool.map(create, [admin] * 4))
    [draft] = admin.list_drafts(COURSE)
    assert {d["draft_id"] for d in drafts} == {draft["draft_id"]}
    assert {item["role"] for item in draft["uploads"]} == {"starter", "solution", "negative"}
    updated = admin.update_draft(COURSE, draft["draft_id"], draft["revision"], title="교수자가 수정한 제목")
    assert create(admin) == updated
    with pytest.raises(PlatformConflict):
        admin.create_draft(COURSE, creation_key=KEY, language="cpp")
    assert create(admin) == updated


def test_import_failure_rolls_back_even_request_key(admin):
    with admin.state._write() as db:
        db.execute("""CREATE TRIGGER reject_starter BEFORE INSERT ON instructor_assignment_uploads
                    WHEN NEW.role='starter' BEGIN SELECT RAISE(ABORT,'disk error'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        create(admin)
    assert admin.list_drafts(COURSE) == []
    with admin.state._write() as db:
        db.execute("DROP TRIGGER reject_starter")
        for table in ("uploads", "create_requests", "events"):
            assert db.execute("SELECT count(*) FROM instructor_assignment_" + table).fetchone()[0] == 0
    assert len(create(admin)["uploads"]) == 3


@pytest.mark.parametrize("files", [
    {"main.py": b"pass", "main.cpp": b""}, {"main.py": b"pass", "helpers.py": b""},
    {"src/main.py": b"pass"}, {"MAIN.py": b""}, {"main.py": b"x" * (512 * 1024 + 1)},
    {"main.py": b"\xff\xfe"}, {"main.py": b"\0"},
])
def test_unsupported_starter_preserves_last_good_draft(admin, files):
    draft = create(admin)
    with pytest.raises(ValueError, match="main.py"):
        admin.upload_zip(COURSE, draft["draft_id"], 1, "starter", service._archive_files(files))
    assert admin.get_draft(COURSE, draft["draft_id"]) == draft


@pytest.mark.parametrize("value", [True, None, {}, [], float("inf"), 10**400, "PRIVATE"])
@pytest.mark.parametrize("field", ["negative_score", "weight"])
def test_invalid_json_score_is_a_safe_input_error(value, field):
    doc = {"mode": "direct", "language": "python", "tests": [{"weight": 10}]}
    (doc if field == "negative_score" else doc["tests"][0])[field] = value
    with pytest.raises(ValueError, match="숫자") as error:
        service._document(doc)
    assert "PRIVATE" not in str(error.value)


def test_durable_validation_on_local_restart_cannot_run_python(admin, monkeypatch):
    draft = create(admin)
    key = draft["draft_id"]
    job = admin.queue_check(COURSE, key, 1, True)
    local = service.AssignmentAdminService(admin.state, admin.paths)
    monkeypatch.setattr(service, "_ValidationGrader", lambda: pytest.fail("local runner reached"))
    assert local.run_one()
    check = local.get_check(COURSE, job["job_id"])
    assert check["status"] == "failed" and check["assignment_id"] is None
    for call in (lambda: local.queue_check(COURSE, key, 1, True),
                 lambda: local.publish(COURSE, key, 1),
                 lambda: local.upload_zip(COURSE, key, 1, "starter", b""),
                 lambda: local.import_grading_template(COURSE, key, 1, b"")):
        with pytest.raises(ValueError, match="격리 채점"):
            call()
    assert local.get_draft(COURSE, key)["revision"] == 1
