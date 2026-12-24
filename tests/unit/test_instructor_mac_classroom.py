"""Finder classroom bridge tests with synthetic inputs and no Mac apps or Docker."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace

import pytest


pytest.importorskip("fcntl")
BRIDGE = Path(__file__).resolve().parents[2] / "ide/instructor-mac/Classroom.py"
SPEC = importlib.util.spec_from_file_location("mac_classroom", BRIDGE)
bridge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bridge)


def test_native_assistance_keeps_nonce_and_no_terminal_required():
    text = (BRIDGE.parents[2] / "scripts/python_demo_console.html").read_bytes()
    localized = bridge.native_text(text)
    assert "터미널".encode() not in localized
    assert "data.seat==='starting'?'시연 IDE 준비 중':active?'시연 IDE 실행 중'".encode() in localized
    assert localized.count("교수자 화면 열기".encode()) >= 2
    assert localized.count(b"__NONCE__") == text.count(b"__NONCE__") > 0
    assert b'id="privateDrafts"' not in localized
    personal = bridge.native_text(text, library=True)
    assert personal.count(b'id="privateDrafts"') == 1
    assert b"/instructor/assignments?visibility=draft" in personal
    assert personal.count(b"__NONCE__") == text.count(b"__NONCE__")
    assert "미저장 입력".encode() in personal and "과제와 초안, 모의 학생의 제출 기록이 삭제".encode() not in personal
    assert b"error.message==='507'" in personal


def test_private_library_does_not_follow_a_shared_support_directory(tmp_path, monkeypatch):
    home = tmp_path.resolve() / "teacher"
    support = home / "Library/Application Support"
    support.parent.mkdir(parents=True)
    elsewhere = tmp_path / "other-account"
    elsewhere.mkdir()
    monkeypatch.setenv("HOME", str(home))
    support.symlink_to(elsewhere, target_is_directory=True)
    with pytest.raises(bridge.Failure, match="^library$"):
        bridge.library_path()
    assert not list(elsewhere.iterdir())
    support.unlink()
    private = bridge.library_path()
    assert private == support / "info.cbchoi.autograde.class/Assignments.aglibrary"
    assert private.parent.stat().st_mode & 0o077 == 0
    assert not private.exists()
    private.parent.chmod(0o750)
    with pytest.raises(bridge.Failure, match="^library$"):
        bridge.library_path()


def test_persistence_warning_does_not_drop_the_live_lesson(monkeypatch):
    commands = iter(["finish", "finish"])
    responses = iter([507, 200])
    ended = threading.Event()
    def finish(action):
        assert action == "/finish"
        status = next(responses)
        if status == 200:
            ended.set()
        return status, {}
    channel = bridge.Channel(io.StringIO(), library=True)
    monkeypatch.setattr(channel, "read", lambda *_: next(commands))
    bridge.wait_for_close(channel, SimpleNamespace(ended=ended, invoke=finish))
    assert ended.is_set() and channel.output.getvalue() == ""


def test_final_rename_never_replaces_an_empty_existing_folder(tmp_path):
    first, second = tmp_path / "source", tmp_path / "installed"
    first.mkdir()
    second.mkdir()
    identity = second.stat().st_ino
    with pytest.raises(bridge.Failure, match="^busy$"):
        bridge.publish_new(first, second)
    assert first.exists() and second.stat().st_ino == identity
    second.rmdir()
    bridge.publish_new(first, second)
    assert not first.exists() and second.is_dir()


# Only a fresh interpreter may redirect fds 1 and 2, change umask and register signals.
# Simulate the noisy demo and its errors, but retain real pipes and main's protocol.
CHILD = """
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("bridge", sys.argv.pop(1))
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)
def fake(channel, topic, resources, cache):
    secret = b"synthetic-password /private/tmp/private-student-path"
    os.write(1, secret)
    os.write(2, secret)
    if topic == "route":
        raise RuntimeError(secret)
    channel.send("class")
    if channel.read(1) == "detached":
        return
    channel.send("closing")
