"""Controller loaded by the disposable VM after checking the input disk. Never run on a host."""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import tarfile
import time
import urllib.request

PINS = None
HOME = Path("/home/ubuntu")
ROOT = HOME / "server-standard"
CERT = HOME / "standard.pem"
UNIT = "autograde-portal@ubuntu.service"
SCRIPT = "/usr/local/lib/autograde-boot/portal_boot.py"
DISK = Path("/dev/vdb")
TEMPLATE = "autograde-portal@.service"
TOOL = ("/usr/bin/python3.12", "-ISB", SCRIPT)
DASHBOARD = "https://127.0.0.1:20010/app/student"
SETTINGS = HOME / ".autograde-boot.json"
USER = ("runuser", "-u", "ubuntu", "--", "env", "-i", "HOME=/home/ubuntu", "USER=ubuntu",
        "LANG=C.UTF-8", "PATH=/opt/node/bin:/usr/bin:/bin:/usr/sbin:/sbin")
ROUTES = dict.fromkeys(("api", "web", "api_route", "next", "instructor_portal", "student_portal",
                        "student_bootstrap", "instructor_login"), True)


def mark(text):
    print("[boot] " + text, flush=True)


def run(*args, deny=False, report=False, timeout=200):
    job = subprocess.run(args, stdin=subprocess.DEVNULL, cwd=HOME, capture_output=True, timeout=timeout)
    if bool(job.returncode) != deny:
        if report:
            print(job.stdout.decode(errors="replace")[-540:], job.stderr.decode(errors="replace")[-690:], flush=True)
        raise ValueError("Command result " + str(job.returncode))
    return job.stdout.decode().strip()


def system(*args):
    return run("systemctl", *args, report=True)


def show(key):
    return system("show", UNIT, "-p", key, "--value")


def tool(*args, deny=False):
    raw = run(*USER, *TOOL, *args, deny=deny, report=True)
    if not deny:
        return json.loads(raw)


def configure(proxy):
    result = tool("configure", "--root", ROOT, "--proxy", proxy, "--ca", CERT)
    release = "6e6e9655ee88" if "boot_candidate.py" in PINS else "08ca712571a0"
    assert result == dict(ok=True, started=False, service=UNIT, proxy=proxy, release=release)


def health(proxy):
    assert Path("/run/dbus/system_bus_socket").is_socket() == ("boot_candidate.py" in PINS)
    assert tool("check") == dict(ok=True, service=UNIT, enabled=True, docker=True, proxy=proxy,
                                 internal=ROUTES, https=ROUTES)
    assert system("is-enabled", UNIT) == "enabled" and system("is-active", UNIT) == "active"


def status_before_login():
    before = time.time()
    floor = (ROOT / 'data/state.sqlite3').stat().st_mtime
    assert floor > before
    for _ in range(150):
        if 'clock_wait' in show('StatusText'):
            break
        assert time.time() < floor
        time.sleep(.1)
    assert 'clock_wait' in show('StatusText')
    for port in (18080, 18081, 18082, 20000, 20010):
        with socket.socket() as probe:
            assert probe.connect_ex(('127.0.0.1', port)) != 0
    mark('clock-wait')
    for _ in range(130):
        if show("ActiveState") in ("active", "failed"):
            break
        time.sleep(1)
    assert system("is-enabled", UNIT) == "enabled" and system("is-active", UNIT) == "active"
    assert time.time() >= floor
    assert show("User") == "ubuntu" and show("SubState") == "running" and show("NRestarts") == "0"
    pid = int(show("MainPID"))
    assert pid > 1 and Path(f"/proc/{pid}").stat().st_uid == 1000
    assert not Path("/run/user/1000").exists() and not Path("/run/systemd/users/1000").exists()
    ctx = ssl.create_default_context(cafile=str(CERT))
    for url in (DASHBOARD, "https://127.0.0.1:20000/v1/healthz"):
        with urllib.request.urlopen(url, context=ctx, timeout=10) as response:
            assert response.status == 200 and response.geturl() == url
    mark("ready-before-login")
    return int(floor-before)


def write_input():
    # Only two fixed, pre-verified service files can go into system paths.
    targets = {TEMPLATE: Path("/etc/systemd/system") / TEMPLATE, "portal_boot.py": Path(SCRIPT)}
    Path(SCRIPT).parent.mkdir(mode=0o755)
    Path(SCRIPT).parent.chmod(0o755)
    with tarfile.open("/dev/vdc", "r|") as stream:
        seen = set()
        for item in stream:
            if item.name == "controller.py":
                continue
            assert item.isreg() and item.name in PINS and item.name not in seen and "/" not in item.name
            seen.add(item.name)
            body = stream.extractfile(item).read()
            assert sha256(body).hexdigest() == PINS[item.name]
            dest = targets.get(item.name, HOME / item.name)
            with dest.open("xb") as f:
                f.write(body)
                if item.name in targets:
                    os.fchmod(f.fileno(), 0o644)
                else:
                    os.fchown(f.fileno(), 1000, 1000)
        assert seen == set(PINS)
    system("daemon-reload")
    run("systemd-analyze", "verify", UNIT, report=True)


def lesson(phase):
    result = run(*USER, ROOT / ".venv/bin/python", "-IB", "boot_lesson.py", phase, report=True, timeout=670)
    score = {"before": 60, "after": 100}[phase]
    assert json.loads(result) == dict(phase=phase, score=score)
    mark("graded-" + str(score))


