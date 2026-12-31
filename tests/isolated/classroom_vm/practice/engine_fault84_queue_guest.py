"""In-guest QA for the unmodified Queue observer during both real .62 faults."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys

QUEUE_SHA = None
TOOL = "Autograde-Queue-R10.49.62.pyz"
VALID = rb"\[queue:([1-9][0-9]?)\] (engine|interrupted|waiting|resolved) (unknown|offline|needs_grader|ready)\n"
DIAG = {"database", "mismatch", "internal", "configuration", "installation", "stopped", "changed",
        "attention", "cancelled", "interrupted", "engine", "quiet", "waiting", "resolved", "busy", "limit"}


def result(stage, samples, child):
    out, err = child.communicate(timeout=25)
    row = json.loads(out)
    fields = dict(schema="autograde.queue.v1", release="R10.49.62", scope="site", production_approved=False,
                  ok=True, engine="ready", code="resolved", samples=samples,
                  counts=dict(waiting=0, running=0, latest=0, older=0, blocked=0, other_failures=0),
                  follow=dict(tracked=1, completed=1, published=1, held=0, unresolved=0))
    elapsed = row.pop("elapsed_seconds")
    checked = row.pop("checked_at")
    if (err or child.returncode or type(elapsed) is not int or not 5*(samples-1) <= elapsed <= 360
            or not re.fullmatch(r"[0-9T:+-]{25}", checked) or json.dumps(row, sort_keys=True) != json.dumps(fields, sort_keys=True)):
        raise ValueError("unexpected outcome")
    print(f"[QUEUE84] {stage} complete {samples}", flush=True)


class Watch:
    def __init__(self, engine, stage):
        self.stage = stage
        self.samples = 0
        qa = engine.HOME / "qa"
        command = engine.user("env", "PATH=/opt/node/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                              "python3.12", "-ISB", "/opt/" + TOOL, "--profile", str(qa / "stage/classroom.json"),
                              "--kits", str(qa / "standard/server"), "--engine", str(engine.HOME / engine.TOOL),
                              "--json", "--watch-seconds", "300")
        self.child = subprocess.Popen(command, cwd=engine.HOME, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, bufsize=0)

    def step(self):
        readable, _, _ = select.select([self.child.stderr], [], [], 180)
        if not readable:
            raise TimeoutError("observer")
        line = self.child.stderr.readline(128)
        match = re.fullmatch(VALID, line)
        if not match:
            if not line:
                body, _ = self.child.communicate(timeout=25)
                code = json.loads(body)["code"]
                if code in DIAG:
                    print(f"[QUEUE84] {self.stage} rejected {code}", flush=True)
            raise ValueError("unexpected observation")
        self.samples += 1
        if int(match[1]) != self.samples:
            raise ValueError("sample order")
        value = (match[2] + b" " + match[3]).decode("ascii")
        print(f"[QUEUE84] {self.stage} {self.samples} {value}", flush=True)
        return value

    def until(self, target, acceptable):
        while (current := self.step()) != target:
            if current not in acceptable:
                raise ValueError("observer state")

    def close(self):
        if self.child.poll() is None:
            self.child.terminate()
            self.child.wait(timeout=15)
        self.child.stderr.close()
        self.child.stdout.close()


def run(engine, fault):
    engine.need(sha256(Path("/opt", TOOL).read_bytes()).hexdigest() == QUEUE_SHA)
    notice, send = fault.notice, fault.send
    watch = None

    def observed_notice(child, label):
        nonlocal watch
        notice(child, label)
        if label.endswith("-interrupted"):
            engine.need(watch is None)
            watch = Watch(engine, label.split("-")[0])
            engine.need(watch.step() in {"engine offline", "engine unknown"})
        elif label.endswith("-recovered"):
            engine.need(label == watch.stage + "-recovered")
            watch.until("resolved ready", {"interrupted ready", "waiting ready"})
            result(watch.stage, watch.samples, watch.child)
            watch.close()
            watch = None
            # The synthetic student must wait for the observer before stopping the portal.
            send(child, "observed")

    def observed_send(child, text):
        if text == "retry":
            watch.until("interrupted ready", {"engine offline", "engine unknown", "engine needs_grader"})
        send(child, text)

    fault.notice, fault.send = observed_notice, observed_send
    try:
        fault.trial(engine, fault.helper("engine-portal83"))
        engine.need(watch is None)
    finally:
        fault.notice, fault.send = notice, send
        if watch is not None:
            watch.close()


if __name__ == "__main__":
    os.umask(0o077)
    if QUEUE_SHA is None or sys.platform != "linux" or os.getppid() != 1:
        sys.exit("Dedicated guest only")
    spec = spec_from_file_location("engine_fault84", "/opt/engine-fault84.py")
    fault = module_from_spec(spec)
    spec.loader.exec_module(fault)
    engine = fault.helper("engine-unit83")
    try:
        run(engine, fault)
    except Exception as exc:
        frame = exc.__traceback__
        while frame.tb_next:
            frame = frame.tb_next
        engine.signal(f"failed {type(exc).__name__} line {frame.tb_lineno}")
        sys.exit(1)
