"""Lifecycle checks for the Ubuntu x86-64 classroom trial. No production code."""
from contextlib import contextmanager
import json
from pathlib import Path


class StartupFailure(RuntimeError):
    """The shipped launcher explicitly failed its readiness loop."""


def readiness_failed(child):
    if child.returncode != 1:
        return False
    try:
        result = json.loads(child.stderr.splitlines()[-1])
    except (IndexError, TypeError, ValueError, RecursionError, AttributeError):
        return False
    return result == {"ok": False, "error": "RuntimeError",
                      "message": "startup failed; inspect logs/portal.log, web.log and supervisor.log"}


def _stop(run):
    stopped = run("stop")
    if stopped.get("portal_shutdown") != "clean" or run("status").get("running") is not False:
        raise RuntimeError("Unexpected shutdown result")


def _report(stage, failure):
    # Do not emit exception messages, environment, source text or filesystem paths.
    category = next((t.__name__ for t in (StartupFailure, AssertionError, KeyError, RuntimeError,
                                          TypeError, ValueError, OSError, ImportError, TimeoutError)
                     if type(failure) is t), "other")
    print("Service failure", stage, category, flush=True)
    tb = failure.__traceback__
    while tb is not None:
        name = Path(tb.tb_frame.f_code.co_filename).name
        if name in {"check_setup_first_class.py", "ide_vm_install.py", "check_installed_accounts.py",
                    "receipt_amd64_probe.py", "check_account_release.py", "test_python_https_classroom.py"}:
            print("Trace", name, tb.tb_lineno, flush=True)
        tb = tb.tb_next


def _state(root, run):
    status = run("status")
    label = "stopped" if status == {"running": False} else (
        "busy" if status.get("control_unavailable") else "running" if status.get("running") else "unknown")
    print("QA observed", label, flush=True)
    for name in ("supervisor", "web", "portal"):
        path = root / "logs" / (name + ".log")
        if not path.is_file() or path.resolve(strict=True) != path:
            continue
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 65536))
            data = stream.read(65536)
        tags = [s for s in ("Traceback", "SIGSEGV", "SIGKILL", "SIGILL", "SIGABRT", "MemoryError",
                             "EADDRINUSE", "OperationalError", "PermissionError", "TypeError", "ENOENT",
                             "Ready in", "Application startup complete", "Shutting down", "Error:")
                if s.encode() in data]
        print("QA service indicators", name, json.dumps(tags), flush=True)
    return status


@contextmanager
def service_trial(run, check_ports, restored, root):
    phase = "restored" if restored else "initial"
    print("QA start", phase, flush=True)
    started = False
    try:
        try:
            result = run("start")
        except StartupFailure as error:
            _report(phase, error)
            if not restored:
                raise
            # One more invocation of the actual CLI, only if the failed
            # start left no active owner and all listeners are free.
            status = _state(root, run)
            if status != {"running": False} or status["running"] is not False:
                raise
            check_ports()
            print("QA retry restored stopped ports-free", flush=True)
            result = run("start")
        started = True
        if not result.get("checks") or not all(result["checks"].values()):
            raise RuntimeError("Start checks failed")
        print("QA started", phase, flush=True)
        yield
    except BaseException as original:
        _report(phase + "-aborted", original)
        try:
            _state(root, run)
        except Exception as observation:
            _report("observation", observation)
        if started:
            try:
                _stop(run)
            except Exception as cleanup:
                _report("cleanup", cleanup)
        raise
    else:
        _stop(run)
        print("QA stopped", phase, flush=True)
