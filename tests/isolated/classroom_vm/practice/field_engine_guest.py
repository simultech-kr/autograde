"""Run the two field-checker editions under a dedicated engine in the offline systemd guest."""
from hashlib import file_digest, sha256
import grp
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
import tarfile


PINS = None  # The builder inserts reviewed, fixed guest inputs, never host paths.
SERVICE = "autograde-grader.service"
CONFIG = "daemon.json"
TOOL = "Autograde-Engine-d833beb51633.pyz"
CHECKER = "Autograde-Check-ubuntu-arm64.pyz"
ARCHIVES = {edition: f"Autograde-Portal-{edition}.zip" for edition in ("standard", "google")}
FILES = ("summary.json", "verified.json", "RESULT.html")
GROUP = "autograde-engine"
RUNTIME = Path("/run/autograde-grader")
ENDPOINT = RUNTIME / "docker.sock"
DEFAULT = Path("/run/docker.sock")
HOME = Path("/home/ubuntu")
DISK = Path("/dev/vdb")
HEADER = b"Autograde field engine QA\n"
DISK_SIZE = 1 << 20
DATA = RUNTIME / "data"
CAP = 1536 << 20
IMAGE = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"


def need(condition):
    if not condition:
        raise ValueError("Guest check failed")


def signal(label):
    print("[FIELD] " + label, flush=True)


def guard():
    """Even a direct attempt to run this helper must never install on a normal host."""
    need(isinstance(PINS, dict) and set(PINS) == {SERVICE, CONFIG, TOOL, CHECKER, *ARCHIVES.values()}
         and sys.platform == "linux" and os.uname().machine == "aarch64" and os.geteuid() == 0
         and os.getppid() == 1 and Path("/proc/1/comm").read_text().strip() == "systemd"
         and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
         and "engine-unit83.service" in Path("/proc/self/cgroup").read_text()
         and Path("/run/systemd/system").is_dir() and {p.name for p in Path("/sys/class/net").iterdir()} == {"lo"}
         and 'VERSION_ID="24.04"' in Path("/etc/os-release").read_text()
         and DISK.is_block_device() and Path("/dev/vdc").is_block_device()
         and Path("/sys/class/block/vdc/ro").read_text().strip() == "1"
         and not any(os.path.lexists(p) for p in (DEFAULT, RUNTIME, "/run/docker.pid",
                 "/etc/autograde-grader", "/etc/systemd/system/" + SERVICE, *(HOME / name for name in PINS),
                 *(HOME / edition for edition in ARCHIVES))))
    with DISK.open("rb") as stream:
        need(stream.read(DISK_SIZE + 1) == HEADER.ljust(DISK_SIZE, b"\0"))
    need(Path("/dev/vda").stat().st_rdev == Path("/").stat().st_dev and
         any(line.split()[4] == "/" and " - ext4 " in line
             for line in Path("/proc/self/mountinfo").read_text().splitlines()))


def run(*args, check=True, timeout=155):
    proc = subprocess.run(args, check=check, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, cwd=HOME, timeout=timeout)
    need(len(proc.stdout) <= 65536)
    return proc


def query(*args):
    return run(*args).stdout.decode().strip()


def user(*args):
    return ("runuser", "-u", "ubuntu", "--", "env", "-i", "HOME=/home/ubuntu", "USER=ubuntu",
            "LANG=C.UTF-8", "PATH=/opt/node/bin:/usr/bin:/bin:/usr/sbin:/sbin", *args)


