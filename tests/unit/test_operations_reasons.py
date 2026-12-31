"""Exercise the operator handoff through the real readiness state machine, without I/O."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from autograde import operations_readiness as readiness
from autograde import operations_reasons as reasons
from autograde.operations_live_view import ALERTS
from autograde.operations_support import support_text


START = datetime(2026, 1, 1, tzinfo=timezone.utc)
PRIVATE = "private-fixture.invalid"


@pytest.fixture
def room(monkeypatch):
    env = SimpleNamespace(seconds=0, engine="ok", python="python_score_mismatch", tls={})
    service = readiness.ClassroomReadiness(
        public_web_url=f"https://{PRIVATE}:20010", public_api_url=f"https://{PRIVATE}:20000",
        probe=lambda *a, **kw: dict(state="ok", code="ok", http_status=200, **env.tls),
        grading_runtime="docker", clock=lambda: env.seconds,
        now=lambda: START + timedelta(seconds=env.seconds))
    worker = SimpleNamespace(healthy=True, grading_runtime="docker", runner_image=PRIVATE, python_enabled=True)
    service.register_validation_worker(worker, runner_image=PRIVATE)

    # Execute jobs after start() releases the lock, without sleeps or global patches.
    env.jobs = []

    def thread(*, target, **kwargs):
        return SimpleNamespace(start=lambda: env.jobs.append(target))

    def outcome(code):
        return dict(code=code, summary=PRIVATE, action=PRIVATE, elapsed_ms=20)

    monkeypatch.setattr(readiness, "threading", SimpleNamespace(Thread=thread))
    monkeypatch.setattr(readiness, "check_grading_engine", lambda runtime: outcome(env.engine))
    monkeypatch.setattr(readiness, "check_instructor_image", lambda *args: outcome("ok"))
    monkeypatch.setattr(readiness, "exercise_python", lambda *args: outcome(env.python))
    env.service = service
    env.report = dict(schema="autograde-operations-v1", database="readable", alerts=[],
                      workers=dict(registered=2, healthy=2), submission_pool=dict(configured=3, live=3),
                      grading=dict(queued=0, running=0), storage=dict(total_bytes=8 << 30, free_bytes=4 << 30),
                      backup=dict(status="verified", last_success_at=START.isoformat(), age_seconds=0))
    return env


def snapshot(room):
    if room.jobs:
        room.jobs.pop(0)()
    status = room.service.snapshot(room.report)
    text = support_text(dict(room.report, readiness=status), ALERTS)
    assert PRIVATE not in text
    return {card["id"]: card for card in status["checks"]}, text


def test_live_submission_problems_and_engine_error_are_independent(room):
    room.engine = "permission_denied"
    assert room.service.start()
    room.report.update(database="unavailable", workers=dict(registered=2, healthy=1),
                       submission_pool=dict(configured=3, live=1),
                       grading=dict(queued=2, oldest_wait_seconds=301, running=2,
                                    oldest_running_seconds=401, running_time_unavailable=1))
    room.report["storage"]["free_bytes"] = 0
    cards, text = snapshot(room)
    codes = cards["workers"]["reasons"]
    assert set(codes) == {"services", "pool", "engine.permission_denied", "records", "storage", "delay", "timing"}
    for code in codes:
        assert text.count(f"[workers.{code}]") == 1
    assert "[validation.engine_unavailable]" in text
    room.seconds += 31
    room.engine = "ok"
    assert room.service.start()
    cards, text = snapshot(room)
    assert cards["workers"]["state"] == "error" and "[workers.records]" in text
    assert "engine.permission_denied" not in text and "engine_unavailable" not in text


@pytest.mark.parametrize("status,coverage,level,reason", [
    ("failed", "destination", "error", "destination"),
    ("failed", "failed", "error", "failed"),
    ("unknown", "closure_pending", "error", "closure_pending"),
    ("unknown", "closure_changed", "error", "closure_changed"),
    ("unknown", "restored", "warning", "restored"),
    ("unknown", "incomplete", "warning", "incomplete"),
    ("unknown", PRIVATE, "warning", "unverified"),
    ("verified", "ide_changed", "warning", "ide_changed"),
    ("verified", "rubric_unknown", "warning", "rubric_unknown"),
    ("verified", "publication_changed", "warning", "publication_changed"),
])
def test_backup_coverage_is_distinct_from_backup_status(room, status, coverage, level, reason):
    room.report["backup"].update(status=status, coverage=coverage)
    assert room.service.start()
    cards, text = snapshot(room)
    assert cards["backup"]["state"] == level
    assert cards["backup"]["reasons"] == [reason]
    assert f"[backup.{reason}]" in text


def test_validation_failure_survives_image_only_and_busy_until_success(room):
    for code, expected in [
        ("python_score_mismatch", ["python_score_mismatch"]),
        (None, ["python_previous_failure"]),
        ("python_busy", ["python_busy", "python_previous_failure"]),
        ("ok", ["python_passed"]),
        (None, ["image_only"]),
    ]:
        room.seconds += 31
        room.python = code
        assert room.service.start(with_python=code is not None)
        cards, text = snapshot(room)
        assert cards["validation"]["reasons"] == expected
        assert all(f"[validation.{value}]" in text for value in expected)
        assert ("[validation.python_passed]" in text) == (code == "ok")


def test_concurrent_api_failure_and_certificate_expiry_survive_together(room):
    room.tls["tls_not_after"] = int(START.timestamp()) + 45
    original = room.service._probe

    def partial(url, expected, **kwargs):
        if ":20000/readyz" in url:
            return dict(state="error", code="connection_error")
        return original(url, expected, **kwargs)

    room.service._probe = partial
    assert room.service.start()
    cards, _ = snapshot(room)
    assert cards["external"]["reasons"] == ["public_api.connection_error", "certificate_expiring"]
    room.seconds = 46
    cards, text = snapshot(room)
    assert cards["external"]["reasons"] == ["public_api.connection_error", "certificate_expired"]
    assert "[external.public_api.connection_error]" in text and "[external.certificate_expired]" in text
    assert "certificate_expiring" not in text


def test_expiration_is_recomputed_and_stale_checks_drop_support_codes(room):
    room.tls["tls_not_after"] = int(START.timestamp()) + 45
    room.report["backup"]["last_success_at"] = (START - timedelta(hours=36)).isoformat()
    assert room.service.start()
    cards, text = snapshot(room)
    assert "[backup.expired]" in text and "[external.certificate_expiring]" in text
    room.seconds = 45
    cards, text = snapshot(room)
    assert cards["external"]["state"] == "error" and "[external.certificate_expired]" in text
    assert "certificate_expiring" not in text
    room.seconds = 300
    cards, text = snapshot(room)
    assert all("reasons" not in card for card in cards.values())
    assert "유효 시간 경과" in text and "최근 점검" not in text and "[" not in text


def test_handoff_filters_wrong_card_wrong_state_unknown_and_duplicate_values():
    values = [PRIVATE, {}, None, "python_passed", "records", "records", "certificate_expired"]
    assert reasons.selected("workers", "error", values) == ["records"]
    assert not reasons.selected("validation", "ok", values)
    assert not reasons.selected("workers", "checking", values)
    checks = [dict(id="workers", state="error", reasons=values, summary=PRIVATE),
              dict(id="validation", state="error", reasons=["python_passed", PRIVATE]),
              dict(id=PRIVATE, state="error", reasons=["records"]),
              dict(id="next", state="ok", reasons=["timeout"])]
    text = support_text(dict(readiness=dict(state="attention", checks=checks)), ALERTS)
    assert text.count("[") == 1 and "[workers.records]" in text and PRIVATE not in text


def test_longest_labels_with_all_alerts_fit_browser_copy_limit():
    checks = []
    for key, labels in reasons._LABELS.items():
        longest = sorted(labels, key=lambda code: len(code) + len(labels[code]), reverse=True)
        checks.append(dict(id=key, state="error", reasons=longest))
    count = 2**63 - 1
    report = dict(observed_at=START.isoformat(), alerts=[*ALERTS, PRIVATE],
                  submission_pool=dict(live=count, configured=count),
                  grading=dict(queued=count, running=count, failed_24h=count),
                  installation=dict(state="matched", fingerprint="c" * 16, release="f" * 12, edition="google"),
                  readiness=dict(state="attention", checks=checks, checked_at=START.isoformat()))
    text = support_text(report, ALERTS)
    assert PRIVATE not in text and text.count("[external.") == 8
    assert len(text.encode("utf-16-le")) // 2 < 4096
