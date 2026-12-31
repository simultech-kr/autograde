"""Mac HTTPS proxy lifecycle with a real in-process HTTP listener and synthetic TLS process."""
from http.client import HTTPConnection
from pathlib import Path
import ssl
import sys
from threading import enumerate as threads
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_portal_static as portal
    from scripts.portal_trial import static_proxy as module
finally:
    sys.path.pop(0)


@pytest.fixture
def trial(monkeypatch):
    state = SimpleNamespace(calls=[], stopped=[], tls=[], server=None, folder=None, failure=None)

    def certificate(folder):
        state.folder = folder
        (folder / "ca.pem").write_bytes(b"test only")
        return "private-test-context"

    def deploy(folder, image, backend, ports, **options):
        assert folder == state.folder and image == "test-image"
        assert backend[:2] == (16501, 16502) and ports == [17701, 17702]
        assert options == dict(native=True, http_server="builtin-pilot", worker_count=2)
        state.server = backend[2]
        if state.failure == "config":
            raise RuntimeError("config")
        return "factory", 2

    def launch(argv, *, stdin):
        assert argv == ["nginx", "-p", str(state.folder) + "/", "-c",
                        str(state.folder / "config/nginx.conf"), "-g", "daemon off;"]
        state.calls.append(argv[0])
        if state.failure == "start":
            raise RuntimeError("start")
        return "nginx"

    def handshake(proc, context, port):
        assert proc == "nginx" and context == "private-test-context"
        state.tls.append(port)
        if state.failure == "tls" and port == 17702:
            raise RuntimeError("tls")

    monkeypatch.setattr(module, "os", SimpleNamespace(getuid=lambda: 123))
    monkeypatch.setattr(module, "subprocess", SimpleNamespace(Popen=launch, DEVNULL=-3))
    monkeypatch.setattr(module, "_wait_tls", handshake)
    https = SimpleNamespace(LOOPBACK="127.0.0.1", _certificate=certificate, _deploy=deploy,
                            _ports=lambda count: [17701, 17702][:count], _stop=state.stopped.append)
    pages = {"*": (404, {}, b""), "/app": (200, {}, b"local test")}
    state.proxy = module.StaticProxy(https, portal, pages, "test-image")
    state.services = [SimpleNamespace(server_port=p) for p in (16501, 16502)]
    return state


def _check_stopped(trial):
    assert not trial.folder.exists()
    assert not any(t.name == "autograde-static-portal" for t in threads())
    assert trial.stopped == (["nginx"] if trial.failure not in {"config", "start"} else [])


def test_one_nginx_process_and_verified_static_pages(trial):
    with trial.proxy(*trial.services) as (origins, context):
        assert origins == ("https://127.0.0.1:17701", "https://127.0.0.1:17702")
        assert context == "private-test-context" and trial.proxy.ca_path.is_file()
        assert trial.proxy.configured_factory == "factory" and trial.proxy.configured_workers == 2
        assert trial.calls == ["nginx"] and trial.tls == [17701, 17702]
        conn = HTTPConnection("127.0.0.1", trial.server, timeout=2)
        try:
            conn.request("GET", "/app")
            assert conn.getresponse().read() == b"local test"
        finally:
            conn.close()
    _check_stopped(trial)


@pytest.mark.parametrize("stage", ["config", "start", "tls", "classroom"])
def test_cleanup_on_partial_start_or_caller_failure(trial, stage):
    trial.failure = stage
    with pytest.raises(RuntimeError, match=stage):
        with trial.proxy(*trial.services):
            raise RuntimeError("classroom")
    _check_stopped(trial)


def test_non_loopback_never_launches_a_listener(trial):
    trial.proxy.https.LOOPBACK = "0.0.0.0"
    with pytest.raises(ValueError), trial.proxy(*trial.services):
        pytest.fail("opened a nonlocal classroom")
    assert trial.folder is None and not trial.calls


def test_tls_verification_failure_is_not_retried(monkeypatch):
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def abort(*a, **kw):
        raise ssl.SSLCertVerificationError("test")

    monkeypatch.setattr(module, "socket", SimpleNamespace(create_connection=lambda *a, **kw: Connection()))
    monkeypatch.setattr(module, "time", SimpleNamespace(sleep=lambda _: pytest.fail("should not retry")))
    with pytest.raises(ssl.SSLCertVerificationError):
        module._wait_tls(SimpleNamespace(poll=lambda: None), SimpleNamespace(wrap_socket=abort), 17701)
    with pytest.raises(RuntimeError, match="시작"):
        module._wait_tls(SimpleNamespace(poll=lambda: 1), None, 17701)
