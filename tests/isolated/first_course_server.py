"""One disposable, initially empty institution on loopback HTTPS and the real ASGI portal."""
from __future__ import annotations

from contextlib import contextmanager
import csv
import http.client
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import subprocess
import sys
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_sessions import totp
from autograde.pilot_config import load_pilot_config
from autograde.platform_state import PlatformStateStore
from autograde.python_lab_browser import PAGE, PACKAGE, read_template
from autograde.settings import AppPaths

import classroom_https as tls


def _configure(root, web_port, api_port):
    # The HTTPS helper normally generates a Next.js allowlist for a demo
    # course. A fresh institutional profile has no such course or allowlist.
    config = root / "pilot.csv"
    with config.open(newline="", encoding="utf-8") as src:
        rows = dict(csv.reader(src))
    rows.pop("instructor_next_course_keys", None)
    rows.update(web_port=str(web_port), port=str(api_port), instructor_next_results_enabled="false")
    locations = (root / "config/nginx-next.locations.conf").read_text(encoding="utf-8")
    ports = set(re.findall(r"proxy_pass http://127\.0\.0\.1:(\d+);", locations))
    ports.difference_update({str(web_port), str(api_port)})
    if len(ports) != 1:
        raise ValueError("Cannot determine the temporary Next.js upstream")
    rows["next_web_port"] = ports.pop()
    with config.open("w", newline="", encoding="utf-8") as out:
        csv.writer(out, lineterminator="\n").writerows(rows.items())
    options = load_pilot_config(config).values
    assert options["instructor_auth_mode"] == "personal" and options["grading_runtime"] == "docker"
    assert options["roster_bootstrap_mode"] == "web" and not options["seed_pilot_courses"]
    assert options["listen"] == tls.LOOPBACK and Path(options["data_root"]) == root / "data"
    return config


def _ready(proc, origins, context):
    deadline = time.monotonic() + 45
    for origin in origins:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Empty portal terminated during startup ({proc.returncode})")
            conn = http.client.HTTPSConnection(tls.LOOPBACK, urlsplit(origin).port, context=context, timeout=2)
            try:
                conn.request("GET", "/readyz")
                if conn.getresponse().status == 200:
                    break
            except ssl.SSLCertVerificationError:
                raise
            except (OSError, http.client.HTTPException):
                pass
            finally:
                conn.close()
            time.sleep(.15)
        else:
            raise RuntimeError("Empty portal did not become ready")
    web, api = origins
    checks = tls.portal_readiness(web, web, api, tls_context=context)
    if not checks or not all(checks.values()):
        raise RuntimeError("Portal readiness failed: " + ", ".join(k for k, v in checks.items() if not v))


@contextmanager
def first_course_server(web_build: Path, image: str, *, lab: Path | None = None):
    """No course, student or enrolled instructor is preloaded. Only a new admin can log in."""
    if not __debug__ or os.environ.get("DOCKER_HOST"):
        raise ValueError("Use an unoptimized interpreter and a local Docker engine")
    docker_context = subprocess.check_output(["docker", "context", "show"], text=True, timeout=10).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", docker_context):
        raise ValueError("Select a local Docker context")
    endpoint = subprocess.check_output(["docker", "context", "inspect", docker_context, "--format",
                                        "{{.Endpoints.docker.Host}}"], text=True, timeout=10).strip()
    if not endpoint.startswith("unix:///"):
        raise ValueError("Choose a local Docker socket for this rehearsal")
    web_build = Path(web_build).resolve(strict=True)
    template = read_template(Path(lab) if lab else web_build.parent / "release" / PACKAGE, packaged=True)
    proxy = tls.ClassroomHTTPS(image, "native", web_build, http_server="uvicorn-asgi", worker_count=4)
    with socket.socket() as web, socket.socket() as api:
        for listener in (web, api):
            listener.bind((tls.LOOPBACK, 0))
        web_port, api_port = web.getsockname()[1], api.getsockname()[1]
        with proxy(SimpleNamespace(server_port=web_port), SimpleNamespace(server_port=api_port)) as (origins, context):
            root = proxy.ca_path.parent
            config = _configure(root, web_port, api_port)
            paths = AppPaths.from_value(root / "data").ensure()
            assert not paths.database.exists()
            users = InstructorIdentityStore(paths.root / "instructor-identities.sqlite3", browser_auth=True)
            users.initialize()
            username, password = "owner", secrets.token_urlsafe(24)
            users.create(username, "수업 관리자", "admin", password)
            users.check_ready()
            landing = paths.root / "python-lab" / PAGE
            landing.parent.mkdir(mode=0o700, exist_ok=True)
            landing.write_bytes(template)
            env = dict(os.environ, PYTHONPATH=str(tls.ROOT / "src"), PYTHONNOUSERSITE="1", DOCKER_CONTEXT=docker_context)
            cmd = [sys.executable, "-B", "-m", "autograde.pilot_portal_cli", "--config", str(config), "--isolated"]
            web.close()
            api.close()
            def start():
                server = subprocess.Popen(cmd, cwd=root, env=env, stdin=subprocess.DEVNULL)
                try:
                    _ready(server, origins, context)
                except BaseException:
                    stop(server)
                    raise
                return server

            def stop(server):
                if server.poll() is None:
                    server.terminate()
                    try:
                        server.wait(timeout=60)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        server.wait(timeout=10)
                        raise

            @contextmanager
            def offline():
                """Stop both services before accessing the private rehearsal installation."""
                nonlocal proc
                assert proc.poll() is None
                stop(proc)
                assert proc.returncode == 0
                yield config
                proc = start()

            proc = start()
            try:
                state = PlatformStateStore(paths.database, initialize=False)
                with state._connection() as db:
                    for table in ("admin_courses", "platform_students", "platform_enrollments", "student_accounts"):
                        assert not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone(), table
                yield SimpleNamespace(origin=origins[0], api_origin=origins[1], proxy=proxy,
                                      admin_user=username, admin_password=password, state=state,
                                      paths=paths, tls_context=context, offline=offline)
                if proc.poll() is not None:
                    raise RuntimeError("The disposable portal stopped unexpectedly")
            finally:
                stop(proc)


def enroll_instructor(page, session, username, password):
    """Complete the first browser login and real TOTP enrollment, without saving MFA material."""
    assert page.goto(session.origin + "/instructor/login").ok
    login = page.locator('form[action="/instructor/login"]')
    login.locator('[name="username"]').fill(username)
    login.locator('[name="password"]').fill(password)
    login.locator("button").click()
    if username != session.admin_user:
        page.wait_for_url(session.origin + "/instructor")
        assert page.goto(session.origin + "/instructor/account").ok
        page.locator('form[action="/instructor/account/mfa"] [name=current_password]').fill(password)
    page.locator('form[action="/instructor/account/mfa"] button').click()
    seed = page.locator("code").filter(has_text=re.compile(r"^[A-Z2-7]{32}$")).inner_text()
    confirm = page.locator('form[action="/instructor/account/mfa/confirm"]')
    confirm.locator('[name="factor"]').fill(totp(seed, int(time.time()) // 30))
    confirm.locator("button").click()
    page.get_by_role("link", name="수업 관리로 이동", exact=True).wait_for()
    recovery = page.locator("pre").inner_text().strip().splitlines()
    page.get_by_role("link", name="수업 관리로 이동", exact=True).click()
    return iter(recovery)


def login_admin(page, session):
    codes = enroll_instructor(page, session, session.admin_user, session.admin_password)
    assert page.goto(session.origin + "/instructor/admin").ok
    assert page.url == session.origin + "/instructor/admin"
    return codes
