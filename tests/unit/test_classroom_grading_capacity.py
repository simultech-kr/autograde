"""Check the classroom evidence rules with synthetic runtime responses only."""
import hashlib
import json
from pathlib import Path

import pytest

from autograde import fixed_stdio_grader
from autograde.platform_grader import SubprocessExecutor
from test_fixed_stdio_grader import Executor, IMAGE, workspace


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tests/isolated"))
    import compare_classroom_grading
    import test_fixed_stdio_capacity
    return test_fixed_stdio_capacity, compare_classroom_grading


def test_instrumented_grader_counts_checks_and_cases_for_each_submission(harness, monkeypatch, tmp_path):
    capacity, compare = harness
    assert capacity.SHARED_INSPECT and not capacity.SPLIT_RUN and capacity.COMPILED_ATTACH
    previous = (ROOT / "tests/fixtures/fixed-stdio-104959.json").read_bytes()
    assert hashlib.sha256(previous).hexdigest() == fixed_stdio_grader.PRE_COMPILED_ATTACH_RECIPE_SHA256
    assert json.loads(previous)["backend_sha256"] == compare.BACKENDS[49]
    recipe = json.loads(fixed_stdio_grader.RECIPE)
    assert recipe["backend_sha256"] == hashlib.sha256(Path(fixed_stdio_grader.__file__).read_bytes()).hexdigest()
    before = (ROOT / "tests/fixtures/fixed-stdio-104960.json").read_bytes()
    assert hashlib.sha256(before).hexdigest() == fixed_stdio_grader.PRE_SINGLE_SYNTAX_RECIPE_SHA256
    assert dict(json.loads(before), backend_sha256=compare.BACKENDS[49]) == json.loads(previous)
    assert recipe["driver_sha256"] == hashlib.sha256(Path(fixed_stdio_grader.fixed_stdio_container_driver.__file__).read_bytes()).hexdigest()
    assert dict(recipe, backend_sha256=json.loads(before)["backend_sha256"],
                driver_sha256=json.loads(before)["driver_sha256"]) == json.loads(before)
    executor = Executor()
    monkeypatch.setattr(SubprocessExecutor, "run", lambda self, *args, **kwargs: executor.run(*args, **kwargs))
    with capacity.MeasuredGrader() as grader:
        for index in range(2):
            job = workspace(tmp_path / str(index), direct=True, language="python")
            tests = [dict(input=str(i), output="Hello, World!\n", weight=2) for i in range(5)]
            (job.data_path / "tests.json").write_text(json.dumps(dict(mode="direct", language="python", tests=tests)))
            assert grader.grade(workspace=job, runner_image=IMAGE, max_score=10).score == 10
    assert grader.job_counts == [(1, 1, 5), (1, 1, 5)]
    timing = grader.executor.summary()
    assert timing["inspect"]["calls"] == timing["grade"]["calls"] == 2
    assert timing["run"]["calls"] == timing["create_admission"]["calls"] == 10


@pytest.mark.parametrize("physical", [7, 18, 25])
def test_only_overlapping_checks_can_reduce_the_inspect_count(harness, physical):
    capacity, _ = harness
    jobs = [(1, int(i < physical), 5) for i in range(25)]
    assert capacity.verify_checks(jobs, physical, shared=True, workshop=True) == 25
    old = [(0, 1, 5)] * 25
    assert capacity.verify_checks(old, 25, shared=False, workshop=True) == 25
    with pytest.raises(AssertionError):
        capacity.verify_checks(old, 25, shared=True, workshop=True)


@pytest.mark.parametrize("shared,first,second", [
    (True, (0, 0, 5), (2, 1, 5)),
    (True, (1, 2, 5), (1, 0, 5)),
    (True, (1, 0, 4), (1, 1, 6)),
    (False, (0, 0, 5), (0, 2, 5)),
])
def test_missing_job_cannot_be_hidden_by_extra_work_for_another(harness, shared, first, second):
    capacity, _ = harness
    jobs = [first, second] + [(int(shared), 1, 5)] * 23
    with pytest.raises(AssertionError):
        capacity.verify_checks(jobs, sum(job[1] for job in jobs), shared=shared, workshop=True)


def transcript(target, physical=25, logical=None, **replacements):
    stages = ("create", "start", "rm") if target == 45 else ("run",)
    counts = {"create_admission": 125, "inspect": physical, "grade": 25, **dict.fromkeys(stages, 125)}
    counts.update(replacements)
    timing = {key: {"calls": count} for key, count in counts.items()}
    metrics = dict(students=25, unique_receipts=25, grade_calls=25, peak_grading_jobs=4,
                   worker_count=4, remaining_instance_containers=0, exercise="bicycle", language="python")
    if logical is not None:
        metrics["logical_image_checks"] = logical
    return "OCI_TIMING " + json.dumps(timing) + "\nISOLATED_CAPACITY " + json.dumps(metrics)


@pytest.mark.parametrize("target", [45, 46, 48])
def test_historical_runs_always_require_25_real_inspections(harness, target):
    _, compare = harness
    for logical in (None, 25):
        assert compare.decode(transcript(target, logical=logical), target)["version"] == f"R10.49.{target}"
    for log in (transcript(target, 24, 25), transcript(target, 25, 24), transcript(target, grade=24),
                transcript(target, create_admission=124), transcript(target, **{"rm" if target == 45 else "run": 124})):
        with pytest.raises(AssertionError):
            compare.decode(log, target)


def test_current_run_requires_all_25_checks_and_125_runs(harness):
    _, compare = harness
    assert compare.SEQUENCES == {46: (45, 46, 46, 45), 49: (48, 49, 49, 48)}
    for inspections in (7, 19, 25):
        result = compare.decode(transcript(49, inspections, 25), 49)
        assert result["metrics"]["logical_image_checks"] == 25
    for log in (transcript(49), transcript(49, 25, 24), transcript(49, 25, 26), transcript(49, 6, 25),
                transcript(49, 26, 25), transcript(49, 8.5, 25), transcript(49, 20, 25, run=124),
                transcript(49, 20, 25, grade=24), transcript(49, 20, 25, create_admission=124),
                transcript(49, 20, 25, create=125)):
        with pytest.raises((AssertionError, KeyError)):
            compare.decode(log, 49)


def test_comparison_uses_distinct_verified_server_archives(harness, monkeypatch, tmp_path):
    _, compare = harness
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import build_fast_classroom
    import build_quiz_recovery_institution
    from portal_update import lab_release, next_release

    def verify(folder, edition, archives):
        assert folder == tmp_path and edition == "standard"
        return archives[edition]

    monkeypatch.setattr(build_fast_classroom.legacy, "_read_edition", verify)
    for target, release in [(45, build_quiz_recovery_institution), (46, build_fast_classroom),
                            (48, next_release), (49, lab_release)]:
        assert compare.verified_archive(tmp_path, target) == release.ARCHIVES["standard"]
