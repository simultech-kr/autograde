"""Python authoring, validation receipts and publication, with no Docker or network."""
import json

import pytest

from autograde.assignment_admin import AssignmentAdminService, _archive_files
from autograde.assignment_admin_grader import evaluate
from autograde.fixed_stdio_grader import FixedStdioContainerGrader
from autograde.platform_grader import sanitize_grade_result
from autograde.platform_runner_image import RunnerImageAvailabilityChecker
from test_instructor_web import BASE, setup


COURSE = "come2201"


@pytest.fixture
def author(setup, monkeypatch, tmp_path):
    browser, state, courses, _, local = setup
    monkeypatch.setattr(RunnerImageAvailabilityChecker, "check", lambda *_: None)
    monkeypatch.setattr(RunnerImageAvailabilityChecker, "check_many", lambda *_: ())
    monkeypatch.setattr(FixedStdioContainerGrader, "reconcile_orphans", lambda _: 0)
    admin = browser.web.assignments = AssignmentAdminService(
        state, local.paths, course_status=courses.get_course, grading_runtime="docker",
        runner_image="registry.example.edu/autograde/fixed-stdio@sha256:" + "a" * 64)

    def example(self, *, workspace, max_score, runner_image):
        # Only model the container output. Use the actual case evaluator,
        # score sanitizer, queued validation and immutable bundle records.
        source = (workspace.submission_path / "main.py").read_bytes()
        config = json.loads((workspace.data_path / "tests.json").read_text())

        def runner(path, stage, seconds, stdin=b""):
            if not stage.startswith("case"):
                return 0, b"", None
            number = int(stdin)
            if b"abs(" in source:
                number = abs(number)
            return 0, f"{number * 2}\n".encode(), None

        raw = evaluate(workspace.submission_path, config, tmp_path, runner=runner)
        return sanitize_grade_result(raw, assignment_max_score=max_score), {}

    monkeypatch.setattr(FixedStdioContainerGrader, "check_python_example", example)

    def create(weights, expected, *, policy="immediate", bad_solution=False):
        draft = admin.create_draft(COURSE, title="두 배", language="python", mode="direct", result_policy=policy)
        path = BASE + "/drafts/" + draft["draft_id"]
        fields = dict(tests_present="yes", negative_score=str(expected))
        for i, (n, weight) in enumerate(weights):
            fields.update({f"test_{i}_{key}": str(v) for key, v in
                           dict(input=f"{n}\n", output=f"{n * 2}\n", weight=weight).items()})
        assert browser.post(path, revision="1", **fields).status == 303
        solution = b"print(abs(2 * int(input())))\n" if bad_solution else b"print(2 * int(input()))\n"
        incorrect = b"print(2 * abs(int(input())))\n"
        revision = 2
        for role, code in (("starter", b"pass\n"), ("solution", solution),
                           ("negative", incorrect)):
            draft = admin.upload_zip(COURSE, draft["draft_id"], revision, role, _archive_files({"main.py": code}))
            revision = draft["revision"]
        return path, draft["draft_id"], str(revision)

    return browser, admin, create


@pytest.mark.parametrize("weights,expected", [
    ([(1, 0.1), (2, 0.2)], 0.3),
    ([(1, 60), (2, 40)], 99.9999999999),
])
def test_indistinguishable_negative_is_editable_but_cannot_validate_or_publish(author, weights, expected):
    browser, admin, create = author
    path, key, revision = create(weights, expected)
    assert browser.get(path).status == 200
    response = browser.post(path + "/checks", revision=revision, trusted_code="yes")
    assert response.status == 400 and "만점과 구별" in response.body
    assert not admin.get_draft(COURSE, key)["latest_check"]
    assert browser.post(path + "/publish", revision=revision, confirm="yes").status == 409

    # Repair on the same draft without re-uploading any sources. A legitimate
    # partial score of 0.1 + 0.2 can be entered as 0.3.
    tests = [dict(input=f"{n}\n", output=f"{2 * n}\n", weight=w) for n, w in [(1, 0.1), (2, 0.2), (-1, 0.7)]]
    fixed = admin.update_draft(COURSE, key, revision, tests=tests, negative_score=0.3)
    revision = str(fixed["revision"])
    assert browser.post(path + "/checks", revision=revision, trusted_code="yes").status == 303
    assert admin.run_one()
    assert not list(admin.paths.workspaces.glob("validation_*"))
    assert admin.get_draft(COURSE, key)["can_publish"]
    assert browser.post(path + "/publish", revision=revision, confirm="yes").status == 303


