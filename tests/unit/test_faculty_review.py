"""The observer chooses an outcome. A recorded machine check never chooses for them."""
import json
import os
from pathlib import Path
import queue
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import faculty_review as bicycle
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


def bicycle_rows():
    return {
        "a": dict(ack=True, version=1, latest=2, status="improved", delta=40, resolved3=True),
        "b": dict(ack=False, version=1, latest=None, status="waiting", delta=None, resolved3=False),
        "c": None,
    }


def test_no_notes_is_distinct_from_an_unavailable_lesson():
    empty = dict.fromkeys("abc")
    choices = ["incomplete", "unanswered", "unanswered", "unanswered"]
    assert bicycle.flags(empty) == [False] * 4
    assert bicycle.build_record(empty, choices)["counts"]["incomplete"] == 1
    with pytest.raises(ValueError):
        bicycle.build_record(None, choices)


@pytest.mark.parametrize("seat,change,verified", [
    ("a", None, 0),
    ("b", None, 0),
    ("c", {}, 0),
    ("a", {"version": 2, "latest": 3}, 0),
    ("b", {"version": 2}, 0),
    ("a", {"ack": False}, 1),
    ("b", {"ack": True}, 1),
    ("a", {"resolved3": False}, 2),
    ("a", {"status": "same", "delta": 0}, 2),
    ("a", {"status": "declined", "delta": -10}, 2),
    ("a", {"status": "pending", "delta": None, "resolved3": False}, 2),
    ("b", {"status": "pending", "latest": 2}, 3),
    ("b", {"status": "attention"}, 3),
])
def test_current_bicycle_conditions_gate_completion_but_allow_partial_observations(seat, change, verified):
    rows = bicycle_rows()
    rows[seat] = None if change is None else (rows[seat] or rows["b"]) | change
    assert bicycle.flags(rows) == [i < verified for i in range(4)]
    choices = ["independent"] * verified + ["incomplete"] * (4 - verified)
    assert bicycle.build_record(rows, choices)["counts"]["independent"] == verified
    for choice in ("independent", "assisted"):
        choices[verified] = choice
        with pytest.raises(ValueError):
            bicycle.build_record(rows, choices)


@pytest.mark.parametrize("change", [
    {"raw": "private"}, {"ack": 1}, {"resolved3": 1}, {"version": True}, {"version": 0},
    {"latest": None}, {"latest": 1}, {"latest": True}, {"latest": 2**53}, {"delta": True},
    {"delta": 0}, {"delta": float("nan")}, {"delta": -1}, {"delta": 101}, {"status": "other"},
    {"status": "waiting", "delta": None, "resolved3": False},
])
def test_bicycle_rejects_ambiguous_projections(change):
    rows = bicycle_rows()
    rows["a"].update(change)
    with pytest.raises(ValueError):
        bicycle.flags(rows)


@pytest.mark.parametrize("choices", [
    None, True, ["independent"] * 3, ["assisted"] * 5, ["unanswered"] * 4, ["free text"] * 4,
    ["independent", "independent", "independent", {}],
])
def test_bicycle_choices_are_fixed_and_explicit(choices):
    with pytest.raises(ValueError):
        bicycle.build_record(bicycle_rows(), choices)


def observed():
    return bicycle.build_record(bicycle_rows(), ["independent", "assisted", "incomplete", "unanswered"])


def test_waiting_student_does_not_prove_the_instructor_interpreted_the_result():
    report = observed()
    assert report["schema"] == "autograde.bicycle-faculty-review.v1"
    assert report["synthetic_class"] is True and report["production_approved"] is False
    assert report["counts"] == dict(independent=1, assisted=1, incomplete=1, unanswered=1)
    assert report["tasks"][-1] == dict(task="followup", verified_at_check=True, observation="unanswered")
    assert "진행자가 관찰" in report["scope"]
    text = json.dumps(report, ensure_ascii=False)
    assert not any(s in text for s in ("40", "delta", "latest", "student", "version"))


def test_bicycle_does_not_save_injected_data(tmp_path):
    report = observed()
    report["tasks"][0]["message"] = "do not save this message"
    with pytest.raises(ValueError):
        bicycle.save_record(tmp_path.resolve(), report)
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(os.name != "posix", reason="Mac presenter only")
class TestBicycleDownloads:
    def test_private_non_overwriting_files(self, tmp_path):
        material = tmp_path.resolve()
        for _ in range(2):
            assert bicycle.save_record(material, observed()) is None
        saved = list((material / "받은 파일/교수자").glob("faculty-review-*.json"))
        assert len(saved) == 2
        for file in saved:
            assert file.stat().st_mode & 0o777 == 0o600
            assert json.loads(file.read_text(encoding="utf-8")) == observed()

    @pytest.mark.parametrize("depth", range(4))
    def test_no_links_in_any_ancestor(self, tmp_path, depth):
        outside = tmp_path.resolve() / "unrelated"
        outside.mkdir()
        materials = tmp_path.resolve() / "room/materials"
        alias = (materials.parent, materials, materials / "받은 파일", materials / "받은 파일/교수자")[depth]
        alias.parent.mkdir(parents=True, exist_ok=True)
        alias.symlink_to(outside, target_is_directory=True)
        with pytest.raises(OSError):
            bicycle.save_record(materials, observed())
        assert not list(outside.iterdir())

    def test_failure_does_not_leave_a_report(self, tmp_path, monkeypatch):
        monkeypatch.setattr(bicycle.os, "fsync", Mock(side_effect=OSError("disk error")))
        with pytest.raises(OSError):
            bicycle.save_record(tmp_path.resolve(), observed())
        assert not list(tmp_path.rglob("*.json"))
