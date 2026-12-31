"""Real HTTP forms, cookies, retry hints and anonymous counts with a private test database."""
import json
import sqlite3
from types import SimpleNamespace

import pytest

from autograde import student_registration as registration
from autograde.platform_service import PlatformResponse
from test_course_portal import login, portal
from test_student_browser_sessions import CookieBrowser
from test_student_membership_api import api
from test_student_registration import member_login


KEY = "20260001"
PASSWORD = "student-pass-2026"


def login_data(browser):
    status, _, body = api(browser)
    assert status == 200 and not body["result"]["authenticated"]
    return dict(csrf=body["result"]["csrf"], student_key=KEY, password=PASSWORD)


def attempts(store):
    with store.state._connection() as db:
        return {r["scope"]: r["count"] for r in db.execute(
            "SELECT scope, count FROM student_account_attempts WHERE scope LIKE 'login%'")}


def test_busy_admission_does_not_lock_out_a_valid_student_or_leak_secrets(portal, monkeypatch, capsys):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    request = login_data(browser)
    before = attempts(facade.members.store).get("login-global", 0)
    with monkeypatch.context() as patch:
        patch.setattr(registration, "_LOGIN_WAIT_SECONDS", 0)
        patch.setattr(registration, "_SLOTS", SimpleNamespace(acquire=lambda timeout: False))
        patch.setattr(registration, "verify_student_password", lambda *_: pytest.fail("No verifier slot"))
        for _ in range(5):
            status, headers, error = api(browser, "login", request)
            assert status == 503 and error["error"]["code"] == "student_auth_busy"
            assert headers["Retry-After"] == "2" and "Set-Cookie" not in headers
        assert attempts(facade.members.store) == {"login-global": before + 5}
    lines = [json.loads(line) for line in capsys.readouterr().err.splitlines() if "student_auth_busy" in line]
    assert len(lines) == 5
    assert all(set(row) == {"event", "component", "level", "request_id"} for row in lines)
    assert lines[-1]["request_id"] == headers["X-Request-ID"]
    assert api(browser, "login", request)[0] == 200
    assert api(browser)[2]["result"]["student"]["student_key"] == KEY
    assert web.http_activity.snapshot()["student_login_requests"] == dict(
        succeeded=1, rejected=0, limited=0, auth_busy=5, service_busy=0, failed=0)


def test_bad_credentials_still_count_and_delay_expires_without_another_charge(portal, monkeypatch):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    request = login_data(browser)
    now = [registration.time.time()]
    monkeypatch.setattr(registration, "time", SimpleNamespace(time=lambda: now[0]))
    for _ in range(5):
        status, headers, _ = api(browser, "login", dict(request, password="different password"))
        assert status == 403 and "Retry-After" not in headers
    for delay in (900, 450, 1):
        now[0] += 0 if delay == 900 else 450.1 if delay == 450 else 449
        status, headers, result = api(browser, "login", request)
        assert status == 429 and result["error"]["code"] == "rate_limited"
        assert headers["Retry-After"] == str(delay)
        assert attempts(facade.members.store)["login"] == 5
    now[0] += 1
    assert api(browser, "login", request)[0] == 200
    assert web.http_activity.snapshot()["student_login_requests"] == dict(
        succeeded=1, rejected=5, limited=3, auth_busy=0, service_busy=0, failed=0)


def test_global_limit_remains_when_hashing_cannot_start(portal, monkeypatch):
    web, _, _, facade, _ = portal
    with facade.members.store.state._write() as db:
        db.execute("INSERT OR REPLACE INTO student_account_attempts VALUES('login-global','*',180,?)",
                   (registration.time.time() + 60,))
    monkeypatch.setattr(registration, "_SLOTS", SimpleNamespace(acquire=lambda timeout: pytest.fail("premature slot")))
    browser = CookieBrowser(web)
    status, headers, _ = api(browser, "login", login_data(browser))
    assert status == 429 and 0 < int(headers["Retry-After"]) <= 60
    assert attempts(facade.members.store) == {"login-global": 180}


@pytest.mark.parametrize("action", ["register", "reset"])
def test_busy_signup_and_reset_charge_only_global_admission(portal, action, monkeypatch):
    web, _, _, facade, _ = portal
    store = facade.members.store
    monkeypatch.setattr(registration, "_SLOTS", SimpleNamespace(acquire=lambda timeout: False))
    key = "20260837"
    for _ in range(6):
        with pytest.raises(registration.StudentAuthBusy):
            if action == "register":
                store.register(key, PASSWORD)
            else:
                store.reset_password(key, "synthetic", PASSWORD)
    with store.state._connection() as db:
        assert not db.execute("SELECT 1 FROM student_account_attempts WHERE identity=?", (key,)).fetchone()
    assert web.http_activity.snapshot()["student_login_requests"]["auth_busy"] == 0


@pytest.mark.parametrize("busy", [True, False])
def test_html_login_forms_explain_delay_and_do_not_affect_portal_counts(portal, monkeypatch, busy):
    web, _, _, facade, _ = portal
    def unavailable(*_):
        if busy:
            raise registration.StudentAuthBusy()
        raise registration.RegistrationError("53초 후 다시 시도하세요.", 429, retry_after=53)
    monkeypatch.setattr(facade.members.store, "authenticate", unavailable)
    for status, headers, page in (login(web, "come3105"), member_login(web, KEY, PASSWORD)):
        assert status == (503 if busy else 429)
        delay = "2" if busy else "53"
        assert headers["Retry-After"] == delay and (delay + "초 후").encode() in page
        assert PASSWORD.encode() not in page
    assert not any(web.http_activity.snapshot()["student_login_requests"].values())


def test_login_metrics_group_final_outcomes_without_paths_or_identity(portal, monkeypatch):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    form = login_data(browser)
    assert api(browser, "login", form, origin="https://other.invalid")[0] == 403
    def unavailable(*args, **kwargs):
        exc = sqlite3.OperationalError("synthetic storage failure")
        exc.sqlite_errorcode, exc.autograde_stage = sqlite3.SQLITE_BUSY, "begin"
        raise exc
    monkeypatch.setattr(facade, "portal_request", unavailable)
    status, headers, body = browser.request("/student/api/login", data=form)
    assert status == 503 and headers["Retry-After"] == "1" and "제출".encode() not in body
    assert json.loads(body)["error"]["code"] == "storage_busy"
    monkeypatch.setattr(facade, "portal_request", lambda *a, **kw: PlatformResponse(200, {"bad": object()}))
    assert browser.request("/student/api/login", data=form)[0] == 500
    assert web.http_activity.snapshot()["student_login_requests"] == dict(
        succeeded=0, rejected=1, limited=0, auth_busy=0, service_busy=1, failed=1)