def save(phase, boot_id, delta):
    data = json.dumps(dict(clock_lag_seconds=delta, phase=phase, boot=boot_id, pid1="systemd", systemd=int(system("--version").split()[1]),
                           docker=run("docker", "version", "--format", "{{.Server.Version}}"),
                           online_users=0 if phase == 2 else None, score=60 if phase == 1 else 100),
                      sort_keys=True, separators=(",", ":")).encode()
    with DISK.open("r+b", buffering=0) as disk:
        disk.seek(phase * 8192)
        disk.write(data)
        os.fsync(disk.fileno())
    os.sync()
    mark("proof-" + sha256(data).hexdigest())


def install():
    write_input()
    mark("installing")
    if "boot_candidate.py" in PINS:
        reply = run(*USER, "/usr/bin/python3.12", "-ISB", "boot_candidate.py", timeout=1050, report=True)
        assert json.loads(reply) == {"release_id": "classroom-5e80ad682b83de91", "installed": True}
    else:
        cmd = "import sys; sys.path.insert(0,'/home/ubuntu'); import offline_install_guest as test; test.check('standard')"
        run(*USER, "/usr/bin/python3.12", "-ISB", "-c", cmd, timeout=830, report=True)
    mark("installed")
    assert not SETTINGS.exists()
    run(*TOOL, "configure", "--root", ROOT, "--proxy", "dedicated", deny=True)
    with socket.socket() as reserved:
        reserved.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        reserved.bind(("127.0.0.1", 18082))
        reserved.listen(1)
        tool("configure", "--root", ROOT, "--proxy", "dedicated", deny=True)
        assert not SETTINGS.exists() and reserved.getsockname()[1] == 18082
    configure("dedicated")
    previous = SETTINGS.read_bytes()
    tool("configure", "--root", ROOT, "--proxy", "existing", deny=True)
    assert SETTINGS.read_bytes() == previous
    mark("guarded")
    system("enable", "--now", UNIT)
    health("dedicated")
    mark("first-ready")
    lesson("before")


def second():
    delta = status_before_login()
    health("dedicated")
    lesson("after")
    # Simulate a real Next.js failure. Only a process in this service's cgroup is eligible.
    first = show("MainPID")
    group = Path("/sys/fs/cgroup" + show("ControlGroup"))
    processes = [Path("/proc") / p for p in (group / "cgroup.procs").read_text().splitlines()]
    node, = [p for p in processes if p.stat().st_uid == 1000 and (p / "exe").resolve() == Path("/opt/node/bin/node")]
    os.kill(int(node.name), 9)
    for _ in range(150):
        if show("ActiveState") == "active" and show("MainPID") != first:
            break
        time.sleep(1)
    assert show("NRestarts") == "1"
    health("dedicated")
    mark("recovered")
    system("disable", "--now", UNIT)
    assert show("ActiveState") == "inactive" and show("Result") == "success"
    assert "portal_shutdown=clean" in run("journalctl", "-b", "-u", UNIT, "--no-pager")
    mark("drained")
    # The independently started proxy must remain alive through a service change.
    command = (*USER, "/usr/bin/python3.12", "-ESB", ROOT / "source/scripts/deploy/deploy.py")
    def manual(action):
        result = run(*command, action, "--profile", ROOT / "deployment.json", report=True)
        return json.loads(result.splitlines()[-1])["result"]
    assert not manual("status")["running"]
    manual("proxy-start")
    ident = ROOT / "run/nginx.pid"
    proxy = int(ident.read_text())
    config = (ROOT / "config/nginx.conf").read_bytes()
    SETTINGS.rename(HOME / "dedicated.json")
    configure("existing")
    system("enable", "--now", UNIT)
    health("existing")
    system("disable", "--now", UNIT)
    assert show("Result") == "success" and not manual("status")["running"]
    assert (ROOT / "config/nginx.conf").read_bytes() == config and int(ident.read_text()) == proxy
    assert Path(f"/proc/{proxy}").stat().st_uid == 1000
    mark("proxy-preserved")
    assert manual("start")["checks"] == ROUTES
    check = json.loads(run(*USER, "SSL_CERT_FILE=" + str(CERT), *command[len(USER):], "check",
                           "--profile", ROOT / "deployment.json", report=True).splitlines()[-1])["result"]
    assert check["internal"] == check["https"] == ROUTES
    assert int(ident.read_text()) == proxy
    run(*USER, "nginx", "-p", str(ROOT) + "/", "-c", ROOT / "config/nginx.conf", "-s", "quit")
    assert manual("stop")["portal_shutdown"] == "clean"
    assert not manual("status")["running"] and show("UnitFileState") == "disabled"
    assert not run("docker", "ps", "-aq")
    mark("manual")
    return delta


def main():
    assert globals().get("QA_ONLY") and isinstance(PINS, dict) and os.getuid() == 0 and os.getppid() == 1
    assert "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
    assert 'VERSION_ID="24.04"' in Path("/etc/os-release").read_text()
    assert Path("/sys/class/block/vdc/ro").read_text().strip() == "1"
    os.umask(0o077)
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    phase = 2 if DISK.read_bytes()[8192] else 1
    mark("cold-" + str(phase))
    try:
        if phase == 1:
            install()
            delta = 0
        else:
            delta = second()
        save(phase, boot, delta)
    except Exception:
        print(run("journalctl", "-b", "-u", UNIT, "--no-pager")[-1450:], flush=True)
        raise


if __name__ == "__main__":
    main()
