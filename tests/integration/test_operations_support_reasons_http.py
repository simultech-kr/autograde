"""An administrator can hand off a failed check without copying the entire report."""
from html import unescape
import json
import re
from types import SimpleNamespace

from autograde.grading_slots import GradingSlots
from autograde.instructor_export_cache import InstructorExportCacheError
from autograde.instructor_sessions import COOKIE
from autograde.instructor_submission_downloads import InstructorSubmissionDownloads
from autograde.operations_portal import CHECKS
from autograde.operations_readiness import ClassroomReadiness, COOLDOWN_SECONDS, FRESH_SECONDS
from test_course_portal import request
from test_instructor_browser_auth import PASSWORD, browser_http
from test_instructor_web import WEB, setup
from test_operations_browser import operations_http
from test_operations_readiness_http import (
    PAGE, PRIVATE_API, PRIVATE_ERROR, PRIVATE_WEB, START, await_complete, form_fields,
)


def _run(server, session, **options):
    status, headers, _ = request(server, START, method="POST", cookie=session, origin=WEB,
                                 data={**form_fields(server, session), **options})
    assert status == 303 and headers["Location"] == PAGE + "#classroom-readiness"
    return await_complete(server, session)


def _summary(server, session):
    status, headers, body = request(server, PAGE + "/status", cookie=session)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    summary = json.loads(body)["overview"]["support_text"]
    status, headers, page = request(server, PAGE, cookie=session)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    preview = re.search(r'<textarea [^>]*id="support-summary"[^>]*>(.*?)</textarea>', page.decode(), re.S)
    assert preview and unescape(preview[1]) == summary
    assert 0 < len(summary) <= 4096
    return summary


def test_support_reasons_follow_explicit_check_expiry_and_recovery(operations_http, monkeypatch, tmp_path):
    server, web, _, session, seat_secret = operations_http
    web.operations.cache_seconds = 30
    now = 0
    calls = []

    def probe(url, expected, *, timeout):
        calls.append(expected)
        if not now and expected == "next":
            return dict(state="error", code="timeout", http_status=None, url=url, body=PRIVATE_ERROR)
        return dict(state="ok", code="ok", http_status=200)

    def portal(website, api):
        calls.append("portal")
        result = dict.fromkeys(CHECKS, "ok")
        if not now:
            result.update(javascript="stale_bundle", stylesheet=PRIVATE_ERROR)
        return result

    def export_check(path):
        calls.append("cache")
        if not now:
            raise InstructorExportCacheError("export_cache_space")

    monkeypatch.setattr(InstructorSubmissionDownloads, "check_cache", staticmethod(export_check))
    web.operations.readiness = ClassroomReadiness(
        public_web_url=PRIVATE_WEB, public_api_url=PRIVATE_API, clock=lambda: now,
        probe=probe, portal_probe=portal, export_cache=tmp_path / PRIVATE_ERROR)
    initial = _summary(server, session)
    assert "점검 전" in initial and not calls
    failure = _run(server, session)
    cards = {item["id"]: item for item in failure["checks"]}
    expected = {"next": "timeout", "external": "public_next.timeout",
                "portal": "javascript.stale_bundle", "exports": "export_cache_space"}
    summary = _summary(server, session)
    for key, reason in expected.items():
        assert cards[key]["state"] == "error" and reason in cards[key]["reasons"]
        assert summary.count(f"[{key}.{reason}]") == 1
    assert calls.count("next") == 2 and calls.count("portal") == calls.count("cache") == 1
    for private in (PRIVATE_ERROR, "private-web.invalid", "private-api.invalid",
                    str(tmp_path), "private-seat", seat_secret, session.split("=", 1)[1]):
        assert private not in summary and private not in str(failure)
    # Portal paths and actions stay in the full operator's report. Only the
    # compact support codes and fixed labels belong in the text handoff.
    assert "/app/student" in str(cards["portal"]["details"])
    assert "/app/student" not in summary
    assert "127.0.0.1" in str(cards["next"]["actions"]) and "127.0.0.1" not in summary

    # The admin's operations counters are still cached. The more recent
    # readiness observation must expire on its own and clear on a new pass.
    now += FRESH_SECONDS + 1
    expired = _summary(server, session)
    assert "유효 시간 경과" in expired
    assert all(f"[{key}.{reason}]" not in expired for key, reason in expected.items())
    assert calls.count("portal") == 1
    recovered = {item["id"]: item for item in _run(server, session)["checks"]}
    refreshed = _summary(server, session)
    for key, reason in expected.items():
        assert recovered[key]["state"] == "ok" and reason not in recovered[key].get("reasons", ())
        assert f"[{key}.{reason}]" not in refreshed
    assert calls.count("portal") == calls.count("cache") == 2


def test_support_distinguishes_image_only_busy_and_successful_python_check(operations_http, monkeypatch):
    server, web, _, session, _ = operations_http
    web.operations.cache_seconds = 30
    now = 0
    pin = "private-image.invalid/runner@sha256:" + "a" * 64
    slots = GradingSlots(1)
    worker = SimpleNamespace(healthy=True, grading_runtime="docker", runner_image=pin,
                             python_enabled=True, grading_slots=slots)
    service = ClassroomReadiness(
        public_web_url=PRIVATE_WEB, public_api_url=PRIVATE_API, clock=lambda: now,
        grading_runtime="docker", probe=lambda *a, **kw: dict(state="ok", code="ok", http_status=200))
    service.register_validation_worker(worker, runner_image=pin)
    web.operations.readiness = service
    calls = []

    def exercise(runtime, image):
        calls.append((runtime, image))
        return dict(code="ok", summary="Python 예제 통과", elapsed_ms=1000)

    normal = dict(code="ok", summary="이미지 확인", action="")
    monkeypatch.setattr("autograde.operations_readiness.check_grading_engine", lambda _: normal)
    monkeypatch.setattr("autograde.operations_readiness.check_instructor_image", lambda *_: normal)
    monkeypatch.setattr("autograde.operations_readiness.exercise_python", exercise)

    def check(reason, **options):
        report = _run(server, session, **options)
        card = next(entry for entry in report["checks"] if entry["id"] == "validation")
        summary = _summary(server, session)
        assert card["reasons"] == [reason]
        assert re.findall(r"\[validation\.([a-z_]+)\]", summary) == [reason]
        assert pin not in summary and pin not in str(report)

    check("image_only")
    now += COOLDOWN_SECONDS + 1
    with slots.acquire() as admitted:
        assert admitted
        check("python_busy", python_check="yes")
    assert not calls
    now += COOLDOWN_SECONDS + 1
    check("python_passed", python_check="yes")
    assert calls == [("docker", pin)]


def test_failed_check_is_not_disclosed_to_course_roles_or_revoked_admin(operations_http):
    server, web, identities, session, _ = operations_http
    web.operations.cache_seconds = 30
    web.operations.readiness = ClassroomReadiness(
        public_web_url=PRIVATE_WEB, public_api_url=PRIVATE_API,
        probe=lambda *a, **kw: dict(state="error", code="timeout", http_status=None))
    _run(server, session)
    summary = _summary(server, session)
    assert "[next.timeout]" in summary
    identities.browser.logout(session.split("=", 1)[1])
    for role in ("teacher", "reader", None):
        cookie = f"{COOKIE}={identities.browser.login(role, PASSWORD)[0]}" if role else session
        for suffix in ("", "/status", "/readiness/status", "/diagnostics.json"):
            status, _, body = request(server, PAGE + suffix, cookie=cookie)
            assert status in ((403,) if role else (401, 303))
            assert b"[next.timeout]" not in body and b'"reasons":' not in body
