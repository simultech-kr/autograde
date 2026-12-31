"""Synthetic Mac launcher contract. No Docker calls, user sessions, sockets or real stdin."""
from contextlib import contextmanager, nullcontext
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.bicycle_mac import entry
finally:
    sys.path.pop(0)


IMAGE = "synthetic-image"
SUCCESS = dict(ok=True, runner_image=IMAGE, arch="arm64", probe="ok", status="reused")
LOCAL = "unix:///synthetic/test.sock"


@pytest.fixture
def launch(monkeypatch, tmp_path):
    work = tmp_path.resolve()
    root = work / "교수자 시연" / "Resources"
    executable = root / "Engine/Python/bin/python3"
    fs = SimpleNamespace(access=Mock(return_value=True), X_OK=os.X_OK, pathsep=os.pathsep,
                         environ=dict(TMPDIR=str(work)), geteuid=lambda: 501, devnull=os.devnull,
                         read=Mock(return_value=b""), umask=Mock())
    isolated = SimpleNamespace(executable=str(executable), version_info=(3, 12, 16),
                               flags=SimpleNamespace(isolated=True, no_site=True), dont_write_bytecode=True,
                               argv=["entry.py", "--check"], path=[], stdout=StringIO())
    process = SimpleNamespace(run=Mock(), check_output=Mock(return_value=LOCAL + "\n"),
                              PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL,
                              SubprocessError=subprocess.SubprocessError)
    process.run.return_value = SimpleNamespace(stdout=json.dumps(SUCCESS).encode(), returncode=0)
    for attr, value in [("sys", isolated), ("os", fs), ("subprocess", process), ("ROOT", root),
                        ("PACKAGES", root / "Engine/Python/packages")]:
        monkeypatch.setattr(entry, attr, value)
    return SimpleNamespace(sys=isolated, os=fs, cmd=process, work=work)


