"""Two supervised grading outages, exclusively in the one-use systemd field VM."""
from contextlib import contextmanager
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import select
import signal
import stat
import subprocess
import sys
import time


PAYLOAD = None
QUEUE = "Autograde-Queue-d833beb51633.pyz"
BOOT = "field_recovery_boot.py"
SESSION = "field_recovery_session.py"
STATUS = rb"\[queue:([1-9][0-9]?)\] (engine|interrupted|waiting|resolved) (unknown|offline|needs_grader|ready)\n"
ERRORS = {"database", "mismatch", "internal", "configuration", "installation", "stopped", "changed",
          "attention", "cancelled", "interrupted", "engine", "quiet", "waiting", "resolved", "busy", "limit"}
DIAGNOSTIC = (rb"(?:failure [a-zA-Z]{1,40} [0-9,:]{1,120}|unexpected "
              rb"(?:infra_failed|assessment_failed|published|failed|rejected|HTTP[0-9]{3}))\n")


def need(condition):
    if not condition:
        raise ValueError("Recovery check failed")


def isolated():
    need(isinstance(PAYLOAD, dict) and set(PAYLOAD) == {QUEUE, BOOT, SESSION}
         and sys.platform == "linux" and os.geteuid() == 0 and os.getppid() == 1
         and os.uname().machine == "aarch64" and Path(__file__) == Path("/opt/field_recovery_guest.py")
         and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
         and "engine-unit83.service" in Path("/proc/self/cgroup").read_text()
         and {p.name for p in Path("/sys/class/net").iterdir()} == {"lo"})


def load_engine():
    isolated()
    helper = Path("/opt/field_engine_guest.py")
    for path in (helper, *(Path("/opt") / n for n in PAYLOAD)):
        info = path.lstat()
        need(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
             and 0 < info.st_size <= 1 << 20 and info.st_nlink == 1)
        if path != helper:
            need(sha256(path.read_bytes()).hexdigest() == PAYLOAD[path.name])
    spec = spec_from_file_location("field_engine_guest", helper)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    module.guard()
    return module


@contextmanager
def launch(engine, *args, observe=False):
    child = subprocess.Popen(engine.user("python3.12", "-ISB", *args), cwd=engine.HOME,
                             stdin=subprocess.DEVNULL if observe else subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE if observe else subprocess.DEVNULL,
                             bufsize=0)
    try:
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=15)
        for pipe in (child.stdin, child.stdout, child.stderr):
            if pipe is not None:
                pipe.close()


def line(stream, timeout):
    if not select.select([stream], [], [], timeout)[0]:
        raise TimeoutError("Waiting for the guest")
    return stream.readline(192)


def send(child, message):
    child.stdin.write((message + "\n").encode("ascii"))
    child.stdin.flush()


def notice(child, label):
    raw = line(child.stdout, 460)
    if re.fullmatch(DIAGNOSTIC, raw):
        print("[FIELD] " + raw.decode("ascii").strip(), flush=True)
    need(raw == (label + "\n").encode("ascii"))


def check_result(raw, samples):
    row = json.loads(raw)
    expected = dict(schema="autograde.queue.v1", release="d833beb51633", scope="site", production_approved=False,
                    ok=True, engine="ready", code="resolved", samples=samples,
                    counts=dict(waiting=0, running=0, latest=0, older=0, blocked=0, other_failures=0),
                    follow=dict(tracked=1, completed=1, published=1, held=0, unresolved=0))
    elapsed = row.pop("elapsed_seconds")
    stamp = row.pop("checked_at")
    need(type(samples) is int and 3 <= samples <= 26 and type(elapsed) is int
         and 5 * (samples - 2) <= elapsed <= 150 and re.fullmatch(r"[0-9T:+-]{25}", stamp)
         and json.dumps(row, sort_keys=True) == json.dumps(expected, sort_keys=True))


class Watch:
    def __init__(self, child):
        self.child = child
        self.samples = 0

    def until(self, wanted, allowed=()):
        while self.samples < 26:
            raw = line(self.child.stderr, 150)
            if not raw:
                payload, _ = self.child.communicate(timeout=15)
                code = json.loads(payload)["code"]
                if code in ERRORS:
                    print("[FIELD] observer " + code, flush=True)
                raise ValueError("Observer exited")
            match = re.fullmatch(STATUS, raw)
            self.samples += 1
            need(match and int(match[1]) == self.samples)
            state = (match[2] + b" " + match[3]).decode("ascii")
            if state == wanted:
                if state == "resolved ready":
                    out, err = self.child.communicate(timeout=20)
                    need(self.child.returncode == 0 and not err)
                    check_result(out, self.samples)
                return
            need(state in allowed)
        raise TimeoutError("Recovery sample limit")


def crash(engine, pid):
    """Only the identified disposable service process may be terminated."""
    isolated()
    need(pid > 1 and engine.SERVICE == "autograde-grader.service"
         and engine.show("MainPID") == str(pid) and engine.show("ActiveState") == "active"
         and engine.show("FragmentPath") == "/etc/systemd/system/" + engine.SERVICE
         and not os.path.lexists(engine.DEFAULT) and not os.path.lexists("/run/docker.pid"))
    # A pidfd continues to name the same kernel process even if its PID is reused.
    handle = os.pidfd_open(pid)
    try:
        proc = Path("/proc", str(pid))
        need((proc / "exe").resolve(strict=True) == Path("/usr/bin/dockerd")
             and engine.SERVICE in (proc / "cgroup").read_text()
             and b"--config-file=/etc/autograde-grader/daemon.json" in (proc / "cmdline").read_bytes().split(b"\0"))
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            active = engine.docker("ps", "--filter", "label=io.autograde.case", "--filter",
                                   "label=io.autograde.managed=true", "--format", "{{.State}}")
            if active == "running":
                signal.pidfd_send_signal(handle, signal.SIGKILL)
                break
            time.sleep(.025)
        else:
            raise TimeoutError("Managed test not observed")
        need(select.select([handle], [], [], 10)[0])
    finally:
        os.close(handle)
    deadline = time.monotonic() + 145
    while engine.show("ActiveState") != "failed":
        if time.monotonic() > deadline:
            raise TimeoutError("Dedicated service failure")
        time.sleep(.25)
    need(engine.show("Result") == "signal" and engine.show("ExecMainStatus") == "9"
         and engine.show("MainPID") == "0" and not os.path.lexists(engine.RUNTIME))
    engine.run("systemctl", "reset-failed", engine.SERVICE)
    engine.pending()


