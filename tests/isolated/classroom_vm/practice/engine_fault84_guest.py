"""Controller in the disposable .62 fault VM only. The server stays up during engine stops."""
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


def notice(child, expected):
    readable, _, _ = select.select([child.stdout], [], [], 1100)
    if not readable:
        raise TimeoutError("trial")
    line = child.stdout.readline(128)
    if re.fullmatch(rb"(?:failure [a-zA-Z]{1,40} [0-9,:]{1,50}|unexpected (?:infra_failed|assessment_failed|published|failed|rejected|HTTP[0-9]{3}))\n", line):
        print("[FAULT84] " + line.decode().strip(), flush=True)
    if line != (expected + "\n").encode():
        raise ValueError("trial")
    print("[FAULT84] " + expected, flush=True)


def send(child, text):
    child.stdin.write(text.encode() + b"\n")
    child.stdin.flush()


def active_stop(engine, states, started):
    pid = started[0]
    engine.need(int(engine.show("MainPID")) == pid)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        state = engine.docker("ps", "--filter", "label=io.autograde.case", "--filter",
                              "label=io.autograde.managed=true", "--format", "{{.State}}")
        if state == "running":
            break
        time.sleep(.025)
    else:
        raise TimeoutError("Managed job not observed")
    engine.signal("managed-running")
    engine.run("systemctl", "stop", engine.SERVICE)
    engine.pending()
    engine.need(not Path("/proc", str(pid)).exists() and engine.show("Result") == "success")
    engine.signal("stopped")
    engine.cli("unavailable", states)


def trial(engine, prior):
    engine.guard()
    engine.need(sha256(Path("/opt/portal83.tar").read_bytes()).hexdigest() == FIXTURE_SHA)
    engine.signal("isolated")
    engine.install()
    engine.pending()
    engine.run("ip", "link", "set", "lo", "up")
    states = []
    engine.cli("unavailable", states)
    started = prior.start(engine, states)
    version = started[1]
    script = prior.BOOTSTRAP.replace("engine_portal83_session.py", "engine_fault84_session.py")
    command = engine.user("env", "PATH=/opt/node/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                          "python3.12", "-ISB", str(engine.HOME / engine.TOOL), "run", "--",
                          "/bin/bash", "-ec", script)
    with subprocess.Popen(command, cwd=engine.HOME, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, bufsize=0) as child:
        try:
            notice(child, "setup")
            notice(child, "baseline")
            for stage in ("offline", "running"):
                notice(child, stage + "-ready")
                if stage == "offline":
                    prior.stop(engine, states, started)
                    send(child, "offline")
                    notice(child, "offline-accepted")
                else:
                    engine.need(not engine.docker("ps", "-aq"))
                    send(child, "submit")
                    notice(child, "running-accepted")
                    active_stop(engine, states, started)
                    send(child, "offline")
                for label in ("persisted", "separate", "interrupted"):
                    notice(child, stage + "-" + label)
                new = prior.start(engine, states)
                engine.need(new[0] != started[0] and new[1] == version)
                started = new
                send(child, "retry")
                notice(child, stage + "-requested")
                notice(child, stage + "-recovered")
            notice(child, "history")
            notice(child, "clean")
            engine.need(child.wait(timeout=20) == 0 and not child.stdout.read(1))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=15)
    engine.need(prior.stop(engine, states, started) == version)
    engine.need(not os.path.lexists(engine.DEFAULT) and os.listdir("/sys/class/net") == ["lo"])
    report = dict(inputs=engine.PINS, qa_sha256=FIXTURE_SHA, release="R10.49.62", edition="standard",
                  pid1="systemd", systemd=int(engine.query("systemctl", "--version").split()[1]),
                  ubuntu="24.04", cpu="arm64", docker=version, operator_uid=1000, docker_group=False,
                  node="v26.15.1", engine_starts=3, engine_clean_stops=3, engine_status=states,
                  engine_image_sha256=engine.IMAGE, private_mount=True, mount_bytes=engine.CAP,
                  residual_mounts=0, orphan_containers=0, portal_clean_stops=1, portal_starts=1, mfa=True,
                  network_interfaces=["lo"], setup_installations=1, scores=[60, 100, 60, 60],
                  formal_receipts=4, source_hashes_verified=4, logout_verified=True,
                  faults=["engine_offline_before_upload", "engine_stop_while_managed_container_running"],
                  interrupted_receipts=2, interrupted_status="infra_failed", failure_code="sandbox_execution_failed",
                  while_interrupted=dict(upload_http=202, result_http=404, score=None, previous_best=100,
                                         student_interrupted=True, instructor_recovery_form=True, rows_with_grade=0),
                  recovery=dict(request_http=303, instructor_requests=2, retries_per_receipt=1,
                                same_submission_id=True, same_receipt_record=True, same_received_at=True,
                                same_digest=True, score=60, previous_best=100, no_automatic_retry=True))
    data = json.dumps(report, separators=(",", ":"), sort_keys=True).encode()
    engine.need(0 < len(data) < 8192)
    with engine.DISK.open("r+b") as disk:
        disk.seek(512)
        disk.write(data)
        disk.flush()
        os.fsync(disk.fileno())
    engine.signal("receipt " + sha256(data).hexdigest())


def helper(name):
    spec = spec_from_file_location(name.replace("-", "_"), "/opt/" + name + ".py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if __name__ == "__main__":
    os.umask(0o077)
    if FIXTURE_SHA is None or sys.platform != "linux" or os.getppid() != 1:
        sys.exit("Dedicated guest only")
    engine = helper("engine-unit83")
    try:
        trial(engine, helper("engine-portal83"))
    except Exception as exc:
        frame = exc.__traceback__
        while frame.tb_next:
            frame = frame.tb_next
        engine.signal(f"failed {type(exc).__name__} line {frame.tb_lineno}")
        sys.exit(1)
