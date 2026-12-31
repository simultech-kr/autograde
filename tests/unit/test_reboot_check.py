"""Offline POSIX tests. No real boot identity, accounts or services are queried."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("pwd", reason="Ubuntu reboot checks require POSIX ownership and directory descriptors")

from scripts.ubuntu_boot import reboot_check as check


SECRET = "private-account-and-log-token"
SNAPSHOT = check.snapshot


@pytest.fixture
def physical_root():
    # The checker walks every directory from / with openat. On a Mac the
    # checkout can be accessible while its Documents ancestor is protected.
    with TemporaryDirectory(prefix="ag-reboot-") as directory:
        yield Path(directory).resolve()


@pytest.fixture(autouse=True)
def lab(physical_root, monkeypatch):
    class Clock(datetime):
        stamp = datetime(2026, 5, 3, 10, 15, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz):
            return cls.stamp.astimezone(tz)

    root = physical_root / "교실 점검"
    root.mkdir(mode=0o700)
    monkeypatch.chdir(root)
    site = dict(release="6e6e9655ee88", edition="standard", architecture="amd64", proxy="dedicated",
                service=f"autograde-portal@{SECRET}.service", machine="a" * 64, boot="b" * 64, installation="c" * 64)
    routes = dict.fromkeys(check.ROUTES, True)
    response = dict(ok=True, enabled=True, docker=True, proxy=site["proxy"], service=site["service"],
                    internal=routes.copy(), https=routes.copy(), debug=SECRET)
    result = SimpleNamespace(stdout=check.encode(response), stderr=SECRET.encode(), returncode=0)
    runner = Mock(return_value=result)
    monkeypatch.setattr(check, "subprocess", SimpleNamespace(
        run=runner, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired))
    monkeypatch.setattr(check, "snapshot", Mock(side_effect=site.copy))
    monkeypatch.setattr(check, "datetime", Clock)
    return SimpleNamespace(root=root, state=root / "state", before=root / "before", after=root / "after",
                           clock=Clock, site=site, response=response, result=result, runner=runner)


@pytest.fixture
def restarted(lab):
    check.run("before", lab.state, lab.before)
    lab.site["boot"] = "d" * 64
    lab.clock.stamp += timedelta(seconds=1)
    lab.runner.reset_mock()
    return lab


@pytest.fixture
def installation(lab, monkeypatch):
    """Run the real snapshot parser against synthetic host paths only."""
    machine = "1" * 32
    boot_id = "12341234-1234-1234-1234-123412341234"
    raw = check.encode(dict(manifest=next(iter(check.MANIFESTS)), proxy="existing", account=SECRET))
    account = SimpleNamespace(pw_dir=str(lab.root), pw_name=SECRET)
    paths = {account.pw_dir: lab.root,
             "/etc/machine-id": Mock(read_text=Mock(return_value=machine)),
             "/proc/sys/kernel/random/boot_id": Mock(read_text=Mock(return_value=boot_id))}
    tool = Mock()
    tool.resolve.return_value = tool
    tool.lstat.return_value = SimpleNamespace(st_uid=0, st_mode=stat.S_IFREG | 0o644, st_size=3)
    tool.read_bytes.return_value = b"kit"
    monkeypatch.setattr(check, "PINS", {tool: check.digest(b"kit")})
    monkeypatch.setattr(check, "Path", paths.__getitem__)
    monkeypatch.setattr(check, "read_private", Mock(return_value=raw))
    monkeypatch.setattr(check, "pwd", SimpleNamespace(getpwuid=lambda uid: account))
    monkeypatch.setattr(check, "os", SimpleNamespace(getuid=lambda: 1000, geteuid=lambda: 1000))
    monkeypatch.setattr(check, "sys", SimpleNamespace(
        platform="linux", version_info=(3, 12), flags=SimpleNamespace(isolated=True, no_site=True),
        dont_write_bytecode=True))
    monkeypatch.setattr(check, "platform", SimpleNamespace(
        machine=lambda: "x86_64", freedesktop_os_release=lambda: dict(ID="ubuntu", VERSION_ID="24.04")))
    return SimpleNamespace(tool=tool, machine=machine, boot=boot_id, raw=raw, paths=paths)


@pytest.mark.parametrize("cpu, expected", [("x86_64", "amd64"), ("aarch64", "arm64")])
def test_snapshot_validates_identity_without_running_installed_code(lab, installation, cpu, expected):
    check.platform.machine = lambda: cpu
    info = SNAPSHOT()
    assert info["architecture"] == expected
    assert info["machine"] == check.digest(installation.machine.encode())
    assert info["boot"] == check.digest(installation.boot.encode())
    assert info["installation"] == check.digest(installation.raw)
    check.read_private.assert_called_once_with((None, lab.root / ".autograde-boot.json"))
    lab.runner.assert_not_called()


@pytest.mark.parametrize("case", ["owner", "writable", "digest", "link", "machine", "boot", "manifest"])
def test_snapshot_rejects_untrusted_service_or_host_configuration(installation, case):
    tool = installation.tool
    if case == "owner":
        tool.lstat.return_value.st_uid = 1000
    elif case == "writable":
        tool.lstat.return_value.st_mode |= 0o020
    elif case == "digest":
        tool.read_bytes.return_value = b"bad"
    elif case == "link":
        tool.resolve.return_value = Mock()
    elif case == "machine":
        installation.paths["/etc/machine-id"].read_text.return_value = "0" * 32
    elif case == "boot":
        installation.paths["/proc/sys/kernel/random/boot_id"].read_text.return_value = SECRET
    else:
        check.read_private.return_value = check.encode({"manifest": SECRET})
    with pytest.raises(check.Problem) as error:
        SNAPSHOT()
    assert SECRET not in str(error.value)


def cli(phase, state, report):
    return check.main([phase, "--state", str(state), "--report", str(report)])


def test_two_boot_cli_matches_relative_and_absolute_paths_with_private_state(lab, capsys):
    assert cli("before", "state", lab.before) == 0
    before = capsys.readouterr()
    original = lab.state.read_bytes()
    assert SECRET.encode() not in original
    lab.site["boot"] = "d" * 64
    lab.clock.stamp += timedelta(seconds=1)
    assert cli("after", lab.state, "./after") == 0
    after = capsys.readouterr()
    assert lab.state.read_bytes() == original
    assert json.loads(before.out)["trial_id"] == json.loads(after.out)["trial_id"] == json.loads(original)["trial_id"]
    for path in (lab.state, lab.before, lab.after):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    for phase, stream, path in (("before", before, lab.before), ("after", after, lab.after)):
        assert not stream.err and stream.out == path.read_text()
        record = json.loads(stream.out)
        assert record["phase"] == phase and record["reboot_observed"] is (phase == "after")
        assert record["scope"] == "server_only" and record["production_approved"] is False
        assert not (set(check.PRIVATE) | {"service", "debug"}) & record.keys()
        for private in (SECRET, str(lab.root), "b" * 64, *(lab.site[k] for k in check.PRIVATE)):
            assert private not in stream.out
    assert lab.runner.call_count == 2
    lab.runner.assert_called_with(
        ["/usr/bin/python3.12", "-ISB", str(check.BOOT), "check"], stdin=subprocess.DEVNULL,
        capture_output=True, timeout=180, cwd="/", env={"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin"})


@pytest.mark.parametrize("case", ["parent", "traversal", "alias", "same", "state", "report", "dangling"])
def test_unsafe_destinations_never_overwrite_files(lab, case):
    state, report = lab.state, lab.before
    preserved = lab.root / "preserved"
    preserved.write_bytes(b"keep")
    if case == "parent":
        lab.root.chmod(0o750)
    elif case == "traversal":
        report = lab.root / ".." / lab.root.name / "before"
    elif case == "alias":
        alias = lab.root.parent / "alias"
        alias.symlink_to(lab.root, target_is_directory=True)
        report = alias / "before"
    elif case == "same":
        report = Path("state")
    elif case == "dangling":
        report.symlink_to(lab.root / "missing")
    else:
        (state if case == "state" else report).write_bytes(b"keep")
    with pytest.raises(check.Problem):
        check.run("before", state, report)
    lab.runner.assert_not_called()
    assert preserved.read_bytes() == b"keep" and not (lab.root / "missing").exists()
    for path in (lab.state, lab.before):
        if path.exists():
            assert path.read_bytes() == b"keep"


@pytest.mark.parametrize("damage", ["permission", "symlink", "hardlink", "oversize", "json", "checksum", "missing"])
def test_rejects_invalid_private_state_before_probing(restarted, damage):
    lab = restarted
    state = lab.state
    if damage == "permission":
        state.chmod(0o640)
    elif damage == "symlink":
        state.symlink_to(state.rename(lab.root / "original"))
    elif damage == "hardlink":
        os.link(state, lab.root / "second-name")
    elif damage == "oversize":
        state.write_bytes(b"x" * 65537)
    elif damage == "json":
        state.write_bytes(b"{")
    elif damage == "checksum":
        state.write_bytes(check.encode(dict(json.loads(state.read_bytes()), checksum="bad")))
    else:
        state.unlink()
    with pytest.raises(check.Problem):
        check.run("after", state, lab.after)
    lab.runner.assert_not_called()
    assert not lab.after.exists()


@pytest.mark.parametrize("change, reason", [
    ({"boot": "b" * 64}, "같은 부팅"), ({"machine": "e" * 64}, "다른 장비"),
    ({"installation": "f" * 64}, "설치 정보"), ({"service": "different.service"}, "설치 정보"),
    ({"architecture": "arm64"}, "설치 정보"), ({"edition": "google"}, "설치 정보"),
    ({"proxy": "existing"}, "설치 정보"), ({"release": "08ca712571a0"}, "설치 정보"),
])
def test_rejects_wrong_boot_machine_or_installation(restarted, change, reason):
    lab = restarted
    lab.site.update(change)
    with pytest.raises(check.Problem, match=reason):
        check.run("after", lab.state, lab.after)
    lab.runner.assert_not_called()
    assert not lab.after.exists()


@pytest.mark.parametrize("delta", [1, 120])
def test_time_must_advance_even_when_boot_changed(restarted, delta):
    lab = restarted
    lab.clock.stamp -= timedelta(seconds=delta)
    with pytest.raises(check.Problem, match="서버 시각"):
        check.run("after", lab.state, lab.after)
    lab.runner.assert_not_called()
    assert not lab.after.exists()


@pytest.mark.parametrize("case", ["identity", "state"])
def test_recheck_after_probe_detects_concurrent_changes(restarted, case):
    lab = restarted

    def probe(*args, **kwargs):
        if case == "identity":
            lab.site["installation"] = "e" * 64
        else:
            lab.state.write_bytes(b"replacement")
        return lab.result

    lab.runner.side_effect = probe
    with pytest.raises(check.Problem):
        check.run("after", lab.state, lab.after)
    assert not lab.after.exists()


@pytest.mark.parametrize("change", [
    {"enabled": False}, {"docker": 1}, {"proxy": "existing"}, {"service": "different.service"},
    {"ok": False}, {"internal": {}}, {"https": None},
    {"https": dict.fromkeys((*check.ROUTES, SECRET), True)},
])
def test_partial_or_mismatched_health_never_creates_baseline(lab, change):
    lab.result.stdout = check.encode({**lab.response, **change})
    with pytest.raises(check.Problem) as error:
        check.run("before", lab.state, lab.before)
    assert SECRET not in str(error.value)
    assert not lab.before.exists() and not lab.state.exists()


@pytest.mark.parametrize("group, route", [("internal", "next"), ("https", "student_bootstrap")])
def test_failed_routes_show_only_expected_name_and_keep_private_state(restarted, group, route, capsys):
    lab = restarted
    original = lab.state.read_bytes()
    lab.response[group][route] = SECRET
    lab.result.returncode = 1
    lab.result.stdout = check.encode(dict(lab.response, ok=False))
    assert cli("after", lab.state, lab.after) == 1
    stream = capsys.readouterr()
    assert not stream.out and route in stream.err and SECRET not in stream.err
    assert lab.state.read_bytes() == original and not lab.after.exists()


@pytest.mark.parametrize("code, body, diagnostic, advice", [
    (0, b"not-json", "", "점검 결과"), (0, b"[]", "", "점검 결과"),
    (1, b'{"ok":true}', "", "점검 결과"), (2, b'{"ok":false}', "", "점검 결과"),
    (1, b"", "Docker", "Docker"), (1, b"", "Google", "check-google"),
    (1, b"", "시각", "시간 동기화"), (1, b"", "", "서버 점검에 실패"),
    (None, b"", "", "3분"),
])
def test_service_errors_redact_child_output_and_paths(lab, capsys, code, body, diagnostic, advice):
    lab.result.returncode, lab.result.stdout = code, body
    lab.result.stderr = (diagnostic + SECRET).encode()
    if code is None:
        lab.runner.side_effect = subprocess.TimeoutExpired([SECRET], 180, stderr=lab.result.stderr)
    assert cli("before", lab.root / SECRET, lab.before) == 1
    stream = capsys.readouterr()
    assert not stream.out and advice in stream.err
    assert SECRET not in stream.err and str(lab.root) not in stream.err
    assert not lab.before.exists() and not (lab.root / SECRET).exists()


def test_clock_steps_back_during_service_probe(restarted):
    lab = restarted

    def probe(*args, **kwargs):
        lab.clock.stamp -= timedelta(minutes=1)
        return lab.result

    lab.runner.side_effect = probe
    previous = lab.state.read_bytes()
    with pytest.raises(check.Problem, match="서버 시각"):
        check.run("after", lab.state, lab.after)
    assert not lab.after.exists() and lab.state.read_bytes() == previous
