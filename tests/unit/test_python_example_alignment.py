"""Student-visible examples should agree with the instructor's saved practice tests."""
import pytest

from autograde.assignment_admin import AssignmentAdminService, RunnerImageAvailabilityChecker, _check_python_disclosure
from autograde.assignment_case_review import case_review, description_warning
from autograde.platform_state import PlatformStateStore
from autograde.python_workshop import DRAFT_PRESETS, build_workshop
from autograde.settings import AppPaths
import test_bundle_platform_state as fixtures


@pytest.mark.parametrize("name", DRAFT_PRESETS)
def test_reviewed_presets_are_consistent(name, admin):
    draft = admin.create_python_workshop("come2201", creation_key="workshop-examples-01", preset=name)
    assert not case_review(draft)["blocker"]
    assert admin.queue_check("come2201", draft["draft_id"], draft["revision"], True)["status"] == "queued"


@pytest.fixture
def admin(tmp_path, monkeypatch):
    monkeypatch.setattr(RunnerImageAvailabilityChecker, "check", lambda *args: None)
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    return AssignmentAdminService(PlatformStateStore(paths.database), paths,
        grading_runtime="docker", runner_image="registry.example.edu/autograde/course@sha256:" + "a" * 64)


def test_changed_practice_value_is_repairable_and_old_success_cannot_publish(admin):
    course = "come2201"
    draft = admin.create_python_workshop(course, creation_key="workshop-examples-01")
    key = draft["draft_id"]
    tests = draft["tests"]
    tests[2]["output"] = "625\n"
    changed = admin.update_draft(course, key, 1, tests=tests)
    assert changed["description"] == draft["description"]
    review = case_review(changed)
    assert review["description_mismatch"] and "3번 테스트" in review["blocker"]
    assert "625" not in review["blocker"] and "500" not in review["blocker"]
    with pytest.raises(ValueError, match="예시 출력"):
        admin.queue_check(course, key, 2, True)
    with admin.state._write() as db:
        db.execute("INSERT INTO instructor_assignment_jobs(job_id,draft_id,course_key,revision,status,created_at) "
                   "VALUES('check_before_review',?,?,2,'succeeded','2026-02-01T00:00:00Z')", (key, course))
    assert not admin.get_draft(course, key)["can_publish"]
    with pytest.raises(ValueError, match="예시 출력"):
        admin.publish(course, key, 2)
    fixed = draft["description"].replace("| `31` | `500`", "| `31` | `625`")
    admin.update_draft(course, key, 2, description=fixed)
    assert admin.queue_check(course, key, 3, True)["status"] == "queued"


def test_already_published_description_edits_are_atomic(admin, monkeypatch):
    course = "come2201"
    monkeypatch.setattr(fixtures, "COURSE", course)
    state = admin.state
    assignment = fixtures.BundleFixture(state).assignment(due_at=None).assignment_id
    draft = admin.create_python_workshop(course, creation_key="workshop-examples-02")
    with state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                   (assignment, draft["draft_id"]))
    before = admin.get_assignment_document(course, assignment)
    stale = "Expected Output | Input\r\n---: | ---:\r\nWRONG | 31"
    with pytest.raises(ValueError, match="3행의 예시 출력"):
        admin.update_assignment_document(course, assignment, 0, stale, "표 보완")
    with pytest.raises(ValueError, match="비공개 테스트 입력과 예상 출력"):
        admin.update_assignment_document(course, assignment, 0, "예시: `63` → `2000`", "예시 추가")
    assert admin.get_assignment_document(course, assignment) == before
    saved = admin.update_assignment_document(course, assignment, 0, stale.replace("WRONG", "500"), "표 보완")
    assert saved["revision"] == 1


@pytest.mark.parametrize("text", [
    "| 입력 | 출력 |\n| --- | --- |\n| 31 | **500** |",
    "| 입력 | 출력 |\n| --- | --- |\n| 31 | `500` (원) |",
    "| 입력 | 출력 |\n| --- | --- |\n| 63 | 1234 |",  # private
    "| 입력 | 출력 |\n| --- | --- |\n| 32 | 1234 |",  # extra
    "| 입력 | 출력 |\n| --- | --- |\n| 31 | 1234 | more |",
    "| 입력 | 출력 | 출력 |\n| --- | --- | --- |\n| 31 | 1234 | 500 |",
    "입력 | 출력\n31 | 1234",
    "```md\n입력 | 출력\n--- | ---\n31 | 1234\n```",
])
def test_no_guesses_from_unrelated_cases_or_ambiguous_tables(text):
    assert not description_warning(build_workshop()["document"], text)


def test_only_current_single_line_practice_examples_are_compared():
    document = build_workshop("python-addition")["document"]
    text = "예시 입력 | 예상 출력\n--- | ---\n2 3 | 6"
    assert "1번 테스트" in description_warning(document, text)
    practice = document["tests"][0]
    for field, value in (("input", "2 3 \n"), ("input", "2 3\nmore"), ("output", "5\n\n"), ("practice", False)):
        updated = dict(document, tests=[{**practice, field: value}])
        assert not description_warning(updated, text)


def test_private_copy_guard_still_applies_in_commented_or_fenced_tables():
    document = build_workshop()["document"]
    for text in ("# 입력 | 출력\n# --- | ---\n# 63 | 2000",
                 "```\n입력 | 출력\n--- | ---\n63 | 2000\n```"):
        with pytest.raises(ValueError, match="비공개 테스트 입력과 예상 출력") as exc:
            _check_python_disclosure(document, b"pass", (("문제 설명", text),))
        assert "63" not in str(exc.value) and "2000" not in str(exc.value)


@pytest.mark.parametrize("text", [
    "입력: 63\n출력: 2000",
    "예시: `63` → `2000`",
    "예제: 63 -> 2000",
    "- **입력**： `63`\r\n- **예상 출력**： 2000",
    "# Sample input: `63`\n# Expected output: `2000`",
    "입력: 63, 출력: 2000",
    "Input: 63 Output: 2000",
])
def test_short_private_pair_location_is_actionable_but_values_are_not_echoed(text):
    with pytest.raises(ValueError, match="과제 설명.*2행.*4번 테스트") as exc:
        _check_python_disclosure(build_workshop()["document"], b"pass", (("과제 설명", "설명\n" + text),))
    assert "63" not in str(exc.value) and "2000" not in str(exc.value)


@pytest.mark.parametrize("text", [
    "63 → 2000",
    "요금 변경 예시: 63 → 2000",
    "단계: `63` -> `2000`",
    "예시: 63 → 20000",
    "입력: 163\n출력: 2000",
    "입력: 63\n출력: 2000.5",
    "입력: 63\n정수 나눗셈\n출력: 2000",
    "입력: 63\n출력: 3000",  # two different private cases
    "입력: 31\n출력: 500",  # public example
])
def test_short_numbers_and_unlabelled_arrows_are_not_private_examples(text):
    _check_python_disclosure(build_workshop()["document"], b"pass", (("과제 설명", text),))


def test_private_pair_cannot_reach_validation_but_draft_is_preserved(admin):
    course = "come2201"
    key = admin.create_python_workshop(course, creation_key="workshop-examples-03")["draft_id"]
    text = "이용료를 계산하세요.\n입력: 63\n출력: 2000"
    admin.update_draft(course, key, 1, description=text, result_policy="score_only")
    with pytest.raises(ValueError, match="과제 설명.*2행.*4번 테스트"):
        admin.queue_check(course, key, 2, True)
    draft = admin.get_draft(course, key)
    assert draft["description"] == text and draft["latest_check"] is None
