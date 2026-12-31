"""In-memory offline collector. Only phase durations leave the guest."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Thread
import time

FIELDS = ("create", "start", "die", "destroy")


def check(ok, issue):
    if not ok:
        raise ValueError(issue)


class Phases:
    """Join events transiently by container. Never persist IDs, paths, arguments or raw rows."""

    def __init__(self):
        self.rows = {}
        self.cases = set()
        self.error = None

    def accept(self, event):
        action = event["Action"]
        if action not in FIELDS:
            check(action == "attach" or action == "detach", "unexpected_action")
            return
        who = event["Actor"]
        attrs = who["Attributes"]
        cid = who["ID"]
        stamp = event["timeNano"]
        case = attrs["io.autograde.case"]
        check(event["Type"] == "container" and attrs.get("io.autograde.managed") == "true"
              and re.fullmatch("[0-9a-f]{64}", cid) and re.fullmatch("[0-9a-f]{32}", case)
              and type(stamp) is int and stamp > 0, "untrusted_event")
        if action == "create":
            check(cid not in self.rows and case not in self.cases and len(self.rows) < 1000, "reused")
            self.cases.add(case)
            self.rows[cid] = (case, [])
        check(cid in self.rows and self.rows[cid][0] == case, "unpaired")
        steps = self.rows[cid][1]
        check(len(steps) < 4 and FIELDS[len(steps)] == action and (not steps or stamp > steps[-1]), "order")
        if action == "die":
            check(attrs.get("exitCode") == "0", "failed_exit")
        steps.append(stamp)

    def receive(self, stream):
        # Consume continuously. Never echo raw exceptions, even on a bad event.
        for raw in stream:
            if self.error is not None:
                continue
            try:
                self.accept(json.loads(raw))
            except (TypeError, KeyError, ValueError, AttributeError) as exc:
                self.error = str(exc) if type(exc) is ValueError and str(exc) in {
                    "unexpected_action", "untrusted_event", "reused", "unpaired",
                    "order", "failed_exit"} else "invalid_event"

    def durations(self, bounds):
        check(self.error is None, self.error)
        check(type(bounds) is list and len(bounds) == 6
              and all(type(i) is int and i > 0 for i in bounds)
              and sorted(set(bounds)) == bounds, "clock")
        result = dict(setup=[], first=[], final=[], follow_up=[])
        begin, middle, later, end, table, checked = bounds
        for _, stamps in self.rows.values():
            check(len(stamps) == 4, "missing_event")
            if stamps[3] < begin:
                group = "setup"
            elif begin <= stamps[0] < stamps[3] <= middle:
                group = "first"
            elif later <= stamps[0] < stamps[3] <= end:
                group = "final"
            elif table <= stamps[0] < stamps[3] <= checked:
                # The standard QA client checks a distinct two-case draft
                # after both submissions. Those cases are never student data.
                group = "follow_up"
            else:
                raise ValueError("boundary")
            result[group].append([b-a for a, b in zip(stamps, stamps[1:])])
        self.rows.clear()
        self.cases.clear()
        # Even the chronological order is unnecessary for the released report.
        for values in result.values():
            values.sort()
        counts = tuple(len(result[k]) for k in ("setup", "first", "final", "follow_up"))
        # Setup and follow-up are separate from timed students. These
        # include verified examples plus any extra managed preflight case.
        check(40 <= counts[0] <= 200 and counts[1:] == (200, 200, 4), "count")
        return result


def command(*args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, text=True, timeout=10).strip()


def offline():
    check(__debug__ and sys.platform == "linux" and os.getuid() == os.geteuid() == 1000
          and os.uname().machine == "aarch64" and len(os.sched_getaffinity(0)) == 8
          and os.listdir("/sys/class/net") == ["lo"] and os.environ.get("AUTOGRADE_OFFLINE_WORKER_STUDY") == "1"
          and not {"DOCKER_HOST", "DOCKER_CONTEXT", "WSL_INTEROP", "container"}.intersection(os.environ)
          and Path("/dev/vdb").is_block_device() and Path("/dev/vdc").is_block_device()
          and Path("/sys/block/vdc/ro").read_text().strip() == "1"
          and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split(), "guest")
    check(command("docker", "info", "--format", "{{.DockerRootDir}} {{.Driver}}") == "/var/lib/docker overlayfs"
          and Path("/var/lib/docker").stat().st_dev == Path("/dev/vda").stat().st_rdev == Path("/").stat().st_dev
          and command("findmnt", "-n", "-o", "FSTYPE", "-T", "/") == "ext4", "storage")


def collect(args):
    offline()
    phases = Phases()
    # Listen live, not the engine's finite recent-event buffer.
    cmd = ["docker", "events", "--filter", "type=container", "--filter", "label=io.autograde.case",
           "--format", "{{json .}}"]
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as consumer:
        thread = Thread(target=phases.receive, args=(consumer.stdout,), daemon=True)
        thread.start()
        try:
            time.sleep(.5)
            check(consumer.poll() is None, "start")
            before = time.time_ns() - time.monotonic_ns()
            trial = subprocess.run([sys.executable, "-ISB", "lifecycle82_child.py", *args],
                                   stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            check(trial.returncode == 0, "trial")
            after = time.time_ns() - time.monotonic_ns()
            check(abs(after-before) < 50_000_000, "clock_shift")
            time.sleep(1)
            check(consumer.poll() is None and thread.is_alive(), "interrupted")
        finally:
            if consumer.poll() is None:
                consumer.terminate()
            consumer.wait(timeout=15)
            thread.join(timeout=5)
    check(not thread.is_alive() and not command("docker", "ps", "-aq"), "unclean")
    marks = Path("wave.clock")
    groups = phases.durations(json.loads(marks.read_text()))
    marks.unlink()
    with Path("durations.json").open("x") as output:
        json.dump(groups, output, sort_keys=True, separators=(",", ":"))
    print("LIFECYCLES", len(groups["setup"]), len(groups["first"]), len(groups["final"]),
          len(groups["follow_up"]), flush=True)


if __name__ == "__main__":
    try:
        collect(sys.argv[1:])
    except Exception as exc:
        safe = type(exc) is ValueError and str(exc) in {
            "unexpected_action", "untrusted_event", "reused", "unpaired", "order", "failed_exit",
            "invalid_event", "clock", "missing_event", "boundary", "count", "guest", "storage",
            "start", "trial", "clock_shift", "interrupted", "unclean"}
        print("LIFECYCLE STOP", str(exc) if safe else "collector", flush=True)
        raise SystemExit(1) from None
