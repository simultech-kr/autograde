"""Opt-in rehearsal of installed packages, supervisor and a built Next.js app.

Use a clean test computer without another instance on 127.0.0.1:18080–18082.
The public example origins are never contacted. No user data or host settings
are imported. The production source installer and external TLS have separate tests.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import pytest


ROOT = Path(__file__).resolve().parents[2]
ADMIN = """
from pathlib import Path
from secrets import token_urlsafe
from autograde.instructor_identity import InstructorIdentityStore

store = InstructorIdentityStore(Path.cwd() / "data/instructor-identities.sqlite3", browser_auth=True)
store.initialize()
store.create("owner", "합성 운영자", "admin", token_urlsafe(24))
store.check_ready()
"""


@pytest.mark.parametrize("transport", ["uvicorn-asgi", "builtin-pilot"])
def test_installed_portal_restarts_and_rejects_config_drift(request, monkeypatch, isolated_image, transport):
    arg = request.config.getoption("--deployment-wheel")
    if not arg or os.name != "posix":
        pytest.skip("Requires --deployment-wheel on a POSIX deployment host")
    wheel = Path(arg).resolve(strict=True)
    assert wheel.name.startswith("school_autograde-") and wheel.suffix == ".whl"
    web = Path(request.config.getoption("--classroom-next")).resolve(strict=True)
    assert (web / ".next/BUILD_ID").is_file()
    monkeypatch.syspath_prepend(str(ROOT / "scripts/deploy"))
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setenv("NEXT_TELEMETRY_DISABLED", "1")
    import deploy
    from deployment_config import RUNTIME_DIRECTORIES, render_installation, validate_profile

    platform = "macos" if sys.platform == "darwin" else "ubuntu"
    template = ROOT / "config/deployment" / f"institution-{platform}.example.json"
    profile = json.loads(template.read_text())
    deploy.check_platform(profile)
    binaries = {key: shutil.which(key) for key in ("node", "npm", "git", "docker")}
    assert all(binaries.values())
    with tempfile.TemporaryDirectory(prefix="ag-portal-", dir="/tmp") as folder:
        root = Path(folder).resolve()
        profile.update(install_dir=str(root), http_server=transport, instructor_assignment_languages="python",
                       runner_image=isolated_image)
        profile = validate_profile(profile)
        for subdir in (*RUNTIME_DIRECTORIES, "data", "source/web"):
            (root / subdir).mkdir(mode=0o700, parents=True, exist_ok=True)
        state = {"binaries": binaries, "status": "installed"}
        deploy.write_json(root / "deployment.json", profile)
        deploy.write_json(root / "installation.json", state)
        for name, contents in render_installation(profile, ROOT, root).items():
            deploy.write_private(root / name, contents)
        (root / "source/scripts/deploy").mkdir(exist_ok=True, parents=True)
        for name in ("supervisor.py", "deployment_config.py"):
            shutil.copyfile(ROOT / "scripts/deploy" / name, root / "source/scripts/deploy" / name)
        target = root / "source/web"
        for filename in ("next.config.ts", "package.json", "tsconfig.json"):
            shutil.copyfile(web / filename, target / filename)
        shutil.copytree(web / ".next", target / ".next", ignore=shutil.ignore_patterns("cache"))
        (target / "node_modules").symlink_to(web / "node_modules", target_is_directory=True)

        py = root / ".venv/bin/python"
        extra = "[server]" if transport == "uvicorn-asgi" else ""
        for command in (
            ["uv", "venv", "--offline", "--python", sys.executable, root / ".venv"],
            ["uv", "pip", "install", "--offline", "--python", py, str(wheel) + extra],
            ["uv", "pip", "check", "--python", py],
            [py, "-I", "-c", deploy.WORKSHOP_CHECK],
            [py, "-I", "-c", ADMIN],
        ):
            subprocess.run(command, cwd=root, check=True, timeout=90)
        asgi = transport == "uvicorn-asgi"
        durations = []
        try:
            for _ in range(2):
                start = time.monotonic()
                result = deploy.start(profile, root, state)
                assert result["running"] and len(result["checks"]) == 8 and all(result["checks"].values())
                assert result["checks"]["api_route"]
                assert deploy.status(root)["http_server"] == transport
                running = time.monotonic()
                assert not deploy.stop(root, asgi=asgi)["running"]
                durations.append([round(running - start, 3), round(time.monotonic() - running, 3)])
            assert not deploy.status(root)["running"]
            assert transport in (root / "logs/portal.log").read_text()
            csv = root / "pilot.csv"
            wrong = "builtin-pilot" if asgi else "uvicorn-asgi"
            csv.write_text(csv.read_text().replace("http_server," + transport, "http_server," + wrong))
            with pytest.raises(RuntimeError, match="failed"):
                deploy.start(profile, root, state)
            assert not deploy.status(root)["running"]
        finally:
            if deploy.status(root)["running"]:
                deploy.stop(root, asgi=asgi)
        print("Installed portal", json.dumps({"http_server": transport, "start_stop_seconds": durations,
                                              "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}))
