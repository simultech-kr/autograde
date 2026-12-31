"""One synthetic class spanning two boots of the disposable Ubuntu ARM64 guest.

Run as ubuntu with the installation's Python -IB. Only the initial teacher
account is provisioned locally. Both clients use the actual HTTPS listeners.
"""
from hashlib import sha256
from html import unescape
from http.client import HTTPSConnection
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import sys
import tarfile
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlencode


HOME = Path("/home/ubuntu")
ROOT = HOME / "server-standard"
DATA = ROOT / "data"
HANDOVER = HOME / ".boot-lesson.json"
WORKSHOP = ROOT / "source/src/autograde/workshops/python_bicycle"
STUDENT = "990001"
IMAGE = ("docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:"
         "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")


def guard():
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.platform == "linux"
            and os.getuid() == os.geteuid() == 1000 and os.uname().machine == "aarch64"
            and Path.home() == Path.cwd() == HOME and Path(sys.prefix) == ROOT / ".venv"
            and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
            and Path("/proc/1/comm").read_text().strip() == "systemd" and os.listdir("/sys/class/net") == ["lo"]
            and Path("/dev/vdb").is_block_device() and Path("/dev/vdc").is_block_device()
            and Path("/sys/class/block/vdc/ro").read_text().strip() == "1"
            and DATA.resolve(strict=True) == DATA and DATA.stat().st_uid == 1000):
        raise ValueError("Dedicated boot trial only")
    state = json.loads((ROOT / "installation.json").read_bytes())
    expected = "5e80ad682b83de91" if (HOME / "boot_candidate.py").exists() else "727d4f8070ea4308"
    assert state["status"] == "installed" and state["release_id"] == "classroom-" + expected
    config = json.loads((ROOT / "deployment.json").read_bytes())
    assert config["web_url"] == "https://127.0.0.1:20010" and config["api_url"] == "https://127.0.0.1:20000"
    assert config["runner_image"] == IMAGE and config["install_dir"] == str(ROOT)
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


class Client:
    """Fixed address, no proxy, no automatic redirects and no credential logging."""
    def __init__(self, port=20010):
        self.port = port
        self.headers = {}
        self.context = ssl.create_default_context(cafile=HOME / "standard.pem")

    def request(self, path, *, form=None, payload=None, archive=None, status=200, method=None):
        assert path.startswith("/") and not path.startswith("//")
        headers = dict(self.headers)
        body = None
        if form is not None:
            body = urlencode(form).encode()
            headers.update({"Content-Type": "application/x-www-form-urlencoded", "Origin": "https://127.0.0.1:20010"})
        elif payload is not None:
            body = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        elif archive is not None:
            body = archive
            headers.update({"Content-Type": "application/gzip", "Idempotency-Key": secrets.token_hex(16)})
        conn = HTTPSConnection("127.0.0.1", self.port, timeout=30, context=self.context)
        try:
            conn.request(method or ("POST" if body is not None else "GET"), path, body, headers)
            with conn.getresponse() as response:
                if response.status != status:
                    raise RuntimeError(f"HTTP {response.status}")
                raw = response.read(4 << 20)
                for name, value in response.getheaders():
                    if name.lower() == "set-cookie":
                        self.headers["Cookie"] = value.split(";", 1)[0]
                if status == 303:
                    return response.getheader("Location")
                if status == 204:
                    assert not raw
                    return None
                return json.loads(raw) if "application/json" in response.getheader("Content-Type", "") else raw
        finally:
            conn.close()

    def student(self, route, **form):
        return self.request("/student/api/" + route, form=form or None)["result"]


def field(page, name="csrf"):
    return unescape(re.search(r'name="' + name + r'" value="([^"]+)"', page.decode())[1])