class Exercise:
    def __init__(self, engine):
        self.engine = engine
        self.statuses = []
        self.signals = []
        self.pid = self.version = None

    def mark(self, label):
        self.engine.signal(label)
        self.signals.append(label)

    def cli(self, label):
        self.engine.cli(label, self.statuses)
        self.signals.append(label)

    def start(self):
        engine = self.engine
        engine.pending()
        engine.run("systemctl", "start", engine.SERVICE)
        pid, version = engine.inspect_engine()
        need(pid != self.pid and self.version in (None, version))
        self.pid, self.version = pid, version
        self.mark("started")
        for command in ("needs_grader", "installed", "passed", "ready"):
            self.cli(command)
        need(not engine.docker("ps", "-aq"))

    def stop(self, *, active=False):
        engine = self.engine
        need(engine.show("MainPID") == str(self.pid))
        if active:
            crash(engine, self.pid)
            self.mark("managed-running")
            self.mark("killed")
        else:
            need(not engine.docker("ps", "-aq"))
            engine.run("systemctl", "stop", engine.SERVICE)
            engine.pending()
            need(engine.show("Result") == "success")
            self.mark("stopped")
        need(not Path("/proc", str(self.pid)).exists() and not os.path.lexists(engine.DEFAULT))
        self.cli("unavailable")

    def edition(self, ed):
        engine = self.engine
        root = engine.HOME / "qa"
        saved = engine.HOME / ("qa-" + ed)
        need(not os.path.lexists(root) and not os.path.lexists(saved))
        command = (str(engine.HOME / engine.TOOL), "run", "--", "python3.12", "-ISB", "/opt/" + BOOT, ed)
        monitor = ("/opt/" + QUEUE, "--root", str(root / "stage/server"), "--engine", command[0],
                   "--watch-seconds", "120", "--json")
        with launch(engine, *command) as child:
            def expect(label):
                notice(child, label)
                self.mark(ed + " " + label)

            expect("baseline")
            for mode in ("offline", "running"):
                expect(mode + "-ready")
                if mode == "offline":
                    self.stop()
                    send(child, "offline")
                    expect("offline-accepted")
                else:
                    need(not engine.docker("ps", "-aq"))
                    send(child, "submit")
                    expect("running-accepted")
                    self.stop(active=True)
                    send(child, "offline")
                expect(mode + "-interrupted")
                with launch(engine, *monitor, observe=True) as tracker:
                    watch = Watch(tracker)
                    watch.until("engine offline")
                    self.mark(ed + " " + mode + " engine offline")
                    self.start()
                    watch.until("interrupted ready", {"engine offline", "engine unknown", "engine needs_grader"})
                    self.mark(ed + " " + mode + " interrupted ready")
                    send(child, "retry")
                    expect(mode + "-recovered")
                    watch.until("resolved ready", {"interrupted ready", "waiting ready"})
                    self.mark(ed + " " + mode + " resolved ready")
                send(child, "observed")
            expect("clean")
            need(child.wait(timeout=30) == 0 and not child.stdout.read(1))
        need(not engine.docker("ps", "-aq") and root.resolve(strict=True) == root and root.stat().st_uid == 1000
             and root.is_dir() and not os.path.lexists(saved))
        root.rename(saved)

    def run(self):
        engine = self.engine
        self.mark("isolated")
        engine.run("ip", "link", "set", "lo", "up")
        engine.install()
        self.start()
        for edition in ("standard", "google"):
            self.edition(edition)
        self.stop()
        need(not os.path.lexists(engine.RUNTIME) and not os.path.lexists("/run/docker.pid"))
        summary = dict(inputs=engine.PINS, extras=PAYLOAD, systemd=int(engine.query("systemctl", "--version").split()[1]),
                       docker=self.version, statuses=self.statuses, signals=self.signals, synthetic=True,
                       production_approved=False)
        data = json.dumps(summary, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
        need(0 < len(data) <= engine.DISK_SIZE - 512)
        with engine.DISK.open("r+b") as stream:
            need(stream.read(engine.DISK_SIZE + 1) == engine.HEADER.ljust(engine.DISK_SIZE, b"\0"))
            stream.seek(512)
            need(stream.write(data) == len(data))
            stream.flush()
            os.fsync(stream.fileno())
        engine.signal("receipt " + sha256(data).hexdigest())


if __name__ == "__main__":
    os.umask(0o077)
    try:
        Exercise(load_engine()).run()
    except Exception as error:
        frame = error.__traceback__
        while frame and frame.tb_next and frame.tb_next.tb_frame.f_code.co_filename == __file__:
            frame = frame.tb_next
        print(f"[FIELD] failed {type(error).__name__} line {frame.tb_lineno}", flush=True)
        sys.exit(1)
