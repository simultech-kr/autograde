"""The observer chooses an outcome. A recorded machine check never chooses for them."""
import json
from pathlib import Path
import queue
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial import trial, trial_review as review
finally:
    sys.path.pop(0)


def attempt(**patch):
    return dict(assignment_id="work", state="published", published_at="now", version=2, score=100,
                max_score=100, previous_best_score=60, previous_best_max_score=100,
                code_version="second-code", submission_id="new") | patch


def overview(**patch):
    return dict(latest=[attempt(**patch)], history=[attempt(version=1, submission_id="earlier", code_version="first-code", score=60)])


@pytest.mark.parametrize("patch", [
    {"assignment_id": "unrelated"}, {"published_at": None}, {"state": "queued"}, {"grading_interrupted": True},
    {"version": 1}, {"version": 3}, {"score": 45}, {"score": 101}, {"score": 60},
    {"max_score": 105}, {"score": None}, {"code_version": None}, {"code_version": "first-code"},
    {"submission_id": "earlier"}, {"score": float("nan")}, {"score": True},
])
def test_improvement_requires_two_distinct_published_results_on_same_scale(patch):
    assert review.improved(overview(**patch), "work") is None


def test_previous_perfect_result_does_not_block_demonstrating_a_new_improvement():
    history = overview(version=3, previous_best_score=100)
    history["history"][0]["version"] = 2
    history["history"].append(attempt(version=1, submission_id="initial"))
    assert review.improved(history, "work") == "new"
    history["history"][0]["published_at"] = None
    assert review.improved(history, "work") is None


@pytest.fixture
def ui(tmp_path, monkeypatch):
    ui = trial.Portals.__new__(trial.Portals)
    ui.guide_url = "https://127.0.0.1/local-class-guide"
    ui.guide = Mock(url=ui.guide_url)
    ui.commands = queue.SimpleQueue()
    ui.display = {}
    ui.profiles = {}
    ui.review = None
    ui.room = {"course": "sensitive-course"}
    ui.downloads = tmp_path.resolve() / "Autograde-test"
    ui.picker = SimpleNamespace(sample_id="seed", selected_id="work", tokens={"work": "visible"})
    ui.faculty_context = Mock(return_value=({"session": "secret"}, []))
    ui.shelf = Mock(visible={})
    ui.refresh = Mock()
    ui.catalog = Mock(return_value=(dict(assignments=[dict(assignment_id="work", practice_zip=True,
                web_submission_revision="secret", environment_package="python-3.12")], **overview()), "now"))
    monkeypatch.setattr(review, "find_import", lambda room, scoped, draft:
                        ("private", "work") if draft == "private" else ("private", None))
    return ui


def test_bridge_opt_in_fixed_verbs_no_injected_scores_or_success(ui):
    owner = dict(page=ui.guide, frame=ui.guide.main_frame)
    for action in ("check", "recheck", "alone", "incomplete", "save", "helped", "next", "prev", "approved", {"score": 999}):
        with pytest.raises(ValueError):
            ui.action(owner, "review", action)
    with pytest.raises(ValueError):
        ui.action(owner | {"frame": object()}, "review", "start")
    ui.action(owner, "review", "start")
    assert ui.commands.get_nowait() == ("review", "start") and ui.commands.empty()
    ui.review_command("start")
    ui.review_command("helped")
    assert ui.display["review"]["outcomes"] == [None]*4
    ui.review_command("incomplete")
    ui.review_command("start")
    assert ui.display["review"]["outcomes"][0] == "incomplete"
    assert not ui.downloads.exists()
    ui.faculty_context.assert_not_called()


def test_progress_is_explicit_and_earlier_files_are_not_overwritten(ui):
    run = ui.review_command
    run("start")
    run("next")
    run("check")
    assert not ui.display["review"]["verified"]
    run("prev")
    run("check")
    assert ui.display["review"]["verified"] and ui.display["review"]["outcomes"] == [None]*4
    run("save")
    earliest, = ui.downloads.iterdir()
    previous = earliest.read_bytes()
    run("alone")
    run("next")
    ui.picker.selected_id = "unrelated"
    run("check")
    assert not ui.display["review"]["verified"]
    ui.picker.selected_id = "work"
    run("check")
    run("helped")
    run("next")
    run("check")
    run("alone")
    run("next")
    ui.review.pairs.matched = Mock(return_value=())
    run("check")
    assert not ui.display["review"]["verified"]
    ui.review.pairs.matched.assert_called_once_with(ui.room, {"session": "secret"}, "work", trial.STUDENT, "new")
    ui.review.pairs.matched.return_value = ("best",)
    run("check")
    run("helped")
    assert ui.display["review"]["dirty"]
    run("save")
    assert not ui.display["review"]["dirty"] and earlier_is_unchanged(earliest, previous)
    last, = set(ui.downloads.iterdir()) - {earliest}
    data = json.loads(last.read_bytes())
    assert data["counts"] == dict(alone=2, helped=2, incomplete=0, unanswered=0)
    assert data["settlement_policies"] == ["best"]
    assert not data["production_approved"] and data["synthetic_class"]
    for secret in ["sensitive-course", "secret", "private", "work", "new", "session", "earlier", trial.STUDENT]:
        assert secret not in last.read_text()


