"""Ordered, instructor-only evidence for successful and failed Python example checks."""
from copy import deepcopy
import json

import pytest

from autograde import assignment_admin_operations as operations
from autograde.assignment_admin import AssignmentAdminService
from autograde.fixed_stdio_grader import FixedStdioContainerGrader
from autograde.instructor_check_feedback import score_breakdown, validated_examples
from autograde.instructor_web import InstructorWeb
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


COURSE = "come2201"


@pytest.fixture
def run_check(tmp_path, monkeypatch):
    """Exercise the web job, immutable bundle and fixed evaluator with synthetic runner evidence."""
    monkeypatch.setattr(operations.RunnerImageAvailabilityChecker, "check", lambda *args: None)
    monkeypatch.setattr(operations, "_check_runner_images", lambda *args: None)
    monkeypatch.setattr(FixedStdioContainerGrader, "reconcile_orphans", lambda self: 0)
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    admin = AssignmentAdminService(PlatformStateStore(paths.database), paths,
        grading_runtime="docker", runner_image="registry.example.edu/autograde/course@sha256:" + "a" * 64)

    def check(*, role="negative", expected=0, issue=None, policy="immediate", tests=None, with_draft=False):
        def run_case(self, image, language, source, stdin, stage, seconds, *, work):
            selected = b"NEVER_SAVE_" + role.encode() in source
            syntax = selected and issue == "syntax"
            compiled = dict(status=int(syntax), failure=None, stdout=b"", stderr=b"NEVER_SAVE_SYNTAX" if syntax else b"")
            run = None
            if stage in {"python_first", "run"} and not syntax:
                wrong = selected and issue != "all_pass" and stdin == b"NEVER_SAVE_INPUT_2\n"
                run = dict(status=int(wrong and issue == "runtime"), failure=None, stderr=b"NEVER_SAVE_STDERR",
                           stdout=b"NEVER_SAVE_ACTUAL\n" if wrong else b"NEVER_SAVE_EXPECTED\n")
                if wrong and issue in {"time_limit", "output_limit"}:
                    run["failure"] = issue
            return {"compile": None if stage == "run" else compiled, "run": run}

        monkeypatch.setattr(FixedStdioContainerGrader, "_run_case", run_case)
        if tests is None:
            tests = [dict(title=f"NEVER_SAVE_TITLE_{n}", input=f"NEVER_SAVE_INPUT_{n}\n",
                          output="NEVER_SAVE_EXPECTED\n", weight=weight, public=n == 1,
                          evaluation="NEVER_SAVE_DESCRIPTION", hint="NEVER_SAVE_HINT")
                     for n, weight in enumerate([40, 40, 20], 1)]
        draft = admin.create_draft(COURSE, language="python", mode="direct", result_policy=policy,
                                   due_at="2099-01-01T00:00:00Z", tests=tests, negative_score=expected)
        for section, sources in (("starter", {"starter": "pass\n"}),
                                 ("grading", {"solution": 'print("NEVER_SAVE_solution")\n',
                                              "negative": 'print("NEVER_SAVE_negative")\n'})):
            draft = admin.save_python_sources(COURSE, draft["draft_id"], draft["revision"], section, sources)
        job = admin.queue_check(COURSE, draft["draft_id"], draft["revision"], True)
        assert admin.run_one()
        result = admin.get_check(COURSE, job["job_id"])
        draft = admin.get_draft(COURSE, draft["draft_id"])
        assert draft["latest_check"] == result
        if result["status"] == "failed":
            history = admin.state.bundle_operation_history(result["assignment_id"], course_key=COURSE)
            assert "NEVER_SAVE" not in json.dumps([history["checks"], result["details"]])
        return (draft, result) if with_draft else result

    return check


@pytest.mark.parametrize("role", ["solution", "negative"])
@pytest.mark.parametrize("policy", ["immediate", "after_deadline", "score_only"])
def test_only_mismatched_example_gets_ordered_verdicts(run_check, role, policy):
    job = run_check(role=role, policy=policy)
    assert job["status"] == "failed" and job["details"]["category"] == "score_mismatch"
    cases = job["details"]["cases"]
    assert len(cases) == (1 if role == "solution" else 2)
    if role == "negative":
        assert cases[0]["passed"] and "test_statuses" not in cases[0]
    mismatch = cases[-1]
    assert mismatch["case"] == role and mismatch["passed"] is False
    assert mismatch["expected_score"] == (100 if role == "solution" else 0)
    assert mismatch["score"] == 60
    assert mismatch["test_statuses"] == ["passed", "failed", "passed"]
    assert "preview" not in mismatch


