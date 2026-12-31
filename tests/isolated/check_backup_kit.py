"""Check stopped Mac trial installs, including the packaged backup command and real closure writes.

Supply SHA-256 values from the trusted build runner. Never give this test an existing
installation. The only Docker operation made by the installer checks its local image.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
from prepare_installed_mac50 import _local_docker, _check_release, offline, IMAGE
from scripts import build_python_acceptance, maintenance_notices

LESSON = """
import sys
from autograde.course_admin import CourseAdminService
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from pathlib import Path
paths = AppPaths(Path(sys.argv[1])).ensure()
create_or_load_auth_secret(paths.platform_auth_secret)
courses = CourseAdminService(PlatformStateStore(paths.database))
if sys.argv[2] == 'archive':
    courses.set_status('come2201','archived')
"""
BASE = ROOT / "build/ops51"


def exercise(args, edition, expected, work):
    kit = offline.local(args.archive_dir / (edition + ".tar.gz"), 16 << 20)
    assert sha256(kit).hexdigest() == expected, "Unexpected trial archive"
    locks = offline._server_locks(kit)
    locks["qa-requirements.txt"] = build_python_acceptance._requirements(locks["uv.lock"])
    pack = args.media / "Autograde-Python-R10.49.18/operations/offline" / edition / "macos-arm64.zip"
    meta = offline.verify(locks, pack, work)
    assert meta["sha256"] == maintenance_notices.PACKS["R10.49.18-" + edition + "/macos-arm64"]
    with tarfile.open(fileobj=BytesIO(kit), mode="r:gz") as archive:
        assert all(m.isdir() or m.isfile() for m in archive)
        archive.extractall(work / "kit", filter="data")
    source = work / "kit/Autograde-Institution-Python/source"
    manifest = json.loads((source / ".autograde-source-manifest.json").read_bytes())
    assert "src/autograde/backup_health.py" in manifest
    target, vault = work / "s", work / "private"
    vault.mkdir(mode=0o700)
    assert len(os.fsencode(target / "run/control.sock")) <= 100
    settings = json.loads((source / "config/deployment/institution-macos.example.json").read_bytes())
    settings.update(install_dir=str(target), google_client_enabled=edition == "google",
                    web_url="https://127.0.0.1:24310", api_url="https://127.0.0.1:24300",
                    allowed_cidrs=["127.0.0.1/32"], runner_image=IMAGE,
                    tls_certificate=str(work / "unused.pem"), tls_key=str(work / "unused.key"))
    profile = work / "profile.json"
    profile.write_text(json.dumps(settings))
    env = dict(PATH=os.environ["PATH"], HOME=str(work), TMPDIR=str(work), LANG="en_US.UTF-8",
               DOCKER_HOST=_local_docker(), PYTHONDONTWRITEBYTECODE="1", **offline.exports(work))

    def call(*cmd, code=0):
        process = subprocess.run(cmd, cwd=source, env=env, capture_output=True, timeout=600)
        assert process.returncode == code, (str(cmd[2])[:50], process.returncode, process.stderr[-120:])
        return json.loads((process.stdout or process.stderr).splitlines()[-1]) if process.stdout or code else {}

    def deploy(action, *cmd, code=0):
        return call(sys.executable, "-ESB", source / "scripts/deploy/deploy.py", action, "--profile",
                    profile, *cmd, code=code)

    assert not deploy("plan")["result"]["will_change"]
    for status in ("installed", "already-installed"):
        result = deploy("install")["result"]
        assert result["status"] == status and result["started"] is False
    release = settings["installation_id"] + "-" + sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    _check_release(target, source, release, env)
    python = target / ".venv/bin/python"
    cli = (python, "-I", "-B", "-m", "autograde.operations_cli")
    data = target / "data"
    history = []

    def check_coverage(category):
        report = call(*cli, "diagnostics", "--config", target / "pilot.csv")["result"]
        assert report["backup"]["coverage"] == category
        assert ("backup_attention" in report["alerts"]) == (category != "current")
        assert all(s not in json.dumps(report) for s in [str(work), "come2201", "closure_stamp", "snapshot_id"])
        history.append(category)

    def drill(receipt, code):
        return call(*cli, "rehearse-restore", receipt["archive"], "--sha256", receipt["sha256"],
                    "--compare-data-root", data, code=code)

    call(python, "-IB", "-c", LESSON, data, "init")
    check_coverage("missing")
    initial = deploy("backup", "--destination", vault)["result"]
    check_coverage("current")
    assert not deploy("backup", "--destination", vault / "missing", code=1)["ok"]
    check_coverage("destination")
    saved = deploy("backup", "--destination", vault)["result"]
    assert initial["snapshot_id"] != saved["snapshot_id"]
    check_coverage("current")
    call(python, "-IB", "-c", LESSON, data, "archive")
    check_coverage("closure_changed")
    assert drill(saved, 1)["error"] == "restore_would_revive_data"
    latest = deploy("backup", "--destination", vault)["result"]
    check_coverage("current")
    checks = drill(latest, 0)["result"]["checks"]
    assert all(checks[k] for k in ("closure_history_compared", "external_digest_checked", "identity_history_compared"))
    return dict(archive_sha256=expected, offline_pack_sha256=meta["sha256"], source_files=len(manifest),
                coverage=history, original_restore_blocked=True, latest_rehearsal=True, repeat_installed=True,
                service_started=False, synthetic=True, production_approved=False)


def main():
    parser = ArgumentParser(allow_abbrev=False)
    for arg in ("media", "archive-dir", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--standard", required=True)
    parser.add_argument("--google", required=True)
    args = parser.parse_args()
    assert __debug__ and sys.version_info[:2] == (3, 12) and os.getuid() and offline.host() == "macos-arm64"
    os.umask(0o077)
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    assert BASE.resolve(strict=True) == BASE and not os.path.lexists(args.output)
    results = {}
    for edition in ("standard", "google"):
        with TemporaryDirectory(dir=BASE, prefix="t") as tmp:
            results[edition] = exercise(args, edition, getattr(args, edition), Path(tmp))
        print(edition, "OK", flush=True)
    with args.output.open("x") as stream:
        stream.write(json.dumps(results, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
