"""The unopened R10.49.19 handoff can be checked without invoking the installer."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import ubuntu_readiness_4919 as probe
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu-only handoff")

INFO = dict(OSType="linux", Architecture="x86_64", DriverStatus=[["driver-type", "io.containerd.snapshotter.v1"]])
ANSWERS = {
    "python3": "cpython (3, 12) True", "git": "git version 2.43.0", "nginx": "nginx version: nginx/1.24.0",
    "openssl": "OpenSSL 3.0.13", "node": "v26.15.1", "npm": "11.21.3", "docker": "Docker version 29.1.3",
}


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for name in probe.PINS:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        body = name.encode() * 8
        path.write_bytes(body)
        monkeypatch.setitem(probe.PINS, name, (len(body), sha256(body).hexdigest()))
    return root


@pytest.fixture
def guest(delivery, monkeypatch):
    # Keep the test independent from local credentials, host Docker and the listener table.
    answers = dict(ANSWERS)
    monkeypatch.setattr(probe, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(probe, "__file__", str(delivery / "ubuntu_readiness_4919.py"))
    monkeypatch.setattr(probe.os, "getuid", lambda: 1000)
    monkeypatch.setattr(probe.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(probe.os, "uname", lambda: SimpleNamespace(machine="x86_64"))
    monkeypatch.setattr(probe, "ubuntu", lambda: True)
    monkeypatch.setattr(probe, "python_ready", lambda: True)
    monkeypatch.setattr(probe, "outside_container", lambda: True)
    monkeypatch.setattr(probe, "port_issue", lambda port: "")
    monkeypatch.setattr(probe, "tool", lambda name, root: Path("/opt/node/bin" if name in ("node", "npm") else "/usr/bin") / name)
    monkeypatch.setattr(probe, "docker_socket", lambda: "/run/docker.sock")
    monkeypatch.setattr(probe, "engine_info", lambda path: INFO)
    for name in ("HOME", "DOCKER_HOST", "NODE_OPTIONS", "NODE_PATH", "PYTHONPATH", "LD_PRELOAD", "npm_config_registry"):
        monkeypatch.setenv(name, "SECRET")
    calls = []

    def invoke(argv, **kwargs):
        name = argv[0].name
        calls.append(name)
        assert "SECRET" not in str(kwargs)
        assert kwargs["stdin"] == subprocess.DEVNULL and kwargs["cwd"] == "/"
        assert kwargs["timeout"] <= 15 and not kwargs.get("shell")
        if name == "python3":
            assert argv[1:3] == ["-ISB", "-c"]
            assert all(module in argv[3] for module in ("sqlite3", "venv", "ensurepip"))
        else:
            assert argv[1:] == [{"nginx": "-v", "openssl": "version"}.get(name, "--version")]
        if name == "npm":
            env = kwargs["env"]
            assert env["PATH"] == "/opt/node/bin:/usr/bin:/bin"
            assert env["npm_config_offline"] == "true" and env["npm_config_cache"] == "/dev/null"
            assert env["npm_config_logs_max"] == "0" and env["npm_config_update_notifier"] == "false"
        result = answers[name]
        if result is None:
            return subprocess.CompletedProcess(argv, 127, stdout=b"", stderr=b"SECRET libatomic.so.1")
        return subprocess.CompletedProcess(argv, 0, stdout=result.encode() if name != "nginx" else b"",
                                           stderr=result.encode() if name == "nginx" else b"SECRET")

    monkeypatch.setattr(probe.subprocess, "run", invoke)
    return SimpleNamespace(root=delivery, calls=calls, answers=answers)


@pytest.mark.parametrize("edition", probe.EDITIONS)
@pytest.mark.parametrize("offline", [True, False])
def test_unopened_kit_can_be_checked_without_an_installer(guest, edition, offline, capsys):
    before = sorted(guest.root.rglob("*"))
    guest.answers["npm"] = "12.0.0"
    code = probe.main(["--json", "--edition", edition] + (["--offline"] if offline else []))
    raw = capsys.readouterr().out
    assert code == 0 and "SECRET" not in raw and str(guest.root) not in raw
    data = json.loads(raw)
    assert data["ok"] and data["failures"] == 0 and data["edition"] == edition and data["offline"] is offline
    assert not data["grading_verified"] and not data["production_approved"]
    assert "START.html" in data["next_step"]
    assert ("offline" in {r["id"] for r in data["checks"]}) is offline
    assert all(row["ok"] and not row["action"] for row in data["checks"])
    assert sorted(guest.calls) == sorted(ANSWERS)
    assert before == sorted(guest.root.rglob("*"))


def test_all_failures_reported_and_redacted_together(guest, capsys, monkeypatch):
    guest.answers.update(node=None, npm="secret", openssl="SECRET", python3="cpython (3, 11) True")
    (guest.root / probe.SETUP).unlink()
    offline = guest.root / "offline/google/ubuntu-amd64.zip"
    offline.write_bytes(b"X" * offline.stat().st_size)
    monkeypatch.setattr(probe, "outside_container", lambda: False)
    monkeypatch.setattr(probe, "engine_info", lambda _: dict(INFO, DriverStatus=None))
    monkeypatch.setattr(probe, "port_issue", lambda p: "점유" if p == 18082 else "")
    assert probe.main(["--edition", "google", "--offline"]) == 1
    output = capsys.readouterr().out
    assert "SECRET" not in output and "secret" not in output and "확인 필요 9건" in output
    for text in (probe.SETUP, "offline/google/ubuntu-amd64.zip", "python3.12-venv", "libatomic1", "npm",
                 "컨테이너", "containerd", "18082", "openssl"):
        assert text in output


def test_ordinary_user_only_and_no_privileged_calls(guest, monkeypatch):
    monkeypatch.setattr(probe.os, "geteuid", lambda: 0)
    monkeypatch.setattr(probe, "engine_issue", lambda: pytest.fail("daemon contacted as root"))
    report = probe.check(guest.root, "standard", True)
    assert not report["ok"] and not guest.calls
    assert any(not c["ok"] and c["id"] == "user" for c in report["checks"])


def test_wrong_edition_mismatched_archive_and_links_rejected(guest):
    a, b = (guest.root / f"offline/{e}/ubuntu-amd64.zip" for e in ("standard", "google"))
    a.write_bytes(b.read_bytes())
    assert probe.check(guest.root, "google", True)["ok"]
    assert not probe.check(guest.root, "standard", True)["ok"]
    assert probe.check(guest.root, "standard", False)["ok"]
    b.rename(guest.root / "alias")
    b.symlink_to(guest.root / "alias")
    assert not probe.check(guest.root, "google", True)["ok"]
    (guest.root / "offline").rename(guest.root / "actual")
    (guest.root / "offline").symlink_to("actual", target_is_directory=True)
    assert "경로" in probe.archive_issue(guest.root, "offline/standard/ubuntu-amd64.zip")


def test_archive_fifo_must_not_hang(delivery):
    path = delivery / probe.SETUP
    path.unlink()
    os.mkfifo(path)
    assert probe.archive_issue(delivery, probe.SETUP)


@pytest.mark.parametrize("version", ["v24.15.0", "v24.20.3", "v26.0.0", "v26.15.1"])
def test_supported_node_branches(version):
    assert not probe.node_issue(version)


@pytest.mark.parametrize("version", ["v24.14.9", "v25.9.0", "v26.00.0", "v26.1.0-rc.1", "v27.0.0", "SECRET"])
def test_bad_node_versions_do_not_leak_values(version):
    assert "24.15" in probe.node_issue(version) and "SECRET" not in probe.node_issue(version)


@pytest.mark.parametrize("bad", ["tcp://SECRET", "ssh://SECRET", "unix:///run/docker.sock?q=SECRET",
                                 "unix:///tmp/../run/docker.sock", "unix:///tmp/untrusted.sock"])
def test_external_or_ambiguous_engine_not_contacted(monkeypatch, bad):
    monkeypatch.setenv("DOCKER_HOST", bad)
    monkeypatch.setattr(probe, "engine_info", lambda _: pytest.fail("engine contacted"))
    assert probe.engine_issue() == probe.REMOTE and "SECRET" not in probe.REMOTE


def test_remote_context_in_client_config_is_rejected_without_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKER_CONFIG", str(tmp_path))
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setattr(probe, "engine_info", lambda _: pytest.fail("engine contacted"))
    (tmp_path / "config.json").write_text('{"currentContext":"remote","auths":{"private":"SECRET"}}')
    folder = tmp_path / "contexts/meta" / sha256(b"remote").hexdigest()
    folder.mkdir(parents=True)
    meta = folder / "meta.json"
    meta.write_text('{"Name":"remote","Endpoints":{"docker":{"Host":"ssh://SECRET"}}}')
    assert probe.engine_issue() == probe.REMOTE
    meta.write_text("{")
    assert probe.engine_issue() == probe.REMOTE


@pytest.mark.parametrize("change", [{"Architecture": "arm64"}, {"OSType": "windows"}, {"DriverStatus": []},
                                    {"DriverStatus": INFO["DriverStatus"] * 2}, {"DriverStatus": [42]}])
def test_engine_rejects_incompatible_responses(change, monkeypatch):
    monkeypatch.setattr(probe, "docker_socket", lambda: "/var/run/docker.sock")
    monkeypatch.setattr(probe, "engine_info", lambda path: dict(INFO, **change))
    assert probe.engine_issue()


def test_local_engine_single_get_no_plugin_or_network(monkeypatch):
    stream = SimpleNamespace()
    body = json.dumps(dict(INFO, Architecture="amd64")).encode()

    class FakeSocket:
        def __init__(self, kind, stype):
            assert kind == socket.AF_UNIX and stype == socket.SOCK_STREAM

        def settimeout(self, seconds):
            assert seconds <= 10

        def connect(self, path):
            assert path == "/run/docker.sock"

        def sendall(self, data):
            assert data.startswith(b"GET /info HTTP/1.1\r\n")
            stream.request = data

        def makefile(self, mode):
            return BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

    monkeypatch.setenv("DOCKER_HOST", "unix:///run/docker.sock")
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setattr(probe, "os", SimpleNamespace(environ=os.environ, geteuid=lambda: 1000,
        stat=lambda *a, **kw: SimpleNamespace(st_uid=0, st_mode=stat.S_IFSOCK)))
    monkeypatch.setattr(socket, "socket", FakeSocket)
    assert not probe.engine_issue() and b"Connection: close" in stream.request


def test_ports_only_try_loopback_bind_and_release(monkeypatch):
    bound = []

    class Bind:
        def __init__(self, family, kind):
            assert family == socket.AF_INET and kind == socket.SOCK_STREAM

        def __enter__(self):
            return self

        def __exit__(self, *args):
            bound.append("closed")

        def setsockopt(self, *args):
            assert args == (socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        def bind(self, addr):
            bound.append(addr)
            if addr[1] == 18081:
                raise OSError("SECRET")

    monkeypatch.setattr(socket, "socket", Bind)
    assert [bool(probe.port_issue(p)) for p in probe.PORTS] == [False, True, False]
    assert bound == [item for port in (18080, 18081, 18082) for item in (("127.0.0.1", port), "closed")]


@pytest.mark.parametrize("args", [[], ["--edition", "SECRET"], ["--edition", "google", "--offline", "--offline"],
                                  ["--edition", "standard", "--edition", "google"]])
def test_cli_usage_never_echoes_input(args, capsys):
    assert probe.main(args) == 2
    assert capsys.readouterr().err.strip() == probe.USAGE


def test_fake_tools_imports_and_user_path_are_never_trusted(tmp_path):
    folder = tmp_path.resolve()
    copy = folder / "ubuntu_readiness_4919.py"
    copy.write_bytes(Path(probe.__file__).read_bytes())
    (folder / "json.py").write_text("raise RuntimeError('SECRET')")
    marker = folder / "RAN"
    for command in ANSWERS:
        fake = folder / command
        fake.write_text(f"#!/bin/sh\ntouch '{marker}'\n")
        fake.chmod(0o700)
    env = dict(os.environ, PATH=f"{folder}:/usr/bin:/bin", DOCKER_HOST="ssh://SECRET", PYTHONPATH=str(folder))
    args = [sys.executable, "-ISB", str(copy), "--edition", "standard", "--json"]
    result = subprocess.run(args, env=env, cwd=folder, capture_output=True, timeout=20)
    assert result.returncode == 1 and "SECRET" not in result.stdout.decode() and not result.stderr
    assert not marker.exists()
    rows = json.loads(result.stdout)["checks"]
    assert set(ANSWERS) <= {row["id"] for row in rows if not row["ok"]}


def test_tool_cannot_fall_back_from_shadowed_path(tmp_path, monkeypatch):
    fake = tmp_path / "git"
    fake.write_text("#!/bin/sh\nexit 99\n")
    fake.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin")
    assert probe.tool("git", tmp_path.parent / "delivery") is None


@pytest.mark.parametrize("version,expected", [((3, 36, 99), False), ((3, 37, 0), True), ((3, 45, 3), True)])
def test_both_python_interpreters_require_sqlite_337(monkeypatch, version, expected):
    import sqlite3

    monkeypatch.setitem(sys.modules, "ensurepip", SimpleNamespace(version=lambda: "24"))
    monkeypatch.setattr(sqlite3, "sqlite_version_info", version)
    monkeypatch.setattr(probe, "sys", SimpleNamespace(version_info=(3, 12, 0), implementation=sys.implementation))
    assert probe.python_ready() is expected
    # Exercise the actual subprocess expression in isolation even when local Python differs.
    code = (f"import sqlite3,sys,types; sqlite3.sqlite_version_info={version!r};"
            "sys.modules['ensurepip']=types.SimpleNamespace(version=lambda:'24');" + probe.PYTHON_QUERY)
    output = subprocess.check_output([sys.executable, "-ISB", "-c", code], text=True)
    assert output.strip().endswith(f" {expected}")


def test_an_old_default_sqlite_does_not_hide_behind_the_checker_python(guest):
    guest.answers["python3"] = "cpython (3, 12) False"
    rows = probe.check(guest.root, "standard", False)["checks"]
    assert [row["id"] for row in rows if not row["ok"]] == ["python3"]
    assert "3.37" in next(r["action"] for r in rows if r["id"] == "python3")


@pytest.mark.parametrize("system,version,expected", [("ubuntu", "24.04", True), ("debian", "24.04", False),
                                                    ("ubuntu", "22.04", False)])
def test_ubuntu_release(monkeypatch, system, version, expected):
    monkeypatch.setattr(probe, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: f'ID={system}\nVERSION_ID="{version}"\n')
    assert probe.ubuntu() is expected


@pytest.mark.parametrize("marker", ["/.dockerenv", "/run/.containerenv", "/run/systemd/container", None])
def test_container_markers_or_cgroups_reject_nested_host(monkeypatch, marker):
    monkeypatch.setattr(probe, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.delenv("container", raising=False)
    monkeypatch.setattr(os.path, "lexists", lambda path: path == marker)
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: "0::/docker/guest" if marker is None else "0::/")
    assert not probe.outside_container()


def test_classic_store_fails_even_on_a_previously_registered_machine(guest, monkeypatch):
    monkeypatch.setattr(probe, "engine_info", lambda _: dict(INFO, DriverStatus=None))
    rows = probe.check(guest.root, "standard", True)["checks"]
    issue, = [row for row in rows if not row["ok"]]
    assert issue["id"] == "engine"
    assert "이번 Ubuntu 점검에는 기존 등록 여부와 관계없이 containerd 이미지 저장소가 필요합니다." in issue["action"]
