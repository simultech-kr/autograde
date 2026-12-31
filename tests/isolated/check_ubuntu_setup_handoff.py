"""Check both R10.49.19 editions from the original setup ZIP on isolated Ubuntu.

  python3.12 -ISB tests/isolated/check_ubuntu_setup_handoff.py \
    --operations ../output/Autograde-Python-R10.49.19/operations \
    --runtime build/python-professor-check/ubuntu/cpython312.tar

Requires the reviewed local Ubuntu 24.04 amd64 image and CPython bin/lib tar.
Both online and offline choices are staged without network access. This tests
file preparation only. No package installation, services, OAuth, or grading.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile


IMAGE = "sha256:1e131a4aeec7cf326ef23cae17e3d2a8e05df6cd440e1bea807fca3c92a506b9"
RELEASE = "R10.49.19"
SETUP = f"Autograde-Python-Setup-{RELEASE}.zip"
PACKAGE = "Autograde-Institution-Python"
TARGET = "ubuntu-amd64"
PINS = {
    SETUP: "4deab7cd2d53f471616a2652fea6b0f3c20e7b05889a404cbc3b666270c57763",
    "runtime.tar": "ebd68c3fa29faceabb9f41d0b9d2553f40313ed82eac2a82acf70f3e0e4d32f4",
    "offline/standard/ubuntu-amd64.zip": "94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d",
    "offline/google/ubuntu-amd64.zip": "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5",
}
KITS = {
    "standard": "ee152384e5e2b183fc8b087f69747bb5e8e72e06fc6d4192e4490dcdfd82ff68",
    "google": "c70d0b9279c31147cf19e6e0a4d8a5e1641020decc04fe0575d14e9bddc0cbf8",
}
BOOT = """
set -euo pipefail
umask 077
cd /tmp
tar xf -
sha256sum --quiet -c inputs
tar xf runtime.tar
mkdir home
export HOME=/tmp/home PATH="/tmp/bin:$PATH" LD_LIBRARY_PATH=/tmp/lib
exec python3.12 -ISB check.py --guest
"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_sums(folder):
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], check=True, cwd=folder)
    return len((folder / "SHA256SUMS").read_text().splitlines())


def tree(folder):
    """Keep inode and timestamps as well as digests to catch silent replacement."""
    result = {}
    for path in [folder, *folder.rglob("*")]:
        info = path.lstat()
        mode = stat.S_IMODE(info.st_mode)
        directory = stat.S_ISDIR(info.st_mode)
        require(info.st_uid == os.getuid() and
                ((directory and mode == 0o700) or (stat.S_ISREG(info.st_mode)
                 and info.st_nlink == 1 and mode in (0o600, 0o700))), f"Unexpected file or mode: {path.name}")
        result[path.relative_to(folder).as_posix()] = (
            mode, None if directory else digest(path), info.st_ino, info.st_mtime_ns)
    return result


def check_installation(server, edition):
    installation = server / "installation"
    original = server / edition / f"{PACKAGE}.tar.gz"
    require(digest(original) == KITS[edition], "Wrong source kit")
    files = {key: item[:2] for key, item in tree(installation).items() if item[1]}
    with tarfile.open(original, "r|gz") as archive:
        for member in archive:
            require(member.isfile(), "Unexpected installation member")
            with archive.extractfile(member) as stream:
                expected = member.mode, hashlib.file_digest(stream, "sha256").hexdigest()
            require(files.pop(member.name, None) == expected, f"Source mismatch: {member.name}")
    require(not files, "Unexpected staged files")
    root = installation / PACKAGE
    release = json.loads((root / "RELEASE.json").read_bytes())
    require(release.get("google_client_available", False) == (edition == "google"), "Wrong installed edition")
    require((root / "START-HERE.md").is_file(), "Missing operator entry point")
    return verify_sums(root) + 1


