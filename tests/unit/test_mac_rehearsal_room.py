"""Verify the local TLS lifecycle without starting a lecture or contacting a campus server."""
from pathlib import Path
import os
import ssl
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import prepare_python_rehearsal as lesson
    from scripts.faculty_tryout import mac_room as room, mac_start
finally:
    sys.path.pop(0)


class TrialError(Exception):
    pass


def test_generated_host_uses_mac_adapter_without_touching_qa_sources(tmp_path):
    origin = lesson.HERE / "faculty_live.py"
    before = origin.read_bytes()
    host = tmp_path / origin.name
    host.write_bytes(before)
    files = {host: before}
    lesson._local_room(tmp_path, files)
    assert origin.read_bytes() == before
    assert files[host] == host.read_bytes()
    assert files[tmp_path / "mac_room.py"] == Path(room.__file__).read_bytes()
    assert b'mac_room.MacRoom(tls, temp, IMAGE, TrialError)' in files[host]
    assert b'mac_room.verify(web, api, TrialError)' in files[host]
    assert b'tls.check_portal(web, api)' not in files[host]
    compile(files[host], str(host), "exec")
    host.write_bytes(before + b"# local change")
    with pytest.raises(ValueError):
        lesson._local_room(tmp_path, {host: before})


@pytest.fixture
def proxy(tmp_path, monkeypatch):
    work = tmp_path / "임시 수업"
    work.mkdir(mode=0o700)
    install = tmp_path / ".live"
    install.mkdir()
    source = install / mac_start.SOURCE
    source.mkdir(parents=True)
    (install / "verified-runtime").write_bytes(b"original")
    info = SimpleNamespace(work=work, stopped=[], ports=[], install=install, before=mac_start.contents(install),
                           fault=None, current=None)

    def certificate(folder):
        info.current = folder
        assert folder.parent == work.resolve() and folder.stat().st_mode & 0o077 == 0
        (folder / "leaf.key").write_bytes(b"synthetic")
        if info.fault == "certificate":
            raise OSError("secret")
        return "test-context"

    def launch(stack, web, port):
        assert web == source / "web" and port == 3000
        stack.callback(info.stopped.append, "next")
        if info.fault == "next":
            raise RuntimeError("secret")

    def deploy(folder, image, backend, ports, **kwargs):
        assert folder == info.current and image == "image"
        assert backend == (1000, 2000, 3000) and ports == [4000, 5000]
        assert kwargs == dict(native=True, worker_count=4, http_server="builtin-pilot")
        if info.fault == "deployment":
            raise ValueError("secret")
        return "factory", 4

    def nginx(argv, **kwargs):
        assert argv[0] == "nginx" and argv[2] == str(info.current) + "/"
        assert kwargs["stderr"] == subprocess.DEVNULL
        return SimpleNamespace(poll=lambda: 1 if info.fault == "nginx" else None)

    def wait(context, process, port, failure):
        assert context == "test-context"
        info.ports.append(port)
        if info.fault == "interrupt" and port == 5000:
            raise KeyboardInterrupt
        if info.fault == "nginx":
            original_wait(context, process, port, failure)

    def stop(proc):
        assert (info.current / "leaf.key").exists()
        info.stopped.append("nginx")

    tls = SimpleNamespace(ROOT=source, LOOPBACK="127.0.0.1", _certificate=certificate,
                          _ports=lambda count: [3000, 4000, 5000], _launch_next=launch,
                          _deploy=deploy, _stop=stop)
    original_wait = room._wait_tls
    monkeypatch.setattr(room.os, "geteuid", lambda: 501, raising=False)
    monkeypatch.setattr(room, "_wait_tls", wait)
    monkeypatch.setattr(room.subprocess, "Popen", nginx)
    info.adapter = room.MacRoom(tls, work, "image", TrialError)
    info.open = lambda: info.adapter(SimpleNamespace(server_port=1000), SimpleNamespace(server_port=2000))
    return info


@pytest.mark.skipif(os.name != "posix", reason="Mac private directory permissions")
def test_interrupted_room_reopens_without_writing_to_installation(proxy):
    with pytest.raises(KeyboardInterrupt):
        with proxy.open() as (origins, context):
            assert origins == ("https://127.0.0.1:4000", "https://127.0.0.1:5000")
            assert context == "test-context" and proxy.ports == [4000, 5000]
            assert proxy.adapter.configured_workers == 4
            assert proxy.adapter.ca_path == proxy.current / "ca.pem"
            assert mac_start.contents(proxy.install) == proxy.before
            raise KeyboardInterrupt
    assert not proxy.current.exists() and proxy.stopped == ["nginx", "next"]
    previous = proxy.current
    with proxy.open():
        assert proxy.current != previous
    assert not proxy.current.exists() and mac_start.contents(proxy.install) == proxy.before