@pytest.mark.parametrize("issue,reason", [
    ("syntax", "python_syntax_check"), ("runtime", "python_runtime_error"),
    ("time_limit", "python_time_limit"), ("output_limit", "python_output_limit"),
])
def test_execution_failures_do_not_imply_an_output_mismatch(run_check, issue, reason):
    job = run_check(issue=issue)
    assert job["status"] == "failed"
    case = job["details"]["cases"][-1]
    assert case["reason"] == reason
    assert "test_statuses" not in case


def test_success_preserves_the_separate_student_preview(run_check):
    job = run_check(expected=60)
    assert job["status"] == "succeeded"
    assert all("test_statuses" not in case for case in job["details"]["cases"])
    assert job["details"]["cases"][-1]["preview"]["case_2"]["status"] == "failed"


@pytest.mark.parametrize("policy", ["immediate", "after_deadline"])
def test_prepublication_confirms_the_specific_cases_not_just_the_total(run_check, policy):
    # Swapping equal-weight cases leaves the aggregate grade unchanged.
    for public_failed in (False, True):
        tests = [dict(title=f"<조건 {n}>", input=f"NEVER_SAVE_INPUT_{n}\n",
                      output="NEVER_SAVE_EXPECTED\n", weight=weight, public=(n == 2 if public_failed else n == 1),
                      hint="PRIVATE_HINT") for n, weight in enumerate((40, 40, 20), 1)]
        draft, job = run_check(expected=60, tests=tests, policy=policy, with_draft=True)
        panel = validated_examples(draft, job)
        assert "정답은 3개 모두 통과" in panel and "<strong>2번</strong>" in panel
        groups = "공개 0 / 40점 · 비공개 60 / 60점" if public_failed else "공개 40 / 40점 · 비공개 20 / 60점"
        assert groups in panel and panel.count('class="verdict mismatch"') == 1
        assert '&lt;조건 2&gt;' in panel and '<조건' not in panel
        assert 'href="#test_1_output" data-check-edit' in panel
        assert "NEVER_SAVE" not in panel and "PRIVATE_HINT" not in panel
        assert panel in InstructorWeb._check_result(None, job, draft, "/drafts/example", editable=True)
        assert "data-check-passed" not in InstructorWeb._check_result(None, job, draft, "/drafts/example")


def test_comparison_never_infers_results_for_score_only_or_a_different_check(run_check):
    private, restricted = run_check(expected=60, policy="score_only", with_draft=True)
    assert not validated_examples(private, restricted)
    draft, job = run_check(expected=60, with_draft=True)
    assert validated_examples(draft, job)
    for change in (dict(mode="template"), dict(result_policy="score_only"), dict(language="cpp"),
                   dict(revision=draft["revision"] + 1), dict(latest_check=None),
                   dict(validation_outdated=True), dict(published_assignment_id="released")):
        assert not validated_examples(dict(draft, **change), job)
    for change in (dict(status="failed"), dict(job_id="older"), dict(details={}), dict(revision=0)):
        assert not validated_examples(draft, dict(job, **change))
    for case_change in (dict(preview={}), dict(score=80), dict(expected_score=50), dict(passed=False),
                        dict(reason="incomplete_tests")):
        changed = deepcopy(job)
        changed["details"]["cases"][1].update(case_change)
        assert not validated_examples(draft, changed)
    missing = deepcopy(job)
    del missing["details"]["cases"][1]["preview"]["case_1"]
    assert not validated_examples(draft, missing)


def test_matching_total_cannot_validate_a_partial_grade(run_check, monkeypatch):
    check = FixedStdioContainerGrader.check_python_example

    def missing_case(self, **request):
        result, issue = check(self, **request)
        if result.score == 60:
            del result.rubric["case_3"]
        return result, issue

    monkeypatch.setattr(FixedStdioContainerGrader, "check_python_example", missing_case)
    job = run_check(expected=60)
    negative = job["details"]["cases"][-1]
    assert job["status"] == "failed" and negative["reason"] == "incomplete_tests"
    assert "preview" not in negative


