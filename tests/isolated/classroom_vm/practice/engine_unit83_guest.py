"""Runs only in the one-use, offline ARM64 guest under its own PID 1."""
from hashlib import sha256
import grp
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tarfile


PINS = None  # The builder inserts reviewed, fixed guest inputs, never host paths.
SERVICE = "autograde-grader.service"
CONFIG = "daemon.json"
TOOL = "Autograde-Engine-R10.49.62.pyz"
CLASSROOM = "Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip"
GROUP = "autograde-engine"
RUNTIME = Path("/run/autograde-grader")
ENDPOINT = RUNTIME / "docker.sock"
DEFAULT = Path("/run/docker.sock")
HOME = Path("/home/ubuntu")
DISK = Path("/dev/vdb")
HEADER = b"Autograde engine QA 83 only\n"
DATA = RUNTIME / "data"
CAP = 1536 << 20
IMAGE = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"


def need(condition):
    if not condition:
        raise ValueError("Guest check failed")


def signal(label):
    print("[UNIT83] " + label, flush=True)


def guard():
    """Even a direct attempt to run this helper must never install on a normal host."""
    need(isinstance(PINS, dict) and set(PINS) == {SERVICE, CONFIG, TOOL, CLASSROOM}
         and sys.platform == "linux" and os.uname().machine == "aarch64" and os.geteuid() == 0
         and os.getppid() == 1 and Path("/proc/1/comm").read_text().strip() == "systemd"
         and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
         and "engine-unit83.service" in Path("/proc/self/cgroup").read_text()
         and Path("/run/systemd/system").is_dir() and {p.name for p in Path("/sys/class/net").iterdir()} == {"lo"}
         and 'VERSION_ID="24.04"' in Path("/etc/os-release").read_text()
         and DISK.is_block_device() and Path("/dev/vdc").is_block_device()
         and Path("/sys/class/block/vdc/ro").read_text().strip() == "1"
         and not any(os.path.lexists(p) for p in (DEFAULT, RUNTIME, "/run/docker.pid",
                 "/etc/autograde-grader", "/etc/systemd/system/" + SERVICE, HOME / TOOL, HOME / CLASSROOM)))
    with DISK.open("rb") as stream:
        need(stream.read(65537) == HEADER.ljust(65536, b"\0"))
    need(Path("/dev/vda").stat().st_rdev == Path("/").stat().st_dev and
         any(line.split()[4] == "/" and " - ext4 " in line
             for line in Path("/proc/self/mountinfo").read_text().splitlines()))


def run(*args, check=True):
    proc = subprocess.run(args, check=check, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, cwd=HOME, timeout=155)
    need(len(proc.stdout) <= 65536)
    return proc


def query(*args):
    return run(*args).stdout.decode().strip()


def user(*args):
    return ("runuser", "-u", "ubuntu", "--", "env", "-i", "HOME=/home/ubuntu", "USER=ubuntu",
            "LANG=C.UTF-8", "PATH=/opt/node/bin:/usr/bin:/bin", *args)


def install():
    """Stage by fixed name. The classroom archive is never extracted by root."""
    paths = {SERVICE: Path("/etc/systemd/system") / SERVICE, CONFIG: Path("/etc/autograde-grader") / CONFIG,
             TOOL: HOME / TOOL, CLASSROOM: HOME / CLASSROOM}
    with tarfile.open("/dev/vdc", "r|") as archive:
        seen = set()
        for item in archive:
            need(item.name in paths and item.name not in seen and item.isreg()
                 and 0 < item.size <= (162 << 20 if item.name == CLASSROOM else 1 << 20))
            body = archive.extractfile(item).read()
            need(sha256(body).hexdigest() == PINS[item.name])
            target = paths[item.name]
            if item.name == CONFIG:
                target.parent.mkdir(mode=0o755)
                target.parent.chmod(0o755)
            with target.open("xb") as out:
                out.write(body)
            target.chmod(0o644)
            need(target.stat().st_uid == target.stat().st_gid == 0 and sha256(target.read_bytes()).hexdigest() == PINS[item.name])
            seen.add(item.name)
    need(seen == set(paths))
    run("groupadd", "--system", GROUP)
    run("usermod", "-G", GROUP, "ubuntu")
    need(query(*user("id", "-u")) == "1000" and set(query(*user("id", "-Gn")).split()) == {"ubuntu", GROUP})
    run("systemctl", "daemon-reload")
    need(show("FragmentPath") == str(paths[SERVICE]) and show("LoadState") == "loaded")


