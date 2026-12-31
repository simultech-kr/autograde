"""Runs inside a disposable Ubuntu guest, with only a loopback interface and synthetic data."""
from hashlib import sha256
import json
import os
from pathlib import Path
import pty
import secrets
import select
import subprocess
import sys
import time

HOME = Path.home()
CHECKER = HOME / "Autograde-Check-ubuntu-arm64.pyz"
PROGRAM = HOME / "Autograde-Install.pyz"
ROUTES = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                        "student_bootstrap", "student_portal", "web"), True)


def run(args, *, deny=False, synthetic_setup=False):
    p = subprocess.run([str(a) for a in args], capture_output=True, timeout=760, stdin=subprocess.DEVNULL)
    if bool(p.returncode) != deny:
        if synthetic_setup:
            print(p.stderr.decode(errors="replace")[-980:], flush=True)
        elif len(args) > 3 and str(args[2]).endswith("/deploy.py"):
            print("AG-CONTROL", args[3], p.stderr.decode(errors="replace")[-500:], flush=True)
            if args[3] == "check":
                print(p.stdout.decode(errors="replace")[-450:], flush=True)
        raise RuntimeError(f"{Path(args[0]).name} returned {p.returncode}")
    return p.stdout if not deny else p.stderr


def admin(command):
    """Exercise the two protected password prompts without echoing the generated password."""
    password = secrets.token_urlsafe(30).encode()
    pid, fd = pty.fork()
    if not pid:
        os.execv(command[0], command)
    captured = bytearray()
    prompts = ("교수자 비밀번호 (12자 이상): ".encode(), "비밀번호 다시 입력: ".encode())
    index = 0
    try:
        while select.select([fd], [], [], 25)[0]:
            try:
                block = os.read(fd, 4096)
            except OSError:
                break
            if not block:
                break
            captured.extend(block)
            if index < len(prompts) and prompts[index] in captured:
                os.write(fd, password + b"\n")
                index += 1
    finally:
        os.close(fd)
    assert os.waitpid(pid, 0)[1] == 0 and index == 2 and password not in captured
    assert b'"account_created": true' in captured


