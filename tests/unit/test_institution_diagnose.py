"""No live endpoints. Only synthetic, isolated status and route responses."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess

import pytest

from scripts.portal_setup import diagnose


SECRET = "private-data-do-not-share"
ROOT = Path("/private") / SECRET
PROFILE = {"install_dir": str(ROOT), "http_server": "uvicorn-asgi", "web_url": "https://" + SECRET}
PORTAL, WEB = 986071, 986072
ROUTES = {"api", "web", "api_route", "next", "instructor_portal", "student_portal",
          "student_bootstrap", "instructor_login"}
LIVE = {"ok": True, "result": {"running": True, "http_server": "uvicorn-asgi", "supports_stop_report": True,
                               "processes": {"portal": PORTAL, "web": WEB}}}
STOPPED = {"ok": True, "result": {"running": False}}


def health(**failures):
    report = {"ok": not failures, "result": {"production_ready": False}}
    for scope in ("internal", "https"):
        report["result"][scope] = {key: key not in failures.get(scope, ()) for key in ROUTES}
    return report


def trial(*responses, profile=PROFILE):
    remaining = list(responses)
    calls = []

    def execute(action):
        calls.append(action)
        assert remaining, "No service probe permitted before confirmed supervisor status"
        result = remaining.pop(0)
        if isinstance(result, BaseException):
            raise result
        if callable(result):
            return result()
        return result

    report = diagnose.run(ROOT, profile, execute)
    assert not remaining
    assert calls == ["status", "check", "status"][:len(responses)]
    text = json.dumps(report, ensure_ascii=False)
    assert not any(v in text for v in (SECRET, str(PORTAL), str(WEB), "/private/", "https://"))
    assert report["ok"] is (report["code"] == "ready")
    assert report["message"]
    if report["checks"]:
        assert len(report["checks"]) == 16
        for scope in ("internal", "https"):
            assert report[scope].keys() == ROUTES
            for key in ROUTES:
                item, = [r for r in report["checks"] if r["code"] == f"{scope}_{key}"]
                assert item["status"] == ("pass" if report[scope][key] else "error")
    else:
        assert "internal" not in report and "https" not in report
    return report


def test_success_retains_no_client_fields_or_mutable_references():
    routes = health()
    routes["result"]["api_route_guidance"] = SECRET
    routes["backend"] = SECRET
    alive = LIVE | {"result": LIVE["result"] | {"address": SECRET}}
    report = trial(alive, routes, alive)
    assert report["ok"] and report["code"] == "ready" and len(report["checks"]) == 16
    routes["result"]["internal"]["api"] = SECRET
    assert report["internal"]["api"] is True


def test_stopped_install_does_not_probe_another_servers_ports():
    report = trial(STOPPED)
    assert report["code"] == "stopped" and not report["checks"]


@pytest.mark.parametrize("fields", [{"install_dir": "/elsewhere"}, {"http_server": "builtin-pilot"}])
def test_mismatched_installation_is_rejected_before_commands(fields):
    assert trial(profile=PROFILE | fields)["code"] == "invalid_report"


@pytest.mark.parametrize("fields", [
    {"running": 1}, {"running": None}, {"stopping": True}, {"control_unavailable": True},
    {"control_unavailable": "false"}, {"http_server": "builtin-pilot"},
    {"processes": {}}, {"processes": {"portal": 1}}, {"processes": {"portal": 1, "web": 1}},
    {"processes": {"portal": 1, "web": True}}, {"processes": {"portal": 0, "web": 4}},
    {"processes": {"portal": 1, "web": SECRET}}, {"processes": {"portal": 1, "web": 2, "old": 3}},
])
def test_unconfirmed_supervisor_fails_closed(fields):
    report = trial({"ok": True, "result": LIVE["result"] | fields})
    assert report["code"] == "control_unavailable" and not report["checks"]


@pytest.mark.parametrize("bad", [
    [], None, {}, {"ok": False, "result": LIVE["result"]}, {"ok": True, "result": []},
    ValueError(SECRET), OSError(SECRET), subprocess.TimeoutExpired(SECRET, 1),
])
def test_unreadable_status_and_service_results_do_not_leak(bad):
    assert trial(bad)["code"] == "control_unavailable"
    assert trial(LIVE, health(), bad)["code"] == "server_changed"
    report = trial(LIVE, bad, LIVE)
    assert not report["checks"] and report["code"] in {"check_failed", "invalid_report"}


@pytest.mark.parametrize("after", [
    STOPPED, {"ok": True, "result": {"running": True, "control_unavailable": True}},
    {"ok": True, "result": LIVE["result"] | {"processes": {"web": WEB, "portal": PORTAL + 5}}},
])
def test_restart_or_shutdown_invalidates_green_results(after):
    report = trial(LIVE, health(), after)
    assert report["code"] == "server_changed" and report["checks"] == []


def test_reused_status_mapping_does_not_mask_changed_identity():
    status = deepcopy(LIVE)

    def swap():
        status["result"]["processes"]["web"] += 200
        return health()

    assert trial(status, swap, status)["code"] == "server_changed"


@pytest.mark.parametrize("scope", ["internal", "https"])
@pytest.mark.parametrize("route", sorted(ROUTES))
def test_each_bad_route_is_distinct_and_does_not_hide_good_checks(scope, route):
    report = trial(LIVE, health(**{scope: [route]}), LIVE)
    failed, = [row for row in report["checks"] if row["status"] == "error"]
    assert report["code"] == scope and failed["code"] == scope + "_" + route
    assert failed["message"] and failed["label"]


def test_internal_first_for_correlated_failures():
    report = trial(LIVE, health(internal=["next"], https=["next", "api_route"]), LIVE)
    messages = {row["code"]: row["message"] for row in report["checks"] if row["status"] == "error"}
    assert report["code"] == "internal"
    assert "18082" in messages["internal_next"] and "먼저" in messages["https_next"]
    assert "/v1/" in messages["https_api_route"] and "18080" in messages["https_api_route"]


@pytest.mark.parametrize("reason,phrase", [
    ("css_http_404", "CSS"), ("js_html", "JavaScript"), ("css_content_type", "/app/_next/static/"),
    ("js_missing", "빌드"), ("unexpected_base", "HTML"), ("malformed_html", "HTML"),
])
def test_asset_failure_is_interpreted_locally(reason, phrase):
    data = health(https=["student_portal"])
    data["result"]["portal_asset_errors"] = {"https": {"student_portal": reason}}
    report = trial(LIVE, data, LIVE)
    failed, = [row for row in report["checks"] if row["status"] == "error"]
    assert report["code"] == "https" and phrase in failed["message"]


@pytest.mark.parametrize("bad", [
    None, [], {"https": None}, {"external": {}}, {"https": {"api": "js_html"}},
    {"https": {"instructor_portal": "css_missing"}}, {"https": {"student_portal": SECRET}},
    {"internal": {"student_portal": "css_http_404"}}, {"https": {"student_portal": "css_http_404" + SECRET}},
])
def test_invalid_or_contradictory_asset_details_invalidate_report(bad):
    data = health(https=["student_portal"])
    data["result"]["portal_asset_errors"] = bad
    assert trial(LIVE, data, LIVE)["code"] == "invalid_report"


@pytest.mark.parametrize("scope", ["internal", "https"])
@pytest.mark.parametrize("corruption", ["partial", "extra", "number", "null", "string", "success", "production"])
def test_partial_or_non_boolean_result_cannot_pass(scope, corruption):
    data = health()
    routes = data["result"][scope]
    if corruption == "partial":
        del routes["next"]
    elif corruption == "extra":
        routes[SECRET] = True
    elif corruption == "success":
        data["ok"] = False
    elif corruption == "production":
        data["result"]["production_ready"] = True
    else:
        routes["web"] = {"number": 1, "null": None, "string": SECRET}[corruption]
    assert trial(LIVE, data, LIVE)["code"] == "invalid_report"
