"""Opt-in end-to-end loopback rehearsal using production Nginx locations and Next."""
import csv
from datetime import datetime, timedelta, timezone
from html import unescape
import http.client
import io
import json
import os
from pathlib import Path
import runpy
import re
import secrets
import subprocess
import tempfile
from urllib.parse import urlsplit
import zipfile

import pytest

from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_sessions import totp
from classroom_https import ClassroomHTTPS, check_portal, ROOT
from python_class_load import exercise_python_class


def _login(demo, web, user, password):
    client = demo["Browser"](web)
    login = client.request("/instructor/login")
    target = client.request("/instructor/login", expected=(303,), form=dict(
        csrf=demo["field"](login, "csrf"), username=user, password=password, factor=""))
    return client, target


def _check_mfa(demo, web, password, store):
    admin, target = _login(demo, web, "owner", password)
    assert target == "/instructor/account"
    admin.request("/instructor/api/v1/bootstrap", expected=(403,))
    account = admin.request(target)
    setup = admin.request(target + "/mfa", form=dict(csrf=demo["field"](account, "csrf")))
    seed = re.search(rb"<code>([A-Z2-7]{32})</code>", setup)[1].decode()
    codes = admin.request(target + "/mfa/confirm", form=dict(csrf=demo["field"](setup, "csrf"),
                          factor=totp(seed, int(store.browser.clock()) // 30)))
    assert codes.count(b"RC-") == 8
    assert b"/instructor/accounts" in admin.request("/instructor")
    admin.request("/instructor/logout", form=dict(csrf=demo["field"](admin.request(target), "csrf")), expected=(303,))
    admin.request("/instructor/api/v1/bootstrap", expected=(401,))


@pytest.fixture
def faculty():
    with tempfile.TemporaryDirectory(prefix="autograde-classroom-faculty-") as folder:
        identities = InstructorIdentityStore(Path(folder) / "instructor-identities.sqlite3", browser_auth=True)
        identities.initialize()
        owner, teacher = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        identities.create("owner", "시연 관리자", "admin", owner)
        identities.create("faculty", "시연 교수자", "instructor", teacher)
        identities.check_ready()
        yield identities, owner, teacher


@pytest.fixture
def classroom_tls(isolated_image, isolated_runtime, request, faculty):
    nginx = request.config.getoption("--classroom-nginx")
    if not nginx:
        pytest.skip("Requires --classroom-nginx and a production build of web/")
    transport = request.config.getoption("--classroom-http-server")
    workers = request.config.getoption("--classroom-workers")
    rubric_language = getattr(request, "param", None)
    proxy = ClassroomHTTPS(isolated_image, nginx, request.config.getoption("--classroom-next"),
                           http_server=transport, worker_count=workers, rubrics=rubric_language is not None,
                           languages=("c", "cpp") if rubric_language in ("c", "cpp") else ("python",))
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    identities, owner, teacher = faculty
    if transport == "uvicorn-asgi":
        from autograde.asgi_server import create_asgi_server as server_factory
    else:
        from autograde.platform_http import create_server as server_factory
    with demo["classroom"](isolated_image, isolated_runtime, proxy=proxy, identities=identities,
                           server_factory=server_factory) as session:
        assert proxy.configured_factory is server_factory
        web, api, key, _, _, admin, _ = session
        pool = web.readiness_check.workers[0]
        assert pool is api.readiness_check.workers[0]
        assert pool.worker_count == proxy.configured_workers == workers and pool.healthy
        assert demo["Browser"](web).request("/readyz")["status"] == "ready"
        assert demo["Browser"](api).request("/readyz")["status"] == "ready"
        print("TLS", transport, check_portal(web, api), "grading workers", pool.worker_count, flush=True)
        _check_mfa(demo, web, owner, identities)
        identities.set_grant("faculty", key, allowed=True)
        instructor, target = _login(demo, web, "faculty", teacher)
        assert target == "/instructor"
        assert b"/instructor/accounts" not in instructor.request("/instructor")
        print("TLS personal accounts · MFA enrollment, scoped teacher and logout verified", flush=True)
        try:
            yield demo, proxy, session, instructor, f"/courses/{key}/instructor"
        finally:
            # A proxy/client timeout may not reach either listener. Preserve
            # only anonymous counters for the failed run as well as successes.
            fields = ("limit", "wait_limit", "active", "waiting", "completed", "rejected", "slow", "timeouts")
            listeners = {}
            for name, server in (("web", web), ("api", api)):
                counts = server.http_activity.snapshot()
                listeners[name] = {field: counts[field] for field in fields}
            print("TLS listeners", json.dumps(listeners, sort_keys=True), flush=True)
    assert not admin.paths.root.exists() and not proxy.ca_path.exists()
    for server in (web, api):
        drained = server.http_activity.snapshot()
        assert drained["completed"] > 0 and drained["active"] == drained["waiting"] == 0


def _export(teacher, base, *, submitted, missing):
    path = base + "/semester-results"
    links = [unescape(url) for url in re.findall(r'href="([^"]+)"', teacher.request(path).decode())]

    def download(name):
        url = next(url for url in links if url.startswith(f"{path}/{name}?") and "scope=all" in url)
        return teacher.request(url)

    with zipfile.ZipFile(io.BytesIO(download("submissions.zip"))) as archive:
        grades = download("grades.csv")
        assert archive.read("grades.csv") == grades
        manifest = json.loads(archive.read("manifest.json"))
        rows = manifest["students"]
        assert len(rows) == submitted + missing
        attempts = [row["cells"][0] for row in rows if row["cells"][0]["has_receipt"]]
        assert len(attempts) == submitted and len({c["source_digest"] for c in attempts}) == submitted
        assert sum(row["cells"][0]["score"] is None for row in rows) == missing
        solution = (ROOT / "src/autograde/workshops/python_bicycle/instructor/solution.py").read_bytes()
        for record in attempts:
            assert record["score"] == 100
            assert archive.read(record["directory"] + "/main.py").startswith(solution)
    print("TLS gradebook · CSV, ZIP and source verified", submitted, "submitted,", missing, "missing")
    return grades, manifest


def test_https_python_class_deadline_and_replays(classroom_tls, request):
    demo, _, session, teacher, base = classroom_tls
    web, api, key, _, _, admin, _ = session
    due = datetime.now(timezone.utc) + timedelta(seconds=90)
    assignment = demo["publish"](teacher, base, key, admin, due_at=due.isoformat())
    print("TLS published; starting student workload", flush=True)
    report = exercise_python_class(session, assignment, connect=demo["connect"],
                                   concurrent_login=request.config.getoption("--classroom-concurrent-login"),
                                   students=request.config.getoption("--classroom-size"))
    grades, manifest = _export(teacher, base, submitted=report["students"], missing=3)
    column, = manifest["assignments"]
    sheet = csv.reader(io.StringIO(grades.decode("utf-8-sig"), newline=""), strict=True)
    assert next(sheet) == ["학번", "이름", column["title"], "총점"]
    for row, student in zip(sheet, manifest["students"], strict=True):
        assert row[:2] == [student["student_key"], student["name"]]
        if student["cells"][0]["score"] is None:
            assert row[2:] == ["", ""]
        else:
            assert list(map(float, row[2:])) == [100, 100]
    report["http_server"] = request.config.getoption("--classroom-http-server")
    print("Python class HTTPS", json.dumps(report, sort_keys=True), flush=True)


def test_https_python_portal_and_large_forms(classroom_tls):
    demo, proxy, session, teacher, base = classroom_tls
    web, api, key, _, pins, admin, _ = session
    entry = teacher.request(base + "/assignments/new")
    description = "실습" * 10000
    form = dict(csrf=demo["field"](entry, "csrf"), creation_key=demo["field"](entry, "creation_key"),
                title="긴 설명 보존", description=description, language="python", mode="direct", platform="linux")
    path = teacher.request(base + "/drafts", form=form, expected=(303,))
    assert path.startswith(base + "/drafts/")
    draft_id = path.rsplit("/", 1)[1]
    assert admin.get_draft(key, draft_id)["description"] == description
    draft = teacher.request(path)
    csrf = demo["field"](draft, "csrf")
    teacher.request(path, form=dict(csrf="x" * 43, revision="1", title="금지한 변경", description=description),
                    expected=(403,))
    assert admin.get_draft(key, draft_id)["title"] == form["title"]
    teacher.request(path, form=dict(csrf=csrf, revision="1", title=form["title"], description=description[::-1]),
                    expected=(303,))
    assert admin.get_draft(key, draft_id)["description"] == description[::-1]
    solution, negative = "# " + "가" * 10000, "# " + "나" * 10000
    teacher.request(path + "/python-code/grading", form=dict(csrf=csrf, revision="2", solution=solution,
                                                           negative=negative, inline_save="yes",
                                                           save_request=secrets.token_hex(16)))
    assert admin.python_sources(key, draft_id, 3, "grading") == dict(solution=solution, negative=negative)
    teacher.request(path, form=dict(csrf=csrf, revision="3", tests_present="yes", test_0_input="가" * 10000),
                    expected=(413,))
    print("Korean draft description · 20,000 characters saved on create and update", flush=True)
    # Exercise the streaming multipart route with a real ZIP larger than
    # both the normal 64 KiB body ceiling and a single ASGI transport read.
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_STORED) as starter:
        starter.writestr("main.py", "print(input())\n")
        starter.writestr("notes.txt", "시연 자료\n" * 50_000)
    archive = data.getvalue()
    origin = urlsplit(web.public_base_url)
    boundary = secrets.token_hex(20)
    fields = {"csrf": csrf, "revision": "3", "starter_confirm": "yes", "inline_save": "yes"}
    part = f'--{boundary}\r\nContent-Disposition: form-data; name='
    body = "".join(f'{part}"{name}"\r\n\r\n{value}\r\n' for name, value in fields.items()).encode()
    body += f'{part}"file"; filename="starter.zip"\r\nContent-Type: application/zip\r\n\r\n'.encode()
    body += archive + f"\r\n--{boundary}--\r\n".encode()
    for source, status in [(api.public_base_url, 403), (web.public_base_url, 200)]:
        conn = http.client.HTTPSConnection(origin.hostname, origin.port, timeout=10, context=web.demo_tls_context)
        try:
            conn.request("POST", path + "/uploads/starter", body, {
                "Origin": source, "Cookie": teacher.cookie, "Content-Type": f"multipart/form-data; boundary={boundary}"})
            with conn.getresponse() as result:
                assert result.status == status
                if status == 200:
                    assert json.loads(result.read())["revision"] == 4
        finally:
            conn.close()
    assert teacher.request(path + "/downloads/starter.zip") == archive
    print("TLS Python ZIP · cross-origin denial and byte-exact multipart round trip", len(archive), flush=True)


def _event(response):
    # No stream buffering: a reverse proxy holding frames until the 30s stream
    # closes would exceed the HTTPS socket timeout long before a snapshot.
    fields = {}
    for _ in range(24):
        line = response.readline(64 * 1024)
        assert line.endswith(b"\n"), "Unexpected end or oversized classroom event"
        if line == b"\n":
            if "event" in fields and fields["event"] != "heartbeat":
                return fields["event"], json.loads(fields["data"])
            fields = {}
        else:
            name, _, value = line.decode("ascii").partition(":")
            fields[name] = value.strip()
    pytest.fail("Classroom stream did not deliver an event")


def test_https_live_classroom_rechecks_course_permission(classroom_tls, faculty):
    demo, _, session, teacher, _ = classroom_tls
    web, api, key, _, pins, _, _ = session
    path = f"/instructor/api/v1/courses/{key}/classroom/events"
    demo["Browser"](web).request(path, expected=(401,))
    teacher.request("/instructor/api/v1/classroom/bootstrap")
    origin = urlsplit(web.public_base_url)
    conn = http.client.HTTPSConnection(origin.hostname, origin.port, timeout=8, context=web.demo_tls_context)
    try:
        conn.request("GET", path, headers={"Cookie": teacher.cookie, "Origin": web.public_base_url})
        with conn.getresponse() as response:
            assert response.status == 200
            assert response.getheader("Content-Type").startswith("text/event-stream")
            assert "no-store" in response.getheader("Cache-Control")
            name, snapshot = _event(response)
            assert name == "snapshot" and snapshot["course_key"] == key
            assert {row["student_key"] for row in snapshot["students"]} == set(pins)
            assert demo["Browser"](api).request("/readyz")["status"] == "ready"
            faculty[0].set_grant("faculty", key, allowed=False)
            name, denial = _event(response)
            assert name == "access_revoked" and "students" not in denial
            assert not response.read(1)
    finally:
        conn.close()
    teacher.request(path, expected=(401, 403, 404))
    print("TLS classroom · live snapshot and immediate access revocation verified", flush=True)


def test_https_python_mac_ide(classroom_tls, request):
    app = request.config.getoption("--mac-ide-app")
    if not app:
        pytest.skip("Requires a packaged Mac app")
    demo, proxy, session, teacher, base = classroom_tls
    web, api, key, _, pins, admin, _ = session
    demo["publish_reference"](api.facade.content_service, key)
    assignment = demo["publish"](teacher, base, key, admin)
    resources = Path(app).resolve(strict=True) / "Contents/Resources"
    student = demo["Browser"](web)
    token = student.request("/student/api/bootstrap")["result"]["csrf"]
    logged = student.request("/student/api/login", form=dict(
        student_key="990003", password=pins["990003"], csrf=token))["result"]
    assert logged["student"] == {"student_key": "990003", "verified": True}
    course = "/student/api/course/" + key
    selected = student.request(course)["result"]
    assert selected["api_base_url"] == api.public_base_url
    issued = student.request(course + "/claims", form=dict(
        assignment_id=assignment, csrf=selected["csrf"], request_id=secrets.token_hex(16)))["result"]["claim"]
    assert issued["api_url"] == api.public_base_url
    claim = issued["code"]
    result = subprocess.run([resources / "runtime/bin/node", ROOT / "scripts/ide/check-python-workshop.cjs",
                             resources / "editor/app/extensions/autograde"],
                            env={**os.environ, "NODE_EXTRA_CA_CERTS": str(proxy.ca_path), "NODE_TLS_REJECT_UNAUTHORIZED": "1"},
                            input=json.dumps({"origin": api.public_base_url, "claim": claim, "assignment": assignment}),
                            text=True, stdout=subprocess.PIPE, check=True, timeout=360)
    report = json.loads(result.stdout)
    assert report["scores"] == [60, 100] and report["localRequests"] == 0
    assert report["feedback"] == ["main.py:1:8", "main.py:3"]
    assert report["material"] == {"downloaded": 1, "reused": 1}
    latest = student.request(course + "/assignments/" + assignment)["result"]["overview"]["latest"]
    assert len(latest) == 1 and latest[0]["score"] == 100 and latest[0]["previous_best_score"] == 60
    review = student.request(course + "/submissions/" + latest[0]["submission_id"])["result"]
    assert review["result"]["source_sha256"] == latest[0]["code_version"]
    _export(teacher, base, submitted=1, missing=2)
    print("TLS Mac IDE", report)
