"""Two synthetic HTTPS classes inside an offline Ubuntu guest.

The caller owns the Ubuntu process and the restricted grading transport. This
module owns no Docker socket or images. It runs the installed wheel's ASGI
handlers behind the native loopback proxy, never a pre-existing classroom.
"""
from contextlib import contextmanager, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import autograde
from autograde import python_lab_browser
from autograde.asgi_server import create_asgi_server
from autograde.course_admin import CourseAdminService
from autograde.platform_bundle import BundleStore
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from classroom_https import ROOT, ClassroomHTTPS, check_portal
from institution_capacity import _connect, _logout
from institution_web_capacity import exercise_web_capacity
from test_python_batch_capacity import _exercise
from test_python_https_classroom import _check_mfa, _login, classroom_tls, faculty
from test_python_institution_install import _check_practice_zip


WORKERS = 8
SEATS = 20


class _Stages(StringIO):
    """Keep the case channel clean. Only forward known test stages to stderr."""
    def flush(self):
        super().flush()
        line = self.getvalue().rstrip().rsplit("\n", 1)[-1]
        if re.fullmatch(r"(?:FEEDBACK_STAGE|WEB_CLASS_STAGE) "
                        r"(?:enroll|login|renewed|practice|first|guidance|final|restore|export|logout|send|"
                        r"acknowledge|retry|comparison|access|(?:first|final)_(?:visibility_timeout|interrupted))", line):
            print(line, file=sys.stderr, flush=True)


def _feedback(image, identities):
    # Reuse the complete checkout fixture, including its teardown checks.
    options = {"--classroom-nginx": "native", "--classroom-next": ROOT / "web",
               "--classroom-workers": WORKERS, "--classroom-http-server": "uvicorn-asgi"}
    request = SimpleNamespace(config=SimpleNamespace(getoption=options.__getitem__))
    prior = os.environ.get("AUTOGRADE_CHECK_FOLLOWUP")
    os.environ["AUTOGRADE_CHECK_FOLLOWUP"] = "1"
    try:
        with contextmanager(classroom_tls.__wrapped__)(image, "docker", request, identities) as ctx:
            demo, _, session, teacher, base = ctx
            web, api, course, _, pins, admin, _ = session
            assignment = demo["publish"](teacher, base, course, admin)
            trial = SimpleNamespace(course=course, assignment=assignment, pin=pins["990001"])
            metrics = _exercise(demo, teacher, web, api, admin, trial, ROOT)
            assert metrics["students"] == metrics["followup_retries"] == metrics["followup_improved"] == SEATS
            assert metrics["followup_compared"] == metrics["followup_private_denials"] == SEATS
            return metrics
    finally:
        if prior is None:
            os.environ.pop("AUTOGRADE_CHECK_FOLLOWUP", None)
        else:
            os.environ["AUTOGRADE_CHECK_FOLLOWUP"] = prior


def _prepare_web_class(root, demo):
    """One enrolled IDE seat, then the 20 web seats added via roster upload.

    The regular walk-through seeds three accounts. That would add two empty
    rows to the CSV and prevent the two export policies being reconciled.
    """
    paths = AppPaths(root / "data").ensure()
    state = PlatformStateStore(paths.database)
    courses = CourseAdminService(state)
    key = courses.create_course(code="py101", name="Python 시험 수업", year=2026, semester=2)["course_key"]
    courses.set_status(key, "active")
    pins = {"990001": secrets.token_urlsafe(24)}
    demo["seed_members"](state, key, pins)

    # This temporary classroom has its own data directory outside sys.prefix.
    # Install the exact reviewed public template for the server, and put the
    # release inputs in the usual locations for the independent ZIP checker.
    for relative in ("release/" + python_lab_browser.PACKAGE, "src/autograde/python_lab_browser.py"):
        file = root / "source" / relative
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, file)
    lab = paths.root / "python-lab"
    lab.mkdir(mode=0o700)
    page = python_lab_browser.read_template(ROOT / "release" / python_lab_browser.PACKAGE, packaged=True)
    (lab / python_lab_browser.PAGE).write_bytes(page)
    return paths, (key, pins)


