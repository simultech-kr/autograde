"""Exercise pinned evaluation inputs on a disposable loopback host, never an existing installation.

Requires Python 3.12 + test extras, local nginx, Node.js, Git, a local Linux Docker
engine with the pinned test grader, and a matching offline pip/npm cache.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from scripts import build_quiz_recovery_institution as recipe
from scripts.faculty_live import IMAGE
from classroom_https import _certificate, _ports
from recovered_python_class import verify_recovered
from test_institution_outage import _loopback
from test_python_institution_install import _course, _extract_release, _init_account, _proxy


def exercise(stage, args):
    if args.candidate_sha256:
        digest = args.candidate_sha256
        version = 'portal-trial-' + digest[:12]
    elif args.target == 46:
        from scripts import build_fast_classroom as candidate
    else:
        candidate = recipe
    started = time.monotonic()
    if not args.candidate_sha256:
        digest, version = candidate.ARCHIVES[args.edition], candidate.VERSION
    source = _extract_release(args.server / (args.edition + ".tar.gz"), digest, stage / "kit")
    release = json.loads((source.parent / "RELEASE.json").read_bytes())
    assert release["trial"] is True and release["production_approved"] is False
    assert release.get("google_client_available", False) is (args.edition == 'google')
    if not args.candidate_sha256:
        assert release["modified"] is False
    else:
        assert type(release["modified"]) is bool
        assert b'def task_groups(' in (source / 'src/autograde/instructor_navigation.py').read_bytes()
    host = "macos" if sys.platform == "darwin" else "ubuntu"
    tls, ports = _certificate(stage), _ports(2)
    web, api = (SimpleNamespace(public_base_url=f"https://127.0.0.1:{p}", demo_tls_context=tls) for p in ports)
    settings = json.loads((source / f"config/deployment/institution-{host}.example.json").read_bytes())
    assert settings["http_server"] == "uvicorn-asgi"
    root, profile, vault = stage / "server", stage / "profile.json", stage / "backup"
    settings.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                    runner_image=IMAGE, web_url=web.public_base_url, api_url=api.public_base_url,
                    allowed_cidrs=["127.0.0.1/32"])
    profile.write_text(json.dumps(settings))
    vault.mkdir()
    cache = args.offline
    shutil.copytree(cache / "npm/_cacache", stage / "npm/_cacache")
    env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "LC_ALL", "USER", "TMPDIR") if k in os.environ}
    env.update(SSL_CERT_FILE=str(stage / "ca.pem"), PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1", PIP_FIND_LINKS=(cache / "wheels").as_uri(),
               npm_config_cache=str(stage / "npm"), npm_config_offline="true", NEXT_TELEMETRY_DISABLED="1",
               npm_config_userconfig=os.devnull, PYTHONDONTWRITEBYTECODE="1")
    command = [sys.executable, "-B", source / "scripts/deploy/deploy.py"]
    ops = [root / ".venv/bin/python", "-I", "-m", "autograde.operations_cli"]

    def run(*items, operations=False, denied=None):
        argv = [*ops, *items] if operations else [*command, *items, "--profile", profile]
        child = subprocess.run(argv, cwd=source, env=env, capture_output=True, timeout=550)
        if denied:
            assert child.returncode == 1 and denied in json.loads(child.stderr)["message"], denied
            return
        if child.returncode:
            raise RuntimeError(f"{items[0]} failed: {child.stderr.decode('utf8', 'replace')[-450:]}")
        response = json.loads(child.stdout.splitlines()[-1])
        assert response["ok"]
        return response["result"]

    routes = []

    @contextmanager
    def service():
        if args.edition == "google":
            # Check both installed environments, without importing a client file or contacting Google.
            subprocess.run([root / ".venv/bin/python", "-IB", "-c",
                            "import google.auth.transport.requests, google.oauth2.id_token"],
                           check=True, cwd=root, env=env, timeout=30)
        config = _loopback(root, ports)
        try:
            assert all(run("start")["checks"].values())
            with _proxy(root, config, env, web):
                health = run("check")
                assert all(len(health[key]) == 8 and all(health[key].values()) for key in ("internal", "https"))
                routes.append({key: health[key] for key in ("internal", "https")})
                print("All internal and HTTPS checks passed", file=sys.stderr, flush=True)
                yield
        finally:
            assert run("stop")["portal_shutdown"] == "clean"
            assert not run("status")["running"]

    assert not run("plan")["will_change"] and not root.exists()
    assert run("install")["status"] == "installed"
    assert run("install")["status"] == "already-installed"
    password = secrets.token_urlsafe(28)
    _init_account([*command, "init-admin", "--profile", profile, "--username", "owner", "--name", "시험 관리자"],
                  env, password)
    with service():
        trial = _course(source, root, env, web, api, password, IMAGE)

    snapshot = run("backup", "--destination", vault)
    archive, pin = Path(snapshot["archive"]), snapshot["sha256"]
    assert archive.parent == vault and hashlib.sha256(archive.read_bytes()).hexdigest() == pin
    ledger = vault / "closure.json"
    issued = run("export-closure-history", "--config", root / "pilot.csv", "--output", ledger, operations=True)
    assert hashlib.sha256(ledger.read_bytes()).hexdigest() == issued["sha256"]
    checked = run("verify-backup", archive, "--sha256", pin, operations=True)
    assert checked["snapshot_id"] == snapshot["snapshot_id"] and not checked["checks"]["assignment_history_compared"]
    print("Initial course backed up. Installing replacement", file=sys.stderr, flush=True)
    prior = stage / "offline"
    root.rename(prior)
    assert run("install")["status"] == "installed"
    comparison = ["--compare-data-root", prior / "data"]
    history = ["--closure-history", ledger, "--closure-sha256", issued["sha256"]]
    rehearsal = ["rehearse-restore", archive, "--sha256", pin]
    historical = run(*rehearsal, *history, operations=True)
    assert historical["access_review_required"] and historical["checks"]["closure_history_compared"]
    assert not historical["checks"]["assignment_history_compared"]
    full = run(*rehearsal, *comparison, operations=True)
    assert full["offline_checks_passed"] and not full["restored"] and not full["services_started"]
    assert full["snapshot_id"] == snapshot["snapshot_id"] and not full["access_review_required"]
    for field in ("submission", "seat", "closure", "identity", "assignment"):
        assert full["checks"][field + "_history_compared"]
    restore = ["restore", "--archive", archive, "--sha256"]
    bad = ("a" if pin[0] != "a" else "b") + pin[1:]
    original = (root / "pilot.csv").read_bytes()
    run(*restore, bad, *comparison, denied="backup_digest_mismatch")
    run(*restore, pin, *history, denied="access_review_required")
    run(*restore, pin, *history, "--confirm-access-review", "wrong", denied="access_review_mismatch")
    assert not any((root / "data").iterdir()) and original == (root / "pilot.csv").read_bytes()
    result = run(*restore, pin, *comparison)
    assert result["restored"] and not result["started"] and not run("status")["running"]
    assert result["restored_course_count"] == 1 and result["release_id"] == checked["release_id"]
    assert result["checks"] == full["checks"] and result["snapshot_id"] == snapshot["snapshot_id"]
    run(*restore, pin, *comparison, denied="새 서버")
    with service():
        verify_recovered(trial, web, api)
    return dict(ok=True, edition=args.edition, release=version, sha256=digest, platform=sys.platform,
                modified=release["modified"], manifest_sha256=release["manifest_sha256"],
                google_imports_checked=args.edition == "google",
                release_id=result["release_id"], wheel_sha256=release["wheel_sha256"], checks=result["checks"],
                closure_only_requires_review=True, archive_only_compared_assignment_history=False,
                bad_digest_rejected=True, missing_and_invalid_review_rejected=True, second_restore_rejected=True,
                same_path_fresh_install=True, mfa_login_after_restore=True, portal_and_api_history=[60, 100, 60],
                previous_best_after_recovery=100, routes=routes, clean_stops=2, grader=IMAGE,
                synthetic=True, docker=True, loopback=True, external_google_account_tested=False,
                production_approved=False, elapsed_seconds=round(time.monotonic() - started, 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", required=True, choices=recipe.ARCHIVES)
    release = parser.add_mutually_exclusive_group()
    release.add_argument("--target", type=int, choices=(45, 46))
    release.add_argument("--candidate-sha256", help="Separate trusted digest of a locally built portal trial")
    parser.add_argument("--server", required=True, type=Path)
    parser.add_argument("--offline", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__ or sys.version_info[:2] != (3, 12) or os.geteuid() == 0:
        parser.error("Use Python 3.12 with assertions enabled as an unprivileged user")
    if args.candidate_sha256 is not None and (len(args.candidate_sha256) != 64 or
            not set(args.candidate_sha256) <= set("0123456789abcdef")):
        parser.error("Expected an independent lowercase SHA-256 for the trial")
    for path in (args.server, args.offline):
        if path != path.resolve(strict=True):
            parser.error("Absolute paths without aliases are required")
    os.umask(0o077)
    for port in (18080, 18081, 18082):
        with socket.socket() as probe:
            # Match the deployer's restart guard. TIME_WAIT is not a live listener.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", port))
    with TemporaryDirectory(prefix="ag-replace-", dir="/tmp") as tmp:
        from contextlib import redirect_stdout
        with redirect_stdout(sys.stderr):
            report = exercise(Path(tmp).resolve(), args)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
