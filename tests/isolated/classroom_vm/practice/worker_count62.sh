#!/bin/bash
# Development experiment only. One offline VM and four fresh Google classrooms.
set -euo pipefail
umask 077
cd "$HOME"
test "$(id -u)" = 1000 && test -b /dev/vdb && test -b /dev/vdc
test "$(ls /sys/class/net)" = lo && test "$(nproc)" = 8
test "$(dpkg --print-architecture)" = arm64
test -z "$(docker image ls -q)"
export LANG=C.UTF-8 TERM=dumb PYTHONUNBUFFERED=1 AUTOGRADE_OFFLINE_WORKER_STUDY=1
station=Autograde-Station-R10.49.62-ubuntu-arm64.pyz
server=Autograde-Classroom-R10.49.62-google-ubuntu-arm64.zip
node --version
python3.12 --version
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
echo "OFFLINE ARM64 8CPU"
slot=1
deliver() {
    gzip -cn "$1" | base64 -w0 > "$1.gz.b64"
    test "$(stat -c %s "$1.gz.b64")" -lt 131072
    sha256sum "$1" "$1.gz.b64"
    dd if="$1.gz.b64" of=/dev/vdb seek="$slot" bs=128K conv=notrunc status=none
    slot=$((slot+1))
}
clean() {
    test "$(docker ps -aq)" = ""
    test -z "$(find /tmp -maxdepth 1 -name 'ag-*' -print -quit)"
}
for name in 01-w4 02-w8 03-w8 04-w4; do
    clean
    echo "START $name"
    args=()
    if test "$name" = "01-w4"; then args=(--allow-install-grader); fi
    python3.12 -ISB - "$name" --workers "${name#*-w}" --station "$station" --server "$server" \
            --output "$name.json" "${args[@]}" <<'PY'
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def number(path, key):
    fields = Path(path).read_text().splitlines()
    return int(next(s for s in fields if s.split()[0] == key).split()[1])


def stall(device, group):
    path = Path("/proc/pressure", device)
    if not path.exists():
        return None
    for line in path.read_text().splitlines():
        if line.startswith(group + " "):
            return int(line.split("total=")[1])
    return None


def sample():
    stat = Path("/proc/stat").read_text().splitlines()
    # guest / guest_nice ticks are already included in user / nice.
    ticks = list(map(int, stat[0].split()[1:9]))
    return [time.monotonic_ns() // 1000000, sum(ticks), ticks[3], ticks[4],
            number("/proc/meminfo", "MemAvailable:"),
            int(next(s for s in stat if s.startswith("procs_running ")).split()[1]),
            number("/proc/vmstat", "oom_kill"), stall("cpu", "some"),
            stall("memory", "some"), stall("memory", "full")]


trace = dict(cpu_count=len(os.sched_getaffinity(0)), memory_total_kib=number("/proc/meminfo", "MemTotal:"),
             interval_ms=1000, rows=[sample()])
if trace["cpu_count"] != 8 or not 6 << 20 <= trace["memory_total_kib"] <= 8 << 20:
    raise SystemExit("Unexpected VM")
cmd = [sys.executable, "-ISB", "worker_count62_child.py", *sys.argv[2:]]
with subprocess.Popen(cmd) as proc:
    while True:
        try:
            result = proc.wait(timeout=1)
            break
        except subprocess.TimeoutExpired:
            trace["rows"].append(sample())
    trace["rows"].append(sample())
if result != 0:
    raise SystemExit("Worker trial failed")
with open(sys.argv[1] + ".trace.json", "x") as out:
    json.dump(trace, out, allow_nan=False, separators=(",", ":"))
PY
    clean
    test -n "$(docker image ls -q)"
    deliver "$name.json"
    deliver "$name.trace.json"
    sync
    echo "END $name"
done
test "$slot" = 9
echo FINISHED
