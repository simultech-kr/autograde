#!/bin/bash
# Guest only: the VM bootstrap extracts and checks the two pinned ZIPs first.
set -euo pipefail
umask 077
cd "$HOME"
test "$(id -u)" = 1000
test "$(uname -sm)" = "Linux aarch64"
grep -qw 'init=/usr/sbin/ag-init' /proc/cmdline
test "$(dpkg --print-architecture)" = arm64
test "$(ls /sys/class/net)" = lo
test -b /dev/vdb
test -b /dev/vdc
test -S /var/run/docker.sock
test -z "${DOCKER_HOST:-}${DOCKER_CONTEXT:-}${DOCKER_CONFIG:-}"
export LANG=C.UTF-8 TERM=dumb PYTHONUNBUFFERED=1
python3.12 --version
python3.12 -ISB - <<'PY'
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

runner = '@RUNNER@'
plan = @PLAN@


def need(ok, reason):
    if not ok:
        sys.exit("CLASSROOM55 FAILED " + reason)


def docker(*args):
    child = subprocess.run(["docker", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=30)
    need(child.returncode == 0, "engine")
    return child.stdout.decode().strip()


def snapshot():
    need(not docker("ps", "-aq"), "container")
    need(not list(Path("/tmp").glob("ag55-*")), "staging")
    return sorted(docker("image", "ls", "-aq", "--no-trunc").splitlines())


def unique(pairs):
    data = dict(pairs)
    need(len(data) == len(pairs), "duplicate")
    return data


def check(folder, edition, option, code):
    child = subprocess.run([sys.executable, "-ISB", folder / "check.py", option, "--json"], cwd=folder,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=900)
    need(0 < len(child.stdout) <= 4096, "command")
    actual = json.loads(child.stdout, object_pairs_hook=unique)
    if code == "missing":
        msg = actual.get("message")
        need(type(msg) is str and 0 < len(msg) < 512, "missing")
        expected = dict(ok=False, code="missing", message=msg, production_approved=False)
    else:
        expected = dict(ok=True, code=code, production_approved=False, release="R10.49.55",
                        edition=edition, target="ubuntu-arm64", runner_image=runner)
    need(child.returncode == (2 if code == "missing" else 0)
         and json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True),
         edition + " " + option + " expected " + code)
    return actual["code"]


need(docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}") == "linux/arm64", "platform")
need(not snapshot(), "cold")
print("CLASSROOM55 OFFLINE linux/arm64 EMPTY")
observed, loaded, identity = [], None, None
with TemporaryDirectory(prefix="kit55-") as private:
    for edition in ("standard", "google"):
        # The host validates all 18 member names, sizes, types and pins before staging.
        archive = Path("media55") / f"Autograde-Classroom-R10.49.55-{edition}-ubuntu-arm64.zip"
        folder = Path(private) / edition
        with ZipFile(archive) as source:
            source.extractall(folder)
        subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=folder,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    for edition, option, code in plan:
        value = check(Path(private) / edition, edition, option, code)
        images = snapshot()
        if value == "installed" or loaded is not None:
            current = docker("image", "inspect", "--format", "{{.Id}}", runner)
            need(images and re.fullmatch("sha256:[0-9a-f]{64}", current), "image")
            if loaded is None:
                loaded, identity = images, current
            need(images == loaded and current == identity, "reuse")
        else:
            need(not images, "unexpected-load")
        observed.append([edition, option, value])
        print("CLASSROOM55", edition, option, value)
need(not Path(private).exists() and loaded and snapshot() == loaded, "cleanup")
report = dict(steps=observed, initial_images=0, image_id=identity, runner_image=runner,
              image_set_unchanged=True, final_containers=0, staging_removed=True)
Path("grader.json").write_text(json.dumps(report, sort_keys=True) + "\n")
PY
test "$(stat -c %s grader.json)" -lt 64000
sha256sum grader.json
dd if=grader.json of=/dev/vdb seek=1 bs=128K conv=notrunc status=none
sync
echo FINISHED