def install():
    """Stage by fixed name. The classroom archive is never extracted by root."""
    paths = {SERVICE: Path("/etc/systemd/system") / SERVICE, CONFIG: Path("/etc/autograde-grader") / CONFIG,
             **{name: HOME / name for name in (TOOL, CHECKER, *ARCHIVES.values())}}
    with tarfile.open("/dev/vdc", "r|") as archive:
        seen = set()
        for item in archive:
            limit = 160 if item.name == CHECKER else 34 if item.name in ARCHIVES.values() else 1
            need(item.name in paths and item.name not in seen and item.isreg() and 0 < item.size <= limit << 20)
            target = paths[item.name]
            if item.name == CONFIG:
                target.parent.mkdir(mode=0o755)
                target.parent.chmod(0o755)
            with archive.extractfile(item) as source, target.open("xb") as out:
                while chunk := source.read(1 << 20):
                    out.write(chunk)
            with target.open("rb") as out:
                need(target.stat().st_uid == target.stat().st_gid == 0 and target.stat().st_size == item.size
                     and file_digest(out, "sha256").hexdigest() == PINS[item.name])
            target.chmod(0o644)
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
    args = (["prepare", "--checker", str(HOME / CHECKER)] if expected in ("installed", "present")
            else ["probe"] if expected == "passed" else ["status"])
    result = run(*user("python3.12", "-ISB", str(HOME / TOOL), *args, "--json"), check=False)
    reply = json.loads(result.stdout)
    ok = expected in ("installed", "ready", "present", "passed")
    if reply.get("code") in {"permission", "media", "docker", "engine", "store", "configuration", "grader",
                              "storage", "platform", "account", "probe", "load", "identity", "changed", "occupied"}:
        signal("unexpected " + reply["code"])
    need(not result.stderr and result.returncode == (0 if ok else 1) and reply["ok"] is ok and reply["code"] == expected
         and reply["release"] == "d833beb51633"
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


def evidence(directory):
    need(directory.resolve(strict=True) == directory and directory.stat().st_uid == 1000
         and {item.name for item in directory.iterdir()} == set(FILES))
    hashes = {}
    for name in FILES:
        item = directory / name
        meta = item.lstat()
        need(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and meta.st_uid == 1000
             and 0 < meta.st_size <= 256 << 10)
        body = item.read_bytes()
        hashes[name] = sha256(body).hexdigest()
        if name == "summary.json":
            report = json.loads(body)
            need(report["passed"] is True and report["scratch_removed"] is True
                 and report["production_approved"] is False)
    return report, hashes


def exercise(edition):
    directory = HOME / edition
    need(not os.path.lexists(directory))
    args = ("--checker", str(HOME / CHECKER), "--archive", str(HOME / ARCHIVES[edition]), "--output", str(directory))
    signal(edition + " trial")
    for action in ("trial", "verify"):
        result = run(*user("python3.12", "-ISB", str(HOME / TOOL), action, *args), check=False, timeout=480)
        if result.returncode != 0:
            signal(f"{edition} {action} failed rc={result.returncode}")
            # Only known error identifiers, never raw output, paths, credentials or traceback messages.
            text = (result.stdout + result.stderr).decode(errors="replace")
            for frame in re.findall(r"\b[a-z][a-z_0-9]{1,58}\.py:[0-9]{1,5}\b", text)[-5:]:
                signal("frame " + frame)
            for code in ("platform", "account", "permission", "engine", "media", "docker", "storage", "probe",
                         "grader", "load", "identity", "changed", "occupied", "internal", "configuration",
                         "preflight", "RuntimeError", "AssertionError", "FileNotFoundError", "TimeoutExpired"):
                if re.search(r"\b" + code + r"\b", text):
                    signal("diagnostic " + code)
            raise ValueError("Field command failed")
        if action == "trial":
            before = evidence(directory)
    need(before == evidence(directory) and not docker("ps", "-aq"))
    need(not any(entry.name.startswith(("ag-setup-", "ag-class-")) for entry in Path("/tmp").iterdir()))
    signal(edition + " verified")
    return before


def trial():
    signal("isolated")
    run("ip", "link", "set", "lo", "up")
    install()
    pending()
    collision()
    signal("refused")
    commands = []
    reports, files = {}, {}
    run("systemctl", "start", SERVICE)
    try:
        pid, version = inspect_engine()
        signal("started")
        for code in ("needs_grader", "installed", "passed", "ready"):
            cli(code, commands)
        name = "autograde-kit-python-312-" + IMAGE[:16]
        refs = json.loads(docker("image", "inspect", name + ":offline", "--format", "{{json .RepoDigests}}"))
        need(any(prefix + name + "@sha256:" + IMAGE in refs for prefix in ("", "docker.io/library/")))
        host = query(*user("python3.12", "-ISB", str(HOME / TOOL), "run", "--", "/usr/bin/printenv", "DOCKER_HOST"))
        need(host == "unix://" + str(ENDPOINT) and not docker("ps", "-aq"))
        signal("run-confirmed")
        for edition in ARCHIVES:
            reports[edition], files[edition] = exercise(edition)
            need(show("MainPID") == str(pid) and show("NRestarts") == "0" and not os.path.lexists(DEFAULT))
    finally:
        run("systemctl", "stop", SERVICE)
    pending()
    need(not Path("/proc", str(pid)).exists() and show("Result") == "success"
         and not os.path.lexists(DEFAULT) and not os.path.lexists("/run/docker.pid"))
    signal("stopped")
    engine = dict(systemd=int(query("systemctl", "--version").split()[1]), docker=version, cpu="arm64",
                  operator_uid=1000, docker_group=False, private_mount=True, mount_type="tmpfs", mount_bytes=CAP,
                  socket_mode="0660", default_socket_preserved=True, service_start_rejected=True,
                  orphan_containers=0, runtime_removed=True, network_interfaces=["lo"], statuses=commands, run_host=host)
    data = json.dumps(dict(inputs=PINS, reports=reports, files=files, engine=engine), allow_nan=False,
                      separators=(",", ":"), sort_keys=True).encode()
    need(0 < len(data) <= DISK_SIZE - 512)
    with DISK.open("r+b") as stream:
        need(stream.read(DISK_SIZE + 1) == HEADER.ljust(DISK_SIZE, b"\0"))
        stream.seek(512)
        need(stream.write(data) == len(data))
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
        sys.exit(1)
