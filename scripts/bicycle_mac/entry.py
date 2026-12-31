"""Private Mac trial. The launcher receives closed stage codes only, never browser output."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
from queue import SimpleQueue
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading

ROOT = Path(__file__).resolve().parent
PACKAGES = ROOT / "Engine/Python/packages"
CLI = Path("/Applications/Docker.app/Contents/Resources/bin")
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
FAILURES = {
    "missing": "MISSING", "identity": "CONFLICT", "store": "STORE", "load": "LOAD",
    "remote": "REMOTE", "platform": "PLATFORM", "engine": "DOCKER", "docker": "DOCKER",
    "storage": "SPACE", "probe": "PROBE",
}


class Issue(Exception):
    pass


def grader(install, expected):
    # This bundled verifier checks the existing namespace and refuses tag replacement.
    option = "--install" if install else "--check"
    try:
        proc = subprocess.run([sys.executable, "-IBS", ROOT / "Grader.pyz", option, "--json"],
                              stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=270 if install else 85)
        data = json.loads(proc.stdout)
        if not isinstance(data, dict):
            raise ValueError
        if proc.returncode or data.get("ok") is not True:
            raise Issue(FAILURES.get(data.get("error"), "GRADER"))
        if (data.get("runner_image") != expected or data.get("arch") != "arm64"
                or data.get("probe") != "ok" or data.get("status") not in (("installed", "reused") if install else ("reused",))):
            raise Issue("CONFLICT")
    except (ValueError, OSError, TypeError, subprocess.SubprocessError):
        raise Issue("GRADER") from None


def local_engine():
    """Fix this session to one local context. Never edit the user's Docker settings."""
    if not os.access(CLI / "docker", os.X_OK):
        raise Issue("DOCKER")
    try:
        data = subprocess.check_output([CLI / "docker", "context", "inspect", "--format",
                                        "{{.Endpoints.docker.Host}}"], timeout=10, text=True,
                                       stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.SubprocessError):
        raise Issue("DOCKER") from None
    if not data.startswith("unix:///") or not data[8:].strip("/") or not data.isprintable() or any(c in data for c in "?#"):
        raise Issue("REMOTE")
    os.environ["DOCKER_HOST"] = data


def command_pipe(queue):
    # Reading the unbuffered descriptor also permits a clean interpreter exit if
    # the child stops while the window still owns the write end.
    pending = b""
    try:
        while block := os.read(0, 128):
            pending += block
            while b"\n" in pending:
                word, pending = pending.split(b"\n", 1)
                if word == b"show-guide":
                    queue.put("show-guide")
                elif word == b"finish":
                    return
            if len(pending) > 128:
                return
    finally:
        queue.put("finish")


def session(mode, notify):
    if (not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode or not __debug__
            or sys.version_info[:2] != (3, 12) or os.geteuid() == 0
            or Path(sys.executable).resolve() != ROOT / "Engine/Python/bin/python3"):
        raise Issue("RUNTIME")
    if ":" in str(ROOT):
        raise Issue("LOCATION")
    sys.path[:0] = [str(ROOT / "Room"), str(PACKAGES)]
    os.environ.update(PATH=os.pathsep.join([str(PACKAGES / "playwright/driver"),
                      str(ROOT / "Engine/Proxy/bin"), str(CLI), "/usr/bin", "/bin", "/usr/sbin", "/sbin"]),
                      PLAYWRIGHT_NODEJS_PATH=str(PACKAGES / "playwright/driver/node"),
                      NEXT_TELEMETRY_DISABLED="1")
    import faculty_live as live
    import live_supervisor
    import lesson_check
    import workspace_check
    if not os.access(CHROME, os.X_OK):
        raise Issue("CHROME")
    interactive = mode in ("--live", "--desk-check", "--sections", "--sections-desk-check",
                           "--workbook", "--workbook-desk-check")
    commands = SimpleQueue()
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True
        commands.put("finish")

    # Do not interrupt an ExitStack while children are starting or shutting down.
    # The non-interactive check stops between steps, after releasing the browser.
    def checkpoint(code):
        if stopped:
            raise Issue("CANCEL")
        notify(code)

    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, stop)
    with ExitStack() as locks:
        try:
            locks.enter_context(live.single_session(Path(__file__)))
        except live.TrialError:
            raise Issue("BUSY") from None
        checkpoint("ENGINE")
        local_engine()
        if stopped:
            raise Issue("CANCEL")
        grader(mode == "--install", live.IMAGE)
        # The image probe uses stdin. Only the actual exercise tests the
        # read-only submission mount and the score of each reference answer.
        checkpoint("FILES")
        issue = workspace_check.check(live)
        if stopped:
            raise Issue("CANCEL")
        if issue:
            raise Issue(issue if issue in {"WORKSPACE", "SPACE", "DOCKER", "REMOTE", "GRADER"} else "GRADER")
        if mode == "--install":
            return "INSTALLED"
        if interactive:
            threading.Thread(target=command_pipe, args=(commands,), daemon=True).start()
        checkpoint("PORTAL")
        ready = False
        with TemporaryDirectory(prefix="ag-faculty-") as directory:
            temp = Path(directory).resolve()
            if not temp.is_relative_to(Path(os.environ["TMPDIR"]).resolve()):
                raise Issue("SPACE")
            def progress(value):
                nonlocal ready
                if value == "READY":
                    ready = True
                    notify("READY")
                elif value == "GUIDE" and mode in ("--sections-desk-check", "--workbook-desk-check"):
                    notify("GUIDE")

            if mode in ("--workbook", "--workbook-check", "--workbook-desk-check"):
                import workbook_room
                workbook_room.run(live, temp, mode, commands, checkpoint, progress)
            elif mode in ("--sections", "--sections-check", "--sections-desk-check"):
                import section_room
                section_room.run(live, temp, mode, commands, checkpoint, progress)
            else:
                with live.class_server(temp) as room:
                    checkpoint("BROWSER")
                    if interactive:
                        live_supervisor.run(live, room, temp, commands, progress, headless=mode == "--desk-check")
                    else:
                        from playwright.sync_api import sync_playwright
                        with sync_playwright() as api, api.chromium.launch(
                            channel="chrome", headless=True, chromium_sandbox=True,
                            args=[live.certificate_flag(room[1]), "--no-proxy-server"],
                            handle_sigint=False, handle_sighup=False, handle_sigterm=False,
                        ) as browser:
                            trial = live.Trial(browser, room, temp, check=True)
                            lesson_check.run(trial, checkpoint)
            notify("CLEAN")
        if temp.exists():
            raise Issue("CLEANUP")
        if mode in ("--desk-check", "--sections-desk-check", "--workbook-desk-check") and not ready:
            raise Issue("BROWSER")
        if stopped and not interactive:
            raise Issue("CANCEL")
    return "CLOSED" if interactive else "PASSED"


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {
        "--live", "--desk-check", "--check", "--install", "--sections", "--sections-check", "--sections-desk-check",
        "--workbook", "--workbook-check", "--workbook-desk-check",
    }:
        return 2
    os.umask(0o077)
    stage = "RUNTIME"
    channel = sys.stdout

    def notify(code):
        nonlocal stage
        stage = code
        try:
            print(code, file=channel, flush=True)
        except BrokenPipeError:
            pass

    with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
        try:
            done = session(sys.argv[1], notify)
        except Issue as error:
            notify("FAIL-" + str(error))
            return 1
        except Exception:
            notify("FAIL-" + stage)
            return 1
        notify(done)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
