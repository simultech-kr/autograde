"""Test the live release and supervisor checks using disposable metadata and no server."""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import tempfile

import pytest

if os.name != "posix":
    pytest.skip("The Ubuntu supervisor requires POSIX", allow_module_level=True)

from scripts.portal_installer import field_identity as field


def write(path, body):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(body if isinstance(body, str) else json.dumps(body))
    path.chmod(0o600)


def installation(root, monkeypatch, *, google=False, enabled=False):
    for name in ("run", "data"):
        (root / name).mkdir(mode=0o700)
    manifest = {}
    for name in ("deploy", "supervisor", "installation_profile", "deployment_config"):
        key = f"scripts/deploy/{name}.py"
        raw = f'raise RuntimeError("{name} must not run")'
        write(root / "source" / key, raw)
        manifest[key] = sha256(raw.encode()).hexdigest()
    write(root / "source/.autograde-source-manifest.json", manifest)
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    monkeypatch.setitem(field.MANIFESTS, "google" if google else "standard", digest)
    write(root / "installation.json", dict(status="installed", release_id="test-" + digest[:16],
                                           source_manifest=manifest))
    write(root / "deployment.json", dict(schema="autograde.deployment.v1", deployment="institution",
                                         platform="ubuntu", install_dir=str(root), installation_id="test",
                                         http_server="uvicorn-asgi", instructor_assignment_languages="python",
                                         worker_count=2, api_url="https://a", web_url="https://b",
                                         runner_image="test", instructor_rubric_web_enabled=True,
                                         google_client_enabled=enabled))
    write(root / "pilot.csv", "key,value\ndata_root,data\ngrading_runtime,docker\nhttp_server,uvicorn-asgi\n"
          "public_base_url,https://a\nweb_public_base_url,https://b\ninstructor_assignment_languages,python\n"
          "bundle_worker_count,2\ninstructor_runner_image,test\ninstructor_rubric_web_enabled,true\n"
          + ("google_client_enabled,true\ninstitution_id,test\n" if enabled else ""))
    write(root / "run/supervisor.lock", "")


@pytest.fixture
def root(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    folder.chmod(0o700)
    installation(folder, monkeypatch)
    return folder


@pytest.mark.parametrize("google,enabled", [(False, False), (True, False), (True, True), (False, True)])
def test_google_availability_is_not_an_opt_in(tmp_path, monkeypatch, google, enabled):
    folder = tmp_path.resolve()
    installation(folder, monkeypatch, google=google, enabled=enabled)
    if enabled and not google:
        with pytest.raises(field.Failure):
            field._configuration(folder)
    else:
        assert len(field._configuration(folder)) == 3


@pytest.mark.parametrize("name,body", [
    ("deployment.json", '{"worker_count":2,"worker_count":4}'),
    ("deployment.json", '{"private":"no-log"}'), ("pilot.csv", "data_root,data\n"),
    ("installation.json", "[]"), ("source/.autograde-source-manifest.json", "{}"),
    ("source/scripts/deploy/deploy.py", "# changed"), ("source/scripts/deploy/supervisor.py", "# changed"),
    ("source/scripts/deploy/installation_profile.py", "# changed"),
    ("source/scripts/deploy/deployment_config.py", "# changed"),
    ("run/upgrade.json", "{}"),
])
def test_invalid_installation_never_contacts_the_control_socket(root, monkeypatch, name, body):
    write(root / name, body)
    monkeypatch.setattr(field, "_running", lambda path: pytest.fail("untrusted supervisor"))
    with pytest.raises(field.Failure, match="^installation$"):
        field.identity(root)


@pytest.mark.parametrize("key,value", [
    ("worker_count", True), ("worker_count", 9), ("install_dir", "/other"), ("http_server", "builtin-pilot"),
    ("installation_id", "other"), ("instructor_rubric_web_enabled", False), ("web_url", "https://other"),
])
def test_mixed_inputs_are_refused(root, key, value):
    dest = root / "deployment.json"
    write(dest, dict(json.loads(dest.read_text()), **{key: value}))
    with pytest.raises(field.Failure):
        field._configuration(root)


@pytest.mark.parametrize("name", ["pilot.csv", "deployment.json", "source/scripts/deploy/deploy.py"])
@pytest.mark.parametrize("mode", ["symlink", "hardlink", "perms", "too_big"])
def test_metadata_must_be_private_and_readable_without_aliases(root, name, mode):
    dest = root / name
    if mode == "hardlink":
        os.link(dest, root / "alias")
    if mode == "symlink":
        dest.rename(root / "alias")
        dest.symlink_to(root / "alias")
    if mode == "perms":
        dest.chmod(0o644)
    if mode == "too_big":
        with dest.open("r+b") as stream:
            stream.truncate((1 << 20) + 1)
    with pytest.raises(field.Failure, match="installation"):
        field._configuration(root)


def test_locked_and_unlocked_are_distinguished(root):
    with pytest.raises(field.Failure, match="^stopped$"):
        field._running(root / "run")
    with pytest.raises(field.Failure, match="^configuration$"):
        field.identity(Path("relative"))
    with pytest.raises(field.Failure, match="^configuration$"):
        field.identity(root / ".." / root.name)


def test_live_control_protocol_sends_only_status(monkeypatch):
    # A connected local socket pair is enough. No listener, worker or server is launched.
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp, socket.socket(socket.AF_UNIX) as marker:
        run = Path(tmp).resolve()
        marker.bind(str(run / "control.sock"))
        (run / "control.sock").chmod(0o600)
        lock = run / "supervisor.lock"
        write(lock, "")
        with lock.open("rb") as holder:
            field.fcntl.flock(holder, field.fcntl.LOCK_EX)

            class Client(socket.socket):
                def connect(self, name):
                    assert name == str(run / "control.sock")

            left, peer = socket.socketpair()
            with peer, Client(fileno=left.detach()) as client:
                peer.sendall(json.dumps(dict(running=True, supports_stop_report=True,
                                             http_server="uvicorn-asgi", processes=dict(portal=12, web=13))).encode())
                peer.shutdown(socket.SHUT_WR)
                monkeypatch.setattr(field.socket, "socket", lambda family: client)
                assert field._running(run)[-2:] == (12, 13)
                peer.settimeout(1)
                assert peer.recv(1024) == b"status\n"


@pytest.mark.skipif(os.getuid() == 0, reason="The field checker requires an unprivileged installation owner")
def test_identity_detects_restarts_and_ignores_data_file_churn(root, monkeypatch):
    monkeypatch.setattr(field, "_running", lambda path: ((), 12, 13))
    first = field.identity(root)
    write(root / "data/example", "student")
    assert field.identity(root) == first
    monkeypatch.setattr(field, "_running", lambda path: ((), 14, 13))
    assert field.identity(root) != first
