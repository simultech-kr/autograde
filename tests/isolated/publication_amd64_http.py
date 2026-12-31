"""Run only inside the offline non-root Ubuntu fixture after the shipped CLI's build check."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


# Exercise the wheel's real ASGI components separately. This intentionally
# has no assignment authoring or validation path, and no registered course.
COMPONENTS = r"""
from contextlib import ExitStack
from pathlib import Path
import signal
import threading
from autograde import pilot_portal_cli as api
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_web import InstructorWeb

config = api.load_pilot_config(Path.cwd() / 'pilot.csv')
values = config.values
factory = api._validate_mode(values, isolated=True)
paths = api.AppPaths.from_value(values['data_root']).ensure()
state = api.PlatformStateStore(paths.database, initialize=False)
courses = api.CourseAdminService(state)
assert not courses.list_courses()
identities = InstructorIdentityStore(paths.root / 'instructor-identities.sqlite3', browser_auth=True)
identities.check_ready()
secret = api.create_or_load_auth_secret(paths.platform_auth_secret)
authorizer = api.StudentPlatformService(state=state, server_secret=secret,
    course_key=values['course_key'], public_base_url=values['public_base_url'],
    instructor_token=api.create_or_load_instructor_token(paths.platform_instructor_token))
controller = InstructorWeb(courses, api.EnrollmentAdminService(state, secret), None,
    authorize=authorizer._authorize_instructor, secret=secret, web_url=values['web_public_base_url'],
    identities=identities)
services = {}
ide = api.CourseAPI(services, secret, courses=courses)
web = api.CoursePortal(services, secret, values['web_public_base_url'], values['public_base_url'],
                       courses=courses, instructor=controller)
stop = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop.set())
worker = api.SharedCourseWorker(state, services, worker_count=1)
with ExitStack() as stack:
    worker.start()
    stack.callback(worker.stop)
    ready = api.PortalReadiness(paths, [worker], stop, module_checks={'instructor_identity': identities.check_ready})
    for port, app, origin in [('port', ide, 'public_base_url'), ('web_port', web, 'web_public_base_url')]:
        server = stack.enter_context(factory(('127.0.0.1', values[port]), app,
            public_base_url=values[origin], readiness_check=ready))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        assert server.wait_started(timeout=20)
    assert stop.wait(timeout=150)
"""


def probe(root, edition):
    # Use deploy from the original operator ZIP staged by the offline installer.
    import deploy

    assert Path(deploy.__file__).resolve().is_relative_to(root.parent / "original")
    profile = json.loads((root / "deployment.json").read_bytes())
    assert profile["http_server"] == "uvicorn-asgi"
    assert profile.get("google_client_enabled") is (edition == "google")
    if edition == "google":
        with (root / "google-oauth.local.json").open("x") as file:
            json.dump({"web": {"client_id": "offline", "client_secret": secrets.token_urlsafe(32),
                               "redirect_uris": [profile["web_url"] + "/auth/google/callback"]}}, file)
    python = root / ".venv/bin/python"
    # No real credentials or interactive terminal in this trial. Account setup
    # is a synthetic fixture, not evidence of a successful interactive login.
    subprocess.run([python, "-IB", "-c", """
import secrets
from pathlib import Path
import sys
from autograde import instructor_identity
assert Path(instructor_identity.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
db = instructor_identity.InstructorIdentityStore(Path.cwd() / 'data/instructor-identities.sqlite3')
db.initialize()
db.create('owner', 'QA Instructor', 'admin', secrets.token_urlsafe(32))
"""], cwd=root, check=True, timeout=45)

    portal = [python, "-IB", "-m", "autograde.pilot_portal_cli", "--config", root / "pilot.csv", "--isolated"]
    startup = subprocess.run(portal, cwd=root, capture_output=True, stdin=subprocess.DEVNULL, timeout=90)
    assert startup.returncode == 1
    failure = json.loads(startup.stdout)
    assert failure["ok"] is False and failure["error"] == "RunnerImageAvailabilityError"
    assert failure["code"] == "runner_image_runtime_unavailable"
    components = [python, "-IB", "-c", COMPONENTS]
    nextjs = ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "18082"]
    processes = []
    try:
        for args, cwd in ((components, root), (nextjs, root / "source/web")):
            processes.append(subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL))
        deadline = time.monotonic() + 90
        while True:
            assert all(p.poll() is None for p in processes), "Runtime exited before readiness"
            checks = deploy.readiness(profile)
            if checks and all(checks.values()):
                break
            assert time.monotonic() < deadline, tuple(k for k, ok in checks.items() if not ok)
            time.sleep(.4)
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
        for process in reversed(processes):
            process.wait(timeout=45)
    assert processes[0].returncode == 0
    return checks


def check_servers(edition):
    root = Path.cwd()
    assert os.getuid() == 1000 and not os.path.lexists("/var/run/docker.sock")
    assert len(Path("/proc/net/route").read_text().splitlines()) == 1
    sys.path.insert(0, str(root / "Autograde-Install.pyz"))
    from scripts.portal_installer import offline_install as installer
    inputs = installer.media.load(root / f"Autograde-Portal-{edition}.zip", root / "Autograde-Runtime-amd64.zip")
    assert (inputs.edition, inputs.arch) == (edition, "amd64")
    installer._host(inputs.arch, "build-check")
    # The CLI removes its successful build before returning. Use its exact
    # unmodified build function again inside a separate temporary directory.
    print("Checking ASGI and Next.js on loopback", edition, file=sys.stderr, flush=True)
    with TemporaryDirectory(dir=root / "tmp") as tmp:
        with installer._isolated_process(Path(tmp)):
            assert installer._operate("build-check", inputs, Path(tmp), None) == "built"
            checks = probe(Path(tmp) / "build", edition)
    sys.stdout.flush()
    assert not os.path.lexists(tmp) and not list((root / "tmp").iterdir())
    subprocess.run(["sha256sum", "--quiet", "-c", "INPUTS"], check=True)
    result = root / "result.json"
    row = json.loads(result.read_bytes())
    row.update(component_http=checks, servers_stopped=True, temporary_runtime_removed=True,
               full_service_started=False, startup_denied="runner_image_runtime_unavailable",
               synthetic_google_config=edition == "google")
    result.write_text(json.dumps(row))


if __name__ == "__main__":
    check_servers(sys.argv[1])
