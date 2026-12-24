"""Time real HTTPS sign-in, claim and IDE download without waiting for grading."""
from datetime import datetime, timedelta, timezone
from importlib.resources import files
import json
import threading
from time import monotonic

import pytest

from institution_capacity import _connect
from python_class_load import _enroll, _seconds, _setup_seats
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401


@pytest.mark.parametrize("entry", ["course", "portal"])
def test_python_startup(classroom_tls, request, monkeypatch, entry):
    demo, _, session, teacher, base = classroom_tls
    web, api, course, _, existing, admin, _ = session
    count = request.config.getoption("--classroom-size")
    assert 20 <= count <= 60
    due = datetime.now(timezone.utc) + timedelta(minutes=5)
    assignment = demo["publish"](teacher, base, course, admin, due_at=due.isoformat())
    pins = _enroll(web.facade.instructor.students, course, count, existing)
    starter = {"main.py": files("autograde").joinpath("workshops", "python_bicycle", "starter", "main.py").read_bytes()}
    if entry == "course":
        path = "/courses/" + course
        routes = {path: "entry", path + "/login": "login", path + "/claims": "claim"}
        connect = demo["connect"]
    else:
        path = "/student/api/course/" + course
        routes = {"/student/api/bootstrap": "entry", "/student/api/login": "login",
                  path: "course", path + "/claims": "claim"}

        def connect(*args):
            return _connect(demo, starter, *args)

    routes.update({
        "/v1/device-authorizations": "device",
        "/v1/assignment-claims/redeem": "redeem",
        "/v1/device-authorizations/token": "token",
        "/v1/accepted-assignments": "catalog",
        f"/v1/assignments/{assignment}/starter": "starter",
    })
    samples = {key: [] for key in routes.values()}
    lock = threading.Lock()
    send = demo["Browser"].request

    def timed(client, url, **options):
        # Includes transport and any retries. Never retain a request or its
        # URL, cookies, student identifier, response or one-use code.
        phase = routes.get(url)
        if phase is None:
            raise AssertionError("Unexpected startup request")
        start = monotonic()
        result = send(client, url, **options)
        duration = monotonic() - start
        with lock:
            samples[phase].append(duration)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(demo["Browser"], "request", timed)
        seats, elapsed = _setup_seats(connect, web, api, course, assignment, pins, True)
    assert len(seats) == count and all(len(values) == count for values in samples.values())
    rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=assignment)
    actual = {row.student_key: (row.acceptance_count, row.download_count, row.submission_count)
              for row in rows if row.student_key in pins}
    assert actual == dict.fromkeys(pins, (1, 1, 0))
    throttled = sum((seat.portal.retries_429 if entry == "portal" else seat.web_retries_429)
                    + (seat.client if entry == "portal" else seat).retries_429 for seat in seats)
    for seat in seats:
        (seat.client if entry == "portal" else seat).request("/v1/sessions/current", method="DELETE", expected=(204,))
    phases = {name: dict(_seconds(values), slow=sum(v >= 2 for v in values)) for name, values in samples.items()}
    print("CLASS_STARTUP", entry, json.dumps(dict(students=count, setup=elapsed, phases=phases,
                                                 retries_429=throttled)), flush=True)
    assert throttled == 0, "Shared-IP rate limit required retries during startup"
