"""Synthetic supervisor and route reports. No network, services or real delays."""
import json
from pathlib import Path
import subprocess

import pytest

from scripts.portal_setup import diagnose, stability


PRIVATE = "sensitive-test-value"
ROOT = Path("/test") / PRIVATE
PROFILE = {"install_dir": str(ROOT), "http_server": "uvicorn-asgi"}
ROUND = ["status", "check", "status"]


def live():
    return dict(ok=True, result=dict(running=True, http_server="uvicorn-asgi", token=PRIVATE,
                                     processes=dict(portal=191991, web=191992)))


def health():
    return dict(ok=True, result=dict(internal=dict.fromkeys(diagnose.ROUTES, True),
                                     https=dict.fromkeys(diagnose.ROUTES, True), url=PRIVATE))


def trial(replies, *, waiting=None):
    events = []
    stream = iter(replies)

    def execute(action):
        events.append(action)
        response = next(stream)
        if isinstance(response, BaseException):
            raise response
        return response() if callable(response) else response

    def delay(seconds):
        events.append(("sleep", seconds))
        if waiting:
            waiting()

    result = stability.run(ROOT, PROFILE, execute, progress=events.append, sleep=delay)
    assert next(stream, None) is None
    assert result["required"] == 3 and result["interval_seconds"] == 10
    assert result["ok"] is (result["code"] == "stable") is (result["failed_at"] is None)
    assert result["completed"] == (result["failed_at"] or 4) - 1
    assert result["elapsed_ms"] >= 0 and result["message"]
    serialized = json.dumps(result, ensure_ascii=False)
    assert not any(value in serialized for value in (PRIVATE, "191991", "191992", "191993", "processes"))
    return result, events


def test_three_completed_rounds_wait_only_between_checks(monkeypatch):
    clock = iter([4_000_000, 23_127_999_999])
    monkeypatch.setattr(stability.time, "monotonic_ns", lambda: next(clock))
    result, events = trial([live(), health(), live()] * 3)
    assert events == [1, *ROUND, ("sleep", 10), 2, *ROUND, ("sleep", 10), 3, *ROUND]
    assert result["ok"] and result["elapsed_ms"] == 23123
    assert [row["code"] for row in result["checks"]] == [
        f"{area}_{key}" for area in ("internal", "https") for key in diagnose.ROUTES]
    assert len(result["checks"]) == 16 and all(row["status"] == "pass" for row in result["checks"])


@pytest.mark.parametrize("name", ["portal", "web"])
@pytest.mark.parametrize("index", [2, 3])
def test_replaced_process_during_delay_never_probes_the_replacement(name, index):
    status = live()
    waits = []

    def replace():
        waits.append(1)
        if len(waits) == index - 1:
            status["result"]["processes"][name] = 191993

    result, events = trial([status, health(), status] * (index - 1) + [status], waiting=replace)
    assert result["code"] == "server_changed" and result["failed_at"] == index
    assert result["checks"] == [] and events[-2:] == [index, "status"]


@pytest.mark.parametrize("scope,index", [("internal", 1), ("https", 2), ("internal", 3)])
def test_transient_failure_stops_and_keeps_only_the_failing_round(scope, index):
    bad = health()
    bad["ok"] = bad["result"][scope]["student_portal"] = False
    result, events = trial([live(), health(), live()] * (index - 1) + [live(), bad, live()])
    assert result["code"] == scope and result["failed_at"] == index
    assert events[-4:] == [index, *ROUND] and len(result["checks"]) == 16
    error, = [row for row in result["checks"] if row["status"] == "error"]
    assert error["code"] == f"{scope}_student_portal"


@pytest.mark.parametrize("failure,code", [
    ([dict(ok=True, result=dict(running=False))], "stopped"),
    ([ValueError(PRIVATE)], "control_unavailable"),
    ([live(), health(), live() | {"ok": False}], "server_changed"),
    ([live(), subprocess.TimeoutExpired(PRIVATE, 12), live()], "check_failed"),
    ([live(), {"ok": True, "result": {"internal": {}, "https": {}}}, live()], "invalid_report"),
    ([live(), KeyboardInterrupt(PRIVATE)], "interrupted"),
])
def test_no_previous_green_checks_after_loss_or_interruption(failure, code):
    result, events = trial([live(), health(), live(), *failure])
    assert result["code"] == code and result["failed_at"] == 2 and result["checks"] == []
    assert events == [1, *ROUND, ("sleep", 10), 2, *ROUND[:len(failure)]]


def test_cancel_between_rounds_and_profile_mismatch():
    def cancel():
        raise KeyboardInterrupt(PRIVATE)

    report, events = trial([live(), health(), live()], waiting=cancel)
    assert events == [1, *ROUND, ("sleep", 10)]
    assert report["code"] == "interrupted" and report["failed_at"] == 2
    report = stability.run(ROOT / "other", PROFILE, pytest.fail, sleep=pytest.fail)
    assert report["code"] == "invalid_report" and report["failed_at"] == 1
