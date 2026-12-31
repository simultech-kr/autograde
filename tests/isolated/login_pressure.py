"""Exercise the pinned prior or candidate wheel or the working tree on loopback only.

Use a fresh process per run. No service URL, student files or credentials are accepted.
"""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.client import HTTPConnection
from http.cookiejar import CookieJar
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import sys
import tarfile
from threading import Barrier, Thread
from time import monotonic, sleep
from urllib.parse import urlencode
from urllib.request import Request
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.maintenance import qa_run
from scripts.portal_update.progress_release import INSTALLERS
from scripts.qa_files import _cli_path, _read, _require

WEB = "https://grade.example.edu:20010"
API = "https://grade.example.edu:20000"
WHEEL = "c963854ad859be688e73636d62399fbc4bf99946c6c524089b8c5a5555a31878"
CANDIDATE_WHEEL = "5f730fda1ade2a10bf34ff2b34a7a7939c0d98c466ec5b1c9fd0e432566e7fb5"
CANDIDATES = {
    "4b3ec0e6cf3aa4a34f8faaa216f11e53e1b0837419215363e7c3002aed200e66": "standard",
    "285d56598852ed42044f7e3f44eecae08fed4c2fb241ef2385d492c8638bfb02": "google",
}
COUNT = 40


class Student:
    def __init__(self, server, key, password):
        self.address = server.server_address
        self.jar = CookieJar()
        self.key, self.password = key, password
        self.csrf = self.bootstrap(connected=False)

    def request(self, action, fields=None):
        path = "/student/api/" + action
        headers = {} if fields is None else {"Origin": WEB, "Content-Type": "application/x-www-form-urlencoded"}
        logical = Request(WEB + path, data=urlencode(fields).encode() if fields else None, headers=headers)
        self.jar.add_cookie_header(logical)
        connection = HTTPConnection(*self.address, timeout=20)
        try:
            connection.request(logical.get_method(), path, body=logical.data, headers=dict(logical.header_items()))
            response = connection.getresponse()
            self.jar.extract_cookies(response, logical)
            value = json.loads(response.read())
            assert response.getheader("Cache-Control") == "no-store"
            return response.status, value, response.getheader("Retry-After")
        finally:
            connection.close()

    def bootstrap(self, *, connected):
        status, body, _ = self.request("bootstrap")
        assert status == 200 and body["result"]["authenticated"] is connected
        if connected:
            assert body["result"]["student"]["student_key"] == self.key
        return body["result"]["csrf"]

    def login(self, barrier=None):
        if barrier:
            barrier.wait(timeout=30)
        started = monotonic()
        status, body, retry = self.request("login", dict(csrf=self.csrf, student_key=self.key, password=self.password))
        elapsed = round(monotonic() - started, 3)
        if status == 200:
            assert body["result"]["student"]["student_key"] == self.key
            assert body["result"]["authenticated"] is True
            return status, "ok", None, elapsed
        code = body["error"]["code"]
        assert code in ("invalid_request", "student_auth_busy", "storage_busy", "rate_limited", "temporarily_unavailable")
        assert retry is None or retry.isdecimal() and 0 < int(retry) <= 900
        return status, code, retry, elapsed


