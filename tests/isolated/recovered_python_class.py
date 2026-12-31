"""Cross-process handover and HTTPS checks for the disposable installation trial."""
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import stat
import tempfile
import time

from autograde.instructor_sessions import totp
from autograde.platform_bundle import BundleStore
from classroom_https import ROOT
from test_python_https_classroom import _export


@dataclass(frozen=True, repr=False)
class TrialClass:
    owner: str
    seed: str
    counter: int
    pin: str
    course: str
    assignment: str
    first: str
    first_digest: str
    final: str
    final_digest: str


def write_handover(state, path):
    """Pass synthetic credentials directly to a private, temporary file, never argv."""
    with open(path, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as file:
        json.dump(asdict(state), file)


def read_handover(path):
    with open(path, encoding="utf-8", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW)) as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077:
            raise ValueError("Expected an isolated trial handover with private permissions")
        os.unlink(path)
        return TrialClass(**json.load(file))


def _teacher(demo, state, web):
    # Enrollment consumed its TOTP counter. Never reuse that factor after restore.
    delay = (state.counter + 1) * 30 - time.time()
    if delay > 31:
        raise RuntimeError("Check the rehearsal machines' clocks")
    if delay > 0:
        time.sleep(delay + .1)
    teacher = demo["Browser"](web)
    login = teacher.request("/instructor/login")
    target = teacher.request("/instructor/login", expected=(303,), form=dict(
        csrf=demo["field"](login, "csrf"), username="owner", password=state.owner,
        factor=totp(state.seed, int(time.time()) // 30)))
    assert target == "/instructor", "Expected existing MFA, not a new enrollment"
    data = teacher.request("/instructor/api/v1/bootstrap")
    assert data["principal"]["mode"] == "personal"
    assert [(c["course_key"], c["status"]) for c in data["courses"]] == [(state.course, "active")]
    return teacher, data["csrf"]


def _check_portal(portal, course, assignment, current, previous):
    overview = portal.request(course + "/assignments/" + assignment)["result"]["overview"]
    latest, = overview["latest"]
    assert latest["assignment_id"] == assignment
    assert (latest["submission_id"], latest["score"], latest["code_version"]) == current
    assert (latest["previous_best_id"], latest["previous_best_score"]) == previous[:2]


def _check_history(student, assignment, records):
    history = student.request(f"/v1/assignments/{assignment}/history")
    assert not history["has_more"]
    assert [(r["submission_id"], r["source_sha256"]) for r in history["submissions"]] == [
        (sid, digest) for sid, _, digest in records]
    for sid, score, digest in records:
        result = student.request(f"/v1/submissions/{sid}/result")["result"]
        assert (result["submission_id"], result["score"], result["source_sha256"]) == (sid, score, digest)
        source = student.request(f"/v1/submissions/{sid}/source")
        assert "sha256:" + hashlib.sha256(source).hexdigest() == digest


def check_mismatch_round_trip(teacher, demo, course, saved, phase):
    """Write a failed private check with per-test verdicts, then repair it on the older server."""
    base = f"/courses/{course}/instructor"
    field = demo["field"]

    def post(target, revision, **values):
        teacher.request(target, expected=(303,), form=dict(
            csrf=field(teacher.request(path), "csrf"), revision=str(revision), **values))

    def validate(revision, expected):
        post(path + "/checks", revision, trusted_code="yes")
        html = teacher.request(path).decode()
        job, = re.findall(rf"<p>작업 ([\w-]+) · 검증 버전 {revision} / 현재 {revision}</p>", html)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            status = teacher.request(f"{base}/checks/{job}/status")
            if status["status"] not in ("queued", "running"):
                assert status == dict(job_id=job, status=expected, revision=revision, draft_revision=revision)
                return job
            time.sleep(1)
        raise AssertionError("Timed out waiting for the private validation job")

    if phase == "upgrade":
        page = teacher.request(base + "/assignments/new")
        path = teacher.request(base + "/drafts", expected=(303,), form=dict(
            csrf=field(page, "csrf"), creation_key=field(page, "creation_key"), preset="python-bicycle"))
        assert path.startswith(base + "/drafts/") and not saved
        # The bicycle preset's negative answer gets the first minute right but overcharges at 31.
        post(path, 1, tests_present="yes", negative_score="0",
             test_0_title="첫 1분", test_0_input="1\n", test_0_output="0\n", test_0_weight="60",
             test_1_title="초과 1분", test_1_input="31\n", test_1_output="500\n", test_1_weight="40")
        job = validate(2, "failed")
        saved.append((path, job))
    else:
        assert phase == "rollback"
        (path, job), = saved

    html = teacher.request(path).decode()
    assert f"<p>작업 {job} · 검증 버전 2 / 현재 2</p>" in html
    assert re.search(r"<td>오답</td><td>0(?:\.0)?</td><td>60(?:\.0)?</td><td>수정 필요</td>", html)
    assert f'action="{path}/publish"' not in html
    if phase == "upgrade":
        panel = html.split('class="check-breakdown" data-check-breakdown', 1)[1].split("</section>", 1)[0]
        assert re.findall(r'<span class="verdict [^"]+">([^<]+)</span>', panel) == ["출력 일치", "출력 불일치"]
        assert "60 / 60점" in panel and "0 / 40점" in panel
        return

    assert 'class="check-breakdown" data-check-breakdown' not in html
    assert teacher.request(f"{base}/checks/{job}/status") == dict(
        job_id=job, status="failed", revision=2, draft_revision=2)
    post(path, 2, negative_score="60")
    assert validate(3, "succeeded") != job
    assert f'action="{path}/publish"' in teacher.request(path).decode()
    # The draft remains private and the original failed check still exists after the repair.
    assert teacher.request(f"{base}/checks/{job}/status") == dict(
        job_id=job, status="failed", revision=2, draft_revision=3)


def verify_recovered(state, web, api, *, inspect_admin=None):
    """Exercise both public origins with fresh sessions and no source installation."""
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    teacher, csrf = _teacher(demo, state, web)
    if inspect_admin is not None:
        inspect_admin(teacher, csrf)
    _export(teacher, f"/courses/{state.course}/instructor", submitted=1, missing=0)
    portal = demo["Browser"](web)
    token = portal.request("/student/api/bootstrap")["result"]["csrf"]
    auth = portal.request("/student/api/login", form=dict(student_key="990001", password=state.pin, csrf=token))
    assert auth["result"]["student"] == {"student_key": "990001", "verified": True}
    course = "/student/api/course/" + state.course
    first = state.first, 60, state.first_digest
    final = state.final, 100, state.final_digest
    _check_portal(portal, course, state.assignment, final, first)
    selected = portal.request(course)["result"]
    issued = portal.request(course + "/claims", form=dict(assignment_id=state.assignment,
                            csrf=selected["csrf"], request_id=secrets.token_hex(16)))["result"]["claim"]
    if issued["api_url"] != api.public_base_url:
        raise RuntimeError("Restored portal points to a different IDE API")
    student = demo["redeem"](api, issued["code"], state.assignment)
    _check_history(student, state.assignment, [final, first])
    # Unique code version, lower score. A stale maximum must never become the latest score.
    partial = ROOT / "src/autograde/workshops/python_bicycle/instructor/partial.py"
    with tempfile.TemporaryDirectory() as folder:
        sid, result = demo["submit"](student, state.assignment, BundleStore(Path(folder).resolve()),
                                     partial.read_bytes() + b"\n# after recovery\n")
    assert sid not in {state.first, state.final} and result["score"] == 60
    previous = result["previous_best"]
    assert (previous["submission_id"], previous["score"]) == final[:2]
    current = sid, 60, result["source_sha256"]
    _check_portal(portal, course, state.assignment, current, final)
    _check_history(student, state.assignment, [current, final, first])
    student.request("/v1/sessions/current", method="DELETE", expected=(204,))
    student.request("/v1/accepted-assignments", expected=(401,))
    portal.request("/student/api/logout", form=dict(csrf=auth["result"]["csrf"]))
    assert not portal.request("/student/api/bootstrap")["result"]["authenticated"]
    teacher.request("/instructor/logout", form=dict(csrf=csrf), expected=(303,))
    teacher.request("/instructor/api/v1/bootstrap", expected=(401,))
    print("Recovered installation · MFA, gradebook, 3 verified sources, 60 -> 100 -> 60, previous 100, logout", flush=True)
    return current
