"""PID 1's trusted helper, embedded only in a disposable, networkless storage study guest."""
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


NAMES = ("01-disk", "02-ram", "03-ram", "04-disk")
CAP = 1536 << 20
IMAGE = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
TAG = f"docker.io/library/autograde-kit-python-312-{IMAGE[:16]}@sha256:{IMAGE}"
ROOT = Path("/study81")
DISK = Path("/dev/vda")


def need(condition, why):
    if not condition:
        raise RuntimeError(why)


def output(*args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, text=True, timeout=15).strip()


def device(dev):
    return f"{os.major(dev)}:{os.minor(dev)}"


def fs_kind(path):
    return output("findmnt", "-n", "-o", "FSTYPE", "-T", path)


def empty_guest():
    need(__debug__ and sys.platform == "linux" and os.geteuid() == 0 and os.getppid() == 1
         and os.uname().machine == "aarch64" and len(os.sched_getaffinity(0)) == 8
         and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
         and Path("/proc/1/exe").resolve() == Path("/bin/bash").resolve(), "private boot")
    need(all(Path("/dev/vd" + letter).is_block_device() for letter in "abc")
         and Path("/sys/block/vdc/ro").read_text().strip() == "1"
         and os.listdir("/sys/class/net") == ["lo"] and not ROOT.exists()
         and not Path("/var/run/docker.sock").exists(), "empty isolated guest")
    need(Path("/").stat().st_dev == DISK.stat().st_rdev and fs_kind("/") == "ext4"
         and fs_kind("/tmp") == "ext4" and fs_kind("/run") == "tmpfs", "guest devices")
    need(json.loads(Path("/etc/docker/daemon.json").read_text()) ==
         {"features": {"containerd-snapshotter": True}}, "same snapshotter")


def disk_counters():
    data = Path("/sys/block/vda/stat").read_text().split()
    return int(data[6]) * 512, int(data[7])


def observe_processes(observed):
    # Inspect kernel metadata only. Never copy input files, code or command arguments.
    for item in Path("/proc").glob("[0-9]*/mountinfo"):
        try:
            lines = item.read_text().splitlines()
            if not any(" /workspace/submission " in line for line in lines):
                continue
            paths = {line.split()[4]: line for line in lines if len(line.split()) >= 10}
            if not all(p in paths for p in ("/", "/tmp", "/workspace/submission")):
                continue
            root, scratch, request = (paths[p] for p in ("/", "/tmp", "/workspace/submission"))
            if " - overlay " not in root or " - tmpfs " not in scratch:
                continue
            if "ro" not in root.split()[5].split(",") or "ro" not in request.split()[5].split(","):
                continue
            if "rw" not in scratch.split()[5].split(","):
                continue
            if request.split()[2] != device(DISK.stat().st_rdev):
                continue
            observed["case_mounts"] = True
            return
        except OSError as exc:
            # Linux may return EINVAL after the task has lost its mount
            # namespace. A disappearing row is never counted as proof.
            if exc.errno not in {errno.ENOENT, errno.ESRCH, errno.EACCES, errno.EPERM, errno.EINVAL}:
                raise


def observe(root, observed, seen):
    if not observed["database"]:
        for path in Path("/tmp").glob("ag-*/ag-setup-load/server/data/state.sqlite3"):
            try:
                if not path.is_symlink() and path.is_file() and path.stat().st_dev == DISK.stat().st_rdev:
                    observed["database"] = True
            except FileNotFoundError:
                pass
    for path in (root / "containers").glob("*/config.v2.json"):
        try:
            if re.fullmatch(r"[0-9a-f]{64}", path.parent.name) and path.is_file():
                need(path.stat().st_dev == root.stat().st_dev, "container metadata outside selected root")
                seen.add(path.parent.name)
        except FileNotFoundError:
            pass
    if not observed["case_mounts"] and seen:
        observe_processes(observed)


def shard(root, target):
    files = list(root.glob("containerd/**/blobs/sha256/" + target))
    need(len(files) == 1 and files[0].is_file() and not files[0].is_symlink()
         and files[0].stat().st_dev == root.stat().st_dev, "content store outside selected root")
    with files[0].open("rb") as stream:
        need(hashlib.file_digest(stream, "sha256").hexdigest() == target, "image content changed")
    return files[0]


def inspect_image(root):
    manifest = json.loads(shard(root, IMAGE).read_bytes())
    need(manifest["layers"], "empty image")
    size = 0
    for desc in [manifest["config"], *manifest["layers"]]:
        key = desc["digest"]
        need(re.fullmatch("sha256:[0-9a-f]{64}", key), "invalid image digest")
        blob = shard(root, key[7:])
        need(blob.stat().st_size == desc["size"], "content size")
        size += desc["size"]
    snapshots = list(root.glob("containerd/**/io.containerd.snapshotter.v1.overlayfs/snapshots/*/fs"))
    need(snapshots and all(p.stat().st_dev == root.stat().st_dev for p in snapshots), "overlay backing device")
    return size, len(snapshots)