bridge.run = fake
sys.exit(bridge.main())
"""


@pytest.mark.parametrize(("topic", "command", "status", "events"), [
    ("signal", b"finish\n", 0, [{"event": "class"}, {"event": "closing"}, {"event": "finished"}]),
    ("signal", b"", 0, [{"event": "class"}]),
    ("route", b"", 1, [{"event": "failure", "kind": "runtime"}]),
    ("../student", b"", 2, []),
])
def test_only_protocol_events_leave_child(tmp_path, topic, command, status, events):
    result = subprocess.run([sys.executable, "-IBS", "-c", CHILD, BRIDGE, topic],
                            input=command, capture_output=True, cwd=tmp_path, timeout=10)
    assert result.returncode == status
    assert result.stderr == b""
    assert [json.loads(line) for line in result.stdout.splitlines()] == events


@pytest.mark.parametrize("flags", [
    (), ("--library",), ("--browser",), ("--library", "--browser"),
    ("--browser", "--library"), ("--browser", "--browser"), ("--unexpected",),
])
def test_submission_mode_and_library_are_independent(tmp_path, flags):
    check = CHILD.replace('channel.send("class")', '''
    if channel.library != ("--library" in sys.argv) or channel.browser != ("--browser" in sys.argv):
        raise ValueError("mode mismatch")
    channel.send("class")''')
    result = subprocess.run([sys.executable, "-IBS", "-c", check, BRIDGE, "signal", *flags],
                            input=b"", capture_output=True, cwd=tmp_path, timeout=10)
    valid = flags in ((), ("--library",), ("--browser",), ("--library", "--browser"))
    assert result.stderr == b""
    assert result.returncode == (0 if valid else 2)
    assert [json.loads(line) for line in result.stdout.splitlines()] == ([{"event": "class"}] if valid else [])


def test_commands_are_framed_and_oversized_input_disconnects(monkeypatch):
    chunks = iter([b"invalid\nfin", b"ish\nfinish\n", b"x" * 128, b"x" * 128, b"x"])
    monkeypatch.setattr(bridge, "os", SimpleNamespace(read=lambda fd, size: next(chunks)))
    monkeypatch.setattr(bridge, "select", SimpleNamespace(select=lambda *_: ([0], [], [])))
    channel = bridge.Channel(io.StringIO())
    assert [channel.read() for _ in range(6)] == [None, "finish", "finish", None, None, "detached"]
    channel.send("ready", url="secret")
    assert not channel.output.getvalue()


@pytest.mark.parametrize("failure", ["stdin", "stdout"])
def test_lost_parent_ends_wait_without_requesting_actions(monkeypatch, failure):
    class Output(io.StringIO):
        def write(self, text):
            if failure == "stdout":
                raise BrokenPipeError()
            return super().write(text)

    closed = iter([b""])
    monkeypatch.setattr(bridge, "os", SimpleNamespace(read=lambda *_: next(closed)))
    monkeypatch.setattr(bridge, "select", SimpleNamespace(select=lambda *_: ([0], [], [])))
    channel = bridge.Channel(Output())
    channel.send("ready", url="synthetic")
    lesson = SimpleNamespace(ended=threading.Event(), invoke=lambda *_: pytest.fail("unexpected action"))
    bridge.wait_for_close(channel, lesson)
    assert channel.detached
    if failure == "stdout":
        assert next(closed) == b""  # The missing reader alone must release the classroom.


def test_private_cache_rejects_shared_permissions_aliases_and_concurrent_sessions(tmp_path):
    cache = tmp_path.resolve() / "cache"
    cache.mkdir()
    cache.chmod(0o755)
    with pytest.raises(bridge.Failure, match="^cache$"):
        bridge.private_folder(cache)
    cache.chmod(0o700)
    alias = tmp_path / "redirect"
    alias.symlink_to(cache, target_is_directory=True)
    with pytest.raises(bridge.Failure, match="^cache$"):
        bridge.private_folder(alias)
    with bridge.exclusive(cache):
        with pytest.raises(bridge.Failure, match="^busy$"), bridge.exclusive(cache):
            pytest.fail("overlapping classrooms")
    with bridge.exclusive(cache):
        assert not list(cache.iterdir())


@pytest.fixture
def installer(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    cache = root / "cache"
    bridge.private_folder(cache)
    asset = root / "IDE.zip"
    asset.write_bytes(b"synthetic archive")
    monkeypatch.setattr(bridge, "IDE", hashlib.sha256(asset.read_bytes()).hexdigest())
    calls = []

    def command(argv, **kwargs):
        assert kwargs["stdin"] == subprocess.DEVNULL
        if argv[0] == "/usr/bin/ditto":
            calls.append("unpack")
            copy, dest = argv[-2:]
            assert copy != asset and copy.read_bytes() == asset.read_bytes()
            (dest / bridge.APP).mkdir()
            (dest / bridge.APP / "signed").write_text("original")
            return subprocess.CompletedProcess(argv, 0)
        assert argv[0] == "/usr/bin/codesign"
        marker = (argv[-1] / "signed").read_text()
        if argv[1:3] == ["--display", "--verbose=4"]:
            calls.append("identity")
            pin = "0" * 64 if marker == "different" else bridge.CDHASH
            return subprocess.CompletedProcess(argv, 0, stderr=f"CandidateCDHashFull sha256={pin}\n".encode())
        assert argv[1:4] == ["--verify", "--deep", "--strict"]
        calls.append("contents")
        return subprocess.CompletedProcess(argv, int(marker != "original"))

    monkeypatch.setattr(bridge.subprocess, "run", command)
    return root, cache, calls


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Launcher requires hashlib.file_digest")
@pytest.mark.parametrize("other", ["different", "damaged"])
def test_install_once_reverify_on_reuse_and_preserve_other_install(installer, other):
    root, cache, calls = installer
    events = []
    app = bridge.install(root, cache, events.append)
    assert events == ["install", "signature"]
    assert calls == ["unpack", "identity", "contents", "identity", "contents"]
    calls.clear()
    (root / "IDE.zip").unlink()
    assert bridge.install(root, cache, events.append) == app
    assert calls == ["identity", "contents"]
    (app / "signed").write_text(other)
    with pytest.raises(bridge.Failure, match="^ide$"):
        bridge.install(root, cache, events.append)
    assert (app / "signed").read_text() == other
    assert events.count("install") == 1


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Launcher requires hashlib.file_digest")
def test_bad_package_never_extracts_or_leaves_a_partial_install(installer):
    root, cache, calls = installer
    (root / "IDE.zip").write_bytes(b"wrong archive")
    with pytest.raises(bridge.Failure, match="^package$"):
        bridge.install(root, cache, lambda _: None)
    assert not calls and not list((cache / bridge.CDHASH).iterdir())


def test_an_install_that_appears_during_staging_is_not_replaced(installer, monkeypatch):
    root, cache, _ = installer
    destination = cache / bridge.CDHASH / bridge.APP

    def unpack(archive, directory, expected):
        stage = directory / bridge.APP
        stage.mkdir()
        (stage / "signed").write_text("original")
        destination.mkdir()
        (destination / "existing").write_text("preserve this installation")

    monkeypatch.setattr(bridge, "unpack", unpack)
    with pytest.raises(bridge.Failure, match="^busy$"):
        bridge.install(root, cache, lambda _: None)
    assert (destination / "existing").read_text() == "preserve this installation"
    assert list(destination.parent.iterdir()) == [destination]


@pytest.mark.parametrize("endpoint", ["tcp://example.invalid:2375", "unix:///tmp/fake.sock",
                                      "unix:///var/run/docker.sock/../other", "", "unix:///var/run/docker.sock"])
def test_unavailable_or_unreviewed_docker_endpoint_stops_class(monkeypatch, endpoint):
    monkeypatch.setattr(bridge.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=endpoint))
    monkeypatch.setattr(Path, "is_socket", lambda p: False)
    with pytest.raises(bridge.Failure, match="^prepare$"):
        bridge.pin_engine()


def test_context_selection_cannot_redirect_grading_after_start(monkeypatch):
    env = {"DOCKER_CONTEXT": "old"}
    monkeypatch.setattr(bridge.os, "environ", env)
    def context(query, **kwargs):
        assert query[:3] == ["docker", "context", "inspect"]
        return SimpleNamespace(stdout="unix:///var/run/docker.sock\n")
    monkeypatch.setattr(bridge.subprocess, "run", context)
    monkeypatch.setattr(Path, "is_socket", lambda p: p == Path("/var/run/docker.sock"))
    bridge.pin_engine()
    assert env == {"DOCKER_HOST": "unix:///var/run/docker.sock"}


@pytest.mark.parametrize("error", ["timeout", "prepare", "image"])
def test_prepare_failures_do_not_start_class_or_keep_teacher_files(tmp_path, monkeypatch, error):
    monkeypatch.setattr(bridge, "pin_engine", lambda: None)
    root = tmp_path.resolve()
    scratch = []
    output = io.StringIO()
    channel = bridge.Channel(output)
    monkeypatch.setattr(channel, "read", lambda: None)
    monkeypatch.setattr(bridge, "sys", SimpleNamespace(version_info=(3, 12), path=[]))
    monkeypatch.setenv("TMPDIR", str(root))
    monkeypatch.setattr(bridge, "tempfile", SimpleNamespace(
        TemporaryDirectory=lambda prefix, dir: tempfile.TemporaryDirectory(prefix=prefix, dir=root)))
    monkeypatch.setattr(bridge, "unpack", lambda archive, dest, pin: scratch.append(dest))
    monkeypatch.setattr(bridge, "install", lambda *_: root / bridge.APP)
    monkeypatch.setattr(bridge, "teach", lambda *_: pytest.fail("class unexpectedly opened"))

    def prepare(argv, **kwargs):
        assert argv[1:] == ["--prepare-only"]
        assert all(kwargs[k] == subprocess.DEVNULL for k in ("stdin", "stdout", "stderr"))
        if error == "timeout":
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
        pin = kwargs["cwd"] / "build/python-class-demo/image.txt"
        pin.parent.mkdir(parents=True)
        pin.write_text("wrong-image")
        return subprocess.CompletedProcess(argv, int(error == "prepare"))

    monkeypatch.setattr(bridge.subprocess, "run", prepare)
    with pytest.raises(bridge.Failure, match=f"^{error}$"):
        bridge.run(channel, "signal", root, root / "cache")
    assert len(scratch) == 1 and not scratch[0].exists()
    assert not bridge.sys.path
    assert [json.loads(line) for line in output.getvalue().splitlines()] == [
        {"event": "class"}, {"event": "prepare"}]


@pytest.mark.parametrize(("seat_status", "retained", "failure"), [
    ("manual", False, "seatCleanup"),
    ("cleaned", False, None), ("failed", False, "seatCleanup"), ("cleaned", True, "finish"),
])
def test_finish_waits_for_ide_and_checks_cleanup(tmp_path, monkeypatch, seat_status, retained, failure):
    url = "http://127.0.0.1:12345/#" + "k" * 43
    data = tmp_path / "synthetic-course"
    admin = SimpleNamespace(paths=SimpleNamespace(root=data))
    seat = SimpleNamespace(status="running")
    ended = threading.Event()
    requests = []

    @contextlib.contextmanager
    def classroom(image):
        assert image == bridge.IMAGE
        data.mkdir()
        yield (None, None, None, None, None, admin, None)
        assert ended.is_set()
        if not retained:
            (data / "python-lab/lab.html").unlink()
            (data / "python-lab").rmdir()
            data.rmdir()

    def invoke(action):
        requests.append(action)
        if len(requests) == 1:
            return 409, {}
        ended.set()
        return 200, {}

    @contextlib.contextmanager
    def console(lesson):
        yield url
        seat.status = seat_status

    demo = SimpleNamespace(classroom=classroom, claim=None, submit_example=None, StudentWork=None,
                           rehearse_lab=lambda *args, topic: topic)
    ui = SimpleNamespace(DemoSeat=lambda app: seat, console=console,
                         Lesson=lambda *args, **opts: SimpleNamespace(ended=ended, invoke=invoke))
    lab = SimpleNamespace(PAGE="lab.html", read_template=lambda path: b"synthetic")
    for name, stub in (("demo_python_class", demo), ("python_demo_console", ui),
                       ("autograde.python_lab_browser", lab)):
        monkeypatch.setitem(sys.modules, name, stub)
    commands = iter([None, None, "finish", "finish"])
    channel = bridge.Channel(io.StringIO())
    monkeypatch.setattr(channel, "read", lambda *_: next(commands))
    with pytest.raises(bridge.Failure, match=f"^{failure}$") if failure else contextlib.nullcontext():
        bridge.teach(channel, "signal", tmp_path, tmp_path / bridge.APP)
    assert requests == ["/finish", "/finish"]
    assert [json.loads(line) for line in channel.output.getvalue().splitlines()] == [
        {"event": "grading"}, {"event": "ready", "url": url},
        {"event": "seatOpen"}, {"event": "closing"}]
