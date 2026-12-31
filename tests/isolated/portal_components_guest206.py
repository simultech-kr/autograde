"""Private observer for check_portal_components206.py. Runs only in its offline AMD64 build."""
from base64 import b64decode
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import signal
import ssl
import subprocess
import sys
import time


def configure(root, deploy, edition):
    profile = json.loads((root / "deployment.json").read_bytes())
    assert profile["http_server"] == "uvicorn-asgi" and profile["course_keys"] == []
    assert profile.get("google_client_enabled") is (edition == "google")
    certificate, key = root / "test.pem", root / "test.key"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                    "-noenc", "-days", "1", "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-keyout", key, "-out", certificate], check=True, capture_output=True, timeout=20)
    profile.update(web_url="https://127.0.0.1:20010", api_url="https://127.0.0.1:20000",
                   tls_certificate=str(certificate), tls_key=str(key), allowed_cidrs=["127.0.0.1/32"])
    files = deploy.render_installation(profile, root / "source", root)
    config = re.sub(r"^user [^\n]+;\n", "", files["config/nginx.conf"], flags=re.MULTILINE)
    for port in (20010, 20000):
        config = config.replace(f"listen {port} ssl;", f"listen 127.0.0.1:{port} ssl;")
    assert re.findall(r"(?m)^\s*listen\s+([^;]+);", config) == ["127.0.0.1:20010 ssl", "127.0.0.1:20000 ssl"]
    deploy.write_private(root / "config/nginx.conf", config)
    for name in ("pilot.csv", "config/nginx-next.locations.conf"):
        deploy.write_private(root / name, files[name])
    deploy.write_json(root / "deployment.json", profile)
    if edition == "google":
        credentials = dict(client_id="offline", client_secret=secrets.token_urlsafe(32),
                           redirect_uris=[profile["web_url"] + "/auth/google/callback"])
        deploy.write_json(root / "google-oauth.local.json", {"web": credentials})
    return profile


def check_startup(root, python):
    # An unmodified isolated-mode server must reject the missing Docker runtime.
    subprocess.run([python, "-IB", "-c", """
import secrets, sys
from pathlib import Path
from autograde import instructor_identity
assert Path(instructor_identity.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
db = instructor_identity.InstructorIdentityStore(Path.cwd() / 'data/instructor-identities.sqlite3')
db.initialize()
db.create('owner', 'QA Instructor', 'admin', secrets.token_urlsafe(32))
"""], cwd=root, check=True, timeout=45)
    startup = subprocess.run([python, "-IB", "-m", "autograde.pilot_portal_cli",
                              "--config", root / "pilot.csv", "--isolated"],
                             cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
    assert startup.returncode == 1
    report = json.loads(startup.stdout)
    assert report["ok"] is False and report["error"] == "RunnerImageAvailabilityError"
    assert report["code"] == "runner_image_runtime_unavailable", report.get("code")
    return report["code"]


@contextmanager
def child(command, cwd):
    process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    try:
        yield process
    finally:
        alive = process.poll() is None
        if alive:
            process.terminate()
        try:
            process.wait(timeout=35)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
            raise
        if sys.exc_info()[0] is None:
            # Next 16.4.6's start-server cleanup explicitly exits 128 + signal.
            expected = 128 + signal.SIGTERM if command[0] == "node" else 0
            assert alive and process.returncode == expected, (command[0], alive, process.returncode)


def readiness(deploy, profile, processes, tls=None):
    deadline = time.monotonic() + 60
    while True:
        assert all(p.poll() is None for p in processes), [p.returncode for p in processes]
        checks = deploy.readiness(profile, external=tls is not None, tls_context=tls)
        if checks and all(checks.values()):
            return checks
        assert time.monotonic() < deadline, [name for name, ok in checks.items() if not ok]
        time.sleep(.5)


def diagnostic(root, profile, edition, phase):
    tool = root.parent / "Portal-Check.pyz"
    if phase == "initial":
        with tool.open("xb") as out:
            out.write(b64decode(HEALTH, validate=True))
    for trusted in ((False, True) if phase == "initial" else (True,)):
        env = dict(PATH=os.environ["PATH"], HOME=str(root.parent), LANG="C.UTF-8")
        if trusted:
            env["SSL_CERT_FILE"] = profile["tls_certificate"]
        proc = subprocess.run([sys.executable, "-ISB", tool, "--json", "--root", root],
                              cwd=root.parent, env=env, capture_output=True, timeout=100)
        row = json.loads(proc.stdout)
        assert row["release"] == "3405e7cc80d5" and row["edition"] == edition, row["code"]
        good = dict(health="ok", instructor="ok", student="ok")
        assert row["production_approved"] is False
        if phase == "stopped":
            down = dict.fromkeys(good, "connection")
            assert proc.returncode == 1 and row["ok"] is False and row["code"] == "internal", row["code"]
            assert row["rounds"] == dict(before=down, https=dict.fromkeys(good, "http_503"), after=down), row["rounds"]
            return row["rounds"]
        assert proc.returncode == int(not trusted) and row["ok"] is trusted, row["code"]
        assert row["code"] == ("ok" if trusted else "https"), row["code"]
        assert row["rounds"] == dict(before=good, after=good, https=good if trusted else dict.fromkeys(good, "tls"))
    return row["rounds"]


def observe(root, _inventory, edition, target):
    assert target == "ubuntu-amd64" and os.getuid() == os.geteuid() == 1000
    assert not os.path.lexists("/var/run/docker.sock") and len(Path("/proc/net/route").read_text().splitlines()) == 1
    assert root.parent.parent == Path("/tmp") and root.name == "trial" and root.parent.name.startswith("ag-package-")
    deploy = sys.modules["deploy"]
    assert Path(deploy.__file__).resolve() == root.parent / "source/scripts/deploy/deploy.py"
    os.environ.update(NEXT_TELEMETRY_DISABLED="1", NODE_ENV="production")
    profile = configure(root, deploy, edition)
    python = root / ".venv/bin/python"
    denied = check_startup(root, python)
    # Only real components with no courses or grading requests. Never replace
    # the grader, patch its checks or add a container runtime to this guest.
    with ExitStack() as stack:
        service = stack.enter_context(child([python, "-IB", "-c", COMPONENTS], root))
        command = ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "18082"]
        proxy = stack.enter_context(child(["/usr/sbin/nginx", "-e", "stderr", "-p", str(root) + "/",
                                           "-c", root / "config/nginx.conf", "-g", "daemon off; master_process off;"], root))
        tls = ssl.create_default_context(cafile=profile["tls_certificate"])
        with child(command, root / "source/web") as web:
            http = readiness(deploy, profile, (service, web, proxy))
            https = readiness(deploy, profile, (service, web, proxy), tls)
            rounds = diagnostic(root, profile, edition, "initial")
        stopped = diagnostic(root, profile, edition, "stopped")
        degraded = deploy.readiness(profile, external=True, tls_context=tls)
        assert degraded == dict(https, next=False, instructor_portal=False, student_portal=False), degraded
        with child(command, root / "source/web") as restarted:
            assert readiness(deploy, profile, (service, restarted, proxy), tls) == https
            assert diagnostic(root, profile, edition, "recovered") == rounds
    exits = [web.returncode, restarted.returncode]
    return dict(edition=edition, http=http, https=https, portal_check=rounds, untrusted_tls_rejected=True,
                stopped=stopped, degraded=degraded, recovered=True, requested_web_exits=exits,
                startup_denied=denied, synthetic_google_config=edition == "google", servers_stopped=True)
