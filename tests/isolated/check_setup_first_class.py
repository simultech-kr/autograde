"""Run the setup helper and a synthetic first class on loopback HTTPS.

Use python3.12 -IB with an installed QA environment, local Docker with the
preloaded grader, nginx and Node.js. Only a private, new root is ever used.
The trial kits must be the pinned archives reviewed in this repository.
Pass --operations and --operations-sha256 to replace the stopped, disposable
installation at the same path and recover from its backup before resubmission.
"""
from argparse import ArgumentParser
from contextlib import contextmanager, redirect_stdout
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import sqlite3
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from scripts.portal_update import ops_release
from check_fast_classroom_upgrade import (
    COMPACT_RELEASES, compact_release, _instructor, _portal_navigation, _task_return,
    grader_for, host, local_docker, qa_timeout, verify_grader, x86_receipt,
)
from classroom_https import _certificate, _ports
from institution_capacity import _login
from institution_guard import check_ports, exclusive_rehearsal
from operations_round_trip import inspect_admin
from recovered_python_class import verify_recovered
from test_institution_outage import _loopback
from test_python_institution_install import _check_release, _course, _extract_release, _init_account, _proxy

ENDPOINTS = {"api", "api_route", "instructor_login", "instructor_portal", "next",
             "student_bootstrap", "student_portal", "web"}


def read(path, limit, expected):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= limit
            or path.resolve(strict=True) != path):
        raise ValueError("Use original local files without links.")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        body = f.read(info.st_size + 1)
    if len(body) != info.st_size or sha256(body).hexdigest() != expected:
        raise ValueError("Incorrect test input digest. Check the helper and compact edition.")
    return body


def release_for(args):
    return compact_release(getattr(args, "release", 51))


def source_fixture(stage, args, target):
    name = f"Autograde-Compact-{args.edition}-{target}.zip"
    edition = release_for(args)
    manifest = ROOT / f"docs/testing/assets/compact{getattr(args, 'release', 51)}/SHA256SUMS"
    if edition is not ops_release:
        assert sha256(manifest.read_bytes()).hexdigest() == edition.SUMS_PIN
    pin, = [line.split("  ")[0] for line in manifest.read_text().splitlines() if line.endswith("  " + name)]
    with ZipFile(BytesIO(read(args.kits / name, 160 << 20, pin))) as z:
        server = stage / "server.tar.gz"
        server.write_bytes(z.read("server.tar.gz"))
    digest = edition.ARCHIVES[args.edition]
    original = _extract_release(server, digest, stage / "expected")
    release = json.loads((original.parent / "RELEASE.json").read_bytes())
    assert release["trial"] is True and release["production_approved"] is False
    assert release.get("google_client_available", False) is (args.edition == "google")
    return original, release, pin


def browser_profile(page_path, settings, target, edition, profile, version=ops_release.VERSION):
    from playwright.sync_api import sync_playwright
    from scripts.portal_setup import page as setup_page

    content = page_path.read_bytes()
    fixed = None
    if version != ops_release.VERSION and content != setup_page.render(version):
        from scripts.build_server_delivery import Pages
        fixed = Pages(edition, target)
    assert content == setup_page.render(version, package=fixed)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        with browser.new_context(offline=True, accept_downloads=True, locale="ko-KR") as ctx:
            page = ctx.new_page()
            page.goto(page_path.absolute().as_uri())
            for selector, expected in (("#target", target), ("#edition", edition)):
                field = page.locator(selector)
                if fixed:
                    assert field.is_disabled() and field.input_value() == expected
                else:
                    field.select_option(expected)
            for field in ("install_dir", "installation_id", "web_url", "api_url", "runner_image",
                          "tls_certificate", "tls_key", "worker_count", "allowed_cidrs"):
                value = settings[field]
                page.locator("#" + field).fill("\n".join(value) if isinstance(value, list) else str(value))
            with page.expect_download(timeout=5000) as event:
                page.locator("#save").click()
            assert event.value.suggested_filename == profile.name
            event.value.save_as(profile)
            assert json.loads(profile.read_bytes()) == settings
        browser.close()
    return sha256(content).hexdigest()


