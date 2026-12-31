"""Verify the .7 or .9 handoff on a disposable HTTPS installation, never on campus."""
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


def test_current_field_check(request, isolated_image, monkeypatch, tmp_path):
    option = request.config.getoption
    if not (option("--rehearse-institution-install") and option("--python-editor-browser") == "chrome"
            and option("--candidate-archive") and option("--isolated-grading-runtime") == "docker"
            and os.name == "posix" and sys.version_info >= (3, 12)):
        pytest.skip("Needs a disposable installation, the archived release, Docker and Chrome")
    import test_python_institution_install as suite
    from classroom_https import LOOPBACK, ROOT, _certificate, _ports
    from portal_station_check import exercise

    handoff = runpy.run_path(str(ROOT / "scripts/build_field_handoff.py"))
    pin = option("--candidate-sha256")
    release, = (name for name, _, pins in handoff["_profiles"]() if pin in pins.values())
    candidate = Path(option("--candidate-archive"))
    pack = tmp_path / f"Autograde-Field-{release}.zip"
    metadata = handoff["build"](candidate, output=pack)
    assert metadata["release"] == release
    lab = tmp_path / "Autograde-Python-Lab.zip"
    with ZipFile(pack) as bundle:
        lab.write_bytes(bundle.read(lab.name))
    print("Field archive SHA-256", metadata["sha256"], flush=True)
    monkeypatch.setenv("AUTOGRADE_STATION_ROOM", secrets.token_hex(8))
    with tempfile.TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as tmp:
        stage = Path(tmp).resolve()
        source = suite._extract_release(candidate, pin, stage / "kit")
        root, profile = stage / "server", stage / "local.json"
        tls, ports = _certificate(stage), _ports(2)
        web, api = (SimpleNamespace(public_base_url=f"https://{LOOPBACK}:{p}", demo_tls_context=tls) for p in ports)
        host = "macos" if sys.platform == "darwin" else "ubuntu"
        values = json.loads((source / f"config/deployment/institution-{host}.example.json").read_text())
        values.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                      runner_image=isolated_image, web_url=web.public_base_url, api_url=api.public_base_url,
                      allowed_cidrs=["127.0.0.1/32"])
        profile.write_text(json.dumps(values))
        env = dict(os.environ, NEXT_TELEMETRY_DISABLED="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
                   SSL_CERT_FILE=str(stage / "ca.pem"))
        env.pop("PYTHONPATH", None)
        env.pop("VIRTUAL_ENV", None)

        def command(action, *args):
            return [sys.executable, "-B", source / "scripts/deploy/deploy.py", action, "--profile", profile, *args]

        def run(action):
            result = subprocess.run(command(action), cwd=source, env=env, capture_output=True, timeout=500)
            assert result.returncode == 0, result.stderr[-800:]
            return json.loads(result.stdout.decode().strip().splitlines()[-1])["result"]

        assert run("install")["status"] == "installed"
        suite._init_account(command("init-admin", "--username", "owner", "--name", "시험 관리자"),
                            env, secrets.token_urlsafe(28))
        conf = root / "config/nginx.conf"
        text = re.sub(r"^user [^\n]+;\n", "", conf.read_text(), flags=re.M)
        for port in ports:
            text = text.replace(f"listen {port} ssl;", f"listen 127.0.0.1:{port} ssl;")
        assert re.findall(r"^\s*listen\s+([^;]+);", text, flags=re.M) == [f"127.0.0.1:{p} ssl" for p in ports]
        conf.write_text(text)
        try:
            assert all(run("start")["checks"].values())
            with suite._proxy(root, conf, env, web):
                checks = run("check")
                assert all(len(checks[k]) == 8 and all(checks[k].values()) for k in ("internal", "https"))
                exercise(root, web, api, lab, tmp_path, rotate=True, release=metadata["release"])
                with ZipFile(pack) as bundle:
                    assert bundle.read("Autograde-Station.pyz") == (tmp_path / "station.pyz").read_bytes()
        finally:
            assert not run("stop")["running"]
