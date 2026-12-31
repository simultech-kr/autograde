"""Runs only on the loopback-only source or replacement boot trial. All data are synthetic."""
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import subprocess
import sys
import tarfile


HOME = Path("/home/ubuntu")
KIT = HOME / "autograde-new"
SETUP = KIT / "classroom-setup"
PROFILE = SETUP / "classroom.local"
SOURCE = SETUP / "Autograde-Institution-Python/source"
RELEASE = "f199b2ad85c3"
EDITION = "BOARD_EDITION"
MANIFEST = "BOARD_MANIFEST"
ROOT = HOME / ("server-" + EDITION)
CERT = HOME / (EDITION + ".pem")
KEY = HOME / (EDITION + ".key")
ARCHIVE = KIT / f"Autograde-Portal-{EDITION}.zip"
RUNTIME = KIT / "Autograde-Runtime-arm64.zip"
INSTALL = KIT / "Autograde-Install.pyz"
RESTORE = HOME / f"Autograde-Restore-Setup-{RELEASE}.pyz"
PY = sys.executable


def guard():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform == "linux"
            and os.getuid() == os.geteuid() == 1000 and platform.machine() == "aarch64"
            and Path.cwd() == Path.home() == HOME and HOME.stat().st_uid == 1000
            and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
            and Path("/proc/1/comm").read_text().strip() == "systemd"
            and os.listdir("/sys/class/net") == ["lo"] and Path("/var/run/docker.sock").is_socket()
            and Path("/dev/vda").stat().st_rdev == Path("/").stat().st_dev
            and Path("/dev/vdb").is_block_device() and Path("/dev/vdc").is_block_device()
            and Path("/sys/class/block/vdc/ro").read_text().strip() == "1"
            and platform.freedesktop_os_release()["VERSION_ID"] == "24.04"
            and EDITION in ("google", "standard") and re.fullmatch("[0-9a-f]{64}", MANIFEST)):
        raise ValueError("Disposable Ubuntu VM only")


def command(args, *, deny=False):
    proc = subprocess.run(args, capture_output=True, stdin=subprocess.DEVNULL, timeout=815)
    if (proc.returncode != 0) != deny:
        # Only report a small closed set of codes, no command line, paths or credentials.
        for code in ("media", "source", "machine", "configuration", "busy", "preflight", "install", "changed",
                     "existing", "runtime"):
            if ('"error": "' + code + '"').encode() in proc.stdout:
                print("setup", code, file=sys.stderr)
        raise RuntimeError("Unexpected process exit")
    return proc.stdout


def control(action, *, deny=False):
    result = command([PY, "-ESB", ROOT / "source/scripts/deploy/deploy.py", action,
                      "--profile", ROOT / "deployment.json"], deny=deny)
    if not deny:
        reply = json.loads(result.splitlines()[-1])
        assert reply["ok"]
        return reply["result"]


def google():
    assert EDITION == "google" and json.loads((ROOT / "installation.json").read_bytes())["status"] == "installed"
    with (ROOT / "google-oauth.local.json").open("x") as f:
        json.dump(dict(web=dict(client_id="offline", client_secret=secrets.token_urlsafe(32),
                                redirect_uris=["https://127.0.0.1:20010/auth/google/callback"])), f)
    assert control("check-google")["network_checked"] is False


