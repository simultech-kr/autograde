"""Opt-in R10.49.24 readiness rehearsal against a fresh, loopback-only installation.

Requires --rehearse-institution-install, --candidate-archive, --candidate-sha256
and --isolated-grading-image. The test accepts no existing installation path.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
import pytest

from classroom_https import LOOPBACK, ROOT, _ports
from institution_guard import GuardError, check_ports, exclusive_rehearsal
from test_python_institution_install import _extract_release, _init_account, _proxy


def _trial_tls(stage):
    """The usual two-hour fixture would trip the 14-day renewal warning."""
    now = datetime.now(timezone.utc)
    ca_key, key = (ec.generate_private_key(ec.SECP256R1()) for _ in range(2))
    issuer = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Disposable classroom")])

    def certificate(subject, public_key, ca):
        return (x509.CertificateBuilder().issuer_name(issuer).subject_name(subject)
                .serial_number(x509.random_serial_number()).public_key(public_key)
                .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=30))
                .add_extension(x509.BasicConstraints(ca=ca, path_length=0 if ca else None), True))

    ca = (certificate(issuer, ca_key.public_key(), True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), False)
          .sign(ca_key, hashes.SHA256()))
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, LOOPBACK)])
    leaf = (certificate(name, key.public_key(), False)
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(LOOPBACK))]), False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
            .sign(ca_key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (stage / "ca.pem").write_bytes(ca.public_bytes(pem))
    (stage / "leaf.pem").write_bytes(leaf.public_bytes(pem))
    (stage / "leaf.key").write_bytes(key.private_bytes(pem, serialization.PrivateFormat.PKCS8,
                                                      serialization.NoEncryption()))
    (stage / "leaf.key").chmod(0o600)
    return ssl.create_default_context(cafile=str(stage / "ca.pem"))


def test_installed_classroom_readiness(request, isolated_image):
    option = request.config.getoption
    if not option("--rehearse-institution-install"):
        pytest.skip("Requires an explicit --rehearse-institution-install on a dedicated test machine")
    if sys.version_info[:2] != (3, 12) or option("--isolated-grading-runtime") != "docker":
        raise pytest.UsageError("Use Python 3.12 and Docker for the installation rehearsal")
    if not __debug__ or sys.platform not in {"darwin", "linux"} or os.geteuid() == 0:
        raise pytest.UsageError("Run as a non-root user on a disposable Mac or Linux host")
    archive, pin = option("--candidate-archive"), option("--candidate-sha256")
    if not archive and not pin:
        pytest.skip("Provide a pinned R10.49.24 institution archive to test its readiness")
    pins = runpy.run_path(str(ROOT / "scripts/prepare_python_readiness_update.py"))["COHORT"]
    if not archive or not pin or pin.lower() not in pins.values():
        raise pytest.UsageError("Provide --candidate-archive and its reviewed R10.49.24 --candidate-sha256")
    try:
        with exclusive_rehearsal(), TemporaryDirectory(prefix="ag-live-", dir="/tmp") as scratch:
            stage = Path(scratch).resolve(strict=True)
            source = _extract_release(Path(archive), pin, stage)
            _exercise(stage, source, isolated_image, google=pin.lower() == pins["google"])
    except GuardError as exc:
        pytest.fail(f"{exc.code} · {exc}", pytrace=False)


def _exercise(stage, source, image, *, google):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV", "NODE_OPTIONS"))}
    env.update(SSL_CERT_FILE=str(stage / "ca.pem"), NEXT_TELEMETRY_DISABLED="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    root = stage / "server"
    ports = _ports(2)
    web = SimpleNamespace(public_base_url=f"https://{LOOPBACK}:{ports[0]}", demo_tls_context=_trial_tls(stage))
    platform = "macos" if sys.platform == "darwin" else "ubuntu"
    values = json.loads((source / f"config/deployment/institution-{platform}.example.json").read_bytes())
    values.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                  runner_image=image, web_url=web.public_base_url, api_url=f"https://{LOOPBACK}:{ports[1]}",
                  allowed_cidrs=[f"{LOOPBACK}/32"], google_client_enabled=google)
    profile = stage / "trial.json"
    profile.write_text(json.dumps(values))
    deploy = [sys.executable, "-B", source / "scripts/deploy/deploy.py"]

    def run(action):
        proc = subprocess.run([*deploy, action, "--profile", profile], cwd=source, env=env,
                              capture_output=True, timeout=600 if action == "install" else 150)
        if proc.returncode:
            pytest.fail(f"Disposable deployment {action} failed ({proc.returncode})", pytrace=False)
        return json.loads(proc.stdout.splitlines()[-1])["result"]

    assert run("install")["status"] == "installed"
    password, client_secret = secrets.token_urlsafe(28), secrets.token_urlsafe(28)
    if google:
        with os.fdopen(os.open(root / "google-oauth.local.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump({"web": {"client_id": "offline", "client_secret": client_secret,
                               "redirect_uris": [web.public_base_url + "/auth/google/callback"]}}, f)
    _init_account([*deploy, "init-admin", "--profile", profile, "--username", "owner", "--name", "시험 관리자"],
                  env, password)

    def check(phase, *, grade=False):
        report = stage / f"{phase}.json"
        command = [sys.executable, "-ISB", ROOT / "scripts/check_classroom_readiness.py",
                   "--root", root, "--report", report]
        proc = subprocess.run(command + (["--python-check"] if grade else []), cwd=stage, env=env,
                              capture_output=True, timeout=360)
        if proc.returncode not in (0, 2) or not report.is_file():
            pytest.fail(f"Failed to produce readiness report for {phase}", pytrace=False)
        assert report.stat().st_mode & 0o777 == 0o600
        raw = report.read_bytes()
        for value in (password, client_secret, str(stage), LOOPBACK, "secret", "student_key", "Cookie",
                      "시험 관리자", "https://", "http://", "Set-Cookie", "access_token"):
            if value.encode() in raw + proc.stdout + proc.stderr:
                pytest.fail(f"Unexpected private diagnostic detail during {phase}", pytrace=False)
        doc = json.loads(raw)
        assert doc["schema"] == "autograde.classroom-readiness.v1"
        assert doc["ok"] is (proc.returncode == 0)
        assert doc["production_approved"] is False and doc["python_requested"] is grade
        rows = doc["checks"]
        assert len(rows) == len({(row["area"], row["key"]) for row in rows}) == 22
        if not grade:
            assert rows[-1]["code"] == "not_requested" and rows[-1]["state"] == "skipped"
        return doc

    assert not run("status")["running"]
    stopped = check("stopped", grade=True)
    assert not stopped["ok"] and all(row["code"] == "server_stopped" for row in stopped["checks"])
    conf = root / "config/nginx.conf"
    locations = root / "config/nginx-next.locations.conf"
    original, good = conf.read_text(), locations.read_text()
    plain = re.sub(r"^user [^\n]+;\n", "", original, flags=re.M)
    for port in ports:
        plain = plain.replace(f"listen {port} ssl;", f"listen {LOOPBACK}:{port} ssl;")
    assert re.findall(r"^\s*listen\s+([^;]+);", plain, flags=re.M) == [f"{LOOPBACK}:{p} ssl" for p in ports]
    route = "location ^~ /app/_next/static/ {"
    assert good.count(route) == 1
    css = good.replace(route, route + "\n    if ($uri ~* [.]css$) { return 404; }")
    wrong = plain.replace("proxy_pass http://127.0.0.1:18080;", "proxy_pass http://127.0.0.1:18081;")
    assert wrong != plain
    check_ports()
    try:
        assert all(run("start")["checks"].values())
        missing = check("no-proxy")
        assert not missing["ok"]
        assert all(r["state"] == "ok" for r in missing["checks"] if r["area"] == "internal")
        assert any(r["state"] != "ok" for r in missing["checks"] if r["area"] == "https")
        for phase in ("healthy", "css", "wrong-ide", "repaired"):
            conf.write_text(wrong if phase == "wrong-ide" else plain)
            locations.write_text(css if phase == "css" else good)
            with _proxy(root, conf, env, web):
                doc = check(phase, grade=phase in ("healthy", "css"))
            rows = doc["checks"]
            assert all(r["state"] == "ok" for r in rows if r["area"] == "internal")
            if phase == "css":
                assert not doc["ok"] and rows[-1]["state"] == "ok"
                assert {r["key"] for r in rows if r["area"] == "https" and r["code"] == "proxy_asset"
                        and "CSS HTTP 404" in r["label"]} == {"instructor_portal", "student_portal"}
            elif phase == "wrong-ide":
                assert not doc["ok"] and any(r["code"] == "proxy_api_route" for r in rows)
                assert any(r["area"] == "https" and r["key"] == "api" and r["state"] == "ok" for r in rows)
            else:
                assert doc["ok"] and rows[-1]["state"] == ("ok" if phase == "healthy" else "skipped")
    finally:
        assert not run("stop")["running"]
    shutdown = check("shutdown")
    assert not shutdown["ok"] and shutdown["checks"][0]["code"] == "server_stopped"
    check_ports()
