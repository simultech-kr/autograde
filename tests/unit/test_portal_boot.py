"""Offline tests for the optional Ubuntu portal service. Never call a host service."""
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import sqlite3
import struct
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import pytest

pytest.importorskip("pwd", reason="Debian/Ubuntu service owner tests require POSIX")

from scripts.ubuntu_boot import portal_boot as boot


@pytest.fixture(autouse=True)
def no_host_services(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("unit test attempted to use a real socket or subprocess")

    monkeypatch.setattr(boot, "socket", SimpleNamespace(
        socket=unexpected, create_connection=unexpected, AF_UNIX=1, SOL_SOCKET=1, SO_PEERCRED=17))
    monkeypatch.setattr(boot, "subprocess", SimpleNamespace(
        run=unexpected, Popen=unexpected, DEVNULL=subprocess.DEVNULL,
        SubprocessError=subprocess.SubprocessError, TimeoutExpired=subprocess.TimeoutExpired))


def write(path, body):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(body)
    path.chmod(0o600)
    return path


@pytest.fixture
def root(tmp_path):
    folder = tmp_path.resolve() / "교실 서버"
    folder.mkdir(mode=0o700)
    return folder


def test_settings_are_private_and_existing_choices_are_never_replaced(root):
    config = root / boot.CONTROL
    boot.save(config, {"proxy": "existing"})
    assert config.stat().st_mode & 0o777 == 0o600
    with pytest.raises(boot.Problem):
        boot.save(config, {"proxy": "dedicated"})
    assert json.loads(boot.load(config)) == {"proxy": "existing"}
    other = root / "another"
    other.symlink_to(config)
    with pytest.raises(boot.Problem):
        boot.load(other)
    with pytest.raises(boot.Problem):
        boot.save(other, {})
    other.unlink()
    os.link(config, other)
    with pytest.raises(boot.Problem):
        boot.load(config)


@pytest.mark.parametrize("state", [
    {"status": "restore-pending"}, {"status": "installed", "for_restore": True},
    {"status": "switching"}, {"status": "failed"}, {"status": "installed"},
])
def test_unfinished_installation_never_creates_restore_lock_or_imports_code(root, state, monkeypatch):
    write(root / "installation.json", json.dumps(state).encode())
    if state == {"status": "installed"}:
        write(root / "run/upgrade.json", b"{}")
    monkeypatch.setattr(boot, "approved_source", lambda _: pytest.fail("access during maintenance"))
    with pytest.raises(boot.Problem) as error:
        boot.inspect_site(dict(root=str(root), proxy="existing"), configuring=True)
    assert not error.value.retry
    assert not (root / "run/supervisor.lock").exists()
    assert not (root / "data").exists()


@pytest.fixture
def release(root, monkeypatch):
    source = root / "source"
    files = {"scripts/deploy/supervisor.py": b"# fake child\n", "scripts/deploy/deploy.py": b"# fake installer\n"}
    manifest = {file: sha256(write(source / file, body).read_bytes()).hexdigest() for file, body in files.items()}
    pin = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    boot.save(source / ".autograde-source-manifest.json", manifest)
    monkeypatch.setattr(boot, "MANIFESTS", {pin: ("synthetic", "standard")})
    assert boot.approved_source(root) == (pin, manifest)
    return manifest


@pytest.mark.parametrize("change", ["pin", "edited", "shadow-package", "shadow-module", "duplicate"])
def test_only_pinned_deployment_tools_accepted(root, release, change):
    folder = root / "source/scripts/deploy"
    manifest = root / "source/.autograde-source-manifest.json"
    if change == "pin":
        boot.MANIFESTS.clear()
    elif change == "edited":
        write(folder / "deploy.py", b"# fake installEr\n")
    elif change == "shadow-package":
        write(folder / "deploy/__init__.py", b"# extra")
    elif change == "shadow-module":
        write(folder / "deploy.pyc", b"extra")
    else:
        write(manifest, manifest.read_bytes().replace(b"{", b'{"scripts/deploy/deploy.py":"duplicate",', 1))
    with pytest.raises(boot.Problem):
        boot.approved_source(root)


def test_only_course_visibility_can_change_while_running():
    raw = "key,value\nhttp_server,uvicorn-asgi\ninstructor_next_results_enabled,false\n"
    edited = raw.replace("false", "true") + "instructor_next_course_keys,py101;py102\n"
    assert boot.fixed_settings(raw) == boot.fixed_settings(edited) == {"http_server": "uvicorn-asgi"}
    assert boot.fixed_settings(edited.replace("uvicorn-asgi", "builtin-pilot")) != boot.fixed_settings(raw)


@pytest.mark.parametrize("raw", ["", "bad,header\n", "key,value\nport,1,2\n", "key,value\nport,1\nport,2\n",
                                 "key,value\ninstructor_next_course_keys,a\ninstructor_next_course_keys,b\n",
                                 'key,value\nport,"unfinished'])
def test_invalid_settings_rejected_even_for_mutable_keys(raw):
    with pytest.raises((boot.Problem, csv.Error)):
        boot.fixed_settings(raw)


def test_active_administrator_required_without_creating_accounts(root):
    db = root / "data/instructor-identities.sqlite3"
    with pytest.raises(boot.Problem, match="init-admin"):
        boot.check_admin(root)
    assert not db.exists()
    write(db, b"")
    conn = sqlite3.connect(db)
    try:
        conn.executescript("CREATE TABLE instructors(role TEXT, active INTEGER);"
                           "INSERT INTO instructors VALUES('admin', 0), ('instructor', 1);")
        with pytest.raises(boot.Problem):
            boot.check_admin(root)
        conn.execute("UPDATE instructors SET active=1 WHERE role='admin'")
        conn.commit()
        before = db.read_bytes()
        boot.check_admin(root)
        assert db.read_bytes() == before
    finally:
        conn.close()


@pytest.fixture
def proxy(root):
    profile = dict(web_url="https://school.invalid:20010", api_url="https://school.invalid:20000",
                   tls_key=str(write(root / "key", b"synthetic")), tls_certificate=str(write(root / "cert", b"stub")))
    rendered = {"config/nginx.conf": "proxy", "config/nginx-next.locations.conf": "paths"}
    for file, contents in rendered.items():
        write(root / file, contents.encode())
    return root, profile, {"binaries": {"nginx": "/usr/sbin/nginx"}}, rendered


def test_private_proxy_runs_in_foreground_with_exact_installation_prefix(proxy):
    root = proxy[0]
    command, ports = boot.proxy_command(*proxy)
    assert command == ["/usr/sbin/nginx", "-p", str(root) + "/", "-c", str(root / "config/nginx.conf"),
                       "-g", "daemon off;"]
    assert ports == [20000, 20010]


@pytest.mark.parametrize("change", ["443", "backend", "key", "nginx.conf", "nginx-next.locations.conf"])
def test_dedicated_proxy_rejects_privileged_ports_changed_routes_and_shared_key(proxy, change):
    root, profile, _, _ = proxy
    if change in ("443", "backend"):
        profile["api_url"] = "https://api.invalid" + (":18082" if change == "backend" else "")
    elif change == "key":
        Path(profile["tls_key"]).chmod(0o640)
    else:
        write(root / "config" / change, b"edited")
    with pytest.raises(boot.Problem):
        boot.proxy_command(*proxy)


@pytest.fixture
def site_inputs(root, release, monkeypatch):
    # Isolate both the import path and the bytecode policy changed by inspect_site.
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(sys, "pycache_prefix", sys.pycache_prefix)
    state = dict(status="installed", source_manifest=release, binaries={"docker": "/usr/bin/docker"})
    profile = dict(install_dir=str(root), deployment="institution", platform="ubuntu",
                   instructor_assignment_languages="python", http_server="uvicorn-asgi", runner_image="approved")
    boot.save(root / "installation.json", state)
    boot.save(root / "deployment.json", profile)
    for name in ("run", "logs", "data"):
        (root / name).mkdir(mode=0o700)
    raw = "key,value\nlisten,127.0.0.1\ninstructor_next_results_enabled,false\n"
    write(root / "pilot.csv", raw.encode())
    deploy = Mock()
    deploy.load_profile.return_value = profile
    deploy.installed.return_value = root, state
    deploy.render_installation.return_value = {"pilot.csv": raw}
    deploy._runner_platform.return_value = "linux/arm64"
    deploy.status.return_value = {"running": False}
    monkeypatch.setitem(sys.modules, "deploy", deploy)
    monkeypatch.setattr(boot, "check_admin", Mock())
    monkeypatch.setattr(boot, "tls_context", Mock())
    monkeypatch.setattr(boot.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(Path, "is_socket", lambda path: path == Path("/var/run/docker.sock"))
    return dict(root=str(root), proxy="existing"), deploy


def test_existing_proxy_check_does_not_reserve_live_ports_or_launch_nginx(site_inputs, root):
    options, deploy = site_inputs
    site = boot.inspect_site(options, configuring=True)
    assert not site.nginx
    deploy._check_listener_ports.assert_called_once_with((18080, 18081, 18082))
    deploy.status.return_value = {"running": True}
    assert boot.inspect_site(site.selection, starting=False).selection == site.selection
    deploy._check_listener_ports.assert_called_once()
    with pytest.raises(boot.Problem):
        boot.inspect_site(site.selection)
    write(root / "deployment.json", (root / "deployment.json").read_bytes() + b" ")
    with pytest.raises(boot.Problem, match="자동 시작 설정"):
        boot.inspect_site(site.selection, starting=False)


@pytest.mark.parametrize("defect", ["port", "settings", "cpu", "docker", "google"])
def test_startup_blocks_mismatch_and_retries_engine_unavailability(site_inputs, root, defect):
    options, deploy = site_inputs
    if defect == "port":
        deploy._check_listener_ports.side_effect = OSError("in use")
    elif defect == "settings":
        write(root / "pilot.csv", b"key,value\nlisten,0.0.0.0\n")
    elif defect == "cpu":
        deploy._runner_platform.return_value = "linux/amd64"
    elif defect == "docker":
        deploy._runner_platform.side_effect = RuntimeError("daemon starting")
    else:
        pin, = boot.MANIFESTS
        boot.MANIFESTS[pin] = ("synthetic", "google")
        deploy.load_profile.return_value["google_client_enabled"] = True
        deploy.check_google_client.side_effect = ValueError("sensitive client details")
    with pytest.raises(boot.Problem) as error:
        boot.inspect_site(options, configuring=True)
    assert error.value.retry is (defect == "docker")
    assert "sensitive" not in str(error.value)


@pytest.mark.parametrize("pid,other_uid", [(343, False), (342, True), (1, False)])
def test_stop_never_sent_to_unrelated_socket_peer(root, pid, other_uid):
    channel = MagicMock()
    boot.socket.socket = MagicMock()
    boot.socket.socket.return_value.__enter__.return_value = channel
    channel.getsockopt.return_value = struct.pack("3i", pid, os.getuid() + int(other_uid), 0)
    with pytest.raises(boot.Problem):
        boot.request(root, "stop-report", 342)
    channel.sendall.assert_not_called()


@pytest.mark.parametrize("fault", ["none", "proxy-timeout", "portal-timeout", "wrong-peer", "stopped"])
def test_proxy_stops_first_and_even_a_stalled_proxy_cannot_skip_grader_drain(root, monkeypatch, fault):
    events = []
    proxy = Mock()
    portal = Mock(pid=342)
    proxy.poll.return_value = None
    portal.poll.return_value = 1 if fault == "stopped" else None
    proxy.send_signal.side_effect = lambda sig: events.append(sig)
    proxy.wait.return_value = portal.wait.return_value = 0
    if fault == "proxy-timeout":
        proxy.wait.side_effect = subprocess.TimeoutExpired("nginx", 10)

    def reply(folder, operation, pid):
        events.append((folder, operation, pid))
        if fault == "wrong-peer":
            raise boot.Problem("wrong peer")
        return pid, {"portal_shutdown": "timeout" if fault == "portal-timeout" else "clean"}

    monkeypatch.setattr(boot, "request", reply)
    assert boot.shutdown(SimpleNamespace(root=root), portal, proxy) is (fault == "none")
    assert events == [signal.SIGQUIT] + ([] if fault == "stopped" else [(root, "stop-report", 342)])
    assert portal.terminate.called is (fault == "wrong-peer")
    assert proxy.terminate.called is (fault == "proxy-timeout")


@pytest.mark.parametrize("bad", [{}, {"ActiveState": "inactive"}, {"SubState": "failed"},
                                 {"NeedDaemonReload": "yes"}, {"UnitFileState": "enabled-runtime"},
                                 {"MainPID": "444"}, {"User": "other"}, {"FragmentPath": "/tmp/other.service"}])
def test_systemctl_requires_persistent_enabled_owner_and_current_process(monkeypatch, bad):
    unit = "autograde-portal@faculty.service"
    monkeypatch.setattr(boot, "parent_of", {342: 341, 341: 1}.__getitem__)
    monkeypatch.setattr(boot, "Path", lambda path: SimpleNamespace(exists=lambda: True))
    monkeypatch.setattr(boot, "pwd", SimpleNamespace(getpwuid=lambda _: SimpleNamespace(pw_name="faculty")))
    values = dict(ActiveState="active", SubState="running", User="faculty", MainPID="341",
                  FragmentPath="/etc/systemd/system/autograde-portal@.service",
                  UnitFileState="enabled", NeedDaemonReload="no")
    values.update(bad)
    boot.subprocess.run = Mock(return_value=SimpleNamespace(
        stdout="".join(f"{key}={value}\n" for key, value in values.items())))
    if bad:
        with pytest.raises(boot.Problem):
            boot.check_unit(unit, 342)
    else:
        boot.check_unit(unit, 342)
    command = boot.subprocess.run.call_args.args[0]
    assert command[:3] == ["/usr/bin/systemctl", "show", unit]
    assert set(command[3].removeprefix("--property=").split(",")) >= values.keys()


@pytest.mark.parametrize("defect", ["none", "disabled", "writable", "wrong-cgroup", "wrong-command"])
def test_minimal_ubuntu_without_dbus_uses_enablement_and_process_identity(monkeypatch, defect):
    unit = "autograde-portal@faculty.service"
    monkeypatch.setattr(boot, "parent_of", {342: 341, 341: 1}.__getitem__)
    units, process = MagicMock(), MagicMock()
    template = Mock()
    template.stat.return_value = SimpleNamespace(st_uid=0, st_mode=0o666 if defect == "writable" else 0o644)
    enabled = MagicMock()
    link = enabled / unit
    link.is_symlink.return_value = defect != "disabled"
    link.lstat.return_value.st_uid = 0
    link.resolve.return_value = template
    units.__truediv__.side_effect = {"autograde-portal@.service": template,
                                     "multi-user.target.wants": enabled}.__getitem__
    cgroup, command = Mock(), Mock()
    cgroup.read_text.return_value = "0::/system.slice/" + ("other.service" if defect == "wrong-cgroup" else unit)
    command.read_bytes.return_value = (b"/usr/bin/python3.12\0-ISB\0/usr/local/lib/autograde-boot/portal_boot.py\0"
                                       + (b"check\0" if defect == "wrong-command" else b"run\0"))
    process.__truediv__.side_effect = {"cgroup": cgroup, "cmdline": command}.__getitem__
    monkeypatch.setattr(boot, "Path", {"/run/dbus/system_bus_socket": SimpleNamespace(exists=lambda: False),
                                       "/etc/systemd/system": units, "/proc/341": process}.__getitem__)
    if defect == "none":
        boot.check_unit(unit, 342)
    else:
        with pytest.raises(boot.Problem):
            boot.check_unit(unit, 342)


@pytest.mark.parametrize("exit_early", [True, False])
def test_notify_only_after_all_internal_routes_and_always_drain_on_exit(root, monkeypatch, exit_early):
    portal = Mock(pid=342)
    portal.poll.side_effect = [None, 1] if exit_early else [None, None, None]
    boot.subprocess.Popen = Mock(return_value=portal)
    handlers = {}
    monkeypatch.setattr(boot, "signal", SimpleNamespace(SIGTERM=signal.SIGTERM, SIGINT=signal.SIGINT,
                                                       signal=handlers.__setitem__))
    monkeypatch.setattr(boot, "time", SimpleNamespace(monotonic=lambda: 0, sleep=lambda delay: None))
    monkeypatch.setattr(boot, "operational", Mock(return_value=342))
    shutdown = Mock(return_value=True)
    monkeypatch.setattr(boot, "shutdown", shutdown)
    site = SimpleNamespace(root=root, nginx=[], endpoints=Mock(side_effect=[dict(boot.ROUTES, next=False),
                                                                           boot.ROUTES]))
    messages = []

    def receive(address, message):
        assert address == "test"
        messages.append(message.splitlines()[0])
        if message.startswith("READY="):
            assert site.endpoints.call_count == 2
            handlers[signal.SIGTERM]()

    monkeypatch.setattr(boot, "notify", receive)
    if exit_early:
        with pytest.raises(boot.Problem) as error:
            boot.supervise(site, "test")
        assert error.value.retry
        assert messages == ["STOPPING=1"]
    else:
        boot.supervise(site, "test")
        assert messages == ["READY=1", "STOPPING=1"]
    shutdown.assert_called_once_with(site, portal, None)


@pytest.mark.parametrize("missing", ["", "internal", "https"])
def test_health_requires_both_route_sets_and_same_live_service_before_and_after(root, monkeypatch, missing):
    operational = Mock(return_value=342)
    unit = Mock()
    monkeypatch.setattr(boot, "operational", operational)
    monkeypatch.setattr(boot, "check_unit", unit)
    site = SimpleNamespace(root=root, selection={"proxy": "existing"}, endpoints=Mock())
    checks = {kind: dict(boot.ROUTES) for kind in ("internal", "https")}
    if missing:
        checks[missing]["student_portal"] = False
    site.endpoints.side_effect = list(checks.values())
    result = boot.check(site, "unit")
    assert result["ok"] is (not missing)
    assert site.endpoints.call_args_list == [call(), call(external=True)]
    assert operational.call_args_list == [call(root), call(root, 342)]
    assert unit.call_args_list == [call("unit", 342)] * 2


def test_clock_looks_at_database_wal_and_never_advances_time(root, monkeypatch):
    database = write(root / "data/state.sqlite3", b"private")
    wal = write(root / "data/state.sqlite3-wal", b"private")
    os.utime(database, (90, 90))
    os.utime(wal, (112, 112))
    clock = SimpleNamespace(time=Mock(side_effect=[100, 108, 112]), monotonic=Mock(return_value=12), sleep=Mock())
    monkeypatch.setattr(boot, "time", clock)
    notify = Mock()
    monkeypatch.setattr(boot, "notify", notify)
    boot.wait_for_clock(root, "@bus")
    assert "clock_wait" in notify.call_args.args[1]
    clock.sleep.assert_called_once()
    assert wal.stat().st_mtime == 112


def test_clock_unset_limits_wait_and_diagnoses_check(root, monkeypatch):
    write(root / "data/state.sqlite3", b"")
    clock = SimpleNamespace(time=lambda: 1, monotonic=Mock(side_effect=[5, 106]), sleep=Mock())
    monkeypatch.setattr(boot, "time", clock)
    monkeypatch.setattr(boot, "notify", Mock())
    with pytest.raises(boot.Problem, match="동기화") as err:
        boot.wait_for_clock(root, "@bus")
    assert err.value.retry
    with pytest.raises(boot.Problem, match="동기화") as err:
        boot.wait_for_clock(root)
    assert not err.value.retry
    clock.sleep.assert_not_called()
