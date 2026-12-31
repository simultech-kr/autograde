"""Synthetic HTTP sessions for the network-isolated Ubuntu release check."""
from contextlib import contextmanager
import csv
from html import unescape
from http.client import HTTPConnection
from http.cookies import SimpleCookie
import json
import re
import secrets
import subprocess
import time
from urllib.parse import urlencode, urlsplit

SEED = """
import json, sys
from pathlib import Path
from autograde.instructor_identity import InstructorIdentityStore
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from autograde.student_registration import StudentRegistration

values = json.load(sys.stdin)
paths = AppPaths(Path.cwd() / "data").ensure()
state = PlatformStateStore(paths.database, initialize=False)
state.migrate(seed_pilot_courses=False)
identities = InstructorIdentityStore(paths.root / 'instructor-identities.sqlite3', browser_auth=True)
identities.initialize()
identities.create('owner', '모의 관리자', 'admin', values['owner'])
identities.create('teacher', '모의 교수자', 'instructor', values['teacher'])
identities.check_ready()
StudentRegistration(state).register('20260001', values['student'])
"""


class Session:
    def __init__(self, origin, port=18081):
        self.origin = origin
        self.port = port
        self.cookies = SimpleCookie()

    def request(self, path, *, form=None, status=200):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": urlsplit(self.origin).netloc}
        if self.cookies:
            headers["Cookie"] = "; ".join(k + "=" + v.coded_value for k, v in self.cookies.items())
        if form is not None:
            headers.update({"Origin": self.origin, "Content-Type": "application/x-www-form-urlencoded"})
        try:
            conn.request("GET" if form is None else "POST", path,
                         None if form is None else urlencode(form).encode(), headers)
            response = conn.getresponse()
            raw = response.read()
            if response.status != status:
                raise ValueError(f"Unexpected status for {path}, got {response.status}, wanted {status}")
            for cookie in response.headers.get_all("Set-Cookie", []):
                self.cookies.load(cookie)
            return raw
        finally:
            conn.close()


def grader_failure(outcome, detailed):
    error = json.loads(outcome.stdout)
    if outcome.returncode != 1 or error["error"] != "RunnerImageAvailabilityError":
        raise ValueError("Expected startup to reject the missing container grader")
    if detailed and (error.get("code") != "runner_image_runtime_unavailable"
                     or "Docker" not in error["message"] or "Podman" not in error["message"]):
        raise ValueError("Missing actionable container runtime guidance")
    return error.get("code")


@contextmanager
def serve(root, profile, *, detailed=False):
    python = root / ".venv/bin/python"
    passwords = {name: secrets.token_urlsafe(24) for name in ("teacher", "owner", "student")}
    subprocess.run([python, "-IB", "-c", SEED], cwd=root, check=True, input=json.dumps(passwords).encode())
    if profile["google_client_enabled"]:
        path = root / "google-oauth.local.json"
        with path.open("x") as file:
            json.dump({"web": {"client_id": "offline", "client_secret": secrets.token_urlsafe(24),
                               "redirect_uris": [profile["web_url"] + "/auth/google/callback"]}}, file)

    # A real deployment must stop when no grading image is installed. Never
    # mount the host Docker socket to satisfy the prerequisite in this test.
    original = root / "pilot.csv"
    command = [python, "-IB", "-m", "autograde.pilot_portal_cli", "--config"]
    outcome = subprocess.run([*command, original, "--isolated"], cwd=root, capture_output=True,
                             text=True, timeout=35)
    code = grader_failure(outcome, detailed)
    with original.open(newline="") as stream:
        options = dict(csv.reader(stream))
    options.pop("instructor_runner_image")
    options.pop("instructor_assignment_languages", None)
    # Exercise both identities on a separate loopback-only test configuration.
    # No course or grading request is created in either process.
    with (root / "teacher.csv").open("x", newline="") as stream:
        csv.writer(stream).writerows(dict(options, grading_runtime="pilot-local", http_server="builtin-pilot").items())
    with started(root, [*command, root / "teacher.csv"], profile) as teacher:
        login = teacher.request("/instructor/login").decode()
        match = re.search(r'name="csrf" value="([^"]+)"', login)
        if not match:
            raise ValueError("Instructor sign-in form missing")
        teacher.request("/instructor/login", form=dict(username="teacher", password=passwords["teacher"],
                        csrf=unescape(match.group(1)), factor=""), status=303)
        if "모의 교수자" not in teacher.request("/instructor").decode():
            raise ValueError("Wrong teacher")
        student = learner(profile, passwords)
        student.request("/instructor/api/v1/bootstrap", status=401)
        other = json.loads(teacher.request("/student/api/bootstrap"))["result"]
        if other.get("student"):
            raise ValueError("Sessions not separated")
        yield dict(readiness=["api", "web"], isolated_authoring_without_grader="rejected",
                   **({"missing_grader_code": code} if detailed else {}),
                   builtin_pilot=dict(teacher=True, student=True, separate_sessions=True))


def learner(profile, passwords):
    student = Session(profile["web_url"])
    csrf = json.loads(student.request("/student/api/bootstrap"))["result"]["csrf"]
    body = student.request("/student/api/login", form=dict(student_key="20260001",
                           password=passwords["student"], csrf=csrf))
    if json.loads(body)["result"]["student"]["student_key"] != "20260001":
        raise ValueError("Wrong student")
    own = json.loads(student.request("/student/api/bootstrap"))["result"]
    if own["student"]["student_key"] != "20260001":
        raise ValueError("Missing session")
    return student


@contextmanager
def started(root, command, profile):
    with subprocess.Popen(command, cwd=root) as server:
        try:
            api = Session(profile["api_url"], port=18080)
            for _ in range(150):
                if server.poll() is not None:
                    raise ValueError("Portal exited before startup")
                try:
                    api.request("/healthz")
                    break
                except ConnectionRefusedError:
                    time.sleep(.2)
            else:
                raise ValueError("API startup timed out")
            api.request("/readyz")
            teacher = Session(profile["web_url"])
            teacher.request("/readyz")
            yield teacher
        finally:
            server.terminate()
            server.wait(timeout=45)
