"""Rehearse anonymous classroom diagnostics against the issued .47 portal.

Uses the actual offline installer and a disposable, TLS-verified loopback campus.
The only inputs are a pinned operator ZIP and the package cache. No address,
credential or existing deployment is accepted. Output contains status codes only.
"""
import argparse
from contextlib import redirect_stdout
from datetime import datetime, timezone
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from autograde.operations_probe import probe_health
from autograde.operations_public import public_targets
from autograde.operations_readiness import ClassroomReadiness
from scripts.build_public_check import PORTAL_SOURCES, build
from scripts.faculty_live import IMAGE
from scripts.portal_update import release
from classroom_https import _certificate, _ports
from institution_guard import check_ports, exclusive_rehearsal
from portal_station_rotation import _issue
from test_institution_outage import _loopback
from test_python_institution_install import _extract_release, _init_account, _proxy


HEALTHY = dict.fromkeys(("instructor_portal", "student_portal", "instructor_login",
                         "student_bootstrap", "javascript", "stylesheet"), "ok")


def _historical_checker(tool):
    # The sealed .47 installation used the session name for an anonymous login
    # form. Test it with the original, pinned diagnostic, never a relaxed check
    # in the current application or today's field tool.
    key = "autograde/operations_portal.py"
    fixture = "tests/fixtures/upgrade/operations_portal_104947.py"
    originals = {f"autograde/operations_{name}.py": f"tests/fixtures/upgrade/operations_{name}_104947.py"
                 for name in ("probe", "public")}
    with patch.dict(PORTAL_SOURCES, {key: fixture, **originals}):
        manifest = build(tool, with_portal=True)
    assert sha256(tool.read_bytes()).hexdigest() == manifest["sha256"] == (
        "9ddc6215af200ac6d05a9e0fd2791ae100e3159f2f0bef518dcb86f178a66284")
    spec = spec_from_file_location("autograde.operations_portal_104947", ROOT / fixture)
    checker = module_from_spec(spec)
    spec.loader.exec_module(checker)
    return checker.inspect_portal, manifest


def _source(stage, operator):
    if operator.is_symlink() or not operator.is_file() or operator.stat().st_size > 16 << 20:
        raise ValueError("Use the issued standard operator ZIP")
    data = operator.read_bytes()
    if sha256(data).hexdigest() != release.OPERATORS["standard"]:
        raise ValueError("Unexpected standard operator ZIP")
    name = "standard.tar.gz"
    with ZipFile(BytesIO(data)) as archive:
        (stage / name).write_bytes(archive.read(name))
    return _extract_release(stage / name, release.ARCHIVES["standard"], stage / "kit")


# The sealed .47 release predates the two protected upload paths.
@patch.dict("autograde.operations_public._SUBMISSION_LABELS", {}, clear=True)
def _check_clients(tool, env, web, api, probe, report, *, expired_soon=False):
    """Cross-check a cold admin request and an isolated Python deployment on the same TLS route."""
    expected = "ok" if report == HEALTHY else "error"
    state = "warning" if expired_soon else expected
    # Keep worker and backup indicators fixed so only the network can affect the summary.
    now = datetime.now(timezone.utc).isoformat()
    fixed = dict(observed_at=now, workers=dict(registered=2, healthy=2),
                 submission_pool=dict(live=1, configured=1),
                 backup=dict(status="verified", last_success_at=now, age_seconds=0))
    readiness = ClassroomReadiness(public_web_url=web, public_api_url=api, portal_probe=probe)
    assert readiness.snapshot(fixed)["state"] == "not_checked" and readiness.start()
    deadline = time.monotonic() + 30
    while (snapshot := readiness.snapshot(fixed))["checking"]:
        assert time.monotonic() < deadline
        time.sleep(.02)
    cards = {c["id"]: c for c in snapshot["checks"]}
    assert cards["portal"]["state"] == expected and len(cards["portal"]["details"]) == len(report)
    assert bool(cards["portal"]["actions"]) == (expected == "error")
    assert cards["external"]["state"] == ("warning" if expired_soon else "ok")
    assert snapshot["state"] == ("ready" if state == "ok" else "attention")
    cmd = [sys.executable, "-ISB", tool, "--portal-url", web, "--api-url", api, "--json"]
    child = subprocess.run(cmd, cwd=tool.parent, env=env, capture_output=True, timeout=35)
    assert child.returncode == (0 if state == "ok" else 2)
    assert not child.stderr and len(child.stdout.splitlines()) == 1
    reply = json.loads(child.stdout)
    assert reply["ok"] is (state == "ok")
    result = reply["result"]
    assert result["portal"] == report and result["state"] == state and not result["production_approved"]
    assert len(result["checks"]) == 4 and all(r["code"] == "ok" for r in result["checks"].values())
    assert result["portal_summary"] == cards["portal"]["summary"]
    combined = child.stdout + json.dumps(snapshot).encode()
    # The remediation text may name Set-Cookie, but not contain a header or value.
    assert not any(item in combined.lower() for item in (b"127.0.0.1", b"set-cookie:", b"autograde_member_entry",
                                                        b"autograde_instructor_entry",
                                                        b"autograde_instructor_session", str(tool.parent).lower().encode()))
    return dict(admin_card=cards["portal"]["state"], admin_summary=snapshot["state"],
                external=cards["external"]["state"], cli_state=result["state"], cli_exit=child.returncode)


