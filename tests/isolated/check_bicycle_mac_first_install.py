"""Run the distributed controller in a clean, private QA VM. Never use a classroom engine."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
from time import monotonic

DOCKER = Path("/Applications/Docker.app/Contents/Resources/bin/docker")
DIGEST = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
NAME = "autograde-kit-python-312-" + DIGEST[:16]
TAG = NAME + ":offline"
PIN = NAME + "@sha256:" + DIGEST


def require(value, message):
    if not value:
        raise ValueError(message)


def safe_location(root):
    require(platform.system() == "Darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0,
            "Run on an Apple Silicon test host without elevation")
    require(root.parent == Path("/private/tmp") and re.fullmatch(r"ag74\.[a-zA-Z0-9]{6}", root.name),
            "Use the test VM created by bicycle_vm/prepare.sh")
    for path in (root, root / "home", root / "shared", root / "unshared", root / "vm", root / "docker.sock"):
        require(path.resolve(strict=True) == path and path.stat().st_uid == os.getuid()
                and not path.stat().st_mode & 0o077, "Private QA paths required")
        require(stat.S_ISSOCK(path.stat().st_mode) if path.name == "docker.sock" else path.is_dir(),
                "Unexpected test path type")
    for leaf in ("home", "shared", "unshared"):
        require(not any((root / leaf).iterdir()), "A fresh disposable home and empty temporary folders are required")


def verify(archive, expected, root, *, shared_first=False):
    safe_location(root)
    require(not archive.is_symlink() and archive.is_file() and re.fullmatch("[0-9a-f]{64}", expected),
            "Supply the local package and the trusted digest")
    with archive.open('rb') as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == expected, "The archive has changed")
    home, shared, hidden = (root / name for name in ("home", "shared", "unshared"))
    sock = root / "docker.sock"
    socket_id = sock.stat()
    endpoint = "unix://" + str(sock)
    env = dict(HOME=str(home), TMPDIR=str(shared), LANG="en_US.UTF-8", PATH="/usr/bin:/bin:/usr/sbin:/sbin")

    def docker(*command):
        # Implicit addressing is reserved for managing the disposable context.
        host = [] if command[0] == "context" else ["--host", endpoint]
        result = subprocess.run([DOCKER, *host, *command], cwd=home, env=env,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=25)
        require(result.returncode == 0, "QA engine query failed")
        return result.stdout.strip()

    def engine():
        require(os.path.samestat(socket_id, sock.lstat()) and not sock.is_symlink(), "VM socket changed")
        info = json.loads(docker("info", "--format", "{{json .}}"))
        require(info["Name"] == "autograde-faculty-qa" and info["ID"] and info["OSType"] == "linux"
                and info["Architecture"] in {"arm64", "aarch64"}
                and ["driver-type", "io.containerd.snapshotter.v1"] in info["DriverStatus"],
                "Refusing to provision any other Docker engine")
        require(info["Containers"] == 0 and not docker("ps", "--all", "--quiet"), "Unexpected containers")
        return info["ID"], info["ServerVersion"]

    ident = engine()
    require(not docker("image", "ls", "--all", "--quiet"), "The QA VM must be empty")
    docker("context", "create", "faculty-test", "--docker", "host=" + endpoint)
    docker("context", "use", "faculty-test")

    def state(installed):
        require(engine() == ident and docker("context", "show") == "faculty-test"
                and docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}") == endpoint,
                "Engine or context changed")
        ids = set(docker("image", "ls", "--all", "--quiet", "--no-trunc").splitlines())
        require(len(ids) == int(installed), "Unexpected image count")
        if not installed:
            return None
        for ref in (TAG, "docker.io/library/" + PIN):
            image = json.loads(docker("image", "inspect", ref, "--format", "{{json .}}"))
            require(image["Os"] == "linux" and image["Architecture"] == "arm64"
                    and {i.removeprefix("docker.io/library/") for i in image["RepoTags"]} == {TAG}
                    and {i.removeprefix("docker.io/library/") for i in image["RepoDigests"]} == {PIN},
                    "Unexpected image identity")
        return ids

    state(False)
    directory = root / "새 학기 시연"
    directory.mkdir(mode=0o700)
    subprocess.run(["/usr/bin/ditto", "-x", "-k", archive, directory], check=True, timeout=120)
    contents = directory / "Autograde Python.app/Contents"
    resources = contents / "Resources"
    launcher = contents / "MacOS/AutogradePython"
    subprocess.run([launcher, "--verify"], env=env, cwd=home, check=True, timeout=30)
    history = []

    def scenario(mode, temp, steps):
        # Use the exact bundled Python and controller. Do not add CLI or
        # environment overrides to the GUI to permit silent provisioning.
        started = monotonic()
        result = subprocess.run([resources / "Engine/Python/bin/python3", "-IBS", resources / "entry.py", mode],
                                cwd=resources, env=dict(env, TMPDIR=str(temp)), capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=450)
        actual = result.stdout.splitlines()
        success = not steps[-1].startswith("FAIL-")
        require(result.returncode == (0 if success else 1) and actual == steps,
                "Expected " + steps[-1] + ", got " + ", ".join(
                    s if re.fullmatch("[A-Z-]{1,25}", s) else "unknown" for s in actual[-4:]))
        require(not any(shared.iterdir()) and not any(hidden.iterdir()), "Temporary files remain")
        history.append(dict(mode=mode, shared=temp == shared, stages=steps,
                            seconds=round(monotonic() - started, 2)))
        print("PASS", steps[-1], flush=True)

    scenario("--check", shared, ["ENGINE", "FAIL-MISSING"])
    state(False)
    if shared_first:
        scenario("--install", shared, ["ENGINE", "FILES", "INSTALLED"])
    else:
        scenario("--install", hidden, ["ENGINE", "FILES", "FAIL-WORKSPACE"])
    image = state(True)
    scenario("--live", hidden, ["ENGINE", "FILES", "FAIL-WORKSPACE"])
    require(state(True) == image, "The registered image changed")
    scenario("--check", shared, ["ENGINE", "FILES", "PORTAL", "BROWSER", "AUTHOR", "SAVE",
                                 "FIRST", "RETRY", "CLEAN", "PASSED"])
    require(state(True) == image, "Recovery changed the image")
    scenario("--install", shared, ["ENGINE", "FILES", "INSTALLED"])
    require(state(True) == image, "Repeated install changed the image")
    subprocess.run([launcher, "--verify"], env=env, cwd=home, check=True, timeout=30)
    return dict(sha256=expected, engine="disposable Ubuntu ARM64 VM", docker=ident[1], initial_images=0,
                final_images=1, final_containers=0, manifest=DIGEST, synthetic=True, gui_install=False,
                installed_with_access=shared_first,
                verified_controller=True, production_approved=False, checks=history)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("sandbox", type=Path)
    parser.add_argument("--shared-first", action="store_true",
                        help="Use a second fresh VM with file sharing available on initial installation")
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(verify(args.archive, args.sha256, args.sandbox, shared_first=args.shared_first), sort_keys=True))