def _warm_up(demo, teacher, web, api, course, admin, pin, code):
    assignment = demo["publish"](teacher, f"/courses/{course}/instructor", course, admin)
    starter = {"main.py": (code.parent / "starter/main.py").read_bytes()}
    seat = _connect(demo, starter, web, api, course, "990001", pin, assignment)
    bundles = BundleStore(admin.paths.root.parent / "client-bundles")
    try:
        first, initial = demo["submit"](seat.client, assignment, bundles, (code / "partial.py").read_bytes())
        final, latest = demo["submit"](seat.client, assignment, bundles, (code / "solution.py").read_bytes())
        assert first != final and initial["score"] == 60 and latest["score"] == 100
        assert latest["previous_best"]["score"] == 60
        return SimpleNamespace(course=course, assignment=assignment, pin=pin, first=first, final=final,
                               first_digest=initial["source_sha256"], final_digest=latest["source_sha256"])
    finally:
        _logout(seat)


def _web(image, identities, output):
    # Use the same private HTTPS setup and owner/instructor checks as the
    # three-seat demo, but keep this cohort's roster and exports independent.
    store, owner, instructor = identities
    proxy = ClassroomHTTPS(image, "native", ROOT / "web", http_server="uvicorn-asgi", worker_count=WORKERS)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    code = ROOT / "src/autograde/workshops/python_bicycle/instructor"
    with TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as folder:
        root = Path(folder).resolve() / "server"
        paths, roster = _prepare_web_class(root, demo)
        with demo["_serve_demo"](paths, image, "docker", restored=roster, proxy=proxy, identities=store,
                                 server_factory=create_asgi_server) as session:
            web, api, key, _, pins, admin, _ = session
            assert proxy.configured_factory is create_asgi_server
            pool = web.readiness_check.workers[0]
            assert pool is api.readiness_check.workers[0]
            assert pool.worker_count == proxy.configured_workers == WORKERS and pool.healthy
            for server in (web, api):
                assert demo["Browser"](server).request("/readyz")["status"] == "ready"
            check_portal(web, api)
            _check_mfa(demo, web, owner, store)
            store.set_grant("faculty", key, allowed=True)
            teacher, target = _login(demo, web, "faculty", instructor)
            assert target == "/instructor" and b"/instructor/accounts" not in teacher.request(target)
            trial = _warm_up(demo, teacher, web, api, key, admin, pins["990001"], code)
            metrics = exercise_web_capacity(demo, teacher, web, api, admin, trial, code, SEATS,
                                            _check_practice_zip, workers=WORKERS, check_restore=True,
                                            check_guidance=True)
        for server in (web, api):
            drained = server.http_activity.snapshot()
            assert drained["completed"] > 0 and drained["active"] == drained["waiting"] == 0
    assert not root.exists() and not proxy.ca_path.exists()
    reader = runpy.run_path(str(ROOT / "scripts/check_python_institution.py"))
    metrics = reader["validate_capacity"](metrics, SEATS, web=True, workers=WORKERS)
    lines = output.getvalue().splitlines()
    metrics["restore"] = reader["_restore_record"](lines, SEATS)
    metrics["guidance"] = reader["_guidance_record"](lines, SEATS)
    return metrics


def run(image, mode):
    """Return aggregate, synthetic metrics only. The caller handles provenance."""
    if not __debug__ or mode not in {"feedback", "web"}:
        raise ValueError("Choose feedback or web with assertions enabled")
    if (platform.system() != "Linux" or platform.machine() != "x86_64" or os.geteuid() == 0
            or platform.freedesktop_os_release().get("ID") != "ubuntu"
            or sys.prefix == sys.base_prefix or not Path(autograde.__file__).resolve().is_relative_to(sys.prefix)):
        raise RuntimeError("Use a non-root Ubuntu amd64 guest and the installed wheel")
    with redirect_stdout(_Stages()) as output, contextmanager(faculty.__wrapped__)() as identities:
        if mode == "feedback":
            return _feedback(image, identities)
        return _web(image, identities, output)
