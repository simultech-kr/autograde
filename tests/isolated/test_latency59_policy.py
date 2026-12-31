"""Offline regression checks for the checkout-only HTTPS latency diagnostic."""
from types import SimpleNamespace

import pytest

from test_capacity_release import responses
import check_portal_latency as diagnostic


@pytest.mark.parametrize("state,fast", [
    ("received", 3), ("accepted", 3), ("queued", 3), ("running", 1), ("graded", 3), ("published", 3),
])
def test_only_the_confirmed_pending_window_changes(state, fast):
    ages = (-1, 0, 59.999, 60, 119.999, 120)
    assert [diagnostic.delay_seconds("baseline", state, age) for age in ages] == [15, fast, fast, 15, 15, 15]
    assert [diagnostic.delay_seconds("candidate", state, age) for age in ages] == [15, fast, fast, fast, fast, 15]
    assert [diagnostic.delay_seconds("candidate", None, age) for age in ages] == [15, 3, 3, 15, 15, 15]


@pytest.mark.parametrize("wait", ["manual", "after_deadline"])
def test_a_deferred_grading_policy_stays_slow(wait):
    assert diagnostic.delay_seconds("candidate", "graded", 3, wait) == 15


@pytest.mark.parametrize("policy,delay", [("baseline", 15), ("candidate", 1)])
def test_opening_an_old_running_receipt_does_not_reset_the_clock(monkeypatch, policy, delay):
    args, body = responses(monkeypatch)
    latest = body["latest"][0]
    latest.update(state="running", score=None, received_at="1970-01-01T00:00:00Z", published_at=None)
    ticks = []
    published_at = "1970-01-01T00:01:01.500000Z"

    def advance(seconds):
        ticks.append(seconds)
        latest.update(state="published", score=60, published_at=published_at)

    clock = SimpleNamespace(monotonic=lambda: sum(ticks), time=lambda: 61 + sum(ticks), sleep=advance)
    monkeypatch.setattr(diagnostic, "time", clock)
    monitor = diagnostic.Polls(policy)
    assert monitor.visible(*args) == published_at
    assert ticks == [delay]
    assert monitor.lags == [delay - 0.5]
    assert monitor.states == {"running": 1, "published": 1}
    assert monitor.after_minute == {delay: 1}
    monitor.waves = [{"running_peak": 1, "queue_peak": 0}]
    summary = monitor.summary(1)
    assert summary["requests"] == 2 and summary["pauses_after_minute"] == {delay: 1}
    assert summary["publication_to_visible_seconds"] == {"p95": delay - .5, "max": delay - .5}
    assert summary["published_after_minute"] == 1
    assert summary["late_publication_to_visible_seconds"] == summary["publication_to_visible_seconds"]
    with pytest.raises(AssertionError):
        monitor.summary(2)


@pytest.mark.parametrize("change", [
    {"submission_id": "old"}, {"previous_best_id": "new"}, {"score": 100}, {"previous_best_score": 60},
])
def test_no_valid_timing_for_the_wrong_result(monkeypatch, change):
    args, body = responses(monkeypatch)
    body["latest"][0].update(change)
    monitor = diagnostic.Polls("candidate")
    with pytest.raises(AssertionError):
        monitor.visible(*args)
    assert not monitor.lags


def _settings(**overrides):
    return SimpleNamespace(**(dict(workers=4, compare_workers=8, students=40, policy="candidate") | overrides))


def _report(config, seconds, limit=None):
    n = config.students
    metrics = dict(students=n, workers=config.workers, portal_results=2*n, submissions=2*n,
                   previous_verified=n, verified_logouts=n)
    waves = {}
    for name, value in (("first", seconds), ("final", seconds + 10)):
        metrics[name + "_receipt_seconds"] = {"p95": .3}
        metrics[name + "_visible_seconds"] = {"p95": value + 1}
        waves[name] = dict(receipt_to_running_seconds={"p95": value - 2}, running_to_graded_seconds={"p95": 2},
                           receipt_to_publication_seconds={"p95": value})
    return dict(workers=config.workers, students=n, policy=config.policy, grading_limit=limit or config.workers,
                typescript_candidate_checks=72, recipe_sha256="a"*64, runner_image="same", metrics=metrics,
                waves=waves, restore={"verified_latest": n}, guidance={"acknowledged": n})


@pytest.mark.parametrize("cap", [None, 2])
def test_worker_comparison_is_balanced_and_distinguishes_the_actual_cap(cap, capsys):
    order = []
    def run(config):
        order.append(config.workers)
        return _report(config, [20, 15, 17, 24][len(order) - 1], cap)

    result = diagnostic._comparison(_settings(), run)
    assert order == [4, 8, 8, 4]
    assert not result["configuration_changed"] and not result["production_approved"]
    assert result["different_grading_limits"] == (cap is None)
    assert ("상한이 같습니다" in capsys.readouterr().err) == (cap is not None)
    assert [r["median_of_p95"]["visible_seconds"] for r in result["summary"]] == [23, 33, 17, 27]
    assert [r["median_of_p95"]["receipt_to_running_seconds"] for r in result["summary"]] == [20, 30, 14, 24]


@pytest.mark.parametrize("change", [{"workers": 8}, {"policy": "baseline"}])
def test_useless_worker_comparison_never_starts_a_class(change):
    with pytest.raises(ValueError):
        diagnostic._comparison(_settings(**change), lambda _: pytest.fail("Unexpected trial"))


@pytest.mark.parametrize("problem", ["runner_image", "recipe_sha256", "restore", "metrics", "grading_limit"])
def test_worker_comparison_rejects_mixed_sources_or_incomplete_results(problem):
    def run(config):
        report = _report(config, 12)
        if config.workers == 8:
            if problem == "restore":
                report["restore"]["verified_latest"] -= 1
            elif problem == "metrics":
                report["metrics"]["portal_results"] -= 1
            elif problem == "grading_limit":
                report["grading_limit"] = next(limits)
            else:
                report[problem] = "changed"
        return report
    limits = iter([8, 6])
    with pytest.raises((ValueError, AssertionError)):
        diagnostic._comparison(_settings(), run)