def study(name, index):
    ram = name.endswith("ram")
    path = ROOT / name
    path.mkdir(mode=0o700)
    if ram:
        subprocess.run(["mount", "-t", "tmpfs", "-o", f"size={CAP},mode=0700,nosuid,nodev",
                        "storage-study", path], check=True)
    root = path / "docker"
    root.mkdir(mode=0o700)
    block = DISK.stat().st_rdev
    fs = fs_kind(root)
    data_dev = root.stat().st_dev
    initial = os.statvfs(root)
    need(fs == ("tmpfs" if ram else "ext4") and ((data_dev != block) == ram)
         and (not ram or initial.f_blocks * initial.f_frsize == CAP), "storage backing")
    need(os.statvfs("/tmp").f_bavail * os.statvfs("/tmp").f_frsize >= 9 << 30, "guest free disk")
    available = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines()
                         if line.startswith("MemAvailable:")))
    need(available > 5 << 20, "guest memory")
    print("ENGINE " + name, flush=True)
    args = ["dockerd", "-H", "unix:///var/run/docker.sock", "--bridge=none", "--iptables=false",
            "--ip6tables=false", "--exec-opt", "native.cgroupdriver=cgroupfs",
            "--data-root", str(root), "--exec-root", "/run/study81-" + name]
    with open("/var/log/engine-" + name, "xb") as log:
        daemon = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    try:
        for _ in range(90):
            need(daemon.poll() is None, "engine exited")
            if Path("/var/run/docker.sock").is_socket():
                try:
                    info = json.loads(output("docker", "info", "--format", "{{json .}}"))
                except (subprocess.CalledProcessError, ValueError):
                    pass
                else:
                    if info.get("ServerVersion"):
                        break
            time.sleep(1)
        else:
            raise RuntimeError("engine startup")
        need(info["DockerRootDir"] == str(root) and info["Driver"] == "overlayfs"
             and "io.containerd.snapshotter.v1" in str(info["DriverStatus"]), "snapshotter mismatch")
        need(not output("docker", "image", "ls", "-q") and not output("docker", "ps", "-aq"), "engine not empty")
        command = ["runuser", "-u", "ubuntu", "--", "env", "HOME=/home/ubuntu", "USER=ubuntu", "LANG=C.UTF-8",
                   "PATH=" + os.environ["PATH"], "STORAGE81_ROUND=" + name]
        command += ["/opt/ag-trial"] if index == 1 else ["bash", "-ec",
                    "cd /home/ubuntu && sha256sum -c SHA256SUMS && bash fast_update_trial"]
        seen = set()
        observed = dict(database=False, case_mounts=False)
        os.sync()
        start = disk_counters()
        reported = False
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, cwd="/home/ubuntu") as child:
            while child.poll() is None:
                observe(root, observed, seen)
                if not reported and all(observed.values()):
                    print("CASE MOUNTS", name, "checked", flush=True)
                    reported = True
                time.sleep(.25)
            need(child.returncode == 0, "nonzero trial")
        os.sync()
        finish = disk_counters()
        need(not output("docker", "ps", "-aq"), "containers remain")
        output("docker", "image", "inspect", "--format", "{{.Id}}", TAG)
        print("PROOF", name, fs, device(data_dev), len(seen), observed, flush=True)
        need(len(seen) > 0 and all(observed.values()), "running container and database devices")
        size, snapshots = inspect_image(root)
        final = os.statvfs(root)
        proof = dict(index=index, name=name, data_fs=fs, data_device=device(data_dev), disk_device=device(block),
                     capacity_bytes=CAP if ram else None, image_sha256=IMAGE, image_config_and_layer_bytes=size,
                     snapshots=snapshots, image_verified=True, service_database_on_disk=True, request_read_only_on_disk=True,
                     root_read_only_overlay=True, case_tmpfs=True, container_metadata_observed=len(seen),
                     snapshotter=info["Driver"], docker_version=info["ServerVersion"],
                     vda_written_bytes=finish[0] - start[0], vda_write_ms=finish[1] - start[1],
                     docker_root_bytes=int(output("du", "-sx", "-B1", root).split()[0]),
                     tmpfs_free_bytes=final.f_bavail * final.f_frsize if ram else None)
    finally:
        if daemon.poll() is None:
            daemon.terminate()
        need(daemon.wait(timeout=45) == 0, "engine shutdown")
    if ram:
        subprocess.run(["umount", path], check=True)
        need(path.stat().st_dev == block, "temporary storage still attached")
    print("MEASURE " + json.dumps(proof, separators=(",", ":"), sort_keys=True), flush=True)
    print("CLOSED " + name, flush=True)


if __name__ == "__main__":
    empty_guest()
    ROOT.mkdir(mode=0o700)
    for index, name in enumerate(NAMES, start=1):
        study(name, index)
    print("FINISHED", flush=True)