def exercise(root, edition, offline):
    mode = "offline" if offline else "online"
    label = f"{edition} {mode}"
    with ZipFile(SETUP) as archive:
        archive.extractall(root)
    outer = verify_sums(root)
    relative = Path("offline") / edition / f"{TARGET}.zip"
    if offline:
        (root / relative).parent.mkdir(parents=True)
        shutil.copyfile(relative, root / relative)
    server = root / "server"
    installation = server / "installation"

    def invoke(action, *, selected=edition, use_offline=offline, error=None):
        command = ["python3.12", "-ISB", str(root / "setup.py"), "--edition", selected,
                   "--target", TARGET, action]
        if use_offline:
            command.append("--offline")
        result = subprocess.run(command, cwd=server if action == "--stage-install" else root,
                                text=True, capture_output=True, timeout=120)
        if error:
            require(result.returncode == 2 and error in result.stderr, f"{label}: expected {error}")
        else:
            require(result.returncode == 0 and f"{RELEASE} · {edition} · {TARGET}" in result.stdout,
                    f"{label}: {action} failed: {result.stderr}")

    invoke("--prepare")
    inner = verify_sums(server)
    guide = (server / "INSTALL.md").read_text()
    title = "Google 선택판" if edition == "google" else "표준판"
    source = "오프라인" if offline else "인터넷 사용"
    require(guide.startswith(f"> **{title} · {TARGET} · {source}**") and
            f"\nedition={edition}\n" in guide and "**Ubuntu 24.04 x86-64**에서는" in guide and
            "**Apple Silicon Mac arm64**에서는" not in guide, f"{label}: wrong guide")
    stage = ('python3.12 -ISB "${received:?1단계부터 다시 진행하세요}/setup.py" --stage-install '
             '--edition "${edition:?1단계부터 다시 진행하세요}" --target ubuntu-amd64')
    require([line for line in guide.splitlines() if "--stage-install" in line] ==
            [stage + (" --offline" if offline else "")], f"{label}: wrong installation command")
    snapshot = tree(server)
    invoke("--prepare", error="server 폴더가 이미 있습니다")
    other = "google" if edition == "standard" else "standard"
    invoke("--stage-install", selected=other, use_offline=False, error="INSTALL.md와 설치판")
    if offline:
        invoke("--stage-install", use_offline=False, error="INSTALL.md와 설치판")
    else:
        invoke("--stage-install", use_offline=True, error=relative.as_posix())
    require(not installation.exists() and tree(server) == snapshot, f"{label}: rejected call modified files")
    invoke("--stage-install")
    count = check_installation(server, edition)
    after = tree(server)
    require(all(after[key] == value for key, value in snapshot.items() if key != "."),
            f"{label}: staging modified inputs")
    invoke("--stage-install", error="installation 폴더가 이미 있습니다")
    require(tree(server) == after, f"{label}: repeat install modified files")
    require(verify_sums(root) == outer and verify_sums(server) == inner, "Source checksums changed")
    if offline:
        require(digest(root / relative) == PINS[str(relative)], "Offline bundle changed")
    return dict(outer=outer, inner=inner, guide_verified=True, kit_sha256=KITS[edition],
                staged_files_with_permissions=count, repeat_prepare_blocked=True,
                conflicting_install_blocked=True, repeat_install_blocked=True, originals_unchanged=True)


def guest():
    os_release = platform.freedesktop_os_release()
    require(os_release["ID"] == "ubuntu" and os_release["VERSION_ID"] == "24.04"
            and platform.machine() == "x86_64", "Expected Ubuntu 24.04 amd64")
    require(os.getuid() == 1000 and Path.cwd() == Path("/tmp")
            and not Path("/var/run/docker.sock").exists(), "Expected unprivileged disposable guest")
    results = {}
    for edition in KITS:
        for offline in (False, True):
            label = edition + (" offline" if offline else " online")
            with TemporaryDirectory(prefix="수령 폴더 ") as temp:
                results[label] = exercise(Path(temp), edition, offline)
            print(f"{label}: verified", file=sys.stderr, flush=True)
    print(json.dumps(dict(release=RELEASE, os=os_release["PRETTY_NAME"], architecture=platform.machine(),
                          python=platform.python_version(), image=IMAGE, inputs=PINS, results=results,
                          script_sha256=digest(Path(__file__)), network="none", packages_installed=False,
                          services_started=False, grading=False, production_approved=False, passed=True),
                     indent=2, sort_keys=True))


def run(operations, runtime):
    inputs = {name: runtime if name == "runtime.tar" else operations / name for name in PINS}
    for name, path in inputs.items():
        require(path.is_file() and not path.is_symlink() and path.stat().st_size < 128 << 20
                and digest(path) == PINS[name], f"Unexpected input: {name}")
    inputs["check.py"] = Path(__file__)
    checks = dict(PINS, **{"check.py": digest(Path(__file__))})
    command = ["docker", "run", "--rm", "-i", "--pull=never", "--platform=linux/amd64", "--network=none",
               "--user=1000:1000", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--pids-limit=64", "--memory=2g", "--cpus=2", "--tmpfs=/tmp:rw,nosuid,nodev,exec,size=1250m",
               "--entrypoint=/bin/bash", IMAGE, "-ec", BOOT]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as docker:
        with docker.stdin, tarfile.open(mode="w|", fileobj=docker.stdin) as archive:
            for name, path in inputs.items():
                with path.open("rb") as stream:
                    entry = tarfile.TarInfo(name)
                    entry.size = os.fstat(stream.fileno()).st_size
                    entry.mode = 0o600
                    archive.addfile(entry, stream)
            sums = "".join(f"{pin}  {name}\n" for name, pin in checks.items()).encode()
            entry = tarfile.TarInfo("inputs")
            entry.size = len(sums)
            archive.addfile(entry, io.BytesIO(sums))
        require(docker.wait() == 0, "Ubuntu setup handoff failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guest", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--operations", type=Path, required="--guest" not in sys.argv)
    parser.add_argument("--runtime", type=Path, required="--guest" not in sys.argv)
    args = parser.parse_args()
    if args.guest:
        guest()
    else:
        run(args.operations, args.runtime)
