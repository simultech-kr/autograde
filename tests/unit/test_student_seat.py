"""Shared PC launch and installation without opening Chrome or using a real profile."""
from hashlib import sha256
import os
from pathlib import Path
import shlex
import subprocess
import sys
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

pytestmark = pytest.mark.skipif(sys.version_info < (3, 12), reason="The optional shared-seat launcher requires Python 3.12")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import build_student_seat as builder
    import student_seat as seat
finally:
    sys.path.pop(0)


PORTAL = "https://classroom.example:20010"


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "student home"
    folder.mkdir(mode=0o700)
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    monkeypatch.setattr(seat, "chrome_path", lambda: folder / "Fake Chrome")
    return folder


def _profile(command):
    path, = (Path(arg.split("=", 1)[1]) for arg in command if arg.startswith("--user-data-dir="))
    return path


def _chrome(command, *, after_open=None, status=0):
    profile = _profile(command)
    welcome = profile.parent / "start.html"
    assert not list(profile.iterdir())
    assert 'id="enter"' not in welcome.read_text(encoding="utf-8")
    assert PORTAL not in welcome.read_text(encoding="utf-8")
    (profile / "Local State").write_text("{}")
    (profile / "Default").mkdir()
    (profile / "Default/Cookies").write_bytes(b"synthetic")

    def wait():
        body = welcome.read_text(encoding="utf-8")
        assert f'id="enter" href="{PORTAL}/app/student"' in body
        assert 'name="referrer" content="no-referrer"' in body
        if after_open:
            after_open(profile)
        return status

    return Mock(poll=Mock(return_value=None), wait=wait)


def test_two_students_receive_empty_distinct_profiles_and_cannot_launch_over_a_live_seat(home, monkeypatch):
    regular = home / "ordinary Chrome"
    regular.mkdir()
    (regular / "Cookies").write_bytes(b"preserve")
    slot = home / ".autograde-seat-session"
    profiles = []

    def start(command):
        profile = _profile(command)
        profiles.append(profile)
        assert profile.parent.parent == slot
        assert command[0] == str(seat.chrome_path())
        assert command[-1] == (profile.parent / "start.html").as_uri()
        assert "--incognito" in command and "--disable-background-mode" in command
        assert not any(PORTAL in part or part.startswith((
            "--ignore-certificate", "--allow-insecure", "--remote-debugging", "--no-sandbox",
            "--disable-web-security", "--enable-logging")) for part in command)
        assert seat.run(PORTAL, home, seat.chrome_path()) == 2
        return _chrome(command)

    monkeypatch.setattr(seat, "start", start)
    for _ in range(2):
        assert seat.run(PORTAL, home, seat.chrome_path()) == 0
        assert not slot.exists()
        assert (regular / "Cookies").read_bytes() == b"preserve"
    assert len(set(profiles)) == 2


def test_start_does_not_invoke_shell_or_capture_browser_output(home, monkeypatch):
    popen = Mock()
    monkeypatch.setattr(seat.subprocess, "Popen", popen)
    command = [str(home / "Chrome"), "--incognito"]
    assert seat.start(command) is popen.return_value
    popen.assert_called_once_with(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, shell=False, close_fds=True)


def _symlink(link, target):
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows account cannot create a symbolic link")
        raise


@pytest.mark.parametrize("linked", [False, True])
def test_existing_slot_is_never_adopted_or_deleted(home, monkeypatch, linked):
    slot = home / seat.SESSION
    target = home / "other" if linked else slot
    target.mkdir()
    (target / "keep").write_bytes(b"before")
    if linked:
        _symlink(slot, target)
    start = Mock()
    monkeypatch.setattr(seat, "start", start)
    assert seat.run(PORTAL, home, seat.chrome_path()) == 2
    start.assert_not_called()
    assert (slot / "keep").read_bytes() == b"before"
    assert slot.is_symlink() == linked


@pytest.mark.parametrize("change", ["marker", "profile", "profile_link"])
def test_replaced_owner_or_profile_stops_removal_and_blocks_reuse(home, monkeypatch, change):
    foreign = home / "other"
    foreign.mkdir()
    (foreign / "keep").write_bytes(b"untouched")

    def change_identity(profile):
        if change == "marker":
            marker = profile.parent / ".owner"
            marker.write_bytes(bytes(b ^ 1 for b in marker.read_bytes()))
        else:
            profile.rename(profile.with_name("original"))
            if change == "profile":
                profile.mkdir()
            else:
                _symlink(profile, foreign)

    start = Mock(side_effect=lambda cmd: _chrome(cmd, after_open=change_identity))
    monkeypatch.setattr(seat, "start", start)
    with pytest.raises(ValueError):
        seat.run(PORTAL, home, seat.chrome_path())
    assert seat.run(PORTAL, home, seat.chrome_path()) == 2
    assert start.call_count == 1
    assert (foreign / "keep").read_bytes() == b"untouched"
    assert (home / seat.SESSION).is_dir()


