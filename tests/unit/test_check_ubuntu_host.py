"""Server readiness uses bounded, local version probes only."""
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_ubuntu_host as host
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu server")
SOCKET = "unix:///run/user/1000/private.sock"
DRIVERS = [["driver-type", "io.containerd.snapshotter.v1"]]
INFO = json.dumps(["linux", "amd64", DRIVERS])


@pytest.mark.parametrize("version", ["v24.15.0", "v24.18.1", "v26.0.0", "v26.13.1"])
def test_stable_node(version):
    assert not host._node(version)


@pytest.mark.parametrize("version", ["v24.14.99", "v25.9.1", "v27.0.0", "v26.1", "v26.0.0-rc1",
                                     "v26.01.0", "v26.1.0+build", "26.1.0", "v24.15.1\nSECRET", "v26.١.٠"])
def test_node_cannot_succeed_with_unknown_or_malformed_values(version):
    assert "24.15" in host._node(version) and "SECRET" not in host._node(version)


@pytest.mark.parametrize("version,ok", [('VERSION_ID="24.04"', True), ("VERSION_ID=24.04", True),
                                        ("VERSION_ID=24.10", False), ("VERSION_ID=24.04.5", False),
                                        ("VERSION_ID=24.04\nID=ubuntu", False), ("", False)])
def test_os_release_must_match_both_unique_fields(monkeypatch, version, ok):
    monkeypatch.setattr(host, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(Path, "read_text", lambda *a, **k: "ID=ubuntu\n" + version)
    assert host._ubuntu() is ok


@pytest.mark.parametrize("address", ["https://remote", "tcp://remote:2376", "ssh://host", "unix:///",
                                     "unix:///tmp/../remote", "unix:///tmp//remote", SOCKET + "#secret",
                                     SOCKET + "\n", SOCKET + "?auth", SOCKET + "%20", "unix://server"])
def test_never_probe_remote_or_ambiguous_docker_sockets(monkeypatch, address):
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("DOCKER_HOST", address)
    monkeypatch.setattr(host, "_run", lambda *a: pytest.fail("contacted docker"))
    assert "Unix" in host._engine("docker")


@pytest.mark.parametrize("info", ["{}", "", "invalid", "[]", '["linux","amd64"]', '["linux",[],null]',
                                  json.dumps(["linux", "amd64", [1, *DRIVERS]]),
                                  json.dumps(["linux", "amd64", DRIVERS * 2]),
                                  json.dumps(["linux", "aarch64", DRIVERS]),
                                  json.dumps(["windows", "amd64", DRIVERS])])
def test_engine_rejects_wrong_platform_or_malformed_data(monkeypatch, info):
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("DOCKER_HOST", SOCKET)
    monkeypatch.setattr(host, "_run", lambda *args: info)
    assert host._engine("docker")


@pytest.mark.parametrize("arch", ["amd64", "x86_64"])
def test_ready_host_binds_local_socket_without_privileges_or_grading(monkeypatch, arch, capsys):
    monkeypatch.setattr(host, "_python", lambda: True)
    monkeypatch.setattr(host, "_ubuntu", lambda: True)
    monkeypatch.setattr(host, "_tool", lambda key: "/trusted/" + key)
    monkeypatch.setattr(host, "os", SimpleNamespace(uname=lambda: SimpleNamespace(machine=arch), geteuid=lambda: 111,
        environ={"DOCKER_HOST": "tcp://remote", "DOCKER_CONTEXT": "local", "NODE_OPTIONS": "SECRET"}))
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        assert kwargs["stdin"] == subprocess.DEVNULL and kwargs["cwd"] == "/"
        assert kwargs["timeout"] <= 15 and "SECRET" not in str(kwargs)
        assert "DOCKER_HOST" not in kwargs["env"]
        assert ("DOCKER_CONTEXT" in kwargs["env"]) == (argv[1] == "context")
        output = {"--version": "v26.0.0\n", "context": SOCKET, "--host": INFO.replace("amd64", arch)}[argv[1]]
        return subprocess.CompletedProcess(argv, 0, stdout=output.encode(), stderr=b"SECRET")

    monkeypatch.setattr(subprocess, "run", run)
    assert host.main(["--json"]) == 0
    result = capsys.readouterr().out
    assert "SECRET" not in result and "private.sock" not in result and "/trusted/" not in result
    report = json.loads(result)
    assert report["ok"] and report["host_only"] and not report["production_approved"] and not report["grading_verified"]
    assert len(report["checks"]) == 10 and all(c["ok"] and not c["action"] for c in report["checks"])
    assert "--install" in report["next_step"] and "--check" in report["next_step"]
    assert calls == [["/trusted/node", "--version"],
                     ["/trusted/docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                     ["/trusted/docker", "--host", SOCKET, "info", "--format", host._INFO]]


def test_all_failures_and_remediation_are_reported_without_tool_output(monkeypatch, capsys):
    monkeypatch.setattr(host, "_ubuntu", lambda: False)
    monkeypatch.setattr(host, "_python", lambda: False)
    monkeypatch.setattr(host, "_tool", lambda name: "/SECRET/" + name if name in ("docker", "node") else None)
    monkeypatch.setattr(host, "os", SimpleNamespace(uname=lambda: SimpleNamespace(machine="arm64"), geteuid=lambda: 0,
                                                   environ={"DOCKER_HOST": SOCKET}))

    def run(argv, **kwargs):
        if argv[1] == "--version":
            return subprocess.CompletedProcess(argv, 127, stderr=b"SECRET libatomic.so.1")
        return subprocess.CompletedProcess(argv, 0, stdout=b'["linux","x86_64",null]')

    monkeypatch.setattr(subprocess, "run", run)
    assert host.main([]) == 1
    result = capsys.readouterr().out
    assert all(term in result for term in ("libatomic1", "python3.12-venv", "일반 사용자", "containerd", "x86-64"))
    assert "SECRET" not in result and result.count("확인 필요") == 10 and "--install" not in result


@pytest.mark.parametrize("response", [OSError("SECRET"), subprocess.TimeoutExpired("SECRET", 15),
                                      b"\xff", b"a" * 16385])
def test_probe_failures_are_redacted(monkeypatch, response):
    def run(*args, **kwargs):
        if isinstance(response, Exception):
            raise response
        return subprocess.CompletedProcess([], 0, stdout=response)

    monkeypatch.setattr(subprocess, "run", run)
    assert host._run("node", "--version") == ""


def test_distributed_script_ignores_bundled_commands_and_imports(tmp_path):
    root = tmp_path.resolve()
    checker = root / "check-ubuntu.py"
    checker.write_bytes(Path(host.__file__).read_bytes())
    (root / "json.py").write_text("raise RuntimeError('SECRET')")
    for cmd in ("git", "node", "docker"):
        exe = root / cmd
        exe.write_text("#!/bin/sh\necho SECRET > \"$HOME/SHOULD_NOT_RUN\"\n")
        exe.chmod(0o700)
    before = sorted(root.iterdir())
    result = subprocess.run([sys.executable, "-ISB", checker, "--json"], cwd=root, capture_output=True,
                            timeout=10, env={"PATH": f".:{root}", "HOME": str(root)})
    assert result.returncode == 1 and not result.stderr
    data = json.loads(result.stdout)
    assert not data["ok"] and {c["id"] for c in data["checks"] if not c["ok"]} >= {"docker", "node", "git"}
    assert sorted(root.iterdir()) == before and str(root).encode() not in result.stdout