def history_verified(report, snapshot):
    assert report["snapshot_id"] == snapshot
    for kind in ("identity", "seat", "submission", "assignment", "closure"):
        assert report["checks"][kind + "_history_compared"] is True


class OperationsTrial:
    """Run the verified operator tool against only the synthetic installation."""

    def __init__(self, stage, args, env):
        self.stage, self.env, self.kits = stage, env, args.kits
        self.pin = args.operations_sha256
        self.version = release_for(args).VERSION
        self.tool = stage / "Autograde-Operate.pyz"
        self.tool.write_bytes(read(args.operations, 16 << 20, self.pin))
        self.status_sequence = []

    def request(self, action, *options, ok=True, expected_code=None):
        cmd = [sys.executable, "-ISB", self.tool, action, "--kits", self.kits, "--json", *options]
        try:
            child = subprocess.run(cmd, cwd=self.stage, env=self.env, stdin=subprocess.DEVNULL,
                                   capture_output=True, timeout=qa_timeout(750))
            reply = json.loads(child.stdout)
        except (subprocess.TimeoutExpired, ValueError):
            raise RuntimeError(f"Operations {action} produced no usable report.") from None
        # Child output, local paths, snapshot IDs and account data stay private.
        code = reply.get("code") if isinstance(reply, dict) else None
        if (not isinstance(reply, dict) or child.returncode != (0 if ok else 1)
                or reply.get("ok") is not ok or reply.get("action") != action or reply.get("release") != self.version
                or expected_code is not None and code != expected_code):
            safe = code if isinstance(code, str) and re.fullmatch("[a-z_]{1,40}", code) else "unknown"
            raise RuntimeError(f"Unexpected operations {action} result (exit {child.returncode}, code {safe}).")
        return reply

    def status(self, expected):
        self.request("status", ok=expected == "ready", expected_code=expected)
        self.status_sequence.append(expected)

    def snapshot(self, vault, reference):
        backup = self.request("backup", "--destination", vault)
        sid, pin = backup["snapshot_id"], backup["sha256"]
        assert re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", sid)
        assert backup["filename"] == f"autograde-backup-{sid}.tar.gz"
        archive = vault / backup["filename"]
        assert archive.resolve(strict=True) == archive and sha256(archive.read_bytes()).hexdigest() == pin
        comparison = self.request("rehearse", "--archive", archive, "--sha256", pin,
                                  "--compare-data-root", reference)
        assert comparison["restored"] is False
        history_verified(comparison, sid)
        return archive, pin, sid

    def restore(self, root, reference, snapshot):
        archive, pin, sid = snapshot
        assert root == self.stage / "s" and reference == self.stage / "offline/data"
        assert reference.is_dir() and reference.resolve() == reference
        pilot = (root / "pilot.csv").read_bytes()

        def attempt(digest, confirm, *, ok=False):
            return self.request("restore", "--archive", archive, "--sha256", digest, "--compare-data-root",
                                reference, "--confirm", confirm, ok=ok)

        def assert_empty():
            assert not any((root / "data").iterdir())
            assert (root / "pilot.csv").read_bytes() == pilot
            assert not os.path.lexists(root / "run/supervisor.lock")

        assert_empty()
        attempt(("a" if pin[0] != "a" else "b") + pin[1:], sid)
        assert_empty()
        attempt(pin, sid[:-1] + ("a" if sid[-1] != "a" else "b"))
        assert_empty()
        restored = attempt(pin, sid, ok=True)
        assert restored["restored"] is True and restored["started"] is False
        assert restored["restored_course_count"] == 1
        history_verified(restored, sid)
        # A stale token can also fail because it expired during installation.
        # Check that the recovered DB actually revoked every outstanding session.
        assert active_sessions(reference) > 0 and active_sessions(root / "data") == 0
        attempt(pin, sid)
        assert sha256(archive.read_bytes()).hexdigest() == pin

    def receipt(self):
        assert self.status_sequence == ["stopped", "https", "ready"] * 2
        return dict(operations_sha256=self.pin, status_sequence=self.status_sequence, restored_course_count=1,
                    same_path_fresh_install=True, bad_digest_rejected=True, wrong_confirmation_rejected=True,
                    second_restore_rejected=True, replacement_backup_verified=True, previous_ide_session_revoked=True,
                    restore_history_verified=True)


