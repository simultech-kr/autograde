"""Disposable ARM64 guest controller, loaded only by the private PID 1 helper."""
import grp
import hashlib
import json
import os
from pathlib import Path

from practice import storage81_guest as storage
from re import fullmatch as re_fullmatch
import socket
import stat
import subprocess
import tarfile
import threading
import time


RUN = Path("/run/autograde-grader")
SOCKET = RUN / "docker.sock"
DATA = RUN / "data"
CLIENT = RUN / "client"
CONFIG = Path("/etc/autograde-grader/daemon.json")
DOCKER = "/usr/bin/docker"
ENDPOINT = "unix://" + str(SOCKET)
DAEMON = "/usr/bin/dockerd" if Path("/usr/bin/dockerd").is_file() else "/usr/sbin/dockerd"
GROUP = "autograde-engine"
LOADER = "Autograde-Engine-R10.49.62.pyz"
CLASSROOM = "Autograde-Classroom-R10.49.62-google-ubuntu-arm64.zip"
HOME = Path("/home/ubuntu")
DEFAULT = Path("/run/docker.sock")
TOKEN = "unix://" + str(DEFAULT)
ROLE = "ubuntu"
ADMIN = (DOCKER, "--host", ENDPOINT)
CONTEXT = {"DOCKER_HOST": TOKEN, "DOCKER_CONTEXT": "default", "DOCKER_TLS_VERIFY": "1",
           "DOCKER_CERT_PATH": "/unavailable", "DOCKER_CONFIG": "/unavailable", "BUILDKIT_HOST": TOKEN}


def need(test, reason):
    if not test:
        raise RuntimeError(reason)


def emit(note):
    print(note, flush=True)


