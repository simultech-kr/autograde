"""Explicit local, disposable R10.49.24 institution backup rehearsal."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest

from classroom_https import LOOPBACK, ROOT, _ports
from institution_guard import GuardError, check_ports, exclusive_rehearsal
from test_classroom_readiness_live import _trial_tls
from test_python_institution_install import _extract_release, _init_account


def test_latest_backup_only(request, isolated_image):
    option = request.config.getoption
    if not option("--rehearse-institution-install"):
        pytest.skip("Requires --rehearse-institution-install on a disposable machine")
    if (not __debug__ or sys.version_info[:2] != (3, 12) or sys.platform not in {"darwin", "linux"}
            or os.geteuid() == 0 or option("--isolated-grading-runtime") != "docker"):
        raise pytest.UsageError("Use a normal account on Mac or Ubuntu with Python 3.12 and Docker")
    archive, digest = option("--candidate-archive"), option("--candidate-sha256")
    if not archive and not digest:
        pytest.skip("Supply a reviewed R10.49.24 kit")
    pins = runpy.run_path(str(ROOT / "scripts/prepare_python_readiness_update.py"))["COHORT"]
    if not archive or not digest or digest.lower() not in pins.values():
        raise pytest.UsageError("Specify a pinned --candidate-archive and --candidate-sha256 for R10.49.24")
    try:
        with exclusive_rehearsal(), TemporaryDirectory(prefix="ag-restore-", dir="/tmp") as folder:
            stage = Path(folder).resolve()
            source = _extract_release(Path(archive), digest, stage)
            experiment(stage, source, isolated_image, google=digest.lower() == pins["google"])
    except GuardError as exc:
        pytest.fail(exc.code, pytrace=False)


def experiment(stage, source, image, *, google):
    _trial_tls(stage)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV", "NODE_OPTIONS"))}
    env.update(SSL_CERT_FILE=str(stage / "ca.pem"), NEXT_TELEMETRY_DISABLED="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    web_port, api_port = _ports(2)
    root, backups, profile = stage / "server", stage / "private", stage / "profile.json"
    backups.mkdir(mode=0o700)
    platform = "macos" if sys.platform == "darwin" else "ubuntu"
    data = json.loads((source / f"config/deployment/institution-{platform}.example.json").read_bytes())
    data.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                runner_image=image, google_client_enabled=google, allowed_cidrs=[f"{LOOPBACK}/32"],
                web_url=f"https://{LOOPBACK}:{web_port}", api_url=f"https://{LOOPBACK}:{api_port}")
    profile.write_text(json.dumps(data))
    deploy = [sys.executable, "-B", source / "scripts/deploy/deploy.py"]

    def invoke(cmd, *flags):
        proc = subprocess.run([*deploy, cmd, "--profile", profile, *flags], env=env, cwd=source,
                              capture_output=True, timeout=600 if cmd == "install" else 180)
        if proc.returncode:
            pytest.fail(f"Disposable server failed at {cmd}", pytrace=False)
        return json.loads(proc.stdout.splitlines()[-1])["result"]

    assert invoke("install")["status"] == "installed"
    password, secret = secrets.token_urlsafe(28), secrets.token_urlsafe(28)
    if google:
        with os.fdopen(os.open(root / "google-oauth.local.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump({"web": {"client_id": "local", "client_secret": secret,
                               "redirect_uris": [data["web_url"] + "/auth/google/callback"]}}, f)
    _init_account([*deploy, "init-admin", "--profile", profile, "--username", "owner", "--name", "시험 관리자"],
                  env, password)

    def check(phase, item, expected, *, wrong_digest=False):
        report = stage / f"{phase}.json"
        args = [sys.executable, "-ISB", ROOT / "scripts/check_cohort_restore.py", "--root", root,
                "--backup", item["archive"], "--backup-sha256", "0"*64 if wrong_digest else item["sha256"],
                "--report", report]
        proc = subprocess.run(args, cwd=stage, env=env, capture_output=True, timeout=90)
        assert report.stat().st_mode & 0o777 == 0o600
        raw = report.read_bytes()
        if any(word.encode() in raw + proc.stdout + proc.stderr for word in (
                str(stage), password, secret, item["sha256"], item["snapshot_id"], "시험 관리자", LOOPBACK)):
            pytest.fail("Private rehearsal data reached report", pytrace=False)
        result = json.loads(raw)
        assert result["code"] == expected
        assert result["ok"] is (expected == "ok")
        assert proc.returncode == (0 if result["ok"] else 2)
        assert result["restored"] is result["services_started"] is result["production_approved"] is False
        if result["ok"]:
            assert result["edition"] == ("google" if google else "standard")
        assert not list(root.glob(".check-restore-*")) and not list(root.glob(".verify-upgrade-*"))

    def tree():
        return {path: sha256(path.read_bytes()).digest() for path in
                [root / "pilot.csv", *(root / "data").rglob("*"), *backups.iterdir()] if path.is_file()}

    check_ports()
    try:
        assert all(invoke("start")["checks"].values())
        probe = backups / "dummy"
        probe.write_bytes(b"synthetic")
        probe.chmod(0o600)
        check("running", dict(archive=str(probe), sha256="1"*64, snapshot_id="private-id"), "busy")
        assert invoke("status")["running"]
    finally:
        assert not invoke("stop")["running"]
    first = invoke("backup", "--destination", backups)
    before = tree()
    check("exact", first, "ok")
    check("wrong", first, "backup_digest_mismatch", wrong_digest=True)
    assert tree() == before
    second = invoke("backup", "--destination", backups)
    before = tree()
    check("stale", first, "backup_not_latest")
    check("new", second, "ok")
    assert tree() == before
    pilot = root / "pilot.csv"
    pilot.write_bytes(pilot.read_bytes() + b"\n")
    changed = tree()
    # The installed history comparison succeeds even when pilot.csv changed.
    # The extra all-files comparison must reject that exact same archive.
    drill = subprocess.run([root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli",
                            "rehearse-restore", second["archive"], "--sha256", second["sha256"],
                            "--compare-data-root", root / "data"], cwd=root, env=env,
                           capture_output=True, timeout=90)
    assert drill.returncode == 0
    assert json.loads(drill.stdout)["result"]["offline_checks_passed"] is True
    check("settings", second, "backup_not_current")
    assert tree() == changed and not invoke("status")["running"]
    check_ports()