def test_abnormal_close_preserves_the_slot_for_review(home, monkeypatch, capsys):
    start = Mock(side_effect=lambda cmd: _chrome(cmd, status=1))
    monkeypatch.setattr(seat, "start", start)
    assert seat.run(PORTAL, home, seat.chrome_path()) == 3
    assert "정리 완료" not in capsys.readouterr().out
    assert seat.run(PORTAL, home, seat.chrome_path()) == 2
    assert start.call_count == 1
    assert _profile(start.call_args.args[0]).is_dir()


@pytest.mark.parametrize("failure", ["spawn", "early_exit"])
def test_failed_start_does_not_report_an_opened_browser(home, monkeypatch, failure):
    fake = Mock(side_effect=FileNotFoundError) if failure == "spawn" else Mock(
        return_value=Mock(poll=Mock(return_value=0), wait=Mock(return_value=0)))
    monkeypatch.setattr(seat, "start", fake)
    assert seat.run(PORTAL, home, seat.chrome_path()) == 4
    assert not (home / seat.SESSION).exists()


@pytest.mark.parametrize("address", [
    "http://classroom.example", "https://user:password@classroom.example", PORTAL + "/app/student",
    PORTAL + "?token=private", PORTAL + "#fragment", PORTAL + "\n", "https://host:0", "https://host:65536",
    "https://127.1", "https://0x7f000001", "https://host.12", "https://169.254.1.1", "https://[::1]other",
])
def test_rejected_address_cannot_open_a_profile_or_write_an_icon(home, monkeypatch, address):
    start = Mock()
    monkeypatch.setattr(seat, "start", start)
    source = home / "launcher.pyz"
    source.write_bytes(b"unused")
    with pytest.raises(ValueError):
        seat.run(address, home, seat.chrome_path())
    with pytest.raises(ValueError):
        seat.install(source, address, home / "bad")
    start.assert_not_called()
    assert list(home.iterdir()) == [source]


def test_shortcuts_preserve_argument_boundaries_and_reject_unsafe_field_codes():
    mac = ["/Test user's $(echo) Python", "-ISB", "/Test space/'sample'/seat.pyz"]
    name, script = seat.shortcut(mac[0], mac[2], "darwin")
    assert name.endswith(".command") and shlex.split(script.splitlines()[1]) == mac
    linux = ["/opt/Python 3.12", "-ISB", "/opt/student files/seat.pyz", "--wait"]
    name, icon = seat.shortcut(linux[0], linux[2], "linux")
    assert name.endswith(".desktop") and shlex.split(icon.split("Exec=")[1]) == linux
    name, batch = seat.shortcut(r"C:\Program Files\python.exe", r"C:\Lab Seat\seat.pyz", "win32")
    assert name.endswith(".cmd")
    assert batch.splitlines()[1] == r'"C:\Program Files\python.exe" -ISB "C:\Lab Seat\seat.pyz" --wait'
    for platform, bad in (("linux", "%U"), ("linux", "$HOME"), ("win32", "%PATH%"),
                          ("win32", "a&b"), ("darwin", "bad\npath")):
        with pytest.raises(ValueError):
            seat.shortcut("python", bad, platform)


def test_install_uses_fixed_portal_and_refuses_overwrite(home, monkeypatch):
    source = home / "launcher.pyz"
    builder.build(source)
    monkeypatch.setattr(sys, "argv", [str(source)])
    target = home / "shared seat"
    assert seat.main(["--setup", "https://Classroom.EXAMPLE:20010/", str(target)]) == 0
    package = target / seat.PACKAGE
    assert package.read_bytes() == source.read_bytes()
    assert (target / "portal.txt").read_text() == PORTAL
    filename, script = seat.shortcut(sys.executable, package, sys.platform)
    assert (target / filename).read_bytes() == script.encode()
    if os.name == "posix":
        assert (target / filename).stat().st_mode & 0o777 == 0o700
    assert seat.main(["--setup", "https://other.example", str(target)]) == 1
    run = Mock(return_value=0)
    monkeypatch.setattr(seat, "run", run)
    monkeypatch.setattr(sys, "argv", [str(package)])
    assert seat.main([]) == 0
    run.assert_called_once_with(PORTAL, home, seat.chrome_path())


def test_standalone_archive_is_deterministic_and_invokable_without_site_packages(home):
    first, second = home / "first.pyz", home / "second.pyz"
    digest = builder.build(first)
    assert builder.build(second) == digest == sha256(first.read_bytes()).hexdigest()
    assert first.read_bytes() == second.read_bytes()
    with ZipFile(first) as archive:
        assert sorted(archive.namelist()) == sorted([
            "__main__.py", "public_check_entry.py", "autograde/__init__.py",
            "autograde/operations_probe.py", "autograde/operations_public.py",
        ])
    with pytest.raises(FileExistsError):
        builder.build(first)
    with pytest.raises(ValueError):
        builder.build(home / "launcher.zip")
    for args, status in ((["--help"], 0), ([], 1), (["--setup", "https://host/?secret=never", "bad"], 1)):
        run = subprocess.run([sys.executable, "-ISB", first, *args], cwd=home, capture_output=True, timeout=15)
        assert run.returncode == status and run.stdout and not run.stderr
        assert b"never" not in run.stdout
    assert not (home / "bad").exists()
