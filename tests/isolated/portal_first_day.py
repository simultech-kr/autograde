"""Opt-in first-day rehearsal, exclusively with the isolated web class of 40.

Keep the installer's real roster confirmation, per-account verification and
session checks. The instructor hands out codes serially. Distinct students
start each of the two POST waves together. Abort the waiters on any error.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier, Lock
import time

import pytest


@pytest.fixture(autouse=True)
def concurrent_signup(request, monkeypatch):
    import institution_capacity as capacity
    import institution_web_capacity as web_capacity

    if (request.node.name != "test_python_institution_from_clean_archive"
            or request.config.getoption("--institution-web-class-size") != 40):
        raise pytest.UsageError("Use only with fresh local HTTPS and --institution-web-class-size 40")
    enroll, activate = capacity._enroll, capacity._activate_member

    def run(demo, teacher, web, course, pins):
        assert len(pins) == 40 and web.public_base_url.startswith("https://127.0.0.1:")
        calls = []

        def collect(d, t, w, c, key, password, csrf):
            assert d is demo and t is teacher and w is web and c == course
            calls.append((key, password, csrf))

        with monkeypatch.context() as patch:
            patch.setattr(capacity, "_activate_member", collect)
            enroll(demo, teacher, web, course, pins)
        assert [call[0] for call in calls] == list(pins)

        teacher_lock = Lock()
        gates = {"/student/api/" + key: Barrier(len(pins), timeout=60) for key in ("register", "activate")}

        class Instructor:
            def request(self, *args, **kwargs):
                with teacher_lock:
                    return teacher.request(*args, **kwargs)

        class Student(demo["Browser"]):
            def request(self, path, *args, **kwargs):
                if path in gates:
                    gates[path].wait()
                value = super().request(path, *args, **kwargs)
                assert self.retries_429 == 0
                return value

        actors = dict(demo, Browser=Student)

        def seat(params):
            try:
                activate(actors, Instructor(), web, course, *params)
            except BaseException:
                for barrier in gates.values():
                    barrier.abort()
                raise

        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=len(pins)) as executor:
            tasks = [executor.submit(seat, call) for call in calls]
            for job in tasks:
                job.result()
        print("FIRST_DAY_METRICS", json.dumps(dict(students=len(tasks), shared_ip=True, signup=len(tasks),
              activation=len(tasks), concurrent_waves=len(gates), student_429_retries=0,
              seconds=round(time.monotonic() - started, 3))), flush=True)

    monkeypatch.setattr(web_capacity, "_enroll", run)