def active_sessions(data):
    db = sqlite3.connect((data / "state.sqlite3").as_uri() + "?mode=ro", uri=True)
    try:
        return db.execute("SELECT count(*) FROM platform_sessions WHERE revoked_at IS NULL").fetchone()[0]
    finally:
        db.close()


def prior_ide(trial, web, api):
    """Leave a real session active in the backup, never write its credentials to disk."""
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    portal, _ = _login(demo, web, "990001", trial.pin)
    course = "/student/api/course/" + trial.course
    selected = portal.request(course)["result"]
    claim = portal.request(course + "/claims", form=dict(
        assignment_id=trial.assignment, csrf=selected["csrf"], request_id=secrets.token_hex(16)))["result"]["claim"]
    assert claim["api_url"] == api.public_base_url
    return demo["redeem"](api, claim["code"], trial.assignment)


def run_trial(stage, args):
    start = time.monotonic()
    target = host()
    image = grader_for(target)
    if args.release >= 54:
        selected = release_for(args)
        assert args.sha256 == selected.SETUP_PIN
        assert args.operations and args.operations_sha256 == selected.OPERATIONS_PIN
        if target == "macos-arm64":
            assert args.page, "Supply the installer START.html to verify its profile and live screens"
    tool = stage / "Autograde-Setup.pyz"
    tool.write_bytes(read(args.tool, 16 << 20, args.sha256))
    original, release, pin = source_fixture(stage, args, target)
    root, profile, vault = stage / "s", stage / "classroom.json", stage / "backup"
    vault.mkdir(mode=0o700)
    tls, ports = _certificate(stage), _ports(2)
    web, api = (SimpleNamespace(public_base_url=f"https://127.0.0.1:{p}", demo_tls_context=tls) for p in ports)
    settings = json.loads((original / f"config/deployment/institution-{target.split('-')[0]}.example.json").read_bytes())
    assert settings["worker_count"] == 4 and settings["course_keys"] == []
    assert settings["http_server"] == "uvicorn-asgi" and settings["instructor_assignment_languages"] == "python"
    settings.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                    runner_image=image, web_url=web.public_base_url, api_url=api.public_base_url,
                    allowed_cidrs=["127.0.0.1/32"])
    google = args.edition == "google"
    settings["google_client_enabled"] = google
    page_pin = None
    if args.page:
        page_pin = browser_profile(args.page, settings, target, args.edition, profile, release_for(args).VERSION)
    else:
        profile.write_text(json.dumps(settings))
    env = dict(PATH=os.environ["PATH"], HOME=str(stage), TMPDIR=str(stage), SSL_CERT_FILE=str(stage / "ca.pem"),
               LANG="en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8", DOCKER_HOST=local_docker(),
               PYTHONDONTWRITEBYTECODE="1", NEXT_TELEMETRY_DISABLED="1")
    operations = OperationsTrial(stage, args, env) if args.operations else None
    verify_grader(target, env, stage)

    def invoke(command, action, *, setup=False):
        child = subprocess.run(command, cwd=stage, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=qa_timeout(750))
        if child.returncode:
            # Do not log raw subprocess output, profiles, account IDs or credentials.
            raise RuntimeError(f"Trial {action} failed (exit {child.returncode}).")
        response = json.loads(child.stdout if setup else child.stdout.splitlines()[-1])
        assert response["ok"] is True, action
        return response if setup else response["result"]

    def command(action):
        return [sys.executable, "-ISB", tool, action, "--kits", args.kits, "--json"]

    for action in ("check", "install", "inspect"):
        print(f"{args.edition} · {action}", flush=True)
        result = invoke(command(action), action, setup=True)
        assert result["release"] == release_for(args).VERSION
        assert result["action"] == action
        if action == "check":
            assert not os.path.lexists(root), "Check must leave the deployment root absent"
        else:
            assert result["installed"] is (action == "install") and result["inspected"] is True
            assert result["web_build_verified"] is True

    def reject(action, code):
        child = subprocess.run(command(action), cwd=stage, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=qa_timeout(300))
        assert child.returncode == 1
        failure = json.loads(child.stdout)
        assert not failure["ok"] and not failure["installed"] and not failure["inspected"]
        assert [c["code"] for c in failure["checks"] if c["status"] == "error"] == [code]

    reject("install", "location")
    build_id = root / "source/web/.next/BUILD_ID"
    previous = build_id.read_bytes()
    try:
        build_id.write_bytes(b"synthetic-build-change")
        reject("inspect", "inspect")
    finally:
        build_id.write_bytes(previous)

    source = root / "source"
    manifest = json.loads((original / ".autograde-source-manifest.json").read_bytes())
    version = settings["installation_id"] + "-" + sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    _check_release(root, original, version, env)
    entry = [sys.executable, "-ESB", source / "scripts/deploy/deploy.py"]
    installed = root / "deployment.json"

    def run(action, *items):
        return invoke([*entry, action, "--profile", installed, *items], action)

    def provision_google():
        if not google:
            return
        callback = web.public_base_url + "/auth/google/callback"
        with (root / "google-oauth.local.json").open("x") as client:
            json.dump({"web": {"client_id": "offline", "client_secret": secrets.token_urlsafe(32),
                               "redirect_uris": [callback]}}, client)
        validation = run("check-google")
        assert validation["google_client_ready"] and validation["redirect_uri"] == callback
        assert validation["network_checked"] is False

    assert not run("status")["running"]
    provision_google()
    owner, faculty = secrets.token_urlsafe(28), secrets.token_urlsafe(28)
    _init_account([*entry, "init-admin", "--profile", installed, "--username", "owner", "--name", "시험 관리자"],
                  env, owner)
    config = _loopback(root, ports)
    routes = []

    @contextmanager
    def running():
        check_ports()
        if operations:
            operations.status("stopped")
        try:
            assert all(run("start")["checks"].values())
            if operations:
                operations.status("https")
            with _proxy(root, config, env, web):
                if operations:
                    operations.status("ready")
                health = run("check")
                for scope in ("internal", "https"):
                    assert health[scope].keys() == ENDPOINTS and all(value is True for value in health[scope].values())
                routes.append({scope: health[scope] for scope in ("internal", "https")})
                yield
        finally:
            assert run("stop")["portal_shutdown"] == "clean"
            assert not run("status")["running"]

    with running():
        trial = _course(source, root, env, web, api, owner, image)
        if operations:
            old_ide = prior_ide(trial, web, api)

    py = root / ".venv/bin/python"
    accounts = [py, "-IB", "-m", "autograde.instructor_identity_cli", "--config", root / "pilot.csv"]
    _init_account([*accounts, "create", "--username", "faculty", "--name", "담당 교수", "--role", "instructor"],
                  env, faculty)
    grant = invoke([*accounts, "grant", "--username", "faculty", "--course", trial.course], "grant")
    assert grant["action"] == "grant"
    if operations:
        snapshot = operations.snapshot(vault, root / "data")
        print(f"{args.edition} · same-path replacement", flush=True)
        # Preserve the entire original installation. The replacement starts with
        # no data, no supervisor, no account creation and its own proxy config.
        previous_root = root.rename(stage / "offline")
        fresh = invoke(command("install"), "replacement install", setup=True)
        assert fresh["installed"] and fresh["inspected"] and fresh["web_build_verified"]
        _check_release(root, original, version, env)
        assert not run("status")["running"]
        provision_google()
        config = _loopback(root, ports)
        operations.restore(root, previous_root / "data", snapshot)
        assert not run("status")["running"]
        # Restoration rotates access and marks the backup stale. Require
        # a separately verified snapshot before reopening the classroom.
        replacement_vault = stage / "replacement-backup"
        replacement_vault.mkdir(mode=0o700)
        replacement = operations.snapshot(replacement_vault, root / "data")
        assert replacement[1] != snapshot[1] and replacement[2] != snapshot[2]
    else:
        backup = run("backup", "--destination", vault)
        archive = Path(backup["archive"])
        assert archive.parent == vault and sha256(archive.read_bytes()).hexdigest() == backup["sha256"]
        comparison = invoke([py, "-IB", "-m", "autograde.operations_cli", "rehearse-restore", archive, "--sha256",
                             backup["sha256"], "--compare-data-root", root / "data"], "rehearse-restore")
        assert comparison["offline_checks_passed"] and not comparison["restored"] and not comparison["services_started"]
        assert not comparison["access_review_required"]
        history_verified(comparison, backup["snapshot_id"])

    with running():
        if operations:
            old_ide.request("/v1/accepted-assignments", expected=(401,))
        current = verify_recovered(trial, web, api, inspect_admin=inspect_admin)
        demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
        teacher, _ = _instructor(demo, web, trial, faculty, resubmission=current)
        student, csrf = _login(demo, web, "990001", trial.pin)
        navigation = _portal_navigation(root, teacher, student, trial.course, portal48=True)
        path = f"/instructor/api/v1/courses/{trial.course}/results?assignment_id={trial.assignment}"
        row, = teacher.request(path)["rows"]
        assert row["submission_id"] == current[0]
        navigation.update(_task_return(root, teacher, student, trial.course, trial.assignment, row))
        if args.release >= 54:
            from check_menu_fit_assets import check_fit_assets
            navigation["fit_assets"] = check_fit_assets(root)
        if args.page and args.release >= 52:
            from check_installed_menu import check_installed_menu
            navigation["installed_menu"] = check_installed_menu(root, web, teacher, student,
                                                               trial.course, trial.assignment,
                                                               check_access=args.release >= 53,
                                                               check_fit=args.release >= 54)
        student.request("/student/api/logout", form={"csrf": csrf})
        teacher.request("/instructor/logout", expected=(303,),
                        form={"csrf": teacher.request("/instructor/api/v1/bootstrap")["csrf"]})

    return dict(ok=True, release=release_for(args).VERSION, edition=args.edition, platform=sys.platform,
                **(x86_receipt(target) or {"target": target}),
                kit_sha256=pin, tool_sha256=args.sha256, server_sha256=release_for(args).ARCHIVES[args.edition],
                wheel_sha256=release["wheel_sha256"], routes=routes, navigation=navigation,
                check_root_absent=True, installed=True, inspected=True, admin_readiness_checked=True,
                page_sha256=page_pin, web_build_verified=True, build_change_refused=True, reinstall_refused=True,
                checked_files=result["checked_files"], checked_components=result["checked_components"],
                mfa_login=True, csv_zip_verified=True, google_local_check=google, backup_rehearsed=True,
                restored=bool(operations), clean_stops=2, portal_and_api_history=[60, 100, 60], previous_best=100,
                synthetic=True, loopback=True, docker=True, external_google_account_tested=False,
                production_approved=False, elapsed_seconds=round(time.monotonic() - start, 1),
                **(operations.receipt() if operations else {}))


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("kits", "tool", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--page", type=Path)
    parser.add_argument("--release", type=int, choices=COMPACT_RELEASES, default=51)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--operations", type=Path)
    parser.add_argument("--operations-sha256")
    parser.add_argument("--edition", required=True, choices=("standard", "google"))
    args = parser.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
            and os.getuid() == os.geteuid() != 0 and re.fullmatch(r"[a-f0-9]{64}", args.sha256)):
        parser.error("Use python3.12 -IB as an unprivileged user with the independent SHA-256.")
    args.kits, args.tool = args.kits.absolute(), args.tool.absolute()
    if (args.operations is None) != (args.operations_sha256 is None):
        parser.error("Supply the operations tool and its independent SHA-256 together.")
    if args.operations is not None:
        if not re.fullmatch(r"[a-f0-9]{64}", args.operations_sha256):
            parser.error("Supply the operations tool's independent SHA-256.")
        args.operations = args.operations.absolute()
    output = args.output.absolute()
    if (output.parent.resolve(strict=True) != output.parent or os.path.lexists(output)
            or args.kits.resolve(strict=True) != args.kits or output.is_relative_to(args.kits)):
        parser.error("Use a fresh report outside the kits and local paths without aliases.")
    os.umask(0o077)
    with exclusive_rehearsal(), TemporaryDirectory(prefix="ag-first-", dir=Path("/tmp").resolve()) as tmp:
        with redirect_stdout(sys.stderr):
            result = run_trial(Path(tmp).resolve(), args)
    with output.open("x", encoding="utf-8") as f:
        json.dump(result, f, sort_keys=True, indent=2)
        f.write("\n")
    print(json.dumps({"ok": True, "edition": args.edition, "target": result["target"]}))


if __name__ == "__main__":
    main()