def _scenarios(root, ports, env, web, api, run, tool, inspect_portal):

    # All configuration edits are local to this disposable installation.
    config = _loopback(root, ports)
    baseline = config.read_text()
    alternate = next(port for port in _ports(3) if port not in ports)
    short = root.parent / "renewal"
    short.mkdir()
    expiring = SimpleNamespace(public_base_url=web.public_base_url, demo_tls_context=_certificate(short))
    locations = root / "config/nginx-next.locations.conf"
    original = locations.read_text()
    build = root / "source/web/.next"
    css = sorted((build / "static").rglob("*.css"))
    assert css
    # Target every generated stylesheet, including the one shared by both roles.
    paths = ["/app/_next/" + p.relative_to(build).as_posix() for p in css]
    assert all(re.fullmatch(r"/app/_next/static/[\w/-]+\.css", path) for path in paths)
    no_css = "".join(f"location = {path} {{ return 404; }}\n" for path in paths)
    def override(uri, directive):
        location = "location = " + uri + " {"
        assert original.count(location) == 1
        return original.replace(location, location + "\n    " + directive)

    def chunk(folder):
        page, = (build / "static/chunks/app" / folder).glob("page-*.js")
        path = "/app/_next/" + page.relative_to(build).as_posix()
        assert re.fullmatch(r"/app/_next/static/chunks/app/(student/)?page-[0-9a-f]+\.js", path)
        return path

    # Even an HTTP 200 response can contain HTML or a JS bundle for another role.
    student = "location = " + chunk("student") + " { "
    html_js = student + "default_type application/javascript; return 200 '<html>fallback</html>'; }\n"
    mixed_js = student + "proxy_pass http://127.0.0.1:18082" + chunk("") + "; }\n"
    hidden = override("/student/api/bootstrap", "proxy_hide_header Set-Cookie;")
    cached = override("/student/api/bootstrap", "proxy_hide_header Cache-Control;")
    trials = [
        ("healthy", original, None, None),
        ("instructor_404", override("/app", "return 404;"), "instructor_portal", "not_found"),
        ("student_404", "location = /app/student { return 404; }\n" + original, "student_portal", "not_found"),
        ("login_404", "location = /instructor/login { return 404; }\n" + original, "instructor_login", "not_found"),
        ("css_404", no_css + original, "stylesheet", "not_found"),
        ("javascript_html", html_js + original, "javascript", "wrong_content"),
        ("javascript_mixed_role", mixed_js + original, "javascript", "stale_bundle"),
        ("cookie_dropped", hidden, "student_bootstrap", "cookie_policy"),
        ("missing_no_store", cached, "student_bootstrap", "cache_policy"),
        ("wrong_api_origin", original, "student_bootstrap", "api_mismatch"),
        ("renewal_warning", original, None, None),
        ("restored", original, None, None),
    ]
    results = {}
    try:
        for name, directive, key, expected in trials:
            listener, settings = web, env
            api_url, text = api.public_base_url, baseline
            if name == "wrong_api_origin":
                # Both API health endpoints remain reachable while the web service
                # still advertises the old API port in the student's sign-in response.
                api_url = f"https://127.0.0.1:{alternate}"
                text = text.replace(f"listen 127.0.0.1:{ports[1]} ssl;", f"listen 127.0.0.1:{alternate} ssl;")
                assert text != baseline
            elif name == "renewal_warning":
                listener = expiring
                settings = dict(env, SSL_CERT_FILE=str(short / "ca.pem"))
                text = text.replace(str(root.parent / "leaf."), str(short / "leaf."))
                assert text != baseline
            config.write_text(text)
            locations.write_text(directive)
            with patch.dict(os.environ, {"SSL_CERT_FILE": settings["SSL_CERT_FILE"]}), \
                    _proxy(root, config, settings, listener):
                web_url = web.public_base_url
                # The four established health checks stay green during every fault.
                probes = {label: probe_health(url, role) for label, url, role in public_targets(web_url, api_url)}
                assert all(p["state"] == p["code"] == "ok" for p in probes.values()), name
                health = {label: probe["http_status"] for label, probe in probes.items()}
                assert len(health) == 4 and set(health.values()) == {200}, (name, health)
                report = inspect_portal(web_url, api_url, timeout=8.0)
                assert report.keys() == HEALTHY.keys(), name
                assert all(re.fullmatch("[a-z_]{2,40}", v) for v in report.values())
                if key:
                    assert report[key] == expected, (name, report)
                else:
                    assert report == HEALTHY, (name, report)
                    if name != "renewal_warning":
                        # The packaged installer's independent live checks must agree.
                        check = run("check")
                        assert all(len(check[k]) == 8 and all(check[k].values()) for k in ("internal", "https"))
                clients = _check_clients(tool, settings, web_url, api_url, inspect_portal, report,
                                         expired_soon=name == "renewal_warning")
                results[name] = dict(health=health, checks=report, **clients)
                print("Passed", name, flush=True)
    finally:
        config.write_text(baseline)
        locations.write_text(original)
    return results


