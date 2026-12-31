"""Single-use root controller for an offline classroom. The portal never runs as root."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import time


FIXTURE_SHA = None
BOOTSTRAP = r"""
set -euo pipefail
umask 077
exec 3>&1
exec >/dev/null 2>&1
test "$(id -u)" = 1000
test "$(command -v docker)" = /usr/bin/docker
test "$(command -v node)" = /opt/node/bin/node
test "$(node --version)" = v26.15.1
test "$(command -v nginx)" = /usr/sbin/nginx
test "$DOCKER_HOST" = unix:///run/autograde-grader/docker.sock
mkdir "$HOME/qa"
cd "$HOME/qa"
tar --no-same-owner -xf /opt/portal83.tar
unzip -q "$HOME/Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip" -d standard
kit=standard/server/Autograde-Compact-standard-ubuntu-arm64.zip
unzip -p "$kit" packages.zip >qa.zip
unzip -q qa.zip 'wheels/*.whl' -d qa-cache </dev/null
python3.12 -IB -m venv checks
checks/bin/python -IB -m pip install -q --no-index --no-deps --disable-pip-version-check qa-cache/wheels/*.whl
unzip -p "$kit" server.tar.gz | tar -xzf - --strip-components=2 Autograde-Institution-Python/source/src
exec checks/bin/python -IB tests/isolated/engine_portal83_session.py
"""


def notice(child, expected):
    # Only fixed tokens cross back from the unprivileged, synthetic course.
    readable, _, _ = select.select([child.stdout], [], [], 1100)
    if not readable:
        raise TimeoutError("trial")
    row = child.stdout.readline(128)
    if re.fullmatch(rb"failure [a-zA-Z]{1,40} [0-9,:]{1,50}\n", row):
        print("[PORTAL83] " + row.decode().strip(), flush=True)
    if row != (expected + "\n").encode():
        raise ValueError("trial")
    print("[PORTAL83] " + expected, flush=True)


def start(engine, states):
    engine.run("systemctl", "start", engine.SERVICE)
    pid, version = engine.inspect_engine()
    engine.signal("started")
    for code in ("needs_grader", "installed", "ready", "passed"):
        engine.cli(code, states)
    return pid, version, int(time.time())


def stop(engine, states, started):
    pid, version, since = started
    engine.need(not os.path.lexists(engine.DEFAULT) and not engine.docker("ps", "-aq"))
    # The per-daemon event ring is bounded. Require proof of actual managed
    # grading on both engines without treating it as an exhaustive count.
    # The CLI takes a whole-second upper bound. Include the last full second.
    time.sleep(1.05)
    actions = engine.docker("events", "--since", str(since), "--until", str(time.time_ns() // 10**9),
                            "--filter", "type=container", "--filter", "label=io.autograde.case",
                            "--filter", "event=destroy", "--format", "{{.Action}}").splitlines()
    engine.need(set(actions) == {"destroy"} and int(engine.show("MainPID")) == pid)
    engine.signal("managed-grading")
    engine.run("systemctl", "stop", engine.SERVICE)
    engine.pending()
    engine.need(not Path("/proc", str(pid)).exists() and engine.show("Result") == "success")
    engine.signal("stopped")
    engine.cli("unavailable", states)
    return version


def trial(engine):
    engine.guard()
    engine.need(sha256(Path("/opt/portal83.tar").read_bytes()).hexdigest() == FIXTURE_SHA)
    engine.signal("isolated")
    engine.install()
    engine.pending()
    engine.run("ip", "link", "set", "lo", "up")
    states = []
    engine.cli("unavailable", states)
    first = start(engine, states)
    command = engine.user("env", "PATH=/opt/node/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                          "python3.12", "-ISB", str(engine.HOME / engine.TOOL), "run", "--",
                          "/bin/bash", "-ec", BOOTSTRAP)
    with subprocess.Popen(command, cwd=engine.HOME, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, bufsize=0) as child:
        try:
            notice(child, "setup")
            notice(child, "first-clean")
            version = stop(engine, states, first)
            second = start(engine, states)
            engine.need(first[0] != second[0] and version == second[1])
            child.stdin.write(b"restart\n")
            child.stdin.close()
            notice(child, "state-intact")
            notice(child, "second-clean")
            engine.need(child.wait(timeout=20) == 0 and not child.stdout.read(1))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=15)
    engine.need(stop(engine, states, second) == version)
    engine.need(not os.path.lexists(engine.DEFAULT) and os.listdir("/sys/class/net") == ["lo"])
    report = dict(inputs=engine.PINS, qa_sha256=FIXTURE_SHA, release="R10.49.62", edition="standard",
                  pid1="systemd", systemd=int(engine.query("systemctl", "--version").split()[1]),
                  ubuntu="24.04", cpu="arm64", docker=version, operator_uid=1000, docker_group=False,
                  node="v26.15.1", engine_starts=2, engine_clean_stops=2, engine_status=states,
                  statuses_per_start=["stopped", "https", "ready"], engine_image_sha256=engine.IMAGE,
                  private_mount=True, mount_bytes=engine.CAP, managed_case_events_on_both_engines=True,
                  residual_mounts=0, orphan_containers=0, portal_clean_stops=2, portal_starts=2, mfa=True,
                  network_interfaces=["lo"], sqlite_same_inode_and_digest_during_engine_restart=True,
                  setup_installations=1, student_claims=2, scores=[60, 100, 60], previous_best=[60, 100],
                  existing_scores_after_restart=[100, 60], history_source_hashes_verified=3, logout_verified=True)
    data = json.dumps(report, separators=(",", ":"), sort_keys=True).encode()
    engine.need(0 < len(data) < 8192)
    with engine.DISK.open("r+b") as disk:
        disk.seek(512)
        disk.write(data)
        disk.flush()
        os.fsync(disk.fileno())
    engine.signal("receipt " + sha256(data).hexdigest())


if __name__ == "__main__":
    os.umask(0o077)
    if FIXTURE_SHA is None or sys.platform != "linux" or os.getppid() != 1:
        sys.exit("Dedicated guest only")
    spec = spec_from_file_location("engine_unit83", "/opt/engine-unit83.py")
    engine = module_from_spec(spec)
    spec.loader.exec_module(engine)
    try:
        trial(engine)
    except Exception as exc:
        frame = exc.__traceback__
        while frame.tb_next:
            frame = frame.tb_next
        engine.signal(f"failed {type(exc).__name__} line {frame.tb_lineno}")
        sys.exit(1)
