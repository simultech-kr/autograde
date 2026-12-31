"""Measure the .49 student timer against real assignment-specific HTTPS reads.

This opt-in adapter leaves previously packaged Ubuntu rehearsal programs and
their fixed three-second reference timings unchanged. It never resends a POST.
"""
from collections import Counter
import json
from threading import Lock
import time

import pytest


def interval(state, age):
    if not 0 <= age < 60:
        return 15
    return 1 if state == "running" else 3


@pytest.fixture(autouse=True)
def current_results(request, monkeypatch):
    import institution_web_capacity as web

    students = request.config.getoption("--institution-web-class-size")
    if request.node.name != "test_python_institution_from_clean_archive" or not students:
        raise pytest.UsageError("Use the fresh isolated web classroom with --institution-web-class-size")
    lock, counts = Lock(), Counter()
    latencies = []

    def visible(seat, trial, student, record, prior):
        sid, score, digest, _ = record
        start = time.monotonic()
        previous_delay = None
        while time.monotonic() - start < 360:
            sent = time.monotonic()
            overview, _, revision = web._overview(seat.portal, seat.scope, trial.course, student, trial.assignment)
            received = time.monotonic()
            assert revision == seat.revision
            latest, = overview["latest"]
            assert (latest["assignment_id"], latest["submission_id"], latest["code_version"]) == (
                trial.assignment, sid, digest)
            assert (latest["previous_best_id"], latest["previous_best_score"]) == (prior[:2] if prior else (None, None))
            state = latest["state"]
            with lock:
                counts[state] += 1
                latencies.append(received - sent)
            if state in ("infra_failed", "assessment_failed"):
                raise web._GradeInterrupted("Grading failed after receipt")
            if state == "published" and latest["published_at"] is not None:
                assert (latest["score"], latest["max_score"]) == (score, 100)
                assert [(r["submission_id"], r["score"], r["code_version"]) for r in overview["history"]] == (
                    [record[:3]] + ([prior[:3]] if prior else []))
                return latest["published_at"]
            assert state in ("accepted", "queued", "running", "graded", "published")
            assert latest["score"] is None and latest["published_at"] is None
            delay = interval(state, received - start)
            # A change in interval resets the React timer. A slow read skips
            # ticks instead of starting another request or cancelling it.
            time.sleep(delay if delay != previous_delay else delay - (received - sent) % delay)
            previous_delay = delay
        raise web._GradeVisibilityTimeout("Result not visible within 360 seconds")

    monkeypatch.setattr(web, "_visible", visible)
    yield
    if counts:
        print("RESULT_POLL_METRICS", json.dumps(dict(states=dict(counts), requests=len(latencies),
            read_seconds=web._seconds(latencies), workers=request.config.getoption("--institution-workers"),
            students=students, running_seconds=1, pending_seconds=3, after_minute_seconds=15)), flush=True)