def exercise(stage, operator, cache):
    source = _source(stage, operator)
    tool = stage / "Autograde-Portal-Check.pyz"
    inspect_portal, manifest = _historical_checker(tool)
    host = "macos" if sys.platform == "darwin" else "ubuntu"
    _issue(stage)
    tls, ports = ssl.create_default_context(cafile=str(stage / "ca.pem")), _ports(2)
    web, api = (SimpleNamespace(public_base_url=f"https://127.0.0.1:{p}", demo_tls_context=tls) for p in ports)
    settings = json.loads((source / f"config/deployment/institution-{host}.example.json").read_bytes())
    root, profile = stage / "server", stage / "profile.json"
    settings.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                    runner_image=IMAGE, web_url=web.public_base_url, api_url=api.public_base_url,
                    allowed_cidrs=["127.0.0.1/32"], google_client_enabled=False)
    profile.write_text(json.dumps(settings))
    shutil.copytree(cache / "npm/_cacache", stage / "npm/_cacache")
    env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "LC_ALL", "USER", "TMPDIR") if k in os.environ}
    env.update(SSL_CERT_FILE=str(stage / "ca.pem"), PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1", PIP_FIND_LINKS=(cache / "wheels").as_uri(),
               npm_config_cache=str(stage / "npm"), npm_config_offline="true", NEXT_TELEMETRY_DISABLED="1",
               npm_config_userconfig=os.devnull, PYTHONDONTWRITEBYTECODE="1")
    command = [sys.executable, "-B", source / "scripts/deploy/deploy.py"]

    def run(action):
        child = subprocess.run([*command, action, "--profile", profile], cwd=source, env=env,
                               capture_output=True, timeout=550)
        if child.returncode:
            raise RuntimeError(f"Disposable trial failed during {action}")
        response = json.loads(child.stdout.splitlines()[-1])
        assert response["ok"]
        return response["result"]

    assert not run("plan")["will_change"] and not root.exists()
    assert run("install")["status"] == "installed"
    profile = root / "deployment.json"
    _init_account([*command, "init-admin", "--profile", profile, "--username", "owner", "--name", "시험 관리자"],
                  env, secrets.token_urlsafe(28))
    check_ports()
    try:
        assert all(run("start")["checks"].values())
        scenarios = _scenarios(root, ports, env, web, api, run, tool, inspect_portal)
    finally:
        assert run("stop")["portal_shutdown"] == "clean"
        assert not run("status")["running"]
    return dict(ok=True, installation=release.VERSION, edition="standard",
                operator_sha256=release.OPERATORS["standard"], server_sha256=release.ARCHIVES["standard"],
                loopback=True, verified_https=True, synthetic=True, production_approved=False,
                authenticated_requests=False, clean_stop=True, scenarios=scenarios,
                diagnostic_sha256=manifest["sha256"], worker_and_backup_inputs="synthetic")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--operator", type=Path, required=True)
    parser.add_argument("--offline", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__ or sys.version_info[:2] != (3, 12) or os.geteuid() == 0:
        parser.error("Use Python 3.12 with assertions enabled as an unprivileged user")
    for path in (args.operator, args.offline):
        if path != path.resolve(strict=True):
            parser.error("Absolute paths without aliases are required")
    os.umask(0o077)
    with exclusive_rehearsal(), TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as tmp, redirect_stdout(sys.stderr):
        report = exercise(Path(tmp).resolve(), args.operator, args.offline)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