@pytest.mark.skipif(os.name != "posix", reason="Mac private directory permissions")
@pytest.mark.parametrize(("fault", "hint", "stopped"), [
    ("certificate", "임시 HTTPS", []), ("next", "Next.js", ["next"]),
    ("deployment", "Nginx", ["next"]), ("nginx", "Nginx", ["nginx", "next"]),
    ("interrupt", "", ["nginx", "next"]),
])
def test_partial_start_releases_each_registered_resource(proxy, fault, hint, stopped):
    proxy.fault = fault
    with pytest.raises(KeyboardInterrupt if fault == "interrupt" else TrialError) as caught:
        with proxy.open():
            pytest.fail("incomplete startup must not yield a room")
    assert hint in str(caught.value) and "secret" not in str(caught.value)
    assert proxy.stopped == stopped and not proxy.current.exists()
    assert mac_start.contents(proxy.install) == proxy.before


def test_certificate_failure_does_not_retry_or_show_certificate_details(monkeypatch):
    calls = []

    def invalid(*args, **kwargs):
        calls.append(1)
        raise ssl.SSLCertVerificationError("secret")

    monkeypatch.setattr(room.socket, "create_connection", invalid)
    with pytest.raises(TrialError, match="인증서 검증") as caught:
        room._wait_tls(None, SimpleNamespace(poll=lambda: None), 1111, TrialError)
    assert calls == [1] and "secret" not in str(caught.value)


@pytest.mark.parametrize("broken", [None, *room.LABELS, "unexpected"])
def test_each_component_has_actionable_bounded_diagnostics(monkeypatch, capsys, broken):
    web = SimpleNamespace(public_base_url="https://127.0.0.1:1000", demo_tls_context="test-context")
    api = SimpleNamespace(public_base_url="https://127.0.0.1:2000")

    def probe(profile, *, external, tls_context, asset_errors):
        assert profile == {"web_url": web.public_base_url, "api_url": api.public_base_url}
        assert external and tls_context == web.demo_tls_context
        result = dict.fromkeys(room.LABELS, True)
        if broken:
            result[broken] = False
            asset_errors[broken] = "css_private_detail"
        return result

    monkeypatch.setitem(sys.modules, "deploy", SimpleNamespace(readiness=probe))
    if broken is None:
        room.verify(web, api, TrialError)
        assert "8개 경로" in capsys.readouterr().out
    else:
        with pytest.raises(TrialError) as caught:
            room.verify(web, api, TrialError)
        message = str(caught.value)
        assert room.LABELS.get(broken, "점검 항목") in message
        assert "실행 환경 점검.command" in message and "private_detail" not in message
        if broken == "instructor_portal":
            assert "CSS" in message


@pytest.mark.skipif(os.name != "posix", reason="POSIX child signal handling")
@pytest.mark.parametrize("stop", ["SIGINT", "SIGTERM", "SIGHUP", "abrupt"])
def test_child_interruption_while_writing_tls_state_cannot_poison_next_launch(tmp_path, stop):
    # Deliberately exit a disposable child during key generation, before
    # starting any server process. No signal is sent to a real classroom.
    home = tmp_path / ".live"
    home.mkdir()
    stub = home / "mac_room.py"
    stub.write_bytes(Path(room.__file__).read_bytes())
    work = tmp_path / "private"
    work.mkdir(mode=0o700)
    before = mac_start.contents(home)
    script = """
import sys, signal, os
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
import mac_room
def stop(*_):
    raise KeyboardInterrupt
for sig in (signal.SIGTERM, signal.SIGHUP):
    signal.signal(sig, stop)
def cert(folder):
    (folder / 'fake.key').write_bytes(b'synthetic')
    if sys.argv[3] == 'abrupt':
        os._exit(44)
    signal.raise_signal(getattr(signal, sys.argv[3]))
adapter = SimpleNamespace(LOOPBACK='127.0.0.1', _certificate=cert)
proxy = mac_room.MacRoom(adapter, Path(sys.argv[2]), 'synthetic', Exception)
try:
    with proxy(None, None):
        sys.exit(2)
except KeyboardInterrupt:
    sys.exit(43)
"""
    child = subprocess.run([sys.executable, "-ISB", "-c", script, home, work, stop], timeout=10)
    assert child.returncode == (44 if stop == "abrupt" else 43)
    assert bool(list(work.glob("https-*/fake.key"))) == (stop == "abrupt")
    assert mac_start.contents(home) == before