def check(edition):
    print("AG-SETUP", edition, flush=True)
    setup = HOME / f"setup-{edition}"
    root = HOME / f"server-{edition}"
    source = setup / "Autograde-Institution-Python/source"
    profile = setup / "classroom.local"
    archive = HOME / f"Autograde-Portal-{edition}.zip"
    temp = HOME / "transient"
    temp.mkdir(exist_ok=True)
    os.environ["TMPDIR"] = str(temp)

    def launcher(action, *, reject=False):
        args = [sys.executable, "-ISB", PROGRAM, action, "--checker", CHECKER, "--archive", archive]
        if action != "register-grader":
            args.extend(["--directory", setup])
        raw = run(args, deny=reject, synthetic_setup=True)
        assert not list(temp.iterdir())
        if reject:
            assert b"Traceback" not in raw
            return
        reply = json.loads(raw)
        assert (reply["ok"] and reply["temporary_removed"] and reply["edition"] == edition
                and reply["arch"] == "arm64" and not reply["service_started"] and not reply["production_approved"])
        return reply

    prepared = launcher("prepare")
    assert prepared["status"] == "prepared" and not root.exists()
    config = json.loads(profile.read_bytes())
    assert config["google_client_enabled"] == (edition == "google") and config["runner_image"] == prepared["image"]
    launcher("prepare", reject=True)
    launcher("preflight", reject=True)
    cert = HOME / (edition + ".pem")
    key = HOME / (edition + ".key")
    run(["openssl", "req", "-newkey", "rsa:2048", "-x509", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1",
         "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", key, "-out", cert])
    os.environ["SSL_CERT_FILE"] = str(cert)
    config.update(install_dir=str(root), tls_key=str(key), tls_certificate=str(cert), worker_count=2,
                  allowed_cidrs=["127.0.0.1/32"], api_url="https://127.0.0.1:20000", web_url="https://127.0.0.1:20010")
    profile.write_text(json.dumps(config))
    command = [sys.executable, "-ESB", str(source / "scripts/deploy/deploy.py")]
    options = ["--profile", str(profile)]
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    assert json.loads(run([*command, "plan", *options]))["result"]["will_change"] is False
    if edition == "standard":
        launcher("preflight", reject=True)
        assert not run(["docker", "image", "ls", "-aq"]).strip()
        assert launcher("register-grader")["status"] == "registered"
    assert launcher("preflight")["status"] == "checked" and not root.exists()
    print("AG-PREFLIGHT", edition, flush=True)
    assert launcher("install")["status"] == "installed"
    installed = (root / "installation.json").read_bytes()
    assert launcher("install")["status"] == "already-installed"
    profile.write_text(json.dumps(dict(config, worker_count=3)))
    launcher("install", reject=True)
    assert (root / "installation.json").read_bytes() == installed
    profile.write_text(json.dumps(config))
    state = json.loads(installed)
    assert state["status"] == "installed" and len(state["source_manifest"]) == 461
    print("AG-INSTALLED", edition, flush=True)
    py = root / ".venv/bin/python"
    run([py, "-IB", "-m", "pip", "check"])
    packages = json.loads(run([py, "-IB", "-c", "import importlib.metadata as m,json; "
                              "print(json.dumps([d.name.lower() for d in m.distributions()]))"]))
    assert "pytest" not in packages and ("google-auth" in packages) == (edition == "google")

    def control(action, *, reject=False):
        raw = run([*command, action, *options], deny=reject)
        if not reject:
            parsed = json.loads(raw.splitlines()[-1])
            assert parsed["ok"]
            return parsed["result"]

    assert not control("status")["running"]
    admin([*command, "init-admin", *options, "--username", "owner", "--name", "시험 관리자"])
    if edition == "google":
        control("start", reject=True)
        assert not control("status")["running"]
        with (root / "google-oauth.local.json").open("x") as dest:
            json.dump({"web": {"client_id": "offline", "client_secret": secrets.token_urlsafe(32),
                               "redirect_uris": [config["web_url"] + "/auth/google/callback"]}}, dest)
        control("check-google")

    print("AG-ADMIN", edition, flush=True)
    assert control("start")["checks"] == ROUTES
    nginx = ["nginx", "-p", str(root) + "/", "-c", str(root / "config/nginx.conf")]
    try:
        control("proxy-start")
        try:
            time.sleep(.25)
            status = control("check")
            assert status["internal"] == status["https"] == ROUTES
            control("stop")
            assert not control("status")["running"]
            assert control("start")["checks"] == ROUTES
            assert control("check")["https"] == ROUTES
        finally:
            run([*nginx, "-s", "quit"])
    finally:
        control("stop")
    assert not control("status")["running"]
    assert (root / "data/instructor-identities.sqlite3").stat().st_size > 0
    assert not list(HOME.glob("**/ag-offline-*"))
    print("AG-VERIFIED", edition, flush=True)
    return dict(edition=edition, archive_sha256=sha256(archive.read_bytes()).hexdigest(),
                release_id=state["release_id"], image=prepared["image"], checks=ROUTES, https=ROUTES,
                repeated_install=True, changed_profile_blocked=True, admin_created=True,
                google_dependency=edition == "google", synthetic_google_config=edition == "google",
                restarted=True, stopped=True, cache_removed=True, grade_tested=False)


def main():
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and os.getuid() == os.geteuid() == 1000
    assert HOME == Path.cwd() and Path("/dev/vdb").is_block_device() and Path("/dev/vdc").is_block_device()
    assert {p.name for p in Path("/sys/class/net").iterdir()} == {"lo"}
    assert not run(["docker", "ps", "-aq"]).strip() and not run(["docker", "image", "ls", "-aq"]).strip()
    results = {key: check(key) for key in ("standard", "google")}
    assert not run(["docker", "ps", "-aq"]).strip()
    run(["sha256sum", "-c", "SHA256SUMS"])
    proof = dict(operator_zip="both", ubuntu="24.04", arch="arm64", interfaces=["lo"], synthetic=True,
                 actual_google_signin=False, production_approved=False, passed=True, editions=results,
                 installer_sha256=sha256(PROGRAM.read_bytes()).hexdigest(), checker_sha256=sha256(CHECKER.read_bytes()).hexdigest())
    raw = json.dumps(proof, sort_keys=True, separators=(",", ":")).encode()
    with Path("/dev/vdb").open("r+b", buffering=0) as report:
        report.seek(1 << 20)
        report.write(raw)
        os.fsync(report.fileno())
    print("AG-REPORT", sha256(raw).hexdigest(), flush=True)


if __name__ == "__main__":
    main()
