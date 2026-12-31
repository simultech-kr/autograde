"""Guest-only diagnostics. No arguments, process IDs, paths or raw logs leave the VM."""

TRACE = r"""
# The root-owned trace buffer belongs to this disposable, offline VM.
trace=/sys/kernel/tracing
if mountpoint -q "$trace" || mount -t tracefs tracefs "$trace" 2>/dev/null; then
    for event in signal/signal_generate syscalls/sys_enter_exit_group; do
        if test -f "$trace/events/$event/enable"; then
            echo 1 >"$trace/events/$event/enable"
        fi
    done
fi
"""

REPORT = r"""
python3.12 -ISB - <<'GUESTDIAG'
from collections import Counter
from pathlib import Path
import json
import re
import subprocess

def role(text):
    if re.search(r"\b(next-server|node)\b", text):
        return "web"
    if re.search(r"\bpython(?:3|3\.12)?\b", text):
        return "python"
    return None

out = Counter()
trace = Path("/sys/kernel/tracing")
for event in ("signal/signal_generate", "syscalls/sys_enter_exit_group"):
    try:
        file = trace / "events" / event / "enable"
        if file.read_text().strip() == "1":
            file.write_text("0")
            out[event.split("/")[1]] = 1
    except OSError:
        pass
try:
    with (trace / "trace").open(errors="replace") as stream:
        for line in stream:
            if "signal_generate:" in line:
                who = role(line.partition("comm=")[2])
                signal = re.search(r"\bsig=(4|6|7|8|9|11|15)\b", line)
                if who and signal:
                    out[who + "_signal_" + signal[1]] += 1
            elif "exit_group" in line:
                who = role(line.partition(" [")[0])
                code = re.search(r"error_code:\s*(0x[0-9a-fA-F]+|[0-9]+)", line)
                if who and code:
                    value = int(code[1], 0)
                    out[who + "_exit_" + (str(value) if value in (0, 1, 2, 9, 127, 134, 139) else "other")] += 1
except OSError:
    pass
for line in Path("/proc/vmstat").read_text().splitlines():
    if line.startswith("oom_kill "):
        out["oom_kill"] = int(line.split()[1])
kernel = subprocess.run(["dmesg"], capture_output=True).stdout.decode(errors="replace")
for line in kernel.splitlines():
    for token, name in (("segfault", "segfault"), ("invalid opcode", "opcode"), ("general protection", "fault"),
                        ("Out of memory: Killed process", "oom")):
        if token in line:
            out["kernel_" + (role(line) or "other") + "_" + name] += 1
print("QA kernel summary", json.dumps(dict(out), sort_keys=True), flush=True)
GUESTDIAG
"""
