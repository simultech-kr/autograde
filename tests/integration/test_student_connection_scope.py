"""One SQLite connection per Next student request, never a cached authorization."""
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import threading

import pytest

from autograde.course_admin import CourseAdminService
from autograde.course_runtime import CourseRuntimeRegistry
from autograde import student_registration, student_workbench_api
from test_course_portal import csrf, portal
from test_student_browser_sessions import CookieBrowser


@pytest.fixture
def classroom(portal):
    web, _, services, facade, _ = portal
    state = facade.members.store.state
    facade.courses = CourseAdminService(state)
    facade.services = CourseRuntimeRegistry(facade.courses, lambda key: (services[key], None))
    return CookieBrowser(web), state


def _login(browser):
    status, _, response = browser.request("/student/api/bootstrap")
    assert status == 200
    fields = {"csrf": json.loads(response)["result"]["csrf"], "student_key": "20260001", "password": "student-pass-2026"}
    status, _, response = browser.request("/student/api/login", data=fields)
    assert status == 200 and json.loads(response)["result"]["authenticated"]


def test_course_registry_membership_uses_the_current_request_connection(classroom, monkeypatch):
    browser, _ = classroom
    opened = []
    connect = sqlite3.connect

    def tracked(*args, **kwargs):
        db = connect(*args, **kwargs)
        opened.append(db)
        return db

    monkeypatch.setattr(sqlite3, "connect", tracked)
    path = "/courses/come3105"
    status, _, page = browser.request(path)
    assert status == 200 and len(opened) == 1
    status, _, choices = browser.request(path + "/login", data={
        "csrf": csrf(page), "student_key": "20260001", "password": "student-pass-2026"})
    assert status == 200 and len(opened) == 2
    status, _, _ = browser.request(path + "/claims", data={
        "csrf": csrf(choices), "assignment_id": "asn_come3105"})
    assert status == 200 and len(opened) == 3
    assert browser.request("/courses/unknown-study-group")[0] == 404
    assert len(opened) == 4
    for db in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            _ = db.in_transaction


def test_login_and_concurrent_reads_use_fresh_connections_and_no_write_during_hashing(classroom, monkeypatch):
    browser, state = classroom
    original = sqlite3.connect
    opened, writes_during_hash = [], []
    barrier = threading.Barrier(2)

    def track(*args, **kwargs):
        connection = original(*args, **kwargs)
        opened.append(connection)
        # Both read handlers must be able to open a distinct connection before
        # acquiring the portal's session guard.
        if len(opened) in (2, 3):
            barrier.wait(5)
        return connection

    def verify(password, digest):
        with state._connection() as db:
            writes_during_hash.append(db.in_transaction)
        return original_verify(password, digest)

    original_verify = student_registration.verify_student_password
    monkeypatch.setattr(student_registration, "verify_student_password", verify)
    monkeypatch.setattr(sqlite3, "connect", track)
    _login(browser)
    # Anonymous bootstrap does not open the database, even during mass login.
    assert len(opened) == 1
    assert writes_during_hash and not any(writes_during_hash)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(browser.request, ["/student/api/home", "/student/api/privacy"]))
    for status, _, payload in responses:
        assert status == 200
        assert json.loads(payload)["result"]["student_key"] == "20260001"
    assert len(opened) == len(set(opened)) == 3
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            _ = connection.in_transaction


def test_home_does_not_return_data_after_roster_revocation_during_read(classroom, monkeypatch):
    browser, state = classroom
    _login(browser)
    original = student_workbench_api.submission_overview
    rotated = threading.Event()

    def revoke(*args, **kwargs):
        result = original(*args, **kwargs)
        # Change the active course from another connection, after the overview
        # was fetched. The final membership proof must observe this commit.
        with sqlite3.connect(state.database) as writer:
            writer.execute("UPDATE admin_courses SET auth_revision=auth_revision+1 WHERE course_key='come3105'")
        writer.close()
        rotated.set()
        return result

    monkeypatch.setattr(student_workbench_api, "submission_overview", revoke)
    status, _, raw = browser.request("/student/api/home")
    assert rotated.is_set()
    assert status == 403 and "result" not in json.loads(raw)
    # The member is still signed in. Only the stale course snapshot was denied.
    assert browser.request("/student/api/privacy")[0] == 200
