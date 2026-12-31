"""Exercise first-install boundaries without starting services or contacting a registry."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

from scripts.portal_setup import driver, host, main


ROOT = Path(__file__).resolve().parents[2]
certificate = runpy.run_path(str(ROOT / "tests/isolated/classroom_https.py"))["_certificate"]
SECRET = "do-not-print-this-secret"


@pytest.fixture
def settings(tmp_path):
    base = tmp_path.resolve()
    return dict(schema="autograde.deployment.v1", deployment="institution", platform="ubuntu",
                installation_id="classroom", install_dir=str(base / "server"),
                web_url="https://127.0.0.1:20010", api_url="https://127.0.0.1:20000",
                runner_image="lab.test/grader@sha256:" + "a" * 64, allowed_cidrs=["127.0.0.1/32"],
                tls_certificate=str(base / "leaf.pem"), tls_key=str(base / "leaf.key"),
                http_server="uvicorn-asgi", instructor_assignment_languages="python", course_keys=[])


@pytest.mark.parametrize("bad", [
    {"client_secret": SECRET}, {"web_url": f"https://user:{SECRET}@lab.test"},
    {"api_url": "https://127.0.0.1:18082"}, {"allowed_cidrs": ["0.0.0.0/0"]},
    {"platform": "macos"}, {"ssh_port": 22}, {"course_keys": ["existing"]},
    {"google_client_enabled": "false"}, {"http_server": "builtin-pilot"},
    {"instructor_assignment_languages": "c+cpp"}, {"web_url": "https://lab.example.edu"},
    {"runner_image": "registry.example.edu/autograde/test@sha256:" + "a" * 64},
])
def test_invalid_profile_stops_before_kit_access(tmp_path, settings, bad, monkeypatch):
    monkeypatch.setattr(host, "machine", lambda: "ubuntu-arm64")
    path = tmp_path.resolve() / "classroom.json"
    path.write_text(json.dumps(settings | bad))
    result = driver.exercise("install", path, tmp_path, {})
    assert not result["ok"] and not result["installed"]
    assert [(c["code"], c["status"]) for c in result["checks"]] == [("profile", "error")]
    assert SECRET not in json.dumps(result)
    assert not Path(settings["install_dir"]).exists()


def test_profile_rejects_duplicate_secret_keys_links_and_oversize_files(tmp_path, settings):
    path = tmp_path.resolve() / "classroom.json"
    path.write_text('{"%s":1,"%s":2}' % (SECRET, SECRET))
    with pytest.raises(ValueError) as failure:
        host.profile_from(path, "ubuntu-amd64")
    assert SECRET not in str(failure.value)
    path.write_text(json.dumps(settings) + " " * 65536)
    with pytest.raises(ValueError, match="64 KiB"):
        host.profile_from(path, "ubuntu-amd64")
    path.write_text(json.dumps(settings))
    alias = path.with_suffix(".link")
    alias.symlink_to(path)
    with pytest.raises(ValueError):
        host.profile_from(alias, "ubuntu-amd64")
    assert host.profile_from(path, "ubuntu-amd64")["worker_count"] == 4


@pytest.mark.parametrize("system,cpu,version,expected", [
    ("darwin", "arm64", "", "macos-arm64"), ("darwin", "x86_64", "", None),
    ("linux", "aarch64", "24.04", "ubuntu-arm64"), ("linux", "x86_64", "24.04", "ubuntu-amd64"),
    ("linux", "x86_64", "22.04", None), ("linux", "riscv64", "24.04", None),
    ("win32", "AMD64", "", None),
])
def test_machine_restricts_platforms(monkeypatch, system, cpu, version, expected):
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(host.platform, "machine", lambda: cpu)
    monkeypatch.setattr(host.platform, "freedesktop_os_release", lambda: {"ID": "ubuntu", "VERSION_ID": version})
    if expected:
        assert host.machine() == expected
    else:
        with pytest.raises(ValueError, match="Ubuntu"):
            host.machine()


def test_internal_port_in_use():
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        port = occupied.getsockname()[1]
        with pytest.raises(ValueError, match=f"내부 포트 {port}"):
            host.listener([port])
    assert host.listener([port])


def test_local_tls_checks_both_names_key_permissions_and_pair(tmp_path, settings):
    certificate(tmp_path)
    assert host.tls(settings)
    for field, label in (("web_url", "포털"), ("api_url", "채점 API")):
        with pytest.raises(ValueError, match=label):
            host.tls(settings | {field: "https://other.test"})
    key = Path(settings["tls_key"])
    key.chmod(0o640)
    with pytest.raises(ValueError, match="소유자"):
        host.tls(settings)
    key.chmod(0o600)
    other = tmp_path / "other"
    other.mkdir()
    certificate(other)
    with pytest.raises(ValueError, match="PEM"):
        host.tls(settings | {"tls_key": str(other / "leaf.key")})


def test_environment_drops_caller_overrides_and_splits_npm_configs(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin::.:../bin:/bin")
    for name in ("PIP_TARGET", "PIP_INDEX_URL", "PYTHONPATH", "NODE_OPTIONS", "NPM_CONFIG_PREFIX",
                 "npm_config_registry", "HTTPS_PROXY", "GOOGLE_CLIENT_SECRET"):
        monkeypatch.setenv(name, SECRET)
    env = driver.environment(tmp_path)
    assert SECRET not in env.values()
    assert env["PATH"] == "/usr/bin:/bin"
    assert env["PIP_NO_INDEX"] == "1" and env["npm_config_offline"] == "true"
    assert env["PIP_FIND_LINKS"] == (tmp_path / "class-kit/wheels").as_uri()
    assert env["npm_config_cache"] == str(tmp_path / "class-kit/npm")
    assert env["npm_config_userconfig"] != env["npm_config_globalconfig"]


def test_docker_rejects_remote_host_and_pins_local_context(monkeypatch):
    monkeypatch.setattr(host.shutil, "which", lambda *a, **kw: "/bin/docker")
    env = {"PATH": "/bin", "DOCKER_HOST": f"ssh://{SECRET}@remote.test"}
    with pytest.raises(ValueError) as failure:
        host.local_engine(env)
    assert SECRET not in str(failure.value)
    with TemporaryDirectory() as base, socket.socket(socket.AF_UNIX) as sock:
        endpoint = str(Path(base) / "engine.sock")
        sock.bind(endpoint)
        env["DOCKER_CONTEXT"] = "local"

        def context(argv, **kwargs):
            assert argv[:3] == ["docker", "context", "inspect"]
            return subprocess.CompletedProcess(argv, 0, stdout=f"unix://{endpoint}\n")

        monkeypatch.setattr(host.subprocess, "run", context)
        assert host.local_engine(env)
        assert "DOCKER_CONTEXT" not in env and env["DOCKER_HOST"] == "unix://" + endpoint


def test_tamper_detected_before_any_extraction(tmp_path):
    path, target = tmp_path.resolve() / "kit.zip", tmp_path / "media"
    with ZipFile(path, "w") as archive:
        archive.writestr("prepare.py", "raise RuntimeError()")
    pin = sha256(path.read_bytes()).hexdigest()
    with ZipFile(path, "a") as archive:
        archive.writestr("extra", b"extra")
    with pytest.raises(ValueError, match="지문"):
        driver.unpack(path, pin, target)
    assert not target.exists()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_failed_preflight_never_calls_install_or_creates_target(tmp_path, settings, monkeypatch, edition):
    base = tmp_path.resolve()
    profile = base / "classroom.json"
    profile.write_text(json.dumps(settings | {"google_client_enabled": edition == "google"}))
    kit = base / f"Autograde-Compact-{edition}-ubuntu-arm64.zip"
    with ZipFile(kit, "w") as archive:
        archive.writestr("prepare.py", b"")
    calls = []

    def invoke(argv, cwd, env, **kwargs):
        if "prepare.py" in argv:
            assert (cwd / "prepare.py").is_file()
            return subprocess.CompletedProcess(argv, 0)
        method = argv[3]
        calls.append(method)
        if method == "plan":
            plan = {"will_change": False, "http_server": "uvicorn-asgi"}
            if edition == "google":
                plan["google_setup"] = True
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(dict(ok=True, result=plan)).encode())
        assert method == "preflight"
        return subprocess.CompletedProcess(argv, 1, stderr=json.dumps(dict(message="Docker " + SECRET)).encode())

    monkeypatch.setattr(driver, "invoke", invoke)
    monkeypatch.setattr(host, "machine", lambda: "ubuntu-arm64")
    monkeypatch.setattr(host, "listener", lambda ports: "ok")
    monkeypatch.setattr(host, "location", lambda root: "ok")
    monkeypatch.setattr(host, "binaries", lambda env: "ok")
    monkeypatch.setattr(host, "local_engine", lambda env: "ok")
    result = driver.exercise("install", profile, base, {kit.name: sha256(kit.read_bytes()).hexdigest()},
                             existing_proxy=True)
    assert calls == ["plan", "preflight"]
    assert not result["ok"] and not result["installed"] and not result["started"]
    assert not Path(settings["install_dir"]).exists()
    assert SECRET not in json.dumps(result)
    assert {c["code"]: c["status"] for c in result["checks"] if c["status"] != "pass"} == {
        "external": "manual", "preflight": "error"}


@pytest.mark.parametrize("flag", ["--profile", "--kits"])
def test_duplicate_cli_values_refused_without_echo(monkeypatch, capsys, flag):
    monkeypatch.setattr(sys, "argv", ["Autograde-Setup.pyz", "install", flag, SECRET, flag, "other"])
    with pytest.raises(SystemExit) as caught:
        main.main()
    assert caught.value.code == 2
    out, err = capsys.readouterr()
    assert not out and err and SECRET not in err
