"""Prepare fresh, stopped R10.49.50 test installs with the released macOS installer.

Use the QA Python 3.12 interpreter with -IB. This needs the local, pinned ARM64
grader image, Apple Silicon, Node.js 26, npm and nginx. Only inspect Docker.
No TLS keys, login credentials, live service or external Google connection.
The two new folders are kept for a separate read-only inventory check.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from scripts import build_python_acceptance, maintenance_notices, prepare_offline_classroom as offline
from scripts.faculty_live import IMAGE
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import ux_release as release
from test_python_institution_install import _check_release


def _local_docker():
    endpoint = os.environ.get("DOCKER_HOST")
    if not endpoint or os.environ.get("DOCKER_CONTEXT"):
        endpoint = subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            text=True, timeout=10).strip()
    if not endpoint.startswith("unix:///") or not stat.S_ISSOCK(Path(endpoint[7:]).stat().st_mode):
        raise ValueError("A local Docker Unix socket is required")
    return endpoint


def _install(inputs, edition, target, scratch, endpoint):
    operator = "Autograde-Portal-" + edition + ".zip"
    data = offline.local(inputs / ("Autograde-Portal-" + release.VERSION) / operator, 16 << 20)
    if sha256(data).hexdigest() != release.OPERATORS[edition]:
        raise ValueError("Unexpected operator ZIP")
    verified_server(BytesIO(data), edition, release.ARCHIVES[edition])
    with ZipFile(BytesIO(data)) as zipped:
        locks = offline._server_locks(zipped.read(edition + ".tar.gz"))
    locks["qa-requirements.txt"] = build_python_acceptance._requirements(locks["uv.lock"])
    pack = inputs / "Autograde-Python-R10.49.18/operations/offline" / edition / "macos-arm64.zip"
    meta = offline.verify(locks, pack, scratch)
    if meta["sha256"] != maintenance_notices.PACKS["R10.49.18-" + edition + "/macos-arm64"]:
        raise ValueError("Unexpected offline dependency pack")
    env = dict(PATH=os.environ["PATH"], HOME=str(scratch), TMPDIR=str(scratch),
               LANG="en_US.UTF-8", DOCKER_HOST=endpoint, PYTHONDONTWRITEBYTECODE="1",
               **offline.exports(scratch))
    (scratch / operator).write_bytes(data)
    subprocess.run([sys.executable, "-ISB", operator, "--prepare", "kit"],
                   cwd=scratch, env=env, timeout=30, check=True)
    source = scratch / "kit/Autograde-Institution-Python/source"
    manifest = json.loads((source / ".autograde-source-manifest.json").read_bytes())
    revision = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if release.RELEASES.get(revision) != (edition, 50):
        raise ValueError("Wrong installer edition")
    settings = json.loads((source / "config/deployment/institution-macos.example.json").read_bytes())
    settings.update(install_dir=str(target), google_client_enabled=edition == "google",
                    web_url="https://127.0.0.1:24310", api_url="https://127.0.0.1:24300",
                    allowed_cidrs=["127.0.0.1/32"], runner_image=IMAGE,
                    tls_certificate=str(scratch / "unused.pem"), tls_key=str(scratch / "unused.key"))
    profile = scratch / "profile.json"
    profile.write_text(json.dumps(settings))

    def deploy(action):
        child = subprocess.run([sys.executable, "-ESB", source / "scripts/deploy/deploy.py",
                                action, "--profile", profile], env=env, cwd=source, capture_output=True, timeout=600)
        if child.returncode:
            raise RuntimeError(f"Test installation failed in {action}: {child.stderr.decode()[-512:]}")
        result = json.loads(child.stdout.splitlines()[-1])
        if not result["ok"]:
            raise RuntimeError(f"Unexpected installer response in {action}")
        return result["result"]

    if deploy("plan")["will_change"] or target.exists():
        raise ValueError("Use a new path")
    for expected in ("installed", "already-installed"):
        status = deploy("install")
        if status["status"] != expected or status["started"] is not False:
            raise ValueError("Expected a successful stopped installation")
    # deploy.release_id uses ordinary json separators, unlike the release fingerprint.
    suffix = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    _check_release(target, source, settings["installation_id"] + "-" + suffix, env)
    return dict(release=release.VERSION, edition=edition, server_sha256=release.ARCHIVES[edition],
                offline_sha256=meta["sha256"], repeat_install=True, server_wheel_checked=True,
                services_started=False, production_approved=False, credentials_created=False)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=ROOT.parent / "output")
    parser.add_argument("--edition", choices=["standard", "google", "both"], default="both")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or offline.host() != "macos-arm64" or not __debug__ or not os.getuid():
        parser.error("Use an ordinary user on macOS ARM64 with Python 3.12 and assertions enabled")
    os.umask(0o077)
    base = offline._location(ROOT / "build/installed50/mac")
    editions = ("standard", "google") if args.edition == "both" else (args.edition,)
    for edition in editions:
        target = base / edition[0]
        if os.path.lexists(target) or len(os.fsencode(target / "run/control.sock")) > 100:
            parser.error("Use a short checkout with unused build/installed50/mac/s and g paths")
    endpoint = _local_docker()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    for edition in editions:
        with TemporaryDirectory(dir=base) as working:
            result = _install(args.inputs.absolute(), edition, base / edition[0], Path(working), endpoint)
        print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