def earlier_is_unchanged(earliest, previous):
    return earliest.read_bytes() == previous and json.loads(previous)["counts"]["unanswered"] == 4


@pytest.fixture
def checked(ui):
    # The first grade improvement is real but not yet a perfect score.
    data, _ = ui.catalog.return_value
    data["history"][0]["score"] = 0
    data["latest"][0].update(score=60, previous_best_score=0)
    run = ui.review_command
    run("start")
    for outcome in ("alone", "helped", "helped"):
        assert not ui.display["review"]["canRecheck"]
        run("recheck")
        assert not ui.display["review"]["verified"]
        run("check")
        run(outcome)
        run("next")
    run("incomplete")
    run("prev")
    run("save")
    assert ui.display["review"]["canRecheck"] and not ui.review.dirty
    data["history"].append(data["latest"][0])
    data["latest"] = [attempt(version=3, submission_id="third-id", code_version="third-code")]
    return ui


def test_explicit_new_improvement_needs_a_new_export_pair(checked, tmp_path, monkeypatch):
    ui, run = checked, checked.review_command
    saved, = ui.downloads.iterdir()
    earlier = saved.read_bytes()
    ui.room["base"] = "https://127.0.0.1/courses/sensitive-course/instructor"
    cookies = ui.faculty_context.return_value[0]

    def observe(name):
        link = ui.room["base"] + "/semester-results/" + name + "?snapshot=current&scope=all&policy=latest"
        path = tmp_path / name
        path.write_bytes(b"sample")
        ui.review.pairs.observe(ui.room, cookies, link, path)

    # Even a pair for the new submission downloaded *before* reconfirming is insufficient.
    verify = Mock(side_effect=lambda *args: args[-1] == "third-id")
    monkeypatch.setattr("scripts.portal_trial.trial_receipts._verify", verify)
    observe("grades.csv")
    observe("submissions.zip")
    run("check")
    assert ui.review.receipt == "new" and not ui.review.dirty
    run("next")
    run("check")
    assert "재제출 다시 확인" in ui.review.notice and not ui.review.verified[3]
    assert verify.call_args.args[-1] == "new"
    run("prev")
    run("recheck")
    assert ui.review.receipt == "third-id" and ui.review.dirty
    assert ui.review.outcomes == ["alone", "helped", None, None]
    assert ui.review.verified == [True, True, True, False]
    assert ui.review.draft == "private" and ui.review.assignment == "work"
    run("alone")
    run("next")
    run("check")
    observe("grades.csv")
    run("check")
    assert verify.call_count == 1 and not ui.review.verified[3]
    observe("submissions.zip")
    run("check")
    assert verify.call_args.args[-3:] == ("work", trial.STUDENT, "third-id")
    assert ui.review.verified[3] and ui.review.policies == ("latest",)
    run("helped")
    run("save")
    assert saved.read_bytes() == earlier
    for serialized in (json.dumps(ui.display["review"]), json.dumps(ui.review.record())):
        assert "third-id" not in serialized and trial.STUDENT not in serialized and "third-code" not in serialized
    run("prev")
    assert not ui.display["review"]["canRecheck"]
    ui.catalog.reset_mock()
    run("recheck")
    ui.catalog.assert_not_called()
    assert ui.review.policies == ("latest",) and not ui.review.dirty


@pytest.mark.parametrize("reason", [
    "same", "old", "different-assignment", "different-student", "expired", "error",
    "same-score", "lower", "unchanged-source", "unpublished", "interrupted",
])
def test_failed_reconfirmation_keeps_observations_and_downloads(checked, reason):
    ui = checked
    row = ui.catalog.return_value[0]["latest"][0]
    student = trial.STUDENT
    if reason == "different-assignment":
        ui.picker.selected_id = "another"
    elif reason == "different-student":
        student = "other"
    elif reason == "expired":
        ui.faculty_context.return_value = ({}, [])
    elif reason == "error":
        ui.catalog.side_effect = RuntimeError("private error")
    else:
        row.update({
            "same": dict(submission_id="new"), "old": dict(version=2),
            "same-score": dict(score=60), "lower": dict(score=40),
            "unchanged-source": dict(code_version="second-code"),
            "unpublished": dict(state="queued"), "interrupted": dict(grading_interrupted=True),
        }[reason])
    record, pairs = ui.review.record(), ui.review.pairs
    ui.review.run("recheck", ui, student, None)
    assert ui.review.record() == record and not ui.review.dirty and ui.review.pairs is pairs
    assert ui.review.receipt == "new" and ui.review.receipt_version == 2
    assert ui.review.notice and "private" not in ui.review.notice


def test_check_and_write_errors_are_redacted_and_observations_survive_retry(ui, monkeypatch):
    run = ui.review_command
    run("start")
    ui.shelf._access.side_effect = RuntimeError("private backend details")
    run("check")
    assert not ui.display["review"]["verified"] and "private" not in repr(ui.display)
    run("incomplete")
    with monkeypatch.context() as local:
        local.setattr(trial, "export_stream", Mock(side_effect=OSError("/private/path")))
        run("save")
        assert "private" not in repr(ui.display) and ui.review.dirty
    run("save")
    assert not ui.review.dirty and ui.review.outcomes[0] == "incomplete"