class Watch:
    """A local socket that never reads a request, kept open until every command has exited."""
    def __init__(self):
        self.done = threading.Event()
        self.count = 0
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(DEFAULT))
        DEFAULT.chmod(0o666)
        self.server.listen(16)
        self.server.settimeout(.1)
        self.key = DEFAULT.lstat()
        self.listener = threading.Thread(target=self.capture, daemon=True)
        self.listener.start()

    def capture(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except socket.timeout:
                if self.done.is_set():
                    return
            else:
                self.count += 1
                conn.close()

    def verify(self):
        need(not self.count and self.listener.is_alive()
             and os.path.samestat(self.key, DEFAULT.lstat()), "default_socket")

    def finish(self):
        self.verify()
        self.done.set()
        self.listener.join(2)
        self.server.close()
        need(not self.listener.is_alive() and not self.count, "default_socket")


def role(*args, dirty=False):
    env = dict(HOME=str(HOME), USER=ROLE, LANG="C.UTF-8", PATH=os.environ["PATH"])
    env.update(CONTEXT if dirty else {"DOCKER_HOST": ENDPOINT, "DOCKER_CONFIG": str(CLIENT)})
    return ["/usr/sbin/runuser", "-u", ROLE, "--", "/usr/bin/env", "-i",
            *(f"{k}={v}" for k, v in env.items()), *args]


def invoke(*args, sensitive=False, **kwargs):
    return subprocess.run(args, check=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL if sensitive else None, stderr=subprocess.DEVNULL, **kwargs)


def capture(*args):
    return subprocess.check_output(args, text=True, timeout=15, stdin=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL).strip()


def product(action, *codes):
    args = ["probe" if action == "probe" else "status"]
    if action == "prepare":
        args = ["prepare", "--server", str(HOME / CLASSROOM)]
    proc = subprocess.run(role("/usr/bin/python3.12", "-ISB", LOADER, *args, "--json", dirty=True),
                          stdin=subprocess.DEVNULL, cwd=HOME, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, timeout=180)
    need(len(proc.stdout) <= 1 << 16, "oversize_reply")
    reply = json.loads(proc.stdout)
    code = reply.get("code")
    if code not in codes:
        if code in ("unavailable", "needs_grader", "ready", "installed", "present", "passed",
                    "identity", "occupied", "engine", "configuration", "permission", "account", "storage",
                    "store", "probe", "grader", "changed", "media", "load", "platform", "docker", "path"):
            emit("UNEXPECTED " + action + " " + code)
        raise RuntimeError("engine_reply")
    want = code in ("ready", "installed", "present", "passed")
    need(reply.get("ok") is want and proc.returncode == int(not want)
         and reply.get("schema") == "autograde.engine.v1" and reply.get("cpu") == "arm64"
         and reply.get("release") == "R10.49.62" and reply.get("production_approved") is False, "reply_contract")
    emit("PRODUCT " + action + " " + code)
    return code


def initialize():
    # Boot guard precedes all changes. The VM has no NIC, shared files or host engine.
    storage.empty_guest()
    need(not any(os.path.lexists(p) for p in (RUN, DEFAULT, CONFIG.parent))
         and not (Path("/var/lib/docker").exists() and any(Path("/var/lib/docker").iterdir()))
         and not os.path.lexists("/run/containerd/containerd.sock"), "not_fresh")
    need(Path(DAEMON).is_file() and Path(DOCKER).is_file() and os.geteuid() == 0, "binaries")
    invoke("/usr/sbin/groupadd", "--system", GROUP)
    invoke("/usr/sbin/usermod", "-a", "-G", GROUP, ROLE)
    need(GROUP in capture("id", "-nG", ROLE).split() and "docker" not in capture("id", "-nG", ROLE).split(),
         "group")
    os.umask(0o077)
    for path, mode in ((RUN, 0o711), (CLIENT, 0o755), (DATA, 0o700), (CONFIG.parent, 0o755)):
        path.mkdir()
        path.chmod(mode)
    # Only the reviewed, read-only VM input can supply the engine configuration.
    with tarfile.open("/dev/vdc", "r|") as archive:
        entry = archive.next()
        need(entry.name == "daemon.json" and entry.isfile() and entry.size < 8192, "daemon_input")
        raw = archive.extractfile(entry).read()
    settings = json.loads(raw)
    need(settings["hosts"] == [ENDPOINT] and settings["data-root"] == str(DATA / "docker")
         and settings["exec-root"] == str(RUN / "exec") and settings["group"] == GROUP
         and settings["bridge"] == "none" and settings["iptables"] is False
         and settings["ip6tables"] is False and settings["features"]["containerd-snapshotter"] is True,
         "daemon_contract")
    with CONFIG.open("xb") as handle:
        handle.write(raw)
    CONFIG.chmod(0o644)
    invoke(DAEMON, "--validate", "--config-file=" + str(CONFIG), sensitive=True)
    invoke(*role("/bin/bash", "-ec", "umask 077;tar -xf /dev/vdc --no-same-owner;sha256sum -c SHA256SUMS"),
           cwd=HOME)
    need((HOME / "daemon.json").read_bytes() == raw, "configuration")
    Path("/study83").mkdir()
    return hashlib.sha256(raw).hexdigest()


def start_engine():
    daemon = subprocess.Popen([DAEMON, "--config-file=" + str(CONFIG)], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(90):
            need(daemon.poll() is None, "engine_exit")
            if SOCKET.is_socket():
                try:
                    info = json.loads(capture(*ADMIN, "info", "--format", "{{json .}}"))
                except (subprocess.CalledProcessError, ValueError):
                    pass
                else:
                    if info.get("ServerVersion"):
                        break
            time.sleep(.5)
        else:
            raise RuntimeError("engine_start")
        s = SOCKET.lstat()
        need(stat.S_ISSOCK(s.st_mode) and s.st_uid == 0 and s.st_gid == grp.getgrnam(GROUP).gr_gid
             and stat.S_IMODE(s.st_mode) == 0o660, "socket_owner")
        need(info["DockerRootDir"] == str(DATA/"docker") and info["Driver"] == "overlayfs"
             and "io.containerd.snapshotter.v1" in str(info["DriverStatus"]), "storage")
        need(not capture(*ADMIN, "ps", "-aq") and not capture(*ADMIN, "image", "ls", "-aq"), "not_empty")
        return daemon, info["ServerVersion"]
    except Exception:
        if daemon.poll() is None:
            daemon.terminate()
        daemon.wait(timeout=45)
        raise


def detach():
    """Only ordinary unmounts in the private guest. Refuse unexpected nested mounts."""
    prefix = str(DATA / "docker")
    nested = waited = False
    for _ in range(60):
        mounts = [line.split()[4] for line in Path("/proc/self/mountinfo").read_text().splitlines()]
        children = [path for path in mounts if path.startswith(str(DATA) + "/")]
        need(mounts.count(str(DATA)) == 1 and all(p == prefix or p.startswith(prefix + "/") for p in children),
             "nested_mount")
        nested |= bool(children)
        target = max(children, key=len) if children else str(DATA)
        need(Path(target).resolve(strict=True) == Path(target), "mount_alias")
        done = subprocess.run(["umount", "--", target], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=5)
        if done.returncode != 0:
            waited = True
            time.sleep(.5)
        elif target == str(DATA):
            need(DATA.stat().st_dev == RUN.stat().st_dev and not any(DATA.iterdir()), "mounted")
            emit("DETACHED " + ("nested" if nested else "direct") + (" retry" if waited else ""))
            return
    raise RuntimeError("busy_mount")


def release(daemon, ram, watcher, config_hash):
    if daemon.poll() is None:
        daemon.terminate()
    need(daemon.wait(timeout=45) == 0, "shutdown")
    if ram:
        product("stopped", "unavailable")
    watcher.verify()
    need(hashlib.sha256(CONFIG.read_bytes()).hexdigest() == config_hash and not any(CLIENT.iterdir()),
         "changed_config")
    detach()


def exercise(name, index, watcher, config_hash):
    ram = name.endswith("ram")
    emit("ENGINE " + name)
    if ram:
        invoke("mount", "-t", "tmpfs", "-o", f"size={storage.CAP},mode=0700,nodev,nosuid", "autograde-grader", DATA)
    else:
        blank = Path("/study83") / name
        blank.mkdir(mode=0o700)
        invoke("mount", "--bind", blank, DATA)
    root = DATA / "docker"
    initial = os.statvfs(DATA)
    block = storage.DISK.stat().st_rdev
    device = DATA.stat().st_dev
    fs = storage.fs_kind(DATA)
    need(fs == ("tmpfs" if ram else "ext4") and ((device != block) == ram)
         and (not ram or initial.f_blocks * initial.f_frsize == storage.CAP), "mount")
    need(not any(DATA.iterdir()) and stat.S_IMODE(DATA.stat().st_mode) == 0o700, "datadir")
    need(os.statvfs("/tmp").f_bavail * os.statvfs("/tmp").f_frsize >= 9 << 30, "space")
    mem = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines()
                   if line.startswith("MemAvailable:")))
    need(mem > 5 << 20, "memory")
    watcher.verify()
    daemon, version = start_engine()
    if index == 0:
        # Catch mount, identity or probe problems before making any synthetic submissions.
        try:
            if ram:
                product("empty", "needs_grader")
                product("prepare", "installed")
                product("ready", "ready")
                product("probe", "passed")
                capture(*ADMIN, "image", "inspect", "--format", "{{.Id}}", storage.TAG)
                storage.inspect_image(root)
            need(not capture(*ADMIN, "ps", "-aq"), "preflight")
            capture("du", "-sx", "-B1", root)
        finally:
            release(daemon, ram, watcher, config_hash)
        emit("CLOSED " + name)
        return
    try:
        os.sync()
        initial_io = storage.disk_counters()
        run = ["/bin/bash", "fast_update_trial", name]
        if ram:
            product("empty", "needs_grader")
            product("prepare", "installed")
            product("ready", "ready")
            run = ["/usr/bin/python3.12", "-ISB", LOADER, "run", "--", *run]
        seen = set()
        observed = dict(case_mounts=False, database=False)
        recorded = False
        with subprocess.Popen(role(*run, dirty=ram), cwd=HOME, stdin=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as child:
            while child.poll() is None:
                storage.observe(root, observed, seen)
                if not recorded and all(observed.values()):
                    emit("MOUNTS " + name)
                    recorded = True
                time.sleep(.25)
            need(child.returncode == 0, "nonzero_trial")
        os.sync()
        last_io = storage.disk_counters()
        watcher.verify()
        need(not capture(*ADMIN, "ps", "-aq") and seen and all(observed.values()), "isolation")
        capture(*ADMIN, "image", "inspect", "--format", "{{.Id}}", storage.TAG)
        size, snapshots = storage.inspect_image(root)
        final = os.statvfs(root)
        proof = dict(index=index, name=name, data_fs=fs, data_device=storage.device(device),
                     disk_device=storage.device(block), capacity_bytes=storage.CAP if ram else None,
                     image_sha256=storage.IMAGE, image_config_and_layer_bytes=size, snapshots=snapshots,
                     image_verified=True, service_database_on_disk=True, request_read_only_on_disk=True,
                     root_read_only_overlay=True, case_tmpfs=True, container_metadata_observed=len(seen),
                     snapshotter="overlayfs", docker_version=version, vda_written_bytes=last_io[0] - initial_io[0],
                     vda_write_ms=last_io[1] - initial_io[1],
                     docker_root_bytes=int(capture("du", "-sx", "-B1", root).split()[0]),
                     tmpfs_free_bytes=final.f_bavail * final.f_frsize if ram else None)
    finally:
        release(daemon, ram, watcher, config_hash)
    emit("MEASURE " + json.dumps(proof, separators=(",", ":"), sort_keys=True))
    emit("CLOSED " + name)


def main():
    config_hash = initialize()
    watcher = Watch()
    for name in ("00-disk", "00-ram"):
        exercise(name, 0, watcher, config_hash)
    for i, name in enumerate(storage.NAMES, 1):
        exercise(name, i, watcher, config_hash)
    watcher.finish()
    emit("DEFAULT CONNECTIONS 0")
    emit("FINISHED")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        name = Path(exc.cmd[0]).name
        if name in ("umount", "docker", "dockerd", "mount", "du", "runuser", "groupadd", "usermod"):
            step = name
            if name == "docker":
                step = next((v for v in ("info", "inspect", "image", "ps") if v in exc.cmd), "client")
            emit(f"STUDY STOP {step} {exc.returncode}")
        else:
            emit("STUDY STOP command")
        raise SystemExit(1) from None
    except Exception as exc:
        safe = type(exc) is RuntimeError and re_fullmatch("[a-z_]{1,40}", str(exc))
        emit("STUDY STOP " + (str(exc) if safe else type(exc).__name__))
        raise SystemExit(1) from None