def burst(students):
    gate = Barrier(len(students))
    with ThreadPoolExecutor(len(students)) as pool:
        rows = list(pool.map(lambda student: student.login(gate), students))
    times = sorted(row[3] for row in rows)
    for student, (status, _, _, _) in zip(students, rows, strict=True):
        student.csrf = student.bootstrap(connected=status == 200)
    return dict(outcomes=dict(Counter(f"{s} {c}" for s, c, _, _ in rows)),
                p95_seconds=times[(95 * len(times) + 99) // 100 - 1], max_seconds=times[-1],
                retry_after_sent=sum(r[2] is not None for r in rows))


def exercise(home, baseline, path):
    from autograde import student_registration as reg
    from autograde.asgi_server import create_asgi_server
    from autograde.platform_portal import CoursePortal
    from autograde.platform_service import StudentPlatformService
    from autograde.platform_state import PlatformStateStore

    assert Path(reg.__file__).resolve() == path / "autograde/student_registration.py"
    store = PlatformStateStore(home / "state.sqlite3")
    secret = secrets.token_bytes(32)
    service = StudentPlatformService(state=store, server_secret=secret, course_key="demo", public_base_url=API)
    portal = CoursePortal({"demo": service}, secret, WEB, API)
    accounts = [(f"998{i:03}", secrets.token_hex(12)) for i in range(COUNT + 1)]
    for key, password in accounts:
        portal.members.store.register(key, password)
    server = create_asgi_server(("127.0.0.1", 0), portal, public_base_url=WEB,
                                max_concurrent_requests=32, max_pending_requests=32)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.wait_started()
        key, password = accounts[-1]
        waiting = [Student(server, key, password) for _ in range(5)]
        # The student owns this account and sends a valid password. No verifier
        # can run while the fixture occupies all four password slots.
        for _ in range(4):
            assert reg._SLOTS.acquire(blocking=False)
        try:
            full = burst(waiting)
        finally:
            for _ in range(4):
                reg._SLOTS.release()
        with store._connection() as db:
            charged = db.execute("SELECT COALESCE(sum(count),0) FROM student_account_attempts WHERE scope='login'").fetchone()[0]
        recovered = waiting[0].login()[0]
        waiting[0].bootstrap(connected=not baseline)
        assert (charged, recovered) == ((5, 429) if baseline else (0, 200)), (charged, recovered)
        assert full["outcomes"] == ({"503 invalid_request": 5} if baseline else {"503 student_auth_busy": 5})
        assert full["retry_after_sent"] == (0 if baseline else 5)
        normal = burst([Student(server, *p) for p in accounts[:-1]])
        real = reg.verify_student_password

        def slower(*args):
            started = monotonic()
            result = real(*args)
            sleep(max(0, .35 - (monotonic() - started)))
            return result

        reg.verify_student_password = slower
        try:
            stressed = burst([Student(server, *p) for p in accounts[:-1]])
        finally:
            reg.verify_student_password = real
        if not baseline:
            assert normal["outcomes"] == stressed["outcomes"] == {"200 ok": COUNT}
        counters = server.http_activity.snapshot().get("student_login_requests", {})
        if not baseline:
            assert counters == dict(succeeded=81, rejected=0, auth_busy=5, service_busy=0, limited=0, failed=0)
        return dict(slots_full=full, failures_charged=charged, first_after_release=recovered,
                    normal=normal, minimum_350ms_per_password=stressed, login_counts=counters)
    finally:
        server.shutdown()
        thread.join(10)
        server.server_close()
        assert not thread.is_alive()


def unpack(archive, home, *, baseline, report):
    raw = _read(archive, 32 << 20)
    pin = sha256(raw).hexdigest()
    if baseline:
        _require(pin == INSTALLERS["google", 2], "Use the original 98d4db2c0858 Google ZIP")
        edition = "google"
    else:
        _require(pin in CANDIDATES, "Use an original d833beb51633 ZIP")
        edition = CANDIDATES[pin]
    with ZipFile(BytesIO(raw)) as outer:
        with tarfile.open(fileobj=BytesIO(outer.read(f"{edition}.tar.gz"))) as src:
            wheel = src.extractfile("Autograde-Institution-Python/source/release/school_autograde-0.1.0-py3-none-any.whl").read()
    wheel_pin = sha256(wheel).hexdigest()
    _require(wheel_pin == (WHEEL if baseline else CANDIDATE_WHEEL), "Unexpected installed code")
    report.update(edition=edition, zip_sha256=pin, wheel_sha256=wheel_pin)
    dest = home / "wheel"
    with ZipFile(BytesIO(wheel)) as package:
        package.extractall(dest)
    return dest


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--baseline", type=_cli_path, help="Original 98d4db2c0858 Google ZIP")
    source.add_argument("--candidate", type=_cli_path, help="Original d833beb51633 standard or Google ZIP")
    args = parser.parse_args()
    _require(__debug__ and sys.flags.isolated and os.getuid() != 0, "Run with the local test environment and -IB")
    os.umask(0o077)
    archive = args.baseline or args.candidate
    with qa_run.attempt(args.output, archive.parent if archive else ROOT / "src") as (stage, report):
        path = unpack(archive, stage, baseline=bool(args.baseline), report=report) if archive else ROOT / "src"
        sys.path.insert(0, str(path))
        metrics = exercise(stage, bool(args.baseline), path)
        report.update(passed=True, synthetic=True, production_approved=False, baseline=bool(args.baseline),
                      seats=COUNT, measurements=metrics,
                      temporary_file_bytes=sum(p.stat().st_size for p in stage.rglob("*") if p.is_file()))
    print(json.dumps(metrics, sort_keys=True))


if __name__ == "__main__":
    main()
