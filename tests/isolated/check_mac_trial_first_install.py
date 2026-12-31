"""Test first installation in a fresh, disposable Lima VM. Keeps the image and final install."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import pwd
import re
import stat
import subprocess
import sys


DOCKER = "/usr/local/bin/docker"
MANIFEST = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
REPO = "autograde-kit-python-312-" + MANIFEST[:16]
TAG = REPO + ":offline"
PIN = REPO + "@sha256:" + MANIFEST
VERSION = "10.49.2"
BUILD = "1049.2"
INSTALL = "AutogradeTrial-" + BUILD.replace(".", "-")


def require(condition, reason):
    if not condition:
        raise SystemExit(reason)


def verify_paths(args):
    user = pwd.getpwuid(os.getuid())
    home = args.home
    require(user.pw_uid != 0 and home.is_absolute() and home.resolve(strict=True) == home
            and home not in (Path(user.pw_dir).resolve(), Path.home().resolve()),
            "Use an unprivileged, disposable home, not the current or account home.")
    sandbox = home.parent
    require(sandbox.parent == Path("/private/tmp") and re.fullmatch(r"ag[\w.-]+", sandbox.name)
            and sandbox.stat().st_uid == user.pw_uid and not sandbox.stat().st_mode & 0o077,
            "Expected a private, owned sandbox under /private/tmp/ag…")
    require(re.fullmatch(r"ag[\w.-]+", args.vm_name), "Expected an ag-prefixed test VM name.")
    roots = (home, args.shared, args.unshared)
    require(len(set(roots)) == 3, "Use three separate directories.")
    for directory in roots:
        require(directory.is_dir() and directory.resolve(strict=True) == directory
                and directory.stat().st_uid == user.pw_uid and directory.is_relative_to(sandbox)
                and all(not directory.is_relative_to(other) for other in roots if other != directory)
                and os.access(directory, os.W_OK | os.X_OK), "Expected distinct, owned sandbox directories.")
    require(args.socket.is_relative_to(sandbox) and args.socket.resolve(strict=True) == args.socket
            and args.socket.stat().st_uid == user.pw_uid and stat.S_ISSOCK(args.socket.stat().st_mode),
            "Expected an owned local VM socket inside the same sandbox.")
    config = home / ".docker"
    require(config.is_dir() and config.resolve() == config and (config / "config.json").is_file()
            and not any(p.is_symlink() for p in config.rglob("*")), "Expected a private Docker configuration.")
    apps = home / "Applications"
    require(not os.path.lexists(apps) or (apps.is_dir() and not apps.is_symlink() and not any(apps.iterdir())),
            "The disposable home must have no existing applications.")
    require(not os.path.lexists(args.evidence) and args.evidence.parent.is_dir()
            and not any(args.evidence.resolve().is_relative_to(root) for root in roots),
            "Provide a new evidence directory outside the home and temporary directories.")
    require(args.installer.is_file() and args.installer.suffix == ".pyz"
            and re.fullmatch("[0-9a-f]{64}", args.sha256), "Provide the installer and its trusted SHA-256.")
    return dict(HOME=str(home), USER=user.pw_name, LOGNAME=user.pw_name, LANG="en_US.UTF-8",
                PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", TMPDIR=str(args.shared))


def check(args):
    env = verify_paths(args)
    endpoint = "unix://" + str(args.socket)
    target = args.home / "Applications" / INSTALL

    def run(command, *, tmp=args.shared, timeout=30):
        return subprocess.run(command, env=dict(env, TMPDIR=str(tmp)), cwd=args.home, timeout=timeout,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8")

    def docker(*command, context=False):
        # Only the read-only context lookup may use an implicit endpoint.
        prefix = [] if context else ["--host", endpoint]
        result = run([DOCKER, *prefix, *command])
        require(result.returncode == 0, "Docker state check failed.")
        return result.stdout.strip()

    def engine():
        context = docker("context", "show", context=True)
        require(re.fullmatch(r"[A-Za-z0-9][\w.-]*", context) and context != "default"
                and docker("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}",
                           context=True) == endpoint, "The isolated context must point to the exact VM socket.")
        info = json.loads(docker("info", "--format", "{{json .}}"))
        require(args.vm_name in info["Name"] and info["ID"] and info["OSType"] == "linux"
                and info["Architecture"] in ("aarch64", "arm64")
                and ["driver-type", "io.containerd.snapshotter.v1"] in info["DriverStatus"],
                "Expected the named Linux ARM64 Lima VM with containerd.")
        require(info["Containers"] == 0 and not docker("ps", "--all", "--quiet"),
                "Unexpected container on the test engine.")
        return context, info["ID"]

    def inventory(loaded):
        rows = docker("image", "ls", "--all", "--quiet", "--no-trunc").splitlines()
        if not loaded:
            require(not rows, "Expected a new VM without images.")
            return None
        require(len(set(rows)) == 1, "Expected only the bundled image.")
        # Listing IDs and inspect IDs can differ between Docker image stores.
        ids = set()
        for ref in (TAG, "docker.io/library/" + PIN):
            item = json.loads(docker("image", "inspect", ref, "--format", "{{json .}}"))
            require(item["Os"] == "linux" and item["Architecture"] == "arm64"
                    and {t.removeprefix("docker.io/library/") for t in item["RepoTags"]} == {TAG}
                    and {d.removeprefix("docker.io/library/") for d in item["RepoDigests"]} == {PIN},
                    "The VM image does not match the approved tag and digest.")
            ids.add(item["Id"])
        require(len(ids) == 1, "Tag and digest refer to different images.")
        return rows[0], ids.pop()

    def install(tmp, register=False):
        with args.installer.open("rb") as installer:
            require(hashlib.file_digest(installer, "sha256").hexdigest() == args.sha256,
                    "Installer does not match trusted SHA-256.")
        require(not os.path.lexists(target) and target.resolve() == target, "Expected a fresh installation path.")
        command = [sys.executable, "-IB", args.installer.resolve(), "--install"]
        if register:
            command.append("--install-grader")
        return run(command, tmp=tmp, timeout=900)

    # No installer runs until the socket, context and completely empty VM have been checked.
    identity = engine()
    inventory(False)
    first = install(args.shared)
    require(first.returncode == 1 and "채점 이미지가 없습니다" in first.stderr
            and "--install-grader" in first.stderr and not os.path.lexists(target),
            "Expected missing image guidance and rollback.")
    require(engine() == identity, "The Docker engine or context changed.")
    inventory(False)
    print("Verified missing-image refusal and empty engine.", flush=True)

    second = install(args.unshared, register=True)
    require(second.returncode == 1 and "임시 폴더" in second.stderr and not os.path.lexists(target),
            "Expected temporary folder guidance and rollback for an unshared mount.")
    require(engine() == identity, "The Docker engine or context changed.")
    image = inventory(True)
    print("Verified image registration and rollback for an unshared temporary directory.", flush=True)

    last = install(args.shared)
    require(last.returncode == 0 and (target / "Autograde Python.app").is_dir()
            and (target / ".local/venv/bin/python").is_file()
            and all(re.search(r"(?<!\d)" + value, last.stdout) for value in ("100점", "0점", "5개")),
            "Expected a complete installation and both scores across five cases.")
    info = plistlib.loads((target / "Autograde Python.app/Contents/Info.plist").read_bytes())
    require(info["CFBundleShortVersionString"] == VERSION and info["CFBundleVersion"] == BUILD,
            "Expected the current classroom version and build.")
    require(engine() == identity and inventory(True) == image, "The engine or the single approved image changed.")
    report = dict(passed=True, synthetic=True, local=True, production_approved=False, release="R" + VERSION,
                  installer_sha256=args.sha256, manifest_sha256=MANIFEST, linux_arm64_containerd=True,
                  empty_engine=True, missing_image_refused=True, unshared_tmp_refused=True,
                  rolled_back_attempts=2, shared_tmp_installed=True, reused_image=True,
                  final_images=1, final_containers=0, solution_score=100, negative_score=0, tests_per_answer=5)
    args.evidence.mkdir(mode=0o700)
    (args.evidence / "first-install.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified shared-mount installation, grading and image reuse.", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for field in ("installer", "home", "socket", "shared", "unshared", "evidence"):
        cli.add_argument("--" + field, required=True, type=Path)
    cli.add_argument("--sha256", required=True, type=str.lower)
    cli.add_argument("--vm-name", default="ag166")
    try:
        check(cli.parse_args())
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as exc:
        raise SystemExit(f"First-install check stopped ({type(exc).__name__}).") from None