def show(key):
    return query("systemctl", "show", SERVICE, "--property", key, "--value")


def pending():
    need(show("ActiveState") == "inactive" and show("MainPID") == "0" and not os.path.lexists(RUNTIME))
    need(not any(Path(line.split()[4]).is_relative_to(RUNTIME)
                 for line in Path("/proc/self/mountinfo").read_text().splitlines()))


def collision():
    """An actual listening default Unix socket must survive a rejected start."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(DEFAULT))
        listener.listen(1)
        marker = DEFAULT.lstat()
        result = run("systemctl", "start", SERVICE, check=False)
        need(result.returncode != 0 and show("AssertResult") == "no" and os.path.samestat(DEFAULT.lstat(), marker))
        pending()
        listener.setblocking(False)
        try:
            client, _ = listener.accept()
        except BlockingIOError:
            pass
        else:
            client.close()
            raise ValueError("Default engine contacted")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as check:
            check.settimeout(2)
            check.connect(str(DEFAULT))
            peer, _ = listener.accept()
            peer.close()
    need(os.path.samestat(DEFAULT.lstat(), marker))
    DEFAULT.unlink()


def cli(expected, commands):
    args = (["prepare", "--server", str(HOME / CLASSROOM)] if expected in ("installed", "present")
            else ["probe"] if expected == "passed" else ["status"])
    result = run(*user("python3.12", "-ISB", str(HOME / TOOL), *args, "--json"), check=False)
    reply = json.loads(result.stdout)
    ok = expected in ("installed", "ready", "present", "passed")
    if reply.get("code") in {"permission", "media", "docker", "engine", "store", "configuration", "grader",
                              "storage", "platform", "account", "probe", "load", "identity", "changed", "occupied"}:
        signal("unexpected " + reply["code"])
    need(not result.stderr and result.returncode == (0 if ok else 1) and reply["ok"] is ok and reply["code"] == expected
         and reply["schema"] == "autograde.engine.v1" and reply["release"] == "R10.49.62"
         and reply["cpu"] == "arm64" and reply["production_approved"] is False)
    commands.append(expected)
    signal(expected)


def docker(*args):
    return query(*user("docker", "--host", "unix://" + str(ENDPOINT), *args))


def inspect_engine():
    pid = int(show("MainPID"))
    need(pid > 1 and show("ActiveState") == "active" and show("Result") == "success"
         and show("Type") == "notify" and show("NRestarts") == "0"
         and not os.path.lexists(DEFAULT) and not os.path.lexists("/run/docker.pid"))
    proc = Path("/proc") / str(pid)
    need((proc / "exe").resolve(strict=True) == Path("/usr/bin/dockerd")
         and (proc / "ns/mnt").stat().st_ino != Path("/proc/self/ns/mnt").stat().st_ino)
    rows = [r.split() for r in (proc / "mountinfo").read_text().splitlines() if r.split()[4] == str(DATA)]
    need(len(rows) == 1 and "tmpfs" == rows[0][rows[0].index("-") + 1]
         and set(rows[0][5].split(",")) >= {"rw", "nosuid", "nodev"})
    private = proc / "root" / DATA.relative_to("/")
    fs = os.statvfs(private)
    need(fs.f_blocks * fs.f_frsize == CAP and stat.S_IMODE(private.stat().st_mode) == 0o700
         and (private / "docker/containerd/daemon").is_dir() and not (DATA / "docker").exists())
    need(RUNTIME.stat().st_uid == 0 and stat.S_IMODE(RUNTIME.stat().st_mode) == 0o711)
    meta = ENDPOINT.lstat()
    need(stat.S_ISSOCK(meta.st_mode) and meta.st_uid == 0 and meta.st_gid == grp.getgrnam(GROUP).gr_gid
         and stat.S_IMODE(meta.st_mode) == 0o660)
    info = json.loads(docker("info", "--format", "{{json .}}"))
    need(info["DockerRootDir"] == str(DATA / "docker") and info["Driver"] == "overlayfs"
         and "io.containerd.snapshotter.v1" in str(info["DriverStatus"])
         and not docker("image", "ls", "-aq") and not docker("ps", "-aq"))
    return pid, info["ServerVersion"]


def trial():
    signal("isolated")
    install()
    pending()
    commands = []
    cli("unavailable", commands)
    collision()
    signal("refused")
    versions = []
    for _ in (1, 2):
        run("systemctl", "start", SERVICE)
        pid, version = inspect_engine()
        versions.append(version)
        signal("started")
        cli("needs_grader", commands)
        cli("installed", commands)
        cli("ready", commands)
        cli("passed", commands)
        cli("present", commands)
        name = "autograde-kit-python-312-" + IMAGE[:16]
        refs = json.loads(query(*user("python3.12", "-ISB", str(HOME / TOOL), "run", "--", "/usr/bin/docker",
                                    "image", "inspect", name + ":offline", "--format", "{{json .RepoDigests}}")))
        need(any(prefix + name + "@sha256:" + IMAGE in refs for prefix in ("", "docker.io/library/"))
             and not docker("ps", "-aq"))
        probe = ("import os,shutil,subprocess; "
                 "assert os.environ['PATH'].split(':')[:2]==['/opt/node/bin','/usr/bin']; "
                 "assert shutil.which('docker')=='/usr/bin/docker' and shutil.which('node')=='/opt/node/bin/node'; "
                 "print(subprocess.check_output(['node','--version'],text=True).strip())")
        need(query(*user("python3.12", "-ISB", str(HOME / TOOL), "run", "--", "/usr/bin/python3.12",
                         "-ISB", "-c", probe)) == "v26.15.1")
        signal("run-confirmed")
        run("systemctl", "stop", SERVICE)
        pending()
        need(not Path("/proc", str(pid)).exists() and show("Result") == "success")
        signal("stopped")
        cli("unavailable", commands)
    need(versions[0] == versions[1] and not os.path.lexists(DEFAULT))
    data = json.dumps(dict(inputs=PINS, systemd=int(query("systemctl", "--version").split()[1]),
                           pid1="systemd", os="Ubuntu 24.04", cpu="arm64", operator_uid=1000, docker_group=False,
                           dedicated_group=GROUP, socket_mode="0660", default_socket_contacted=False,
                           default_socket_preserved=True, service_start_rejected=True, private_mount=True,
                           containerd_private=True, mount_type="tmpfs", mount_bytes=CAP, mount_mode="0700",
                           mount_flags=["rw", "nosuid", "nodev"], runtime_mode="0711", docker=versions[0],
                           image_sha256=IMAGE, starts=2, empty_at_each_start=True, runtime_removed_after_both_stops=True,
                           statuses=commands, run_commands=4, synthetic_read_only_probes=2, orphan_containers=0,
                           operator_path_preserved=True, selected_node="v26.15.1", residual_mounts=0,
                           network_interfaces=["lo"]),
                      separators=(",", ":"), sort_keys=True).encode()
    need(0 < len(data) < 8192)
    with DISK.open("r+b") as stream:
        stream.seek(512)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    signal("receipt " + sha256(data).hexdigest())


if __name__ == "__main__":
    os.umask(0o077)
    try:
        guard()
        trial()
    except Exception as error:
        frame = error.__traceback__
        while frame and frame.tb_next and frame.tb_next.tb_frame.f_code.co_filename == __file__:
            frame = frame.tb_next
        signal(f"failed {type(error).__name__} line {frame.tb_lineno}")
        if isinstance(error, subprocess.CalledProcessError) and error.cmd[0:2] == ("systemctl", "start"):
            log = query("journalctl", "-b", "-u", SERVICE, "--no-pager", "-n", "24")
            for pattern in ("ExecStartPre", "ExecStartPost", "Failed", "error", "mount", "containerd",
                            "permission denied", "assertion", "unrecognized", "invalid", "not found"):
                if pattern.lower() in log.lower():
                    signal("journal " + pattern)
        sys.exit(1)