@pytest.mark.parametrize(("install", "status"), [(False, "reused"), (True, "installed"), (True, "reused")])
def test_grader_changes_storage_only_after_an_install_request(launch, install, status):
    launch.cmd.run.return_value.stdout = json.dumps(dict(SUCCESS, status=status)).encode()
    entry.grader(install, IMAGE)
    launch.cmd.run.assert_called_once_with(
        [launch.sys.executable, "-IBS", entry.ROOT / "Grader.pyz", "--install" if install else "--check", "--json"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=270 if install else 85)


@pytest.mark.parametrize("change", [
    {"runner_image": "different"}, {"arch": "amd64"}, {"status": "installed"},
    {"status": "unknown"}, {"probe": "failed"},
])
def test_grader_rejects_an_inconsistent_success(launch, change):
    launch.cmd.run.return_value.stdout = json.dumps(SUCCESS | change).encode()
    with pytest.raises(entry.Issue, match="^CONFLICT$"):
        entry.grader(False, IMAGE)


@pytest.mark.parametrize(("error", "code"), [
    ("missing", "MISSING"), ("identity", "CONFLICT"), ("storage", "SPACE"), ("load", "LOAD"),
    ("platform", "PLATFORM"), ("store", "STORE"), ("probe", "PROBE"), ("remote", "REMOTE"),
    ("engine", "DOCKER"), ("docker", "DOCKER"), ("untrusted error text", "GRADER"), (["invalid"], "GRADER"),
])
def test_grader_only_returns_known_error_codes(launch, error, code):
    launch.cmd.run.return_value = SimpleNamespace(returncode=1, stdout=json.dumps({"error": error}).encode())
    with pytest.raises(entry.Issue, match=f"^{code}$"):
        entry.grader(False, IMAGE)


@pytest.mark.parametrize("bad", [b"unexpected output", b"[]", b'{"ok":1}', b"\xff",
                                 subprocess.TimeoutExpired("synthetic command", 85), OSError("synthetic")])
def test_grader_malformed_output_or_interruption_is_not_success(launch, bad):
    if isinstance(bad, bytes):
        launch.cmd.run.return_value.stdout = bad
    else:
        launch.cmd.run.side_effect = bad
    with pytest.raises(entry.Issue, match="^GRADER$"):
        entry.grader(False, IMAGE)


@pytest.mark.parametrize("value", [
    "ssh://example.invalid", "tcp://127.0.0.1:2375", "https://example.invalid",
    "unix://host/remote", "unix://relative", "unix:///", "unix:////", "",
    LOCAL + "?mode=remote", LOCAL + "#fragment", LOCAL + "\n" + LOCAL, LOCAL + "\x00",
])
def test_engine_never_uses_a_remote_or_ambiguous_endpoint(launch, value):
    launch.cmd.check_output.return_value = value
    with pytest.raises(entry.Issue, match="^REMOTE$"):
        entry.local_engine()
    assert "DOCKER_HOST" not in launch.os.environ
    launch.cmd.run.assert_not_called()


def test_engine_only_reads_the_current_desktop_context(launch):
    entry.local_engine()
    launch.cmd.check_output.assert_called_once_with(
        [entry.CLI / "docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        timeout=10, text=True, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert launch.os.environ["DOCKER_HOST"] == LOCAL
    assert "DOCKER_CONTEXT" not in launch.os.environ
    launch.cmd.run.assert_not_called()


@pytest.mark.parametrize("fault", ["absent", "timeout", "denied"])
def test_missing_or_unavailable_desktop_never_runs_grader(launch, fault):
    launch.os.access.return_value = fault != "absent"
    launch.cmd.check_output.side_effect = (PermissionError() if fault == "denied"
                                           else subprocess.TimeoutExpired("synthetic", 10))
    with pytest.raises(entry.Issue, match="^DOCKER$"):
        entry.local_engine()
    assert launch.cmd.check_output.call_count == (0 if fault == "absent" else 1)
    launch.cmd.run.assert_not_called()


@pytest.mark.parametrize(("chunks", "commands"), [
    ([b""], ["finish"]),
    ([b"show-", b"guide\nshow-guide\n", b"fin", b"ish\nshow-guide\n"], ["show-guide", "show-guide", "finish"]),
    ([b"show-guide\nfinish\n", b"show-guide\n"], ["show-guide", "finish"]),
    ([b"show-guide", b""], ["finish"]),
    ([b"unknown\n\xff\n\n", b""], ["finish"]),
    ([b"x" * 128, b"x", b"show-guide\n"], ["finish"]),
])
def test_pipe_parses_complete_commands_only_and_finishes_once(launch, chunks, commands):
    output = []
    launch.os.read.side_effect = chunks
    entry.command_pipe(SimpleNamespace(put=output.append))
    assert output == commands
    assert all(call.args == (0, 128) for call in launch.os.read.call_args_list)


@pytest.fixture
def classroom(launch, monkeypatch):
    @contextmanager
    def server(folder):
        assert folder.parent == launch.work
        launch.temp = folder
        (folder / "synthetic").write_text("test data")
        yield ("web", "certificate")

    live = SimpleNamespace(IMAGE=IMAGE, single_session=lambda _: nullcontext(), TrialError=RuntimeError, class_server=server,
                           certificate_flag=lambda cert: "--fake-" + cert, Trial=Mock(return_value="trial"))
    chromium = SimpleNamespace(launch=Mock(return_value=nullcontext("browser")))
    api = SimpleNamespace(sync_playwright=lambda: nullcontext(SimpleNamespace(chromium=chromium)))
    launch.live = live
    launch.browser = chromium.launch
    launch.supervisor = Mock()
    launch.lesson = Mock()
    launch.workspace = Mock(return_value=None)
    monkeypatch.setitem(sys.modules, "workspace_check", SimpleNamespace(check=launch.workspace))
    monkeypatch.setitem(sys.modules, "faculty_live", live)
    monkeypatch.setitem(sys.modules, "live_supervisor", SimpleNamespace(run=launch.supervisor))
    monkeypatch.setitem(sys.modules, "lesson_check", SimpleNamespace(run=launch.lesson))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", api)
    monkeypatch.setattr(entry, "TemporaryDirectory", lambda **kw: TemporaryDirectory(dir=launch.work, **kw))
    # Never change the test process signal handlers, stdin, environment, or import paths.
    monkeypatch.setattr(entry, "signal", SimpleNamespace(SIGTERM=1, SIGHUP=2, SIGINT=3, signal=Mock()))
    monkeypatch.setattr(entry, "threading", SimpleNamespace(
        Thread=lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args))))
    return launch


def test_check_runs_headless_with_local_tools_and_discards_the_trial(classroom):
    assert entry.main() == 0
    assert classroom.sys.stdout.getvalue().splitlines() == ["ENGINE", "FILES", "PORTAL", "BROWSER", "CLEAN", "PASSED"]
    assert classroom.cmd.run.call_args.args[0][-2:] == ["--check", "--json"]
    assert classroom.sys.path == [str(entry.ROOT / "Room"), str(entry.PACKAGES)]
    assert classroom.os.environ["PLAYWRIGHT_NODEJS_PATH"] == str(entry.PACKAGES / "playwright/driver/node")
    assert classroom.os.environ["NEXT_TELEMETRY_DISABLED"] == "1"
    options = classroom.browser.call_args.kwargs
    assert options["channel"] == "chrome" and options["headless"] and options["chromium_sandbox"]
    assert "--no-proxy-server" in options["args"]
    assert classroom.live.Trial.call_args.kwargs == {"check": True}
    assert classroom.lesson.call_args.args[0] == "trial"
    classroom.supervisor.assert_not_called()
    classroom.os.umask.assert_called_once_with(0o077)
    assert not classroom.temp.exists()


def test_install_is_separate_and_stops_after_verification(classroom):
    classroom.sys.argv[1] = "--install"
    assert entry.main() == 0
    assert classroom.sys.stdout.getvalue().splitlines() == ["ENGINE", "FILES", "INSTALLED"]
    classroom.workspace.assert_called_once_with(classroom.live)
    assert classroom.cmd.run.call_args.args[0][-2:] == ["--install", "--json"]
    classroom.browser.assert_not_called()
    classroom.lesson.assert_not_called()
    assert not hasattr(classroom, "temp")


@pytest.mark.parametrize(("mode", "headless"), [("--live", False), ("--desk-check", True)])
def test_interactive_session_forwards_ready_and_closes_on_eof(classroom, mode, headless):
    def run(live, room, temp, commands, progress, **kwargs):
        assert kwargs == {"headless": headless}
        assert commands.get_nowait() == "finish"
        progress("ignored")
        progress("READY")
    classroom.sys.argv[1] = mode
    classroom.supervisor.side_effect = run
    assert entry.main() == 0
    assert classroom.sys.stdout.getvalue().splitlines() == ["ENGINE", "FILES", "PORTAL", "BROWSER", "READY", "CLEAN", "CLOSED"]
    assert classroom.cmd.run.call_args.args[0][-2:] == ["--check", "--json"]
    assert not classroom.temp.exists()


def test_failure_reports_only_stage_and_deletes_temporary_state(classroom, capsys):
    def interrupted(_, notify):
        notify("SAVE")
        print("synthetic private detail")
        print("synthetic private detail", file=sys.stderr)
        raise RuntimeError("synthetic private detail")
    classroom.lesson.side_effect = interrupted
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue().splitlines() == ["ENGINE", "FILES", "PORTAL", "BROWSER", "SAVE", "FAIL-SAVE"]
    assert capsys.readouterr() == ("", "")
    assert not classroom.temp.exists()


def test_unapproved_modes_and_runtime_fail_before_inspecting_docker(classroom):
    for args in ([], ["--other"], ["--check", "--install"]):
        classroom.sys.argv = ["entry.py", *args]
        assert entry.main() == 2
    classroom.sys.argv = ["entry.py", "--live"]
    classroom.sys.flags.no_site = False
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue() == "FAIL-RUNTIME\n"
    classroom.cmd.check_output.assert_not_called()
    classroom.cmd.run.assert_not_called()


def test_missing_image_cannot_install_itself_or_start_a_session(classroom):
    classroom.cmd.run.return_value = SimpleNamespace(returncode=1, stdout=b'{"error":"missing"}')
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue() == "ENGINE\nFAIL-MISSING\n"
    assert classroom.cmd.run.call_count == 1
    assert classroom.cmd.run.call_args.args[0][-2:] == ["--check", "--json"]
    classroom.browser.assert_not_called()
    assert not hasattr(classroom, "temp")


def test_cloud_context_never_reaches_the_installer(classroom):
    classroom.sys.argv[1] = "--install"
    classroom.cmd.check_output.return_value = "ssh://remote.invalid"
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue() == "ENGINE\nFAIL-REMOTE\n"
    classroom.cmd.run.assert_not_called()
    assert not hasattr(classroom, "temp")


def test_missing_chrome_prevents_host_changes(classroom):
    classroom.os.access.side_effect = lambda path, mode: path != entry.CHROME
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue() == "FAIL-CHROME\n"
    classroom.cmd.check_output.assert_not_called()
    classroom.cmd.run.assert_not_called()


def test_wrong_temp_root_is_rejected_before_creating_a_classroom(classroom):
    classroom.os.environ["TMPDIR"] = str(classroom.work / "other")
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue().endswith("PORTAL\nFAIL-SPACE\n")
    assert not hasattr(classroom, "temp") and not list(classroom.work.iterdir())


def test_stale_files_after_exit_cannot_be_reported_as_a_success(classroom, monkeypatch):
    # Deliberately substitute an unmanaged synthetic folder for TemporaryDirectory.
    stale = classroom.work / "incomplete-cleanup"
    stale.mkdir()
    monkeypatch.setattr(entry, "TemporaryDirectory", lambda **kw: nullcontext(stale))
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue().endswith("CLEAN\nFAIL-CLEANUP\n")
    assert (stale / "synthetic").is_file()


def test_broken_output_pipe_does_not_interrupt_cleanup(classroom):
    classroom.sys.stdout = Mock()
    classroom.sys.stdout.write.side_effect = BrokenPipeError
    assert entry.main() == 0
    assert not classroom.temp.exists()


def _stop(signum):
    # Exercise the callback the launcher registered, not a process-wide signal.
    installed = {sig: handler for (sig, handler), _ in entry.signal.signal.call_args_list}
    assert set(installed) == {entry.signal.SIGTERM, entry.signal.SIGHUP, entry.signal.SIGINT}
    installed[signum](signum, None)


@pytest.mark.parametrize("signum", [1, 2, 3])
def test_interrupted_check_stops_at_next_checkpoint_and_cleans_up(classroom, signum):
    def interrupted(_, notify):
        notify("SAVE")
        _stop(signum)
        assert (classroom.temp / "synthetic").is_file()
        notify("FIRST")
        pytest.fail("No submission after a cancellation")
    classroom.lesson.side_effect = interrupted
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue().endswith("SAVE\nFAIL-CANCEL\n")
    assert not classroom.temp.exists()


def test_stop_after_last_checkpoint_does_not_claim_a_complete_rehearsal(classroom):
    classroom.lesson.side_effect = lambda *_: _stop(entry.signal.SIGTERM)
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue().endswith("CLEAN\nFAIL-CANCEL\n")
    assert not classroom.temp.exists()


def test_stop_during_preparation_never_starts_a_browser(classroom):
    def during_grader(*args, **kwargs):
        _stop(entry.signal.SIGHUP)
        return classroom.cmd.run.return_value
    classroom.cmd.run.side_effect = during_grader
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue().splitlines() == ["ENGINE", "FAIL-CANCEL"]
    classroom.browser.assert_not_called()
    assert not hasattr(classroom, "temp")


def test_live_signal_posts_finish_without_interrupting_the_supervisor(classroom, monkeypatch):
    # Hold the input side open. The signal, rather than EOF, must wake the queue.
    monkeypatch.setattr(entry.threading, "Thread", Mock())
    def finish(live, room, temp, commands, progress, **kwargs):
        assert commands.empty()
        progress("READY")
        _stop(entry.signal.SIGINT)
        assert commands.get_nowait() == "finish" and temp.exists()
    classroom.sys.argv[1] = "--live"
    classroom.supervisor.side_effect = finish
    assert entry.main() == 0
    assert classroom.sys.stdout.getvalue().endswith("READY\nCLEAN\nCLOSED\n")
    assert not classroom.temp.exists()


def test_desk_check_requires_browser_readiness_even_on_clean_exit(classroom):
    classroom.sys.argv[1] = "--desk-check"
    classroom.supervisor.side_effect = lambda live, room, temp, commands, progress, **kwargs: progress("OTHER")
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue().endswith("BROWSER\nCLEAN\nFAIL-BROWSER\n")
    assert not classroom.temp.exists()


@pytest.mark.parametrize("mode", ["--install", "--check", "--live", "--desk-check"])
def test_stop_while_inspecting_docker_never_runs_the_grader_or_installer(classroom, mode):
    def during_engine(*args, **kwargs):
        _stop(entry.signal.SIGTERM)
        return LOCAL
    classroom.sys.argv[1] = mode
    classroom.cmd.check_output.side_effect = during_engine
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue().splitlines() == ["ENGINE", "FAIL-CANCEL"]
    classroom.cmd.run.assert_not_called()
    classroom.browser.assert_not_called()
    classroom.supervisor.assert_not_called()
    assert not hasattr(classroom, "temp")


@pytest.mark.parametrize("mode", ["--live", "--desk-check", "--check", "--install"])
@pytest.mark.parametrize("reason", ["WORKSPACE", "SPACE", "DOCKER", "REMOTE", "GRADER", "private detail"])
def test_each_mode_requires_workspace_grading_before_reporting_success(classroom, mode, reason):
    classroom.sys.argv[1] = mode
    classroom.workspace.return_value = reason
    assert entry.main() == 1
    code = "GRADER" if reason == "private detail" else reason
    assert classroom.sys.stdout.getvalue().splitlines() == ["ENGINE", "FILES", "FAIL-" + code]
    classroom.workspace.assert_called_once_with(classroom.live)
    classroom.lesson.assert_not_called()
    classroom.supervisor.assert_not_called()
    assert not hasattr(classroom, "temp")


def test_another_native_window_does_not_touch_engine_while_class_running(classroom):
    @contextmanager
    def taken(path):
        raise classroom.live.TrialError("private file already in use")
        yield

    classroom.live.single_session = taken
    classroom.sys.argv[1] = "--install"
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue() == "FAIL-BUSY\n"
    classroom.workspace.assert_not_called()
    classroom.cmd.check_output.assert_not_called()
    classroom.cmd.run.assert_not_called()


@pytest.mark.parametrize("stop_at", ["load", "grade"])
def test_stop_during_install_never_reports_installed(classroom, stop_at):
    classroom.sys.argv[1] = "--install"

    def stop(*args, **kwargs):
        _stop(entry.signal.SIGTERM)
        return classroom.cmd.run.return_value if stop_at == "load" else None

    check = stop_at == "grade"
    (classroom.workspace if check else classroom.cmd.run).side_effect = stop
    assert entry.main() == 1
    assert classroom.sys.stdout.getvalue().splitlines() == ["ENGINE", *(["FILES"] if check else []), "FAIL-CANCEL"]
    assert classroom.workspace.call_count == int(check)
    assert not hasattr(classroom, "temp")