def test_tiny_but_distinct_scores_and_previous_full_credit_negative(author):
    browser, admin, create = author
    path, key, revision = create([(-1, 1e-10)], 0, policy="score_only")
    queued = admin.queue_check(COURSE, key, revision, True)
    assert admin.run_one()
    draft = admin.get_draft(COURSE, key)
    assert draft["can_publish"]
    assert admin.queue_check(COURSE, key, revision, True)["job_id"] == queued["job_id"]
    # Reproduce the old absolute 1e-9 tolerance accepting a full-credit
    # negative with an expected zero, even when the release has no preview.
    legacy = draft["latest_check"]["details"]
    legacy["cases"][1]["score"] = 1e-10
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_jobs SET details_json=? WHERE job_id=?",
                   (json.dumps(legacy), queued["job_id"]))
    assert not admin.get_draft(COURSE, key)["can_publish"]
    assert browser.post(path + "/publish", revision=revision, confirm="yes").status == 409
    retry = admin.queue_check(COURSE, key, revision, True)
    assert retry["job_id"] != queued["job_id"] and admin.run_one()
    assert browser.post(path + "/publish", revision=revision, confirm="yes").status == 303
    # A release published on the old server stays visible and idempotent.
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_jobs SET details_json=? WHERE job_id=?",
                   (json.dumps(legacy), retry["job_id"]))
    assert not admin.outdated_validations(COURSE, [key])
    assert admin.publish(COURSE, key, revision).ready
    assert admin.get_draft(COURSE, key)["visibility"] == "open"


def test_all_passed_negative_is_rejected_even_if_reported_total_matches(author, monkeypatch):
    browser, admin, create = author
    path, key, revision = create([(-1, 100)], 0)
    grade = FixedStdioContainerGrader.check_python_example

    def inconsistent_total(self, **kwargs):
        result, issue = grade(self, **kwargs)
        if result.score == 0:
            result.rubric["case_1"]["status"] = "passed"
        return result, issue

    monkeypatch.setattr(FixedStdioContainerGrader, "check_python_example", inconsistent_total)
    admin.queue_check(COURSE, key, revision, True)
    assert admin.run_one()
    latest = admin.get_draft(COURSE, key)["latest_check"]
    case = latest["details"]["cases"][-1]
    assert case["case"] == "negative" and case["score"] == case["expected_score"] == 0
    assert case["test_statuses"] == ["passed"] and not case["passed"]
    assert browser.post(path + "/publish", revision=revision, confirm="yes").status == 409


@pytest.mark.parametrize("cases,expected,solution_bad,role", [
    ([(1, 1e-10)], 0, False, "negative"),
    ([(1, 1), (-1, 1e-10)], 0, True, "solution"),
    ([(1, 1e-11), (-1, 1e-10)], 0, False, "negative"),
])
def test_failed_case_or_unexpected_points_block_publication(author, cases, expected, solution_bad, role):
    browser, admin, create = author
    path, key, revision = create(cases, expected, bad_solution=solution_bad)
    admin.queue_check(COURSE, key, revision, True)
    assert admin.run_one()
    latest = admin.get_draft(COURSE, key)["latest_check"]
    assert latest["status"] == "failed"
    assert not list(admin.paths.workspaces.glob("validation_*"))
    failed = latest["details"]["cases"][-1]
    assert failed["case"] == role and not failed["passed"]
    assert browser.post(path + "/publish", revision=revision, confirm="yes").status == 409