def teacher():
    from autograde.instructor_identity import InstructorIdentityStore
    from autograde.instructor_sessions import totp

    password = secrets.token_urlsafe(24)
    store = InstructorIdentityStore(DATA / "instructor-identities.sqlite3")
    store.create("bootteacher", "모의 수업 교수자", "admin", password)
    instructor = Client()
    request = instructor.request
    path = request("/instructor/login", status=303, form=dict(csrf=field(request("/instructor/login")),
                   username="bootteacher", password=password, factor=""))
    assert path == "/instructor/account"
    setup = request(path + "/mfa", form=dict(csrf=field(request(path))))
    seed = re.search(rb"<code>([A-Z2-7]{32})</code>", setup)[1].decode()
    confirmed = request(path + "/mfa/confirm", form=dict(csrf=field(setup), factor=totp(seed, int(time.time()) // 30)))
    assert confirmed.count(b"RC-") == 8
    csrf = field(request("/instructor/admin"))
    base = request("/instructor/courses", status=303, form=dict(
        csrf=csrf, code="py101", name="Python 입문", year=str(time.gmtime().tm_year),
        semester="2", section="01", description="가상 서버 재부팅 검증용 합성 수업"))
    assert re.fullmatch("/courses/[a-z0-9_-]+/instructor", base)
    settings = request(base + "/settings")
    form = dict(csrf=csrf, confirm="yes", status="active")
    if b'name="opening_review"' in settings:
        form["opening_review"] = field(settings, "opening_review")
    request(base + "/status", status=303, form=form)
    return instructor, base, base.split("/")[2]


def enroll(instructor, base, course, pin):
    csrf = field(instructor.request(base + "/students"))
    preview = instructor.request(base + "/students", form=dict(csrf=csrf, student_key=STUDENT))
    instructor.request(base + "/registrations/roster/confirm", form=dict(
        csrf=csrf, confirm="yes", change_id=field(preview, "change_id")))
    student = Client()
    signup = student.student("register", student_key=STUDENT, password=pin, csrf=student.student("bootstrap")["csrf"])
    pending = student.student("enroll", csrf=signup["csrf"], course_keys=json.dumps([course]))
    row, = pending["courses"]
    assert row["course_key"] == course and row["eligible"] and row["status"] == "pending"
    receipt = instructor.request(base + "/registrations/code", form=dict(
        csrf=csrf, student_key=STUDENT, purpose="activate", reason="Synthetic boot trial", confirm="yes"))
    token, = re.findall(rb'<input readonly value="(ACT1-[A-Za-z0-9_-]+)"', receipt)
    member = student.student("activate", csrf=pending["csrf"], token=token.decode("ascii"))
    assert member["student"] == {"student_key": STUDENT, "verified": True}
    student.student("logout", csrf=member["csrf"])


def publish(instructor, base, course):
    from autograde.assignment_admin import AssignmentAdminService
    from autograde.course_admin import CourseAdminService
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    paths = AppPaths(DATA)
    state = PlatformStateStore(paths.database, initialize=False)
    admin = AssignmentAdminService(state, paths, course_status=CourseAdminService(state).get_course,
                                   grading_runtime="docker", runner_image=IMAGE, languages=("python",))
    page = instructor.request(base + "/assignments/new")
    path = instructor.request(base + "/drafts", status=303, form=dict(
        csrf=field(page), creation_key=field(page, "creation_key"), preset="python-bicycle"))
    assert path.startswith(base + "/drafts/")
    draft = path.rsplit("/", 1)[1]
    form = dict(csrf=field(instructor.request(path)), revision="1")
    instructor.request(path + "/checks", status=303, form=dict(form, trusted_code="yes"))
    deadline = time.monotonic() + 270
    while time.monotonic() < deadline:
        checked = admin.get_draft(course, draft)
        check = checked["latest_check"]
        if check["status"] not in ("queued", "running"):
            assert checked["can_publish"] and [case["score"] for case in check["details"]["cases"]] == [100, 0]
            instructor.request(path + "/publish", status=303, form=dict(form, confirm="yes"))
            return admin.get_draft(course, draft)["published_assignment_id"]
        time.sleep(.5)
    raise TimeoutError("Assignment check")


def connect(portal, course, assignment):
    from autograde.platform_bundle import BUNDLE_MANIFEST_NAME

    route = "course/" + course
    claim = portal.student(route + "/claims", assignment_id=assignment, csrf=portal.student(route)["csrf"],
                           request_id=secrets.token_hex(16))["claim"]
    assert claim["assignment_id"] == assignment and claim["api_url"] == "https://127.0.0.1:20000"
    api = Client(20000)
    auth = "/v1/device-authorizations"
    device = api.request(auth, status=201, payload=dict(device_name="Ubuntu 시험", claim_code=claim["code"]))
    data = dict(device_code=device["device_code"])
    api.request("/v1/assignment-claims/redeem", payload=dict(data, claim_code=claim["code"]))
    api.headers["Authorization"] = "Bearer " + api.request(auth + "/token", payload=data)["access_token"]
    item, = api.request("/v1/accepted-assignments")["assignments"]
    assert item["assignment_id"] == assignment and item["environment_package"] == "python-3.12"
    payload = api.request(f"/v1/assignments/{assignment}/starter")
    with tarfile.open(fileobj=BytesIO(payload), mode="r:gz") as starter:
        assert sorted(starter.getnames()) == [BUNDLE_MANIFEST_NAME, "README.md", "main.py"]
        assert starter.extractfile("main.py").read() == (WORKSHOP / "starter/main.py").read_bytes()
    return api


def submit(api, assignment, phase):
    from autograde.platform_bundle import BundleStore

    filename = "partial.py" if phase == "before" else "solution.py"
    with TemporaryDirectory() as tmp:
        source = Path(tmp) / "code"
        source.mkdir()
        (source / "main.py").write_bytes((WORKSHOP / "instructor" / filename).read_bytes())
        bundle = BundleStore(Path(tmp) / "archives").create_from_directory(source, kind="submission")
        reply = api.request(f"/v1/assignments/{assignment}/submissions", archive=bundle.path.read_bytes(), status=202)
        assert not reply["replayed"] and reply["submission"]["source_sha256"] == bundle.digest
    sid = reply["submission"]["submission_id"]
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        state = api.request(f"/v1/submissions/{sid}")["submission"]["state"]
        if state == "published":
            return sid, (60 if phase == "before" else 100), bundle.digest
        assert state in {"accepted", "queued", "running", "graded"}
        time.sleep(1)
    raise TimeoutError("Student result")


def verify(portal, api, course, assignment, records):
    history = api.request(f"/v1/assignments/{assignment}/history")
    assert not history["has_more"]
    assert [(r["submission_id"], r["source_sha256"]) for r in history["submissions"]] == [
        (sid, digest) for sid, _, digest in records]
    for index, (sid, score, digest) in enumerate(records):
        result = api.request(f"/v1/submissions/{sid}/result")["result"]
        assert (result["submission_id"], result["score"], result["max_score"], result["source_sha256"]) == (
            sid, score, 100, digest)
        best = result["previous_best"]
        if index + 1 < len(records):
            assert (best["submission_id"], best["score"]) == records[index + 1][:2]
        source = api.request(f"/v1/submissions/{sid}/source")
        assert "sha256:" + sha256(source).hexdigest() == digest
    selected = portal.student(f"course/{course}/assignments/{assignment}")
    assert selected["student_key"] == STUDENT and selected["course"]["course_key"] == course
    assert selected["assignment_scope"] == assignment
    latest, = selected["overview"]["latest"]
    assert (latest["submission_id"], latest["score"], latest["code_version"]) == records[0]
    previous = records[1][:2] if len(records) == 2 else (None, None)
    assert (latest["previous_best_id"], latest["previous_best_score"]) == previous


def trial(phase):
    boot = guard()
    assert phase in ("before", "after")
    records = []
    if phase == "before":
        assert not os.path.lexists(HANDOVER)
        pin = secrets.token_hex(12)
        instructor, base, course = teacher()
        enroll(instructor, base, course, pin)
        assignment = publish(instructor, base, course)
        instructor.request("/instructor/logout", status=303, form=dict(csrf=field(instructor.request(base))))
    else:
        with os.fdopen(os.open(HANDOVER, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            info = os.fstat(stream.fileno())
            assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
            assert not info.st_mode & 0o077 and os.path.samestat(info, HANDOVER.lstat()) and info.st_size < 4096
            saved = json.load(stream)
        assert boot != saved["boot"] and saved["first"][1] == 60
        course, pin, assignment = saved["course"], saved["pin"], saved["assignment"]
        records.append(tuple(saved["first"]))
    portal = Client()
    auth = portal.student("login", csrf=portal.student("bootstrap")["csrf"], student_key=STUDENT, password=pin)
    assert auth["student"] == {"student_key": STUDENT, "verified": True}
    api = connect(portal, course, assignment)
    if records:
        verify(portal, api, course, assignment, records)
    records.insert(0, submit(api, assignment, phase))
    verify(portal, api, course, assignment, records)
    api.request("/v1/sessions/current", method="DELETE", status=204)
    portal.student("logout", csrf=auth["csrf"])
    if phase == "before":
        with HANDOVER.open("x") as stream:
            json.dump(dict(boot=boot, course=course, assignment=assignment, pin=pin, first=records[0]), stream)
            stream.flush()
            os.fsync(stream.fileno())
    else:
        assert os.path.samestat(info, HANDOVER.lstat())
        HANDOVER.unlink()
    print(json.dumps({"phase": phase, "score": records[0][1]}, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        trial(sys.argv[1])
    except Exception as error:
        frame, lines = error.__traceback__, []
        while frame and frame.tb_frame.f_code.co_filename == __file__:
            lines.append(str(frame.tb_lineno))
            frame = frame.tb_next
        print("Boot lesson", type(error).__name__, ",".join(lines), file=sys.stderr)
        sys.exit(1)
