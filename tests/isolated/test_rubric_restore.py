"""Exercise a real stopped-server backup and replacement using synthetic TLS and OCI only."""
from contextlib import contextmanager
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace

import pytest

from autograde.assignment_admin import AssignmentAdminService
from autograde.backup_integrity import _offline
from autograde.course_admin import CourseAdminService
from autograde.course_deletion_runtime import configure_course_deletion
from autograde.course_runtime import CourseRuntimeRegistry
from autograde.instructor_identity import InstructorIdentityStore
from autograde.pilot_config import load_pilot_config
from autograde.platform_bundle import BundleStore
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from classroom_https import ClassroomHTTPS, ROOT, _ports, check_portal
from test_python_https_classroom import _check_mfa, _login
from test_rubric_oci import _author, _review


def _ops(*args, error=None):
    proc = subprocess.run([sys.executable, "-B", "-m", "autograde.operations_cli", *args],
                          capture_output=True, timeout=90)
    response = json.loads(proc.stdout)
    assert proc.returncode == (1 if error else 0), (args[0], response.get("error"))
    if error:
        assert response["ok"] is False and response["error"] == error
        return
    assert response["ok"]
    return response["result"]


@contextmanager
def _portal(config, web, api, demo):
    # Do not log temporary credentials or inherit an operator's service process.
    with (config.parent / "run.log").open("ab") as log:
        child = subprocess.Popen([sys.executable, "-B", "-m", "autograde.pilot_portal_cli",
                                  "--config", config, "--isolated"], stdout=log, stderr=log)
        try:
            for _ in range(300):
                if child.poll() is not None:
                    # Preserve only the operator error category, never session details.
                    failures = re.findall(rb'"error":\s*"([A-Za-z0-9_]+)"', (config.parent / "run.log").read_bytes())
                    pytest.fail(f"portal stopped before readiness ({failures[-1:]})")
                try:
                    if demo["Browser"](web).request("/readyz")["status"] == "ready":
                        break
                except (OSError, demo["DemoHTTPError"]):
                    pass
                time.sleep(.1)
            else:
                pytest.fail("portal readiness timed out")
            assert demo["Browser"](api).request("/readyz")["status"] == "ready"
            assert all(check_portal(web, api).values())
            yield
        finally:
            if child.poll() is None:
                child.terminate()
            try:
                status = child.wait(timeout=45)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise
        assert status == 0, "portal did not drain its workers"


def _reviews(paths):
    with _offline(paths.root / "rubric-catalog.sqlite3") as db:
        return {r["submission_id"]: (r["assessment_id"], sha256(r["result_json"].encode()).hexdigest())
                for r in db.execute("SELECT * FROM rubric_web_assessments")}


def _snapshot(config, destination):
    receipt = _ops("backup", "--config", config, "--destination", destination, "--release-id", "synthetic-rubric")
    archive = Path(receipt["archive"])
    digest = sha256(archive.read_bytes()).hexdigest()
    assert digest == receipt["sha256"]
    args = [archive, "--sha256", digest]
    checks = _ops("verify-backup", *args)["checks"]
    assert checks["rubric_history_compared"] is False
    return args, checks


def _seed(paths, owner, teacher):
    state = PlatformStateStore(paths.database)
    courses = CourseAdminService(state)
    course = courses.create_course(code="py101", name="Python 실습 · 복구 시험", year=date.today().year, semester="1")["course_key"]
    courses.set_status(course, "active")
    accounts = InstructorIdentityStore(paths.root / "instructor-identities.sqlite3", browser_auth=True)
    accounts.initialize()
    accounts.create("owner", "시연 관리자", "admin", owner)
    accounts.create("faculty", "시연 교수자", "instructor", teacher)
    accounts.set_grant("faculty", course, allowed=True)
    accounts.check_ready()
    return state, courses, course, accounts


