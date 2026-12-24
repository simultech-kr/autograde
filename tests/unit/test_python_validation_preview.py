"""The sample student's feedback belongs only to an instructor's successful validation."""
import json
from types import SimpleNamespace

import pytest

from autograde import assignment_admin_operations as operations
from autograde.assignment_admin import AssignmentAdminService
from autograde.fixed_stdio_grader import FixedStdioContainerGrader
from autograde.platform_grader import PublicGradeResult
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


COURSE = "come2201"


@pytest.fixture
def admin(tmp_path, monkeypatch):
    """Keep real jobs, SQLite, release checks and bundles. Substitute only the container."""
    monkeypatch.setattr(operations.RunnerImageAvailabilityChecker, "check", lambda *args: None)
    monkeypatch.setattr(operations, "_check_runner_images", lambda *args: None)
    monkeypatch.setattr(FixedStdioContainerGrader, "reconcile_orphans", lambda self: 0)

    def example(self, *, workspace, max_score, runner_image):
        negative = (workspace.submission_path / "main.py").read_bytes() == b"pass\n"
        score = 5 if negative else max_score
        return PublicGradeResult(score, max_score, {
            "compile": {"title": "문법 검사", "status": "passed", "feedback": "문법 통과",
                        "score": 2, "max_score": 2},
            "execution": {"title": "정상 실행", "status": "passed", "feedback": "정상 종료",
                          "score": 3, "max_score": 3},
            "output": {"title": "출력 비교", "status": "failed" if negative else "passed",
                       "feedback": "학생에게 공개할 안내" if negative else "DO_NOT_STORE_SOLUTION",
                       "hint": "대소문자 확인", "score": score - 5, "max_score": 5,
                       "stdout": "DO_NOT_STORE_STDOUT", "input": "DO_NOT_STORE_INPUT"},
        }, ({"message": "DO_NOT_STORE_DIAGNOSTIC"},)), {}

    monkeypatch.setattr(FixedStdioContainerGrader, "check_python_example", example)
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    return AssignmentAdminService(PlatformStateStore(paths.database), paths,
        grading_runtime="docker", runner_image="registry.example.edu/autograde/course@sha256:" + "a" * 64)


def check(admin, policy="immediate"):
    draft = admin.create_draft(COURSE, language="python", mode="template", result_policy=policy,
                               due_at="2099-01-01T00:00:00Z")
    job = admin.queue_check(COURSE, draft["draft_id"], 1, True)
    assert admin.run_one()
    checked = admin.get_check(COURSE, job["job_id"])
    assert checked["status"] == "succeeded", checked["details"]
    return checked


@pytest.mark.parametrize("policy", ["immediate", "after_deadline", "score_only"])
def test_preview_is_opt_in_for_instructor_jobs_only(admin, policy):
    job = check(admin, policy)
    details = job["details"]
    positive, negative = details["cases"]
    assert "preview" not in positive
    assert "DO_NOT_STORE" not in json.dumps(details)
    if policy == "score_only":
        assert "preview" not in negative
    else:
        preview = negative["preview"]
        assert set(preview) == {"compile", "execution", "output"}
        assert preview["output"] == {"title": "출력 비교", "status": "failed", "score": 0, "max_score": 5,
                                      "feedback": "학생에게 공개할 안내", "hint": "대소문자 확인"}
    assert admin.queue_check(COURSE, job["draft_id"], 1, True, refresh_preview=True) == job
    audit = admin.state.bundle_operation_history(job["assignment_id"], course_key=COURSE)
    assert "preview" not in json.dumps(audit["checks"])


def test_default_bundle_check_has_no_preview_even_for_fixed_python(admin, tmp_path):
    job = check(admin)
    solution, negative = tmp_path / "answer", tmp_path / "wrong"
    for folder, text in [(solution, 'print("Hello, World!")\n'), (negative, "pass\n")]:
        folder.mkdir()
        (folder / "main.py").write_text(text)
    args = SimpleNamespace(assignment_id=job["assignment_id"], solution=solution,
                           negative_solution=negative, negative_score=5, grading_runtime="docker")
    standard = operations._check_bundle_assignment(args, admin.paths, admin.state, COURSE)
    assert standard["status"] == "passed" and "preview" not in json.dumps(standard)


def test_preview_recheck_preserves_old_record_and_ordinary_retries(admin):
    job = check(admin)
    job["details"]["cases"][1].pop("preview")
    with admin.state._write() as connection:
        connection.execute("UPDATE instructor_assignment_jobs SET details_json=? WHERE job_id=?",
                           (json.dumps(job["details"]), job["job_id"]))
    args = COURSE, job["draft_id"], 1, True
    assert admin.get_draft(COURSE, job["draft_id"])["can_publish"]
    assert admin.queue_check(*args) == job
    retry = admin.queue_check(*args, refresh_preview=True)
    assert retry["status"] == "queued" and retry["job_id"] != job["job_id"]
    assert admin.queue_check(*args, refresh_preview=True) == retry
    assert admin.run_one()
    assert admin.get_check(COURSE, job["job_id"]) == job
    current = admin.queue_check(*args, refresh_preview=True)
    assert current["job_id"] == retry["job_id"]
    assert current["details"]["cases"][1]["preview"]["output"]["status"] == "failed"


def test_private_diagnostics_and_unrecognized_rubric_keys_are_never_projected():
    view = operations._python_feedback_preview(PublicGradeResult(0, 20, {
        "compile": {"status": "passed"},
        "case_1": {"title": "테스트 1", "line": 2, "path": "main.py", "column": 4,
                   "status": "failed", "feedback": "출력 비교", "hint": "공백 확인"},
        "internal": {"feedback": "PRIVATE"},
        "case_1_origin": {"title": "PRIVATE"},
    }, ({"message": "PRIVATE"},)))
    assert view == {"compile": {"status": "passed"},
                    "case_1": {"title": "테스트 1", "line": 2, "status": "failed",
                               "feedback": "출력 비교", "hint": "공백 확인"}}