def install(source_pin):
    assert not any(os.path.lexists(path) for path in (KIT, CERT, KEY, ROOT))
    KIT.mkdir(mode=0o700)
    for artifact in (ARCHIVE, RUNTIME, INSTALL):
        (HOME / artifact.name).rename(artifact)
    temp = HOME / "setup-scratch"
    temp.mkdir(mode=0o700)
    os.environ["TMPDIR"] = str(temp)
    report = HOME / "receipt-input/source.json"

    def launch(action, *, restore=False, pin=source_pin, deny=False):
        args = [PY, "-ISB", RESTORE if restore else INSTALL, action,
                "--archive", ARCHIVE, "--runtime", RUNTIME]
        if action != "register-grader":
            args.extend(["--directory", SETUP])
        if restore:
            args.extend(["--source-report", report, "--source-sha256", pin])
        raw = command(args, deny=deny)
        assert not list(temp.iterdir())
        reply = json.loads(raw)
        if deny:
            assert reply["ok"] is False
            return reply["error"]
        assert reply["ok"] and reply["action"] == action and reply["edition"] == EDITION
        assert reply["offline"] and reply["arch"] == "arm64" and reply["release"] == RELEASE
        assert reply["temporary_removed"] and not reply["service_started"] and not reply["production_approved"]
        if restore:
            assert reply["source_sha256"] == source_pin and not reply["restored"]
        return reply["status"]

    assert launch("prepare") == "prepared"
    assert launch("register-grader") == "registered"
    config = json.loads(PROFILE.read_bytes())
    assert config["google_client_enabled"] == (EDITION == "google")
    config.update(install_dir=str(ROOT), worker_count=2, tls_key=str(KEY), tls_certificate=str(CERT),
                  api_url="https://127.0.0.1:20000", web_url="https://127.0.0.1:20010", allowed_cidrs=["127.0.0.1/32"])
    PROFILE.write_text(json.dumps(config))
    command(["openssl", "req", "-newkey", "rsa:2048", "-x509", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1",
             "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", KEY, "-out", CERT])
    assert launch("preflight") == "checked" and not ROOT.exists()
    if source_pin:
        report.parent.mkdir(mode=0o700)
        with tarfile.open(HOME / "transfer.tar.gz", "r:gz") as bundle:
            item = bundle.getmember("source.json")
            assert item.isreg() and 0 < item.size < 8192
            data = bundle.extractfile(item).read()
            assert sha256(data).hexdigest() == source_pin
            with report.open("xb") as out:
                out.write(data)
        assert launch("install", restore=True, pin="0"*64, deny=True) == "source" and not ROOT.exists()
        assert launch("inspect", restore=True) == "new" and not ROOT.exists()
        assert launch("install", restore=True) == "restore-pending"
        assert launch("inspect", restore=True) == "restore-pending"
        assert launch("install", restore=True, deny=True) == "existing"
        assert control("status")["restore_pending"] and not any((ROOT / "data").iterdir())
        control("start", deny=True)
        assert not any((ROOT / "data").iterdir())
    else:
        assert launch("install") == "installed"
        assert launch("install") == "already-installed"
        admin = runpy.run_path(str(HOME / "offline_install_guest.py"))["admin"]
        admin([PY, "-ESB", str(SOURCE / "scripts/deploy/deploy.py"), "init-admin", "--profile",
               str(PROFILE), "--username", "owner", "--name", "시험 관리자"])
        if EDITION == "google":
            google()
    command([ROOT / ".venv/bin/python", "-IB", "-m", "pip", "check"])
    result = json.loads((ROOT / "installation.json").read_bytes())
    assert result["status"] == ("restore-pending" if source_pin else "installed")
    assert sha256(json.dumps(result["source_manifest"], sort_keys=True).encode()).hexdigest() == MANIFEST
    assert result["release_id"] == "classroom-" + MANIFEST[:16] and not control("status")["running"]
    assert not command(["docker", "ps", "-aq"]).strip()
    temp.rmdir()
    print(json.dumps(dict(release_id=result["release_id"], installed=True)))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        guard()
        if sys.argv[1:] == ["configure-google"]:
            google()
        else:
            install(sys.argv[1] if sys.argv[1:] else None)
    except Exception as exc:
        lines, tb = [], exc.__traceback__
        while tb:
            if tb.tb_frame.f_code.co_filename == __file__:
                lines.append(str(tb.tb_lineno))
            tb = tb.tb_next
        print("Restore trial", type(exc).__name__, ",".join(lines), file=sys.stderr)
        sys.exit(1)