@pytest.mark.parametrize("expected", [60, 0])
def test_large_private_cases_preserve_all_scores_and_verdicts(run_check, expected):
    tests = [dict(title=f"NEVER_SAVE_TITLE_{i}", weight=2, public=False,
                  input="NEVER_SAVE_INPUT_2\n" if i <= 20 else "NEVER_SAVE_INPUT_1\n",
                  output="NEVER_SAVE_EXPECTED\n", evaluation="평가" * 150, hint="힌트" * 140)
             for i in range(1, 51)]
    job = run_check(expected=expected, tests=tests)
    negative = job["details"]["cases"][-1]
    assert negative["score"] == 60
    if expected != 60:
        assert job["status"] == "failed"
        assert negative["test_statuses"] == ["failed"] * 20 + ["passed"] * 30
        assert "preview" not in negative
        return
    assert job["status"] == "succeeded"
    preview = negative["preview"]
    assert preview["compile"]["status"] == "passed"
    cases = [preview[f"case_{i}"] for i in range(1, 51)]
    assert [test["status"] for test in cases] == ["failed"] * 20 + ["passed"] * 30
    assert sum(test["score"] for test in cases) == 60
    assert sum(test["max_score"] for test in cases) == 100
    assert all("평가" in test["feedback"] for test in cases)
    assert all("힌트" in test["hint"] for test in cases[:20])
    assert "NEVER_SAVE" not in json.dumps(preview)


def test_perfect_negative_requires_a_distinguishing_case_not_an_impossible_score(run_check):
    job = run_check(issue="all_pass")
    assert job["status"] == "failed"
    case = job["details"]["cases"][-1]
    assert case["case"] == "negative" and case["score"] == 100
    assert case["test_statuses"] == ["passed"] * 3
    draft = dict(language="python", mode="direct", revision=job["revision"], latest_check=job,
                 tests=[dict(weight=n) for n in (40, 40, 20)])
    html = score_breakdown(draft, job)
    assert "정답과 오답을 구별할 수 없습니다" in html
    assert 'href="#test_3_title"' in html and "data-check-add" in html
    assert "#negative_score" not in html and "기대 점수를 실제 점수로 변경" not in html
    assert 'href="#draft-grading"' in html and "NEVER_SAVE" not in html

    case["test_statuses"] = ["passed"] * 50
    draft["tests"] = [dict(weight=2) for _ in range(50)]
    full = score_breakdown(draft, job)
    assert "테스트 50개를 모두 사용" in full and 'href="#test_49_output"' in full
    assert "data-check-add" not in full and "#negative_score" not in full


@pytest.mark.parametrize("count", [1, 10, 50])
def test_verdicts_follow_numeric_case_order_and_reject_partial_or_extra_keys(count):
    expected = ["failed" if i % 3 == 0 else "passed" for i in range(1, count + 1)]
    rubric = {"compile": {"status": "passed"}}
    for n in reversed(range(1, count + 1)):
        rubric[f"case_{n}"] = {"status": expected[n-1], "feedback": "NEVER_SAVE"}
    verdicts = operations._python_test_statuses
    assert verdicts(rubric, count) == expected
    assert verdicts(rubric, count + 1) is None
    assert verdicts({**rubric, "case_1": {"status": "blocked"}}, count) is None
    assert verdicts({**rubric, "compile": {"status": "failed"}}, count) is None
    rubric["case_01"] = rubric.pop("case_1")
    assert verdicts(rubric, count) is None


@pytest.mark.parametrize("role", ["solution", "negative"])
def test_explanation_uses_the_checked_revision_and_only_editable_field_labels(run_check, role):
    job = run_check(role=role)
    draft = dict(language="python", mode="direct", revision=job["revision"], latest_check=job,
                 tests=[dict(title=f"<case {n}>", input="NEVER_RENDER_INPUT", output="NEVER_RENDER_OUTPUT",
                             weight=weight, hint="NEVER_RENDER_HINT")
                        for n, weight in enumerate((40, 40, 20))])
    html = score_breakdown(draft, job)
    assert "&lt;case 0&gt;" in html and "<case " not in html and "NEVER_RENDER" not in html
    assert 'href="#test_1_output"' in html and "0 / 40점" in html and "20 / 20점" in html
    assert ('href="#negative_score"' in html) == (role == "negative")
    for changes in (dict(language="cpp"), dict(mode="template"), dict(revision=job["revision"] + 1),
                    dict(latest_check={"job_id": "different"}), dict(validation_outdated=True),
                    dict(published_assignment_id="published"), dict(tests=draft["tests"][:-1])):
        assert not score_breakdown({**draft, **changes}, job)
    mismatch = job["details"]["cases"][-1]
    for changes in (dict(test_statuses=None), dict(test_statuses=["passed", "blocked", "failed"]),
                    dict(score=None), dict(score=float("nan")), dict(score=False),
                    dict(reason="python_time_limit")):
        failed = dict(job, details={"cases": [{**mismatch, **changes}]})
        assert not score_breakdown(draft, failed)