def _run(root, image, proxy, web, api, channel, demo):
    from playwright.sync_api import sync_playwright

    config = root / "pilot.csv"
    raw = (proxy.ca_path.parent / "pilot.csv").read_text()
    config.write_text(raw.replace("web_port,18081\n", f"web_port,{web.server_port}\n")
                         .replace("\nport,18080\n", f"\nport,{api.server_port}\n"))
    config.chmod(0o600)
    values = load_pilot_config(config).values
    assert values["web_port"] == web.server_port and values["port"] == api.server_port
    assert values["instructor_rubric_web_enabled"] and values["listen"] == "127.0.0.1"
    paths = AppPaths(root / "data").ensure()
    assert Path(values["data_root"]) == paths.root
    vault = root / "backups"
    vault.mkdir(mode=0o700)
    owner, password, pin = (secrets.token_urlsafe(24) for _ in range(3))
    state, courses, course, accounts = _seed(paths, owner, password)
    base = f"/courses/{course}/instructor"
    bundles = BundleStore(paths.bundles)
    examples = ROOT / "src/autograde/workshops/python_bicycle/instructor"
    sources = [b"if True\n    print(0)\n", (examples / "partial.py").read_bytes(), (examples / "solution.py").read_bytes()]

    with _portal(config, web, api, demo):
        _check_mfa(demo, web, owner, accounts)
        # The server performs the one-time empty roster initialization at startup.
        demo["seed_members"](state, course, {"990001": pin})
        teacher, _ = _login(demo, web, "faculty", password)
        admin = AssignmentAdminService(state, paths, course_status=courses.get_course, grading_runtime="docker",
                                       runner_image=image, languages=("python",))
        assignment = demo["publish"](teacher, base, course, admin)
        client = demo["connect"](web, api, course, "990001", pin, assignment)
        submissions = [demo["submit"](client, assignment, bundles, data) for data in sources]
        ids, grades = zip(*submissions, strict=True)
        assert [grade["score"] for grade in grades] == [0, 60, 100]
        before = [client.request(f"/v1/submissions/{sid}/result")["result"] for sid in ids]
    old, checks = _snapshot(config, vault)
    assert checks["rubric_web_assessments"] == 0 and checks["submission_receipts"] == 3

    with _portal(config, web, api, demo), sync_playwright() as pw:
        teacher, _ = _login(demo, web, "faculty", password)
        origin = web.public_base_url
        assert re.fullmatch(r"https://127\.0\.0\.1:\d+", origin)
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            context = browser.new_context(locale="ko-KR", ignore_https_errors=True, service_workers="block",
                                          viewport={"width": 1366, "height": 920})
            context.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            name, value = teacher.cookie.split("=", 1)
            context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
            page = context.new_page()
            page.set_default_timeout(8000)
            _author(page, origin, base, assignment, True)
            _review(page, "990001", ids, None, {}, True, [0, 60, 100])
        finally:
            browser.close()
    records = _reviews(paths)
    assert len(records) == 3
    _ops("rehearse-restore", *old, "--compare-data-root", paths.root, error="rubric_history_mismatch")
    current, checks = _snapshot(config, vault)
    assert checks["rubric_versions"] == 1 and checks["rubric_web_assessments"] == 3
    previous = root / "previous"
    paths.root.rename(previous)
    comparison = ["--compare-data-root", previous]
    _ops("restore", *old, "--target", paths.root, *comparison, error="rubric_history_mismatch")
    assert not paths.root.exists()
    report = root / "review.html"
    check = _ops("rehearse-restore", *current, *comparison, "--report", report)
    assert check["checks"]["rubric_history_compared"] and not paths.root.exists()
    document = report.read_text(encoding="utf-8")
    assert "교수자 비공개 평가 3건" in document and not any(mark in document for mark in (*ids, pin))
    assert not re.search(r"(?<![a-zA-Z0-9])990001(?![a-zA-Z0-9])", document)
    _ops("restore", *current, "--target", paths.root, *comparison)
    assert _reviews(paths) == records and _reviews(AppPaths(previous)) == records
    with _portal(config, web, api, demo):
        demo["Browser"](api, client.authorization).request("/v1/accepted-assignments", expected=(401,))
        stale = demo["Browser"](web)
        stale.cookie = teacher.cookie
        stale.request("/instructor/api/v1/bootstrap", expected=(401,))
        fresh, _ = _login(demo, web, "faculty", password)
        for sid, points in zip(ids, ["총점 미확정", "50.00 / 100점", "100.00 / 100점"], strict=True):
            saved = fresh.request(base + "/rubrics/assessments/" + records[sid][0]).decode()
            assert points in saved and "학생 미공개" in saved
        current_client = demo["connect"](web, api, course, "990001", pin, assignment)
        assert [current_client.request(f"/v1/submissions/{sid}/result")["result"] for sid in ids] == before
        _, latest = demo["submit"](current_client, assignment, bundles, sources[1] + b"\n")
        assert latest["score"] == 60 and latest["previous_best"]["score"] == 100
        assert records == _reviews(paths)

    restored_courses = CourseAdminService(PlatformStateStore(paths.database))
    registry = CourseRuntimeRegistry(restored_courses, lambda _: pytest.fail("offline cleanup started a worker"))
    configure_course_deletion(paths, restored_courses, registry)
    restored_courses.set_status(course, "archived")
    status = restored_courses.archive_status(course)
    assert status["cleanup_status"] == "complete", status["pending_tasks"]
    assert _reviews(paths) == {}
    for verb in ("rehearse-restore", "restore"):
        if verb == "restore":
            paths.root.rename(root / "closed")
            reference = root / "closed"
            target = ["--target", paths.root]
        else:
            reference, target = paths.root, []
        _ops(verb, *current, "--compare-data-root", reference, *target, error="restore_would_revive_data")
    assert not paths.root.exists()
    (root / "closed").rename(paths.root)
    after, checks = _snapshot(config, vault)
    assert checks["rubric_web_assessments"] == checks["submission_receipts"] == 0
    assert _ops("rehearse-restore", *after, "--compare-data-root", paths.root)["checks"]["rubric_history_compared"]
    return report


def test_stopped_server_private_assessments(isolated_image, isolated_runtime, request):
    channel = request.config.getoption("--python-editor-browser")
    if not channel or request.config.getoption("--classroom-nginx") != "native" or isolated_runtime != "docker":
        pytest.skip("Requires local Chrome/Chromium, native Nginx and a reviewed Docker Python image")
    proxy = ClassroomHTTPS(isolated_image, "native", request.config.getoption("--classroom-next"),
                          http_server="uvicorn-asgi", worker_count=2, rubrics=True)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    web, api = (SimpleNamespace(server_port=port) for port in _ports(2))
    with TemporaryDirectory(prefix="rubric-restore-") as folder, proxy(web, api) as (origins, context):
        for server, origin in zip((web, api), origins, strict=True):
            server.public_base_url, server.demo_tls_context = origin, context
        report = _run(Path(folder).resolve(), isolated_image, proxy, web, api, channel, demo)
        if output := os.environ.get("AUTOGRADE_RESTORE_PREVIEW"):
            html = report.read_bytes()
            with Path(output).open("xb") as stream:
                stream.write(html)
            request.node.user_properties.append(("restore_sha256", sha256(html).hexdigest()))
    assert not Path(folder).exists() and not proxy.ca_path.exists()
