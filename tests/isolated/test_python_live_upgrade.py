"""Opt-in recovery drill for the unmodified R10.49.7 institution archives.

Run separately from the checker embedded in each release. Only the switching
commands use the standalone tool ZIP. The servers, installer, data and
operational commands under test are those of the two supplied archives.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


def _standalone_tool(root, stage):
    archive = stage / "upgrade-tool.zip"
    build = runpy.run_path(str(root / "scripts/build_python_upgrade_tool.py"))["build"]
    digest = build(archive)
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == digest
    tools = stage / "tools"
    with ZipFile(archive) as bundle:
        bundle.extractall(tools)
    assert (tools / "scripts/deploy/deploy.py").is_file()
    print("Standalone upgrade tool SHA-256", digest, flush=True)
    return tools


def test_archived_python_upgrade(request, isolated_image):
    option = request.config.getoption
    if not (option("--rehearse-institution-install") and option("--upgrade-from-archive")
            and option("--candidate-archive") and option("--isolated-grading-runtime") == "docker"
            and os.name == "posix" and sys.version_info >= (3, 12)):
        pytest.skip("Needs a dedicated host with two archived server kits and local Docker")
    import test_python_institution_install as suite
    from classroom_https import LOOPBACK, ROOT, _certificate, _ports

    releases = runpy.run_path(str(ROOT / "scripts/prepare_offline_classroom.py"))["WEB_RELEASES"]
    old_pin, new_pin = option("--upgrade-from-sha256"), option("--candidate-sha256")
    edition, = (e for e in ("standard", "google") if releases[f"R10.49.7-{e}"].kit == new_pin)
    assert old_pin == releases[f"R10.49.6-{edition}"].kit
    with tempfile.TemporaryDirectory(prefix="ag-upgrade-", dir="/tmp") as tmp:
        stage = Path(tmp).resolve()
        tools = _standalone_tool(ROOT, stage)
        old = suite._extract_release(Path(option("--upgrade-from-archive")), old_pin, stage / "old")
        new = suite._extract_release(Path(option("--candidate-archive")), new_pin, stage / "new")
        root, profile, backups = stage / "server", stage / "local.json", stage / "backups"
        backups.mkdir(mode=0o700)
        tls, ports = _certificate(stage), _ports(2)
        web, api = (SimpleNamespace(public_base_url=f"https://{LOOPBACK}:{p}", demo_tls_context=tls) for p in ports)
        host = "macos" if sys.platform == "darwin" else "ubuntu"
        values = json.loads((old / f"config/deployment/institution-{host}.example.json").read_text())
        values.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                      runner_image=isolated_image, web_url=web.public_base_url, api_url=api.public_base_url,
                      allowed_cidrs=["127.0.0.1/32"])
        profile.write_text(json.dumps(values))
        env = dict(os.environ, NEXT_TELEMETRY_DISABLED="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
                   SSL_CERT_FILE=str(stage / "ca.pem"))
        env.pop("PYTHONPATH", None)
        env.pop("VIRTUAL_ENV", None)

        def command(tool, action, *args):
            # Exclude site-packages and editable checkouts during the switch.
            flags = "-SB" if tool == tools else "-B"
            return [sys.executable, flags, tool / "scripts/deploy/deploy.py", action, "--profile", profile, *args]

        def run(tool, action, *args, denied=None):
            runtime = env if not action.startswith("rollback") else dict(
                env, DOCKER_HOST="unix:///unavailable-during-rollback", PIP_NO_INDEX="1", npm_config_offline="true")
            result = subprocess.run(command(tool, action, *args), cwd=tool, env=runtime, capture_output=True,
                                    timeout=500)
            if denied:
                assert result.returncode == 1 and denied in result.stderr.decode(), result.stderr[-500:]
                assert not (root / "run/upgrade.json").exists()
                return
            assert result.returncode == 0, result.stderr[-800:]
            return json.loads(result.stdout.decode().strip().splitlines()[-1])["result"]

        assert run(old, "install")["status"] == "installed"
        password = secrets.token_urlsafe(28)
        suite._init_account(command(old, "init-admin", "--username", "owner", "--name", "시험 관리자"), env, password)
        conf = root / "config/nginx.conf"
        text = re.sub(r"^user [^\n]+;\n", "", conf.read_text(), flags=re.M)
        for port in ports:
            text = text.replace(f"listen {port} ssl;", f"listen 127.0.0.1:{port} ssl;")
        assert re.findall(r"^\s*listen\s+([^;]+);", text, flags=re.M) == [f"127.0.0.1:{p} ssl" for p in ports]
        conf.write_text(text)
        code = old / "src/autograde/workshops/python_bicycle/instructor"
        for action, target in (("initial", old), ("upgrade", new), ("rollback", old)):
            if action != "initial":
                settings = {root / path: (root / path).read_bytes() for path in (
                    "deployment.json", "pilot.csv", "config/nginx.conf", "config/nginx-next.locations.conf")}
                args = ("--source-root", new) if action == "upgrade" else ()
                plan = run(tools, action + "-plan", *args)
                assert plan["status"] == action + "-available"
                assert not plan["will_change"] and not plan["compatibility"]["migration_required"]
                assert plan["compatibility"]["edition"] == edition
                print(plan["compatibility"]["reviewed_transition"], edition, action, flush=True)
                if action == "rollback":
                    run(tools, "upgrade-plan", "--source-root", old, denied="rollback")
                    run(tools, action, "--backup", stale["archive"], "--backup-sha256", stale["sha256"],
                        denied="backup_mismatch")
                switched = run(tools, action, *args, "--backup", snapshot["archive"],
                               "--backup-sha256", snapshot["sha256"])
                assert switched["portal_assets_verified"] and not switched["data_restored"]
                assert switched["status"] == ("upgraded" if target == new else "rolled-back")
                suite._check_release(root, target, plan["target_release"], env)
                assert not [p.name for p, data in settings.items() if p.read_bytes() != data]
                if action == "upgrade":
                    stale = run(new, "backup", "--destination", backups)
            try:
                assert all(run(target, "start")["checks"].values())
                with suite._proxy(root, conf, env, web):
                    checks = run(target, "check")
                    assert all(len(checks[k]) == 8 and all(checks[k].values()) for k in ("internal", "https"))
                    if action == "initial":
                        trial = suite._course(old, root, env, web, api, password, isolated_image)
                        records = [(trial.final, 100, trial.final_digest), (trial.first, 60, trial.first_digest)]
                        previous = (code / "solution.py").read_bytes()
                    else:
                        trial, previous = suite._exercise_changed_server(
                            trial, records, web, api, code, previous, action, None, checker=True,
                            feedback=True, student_attempts=True, progress=True, comparison=True)
            finally:
                assert not run(target, "stop")["running"]
            snapshot = run(target, "backup", "--destination", backups)
            assert snapshot["backup"] == "completed"
            replay = json.loads(subprocess.check_output([
                root / ".venv/bin/python", "-I", "-m", "autograde.operations_cli", "rehearse-restore", snapshot["archive"],
                "--sha256", snapshot["sha256"], "--compare-data-root", root / "data"], env=env, cwd=root, timeout=120))
            assert replay["ok"] and replay["result"]["offline_checks_passed"] and not replay["result"]["services_started"]
            print(action, "verified records and offline backup rehearsal", flush=True)
