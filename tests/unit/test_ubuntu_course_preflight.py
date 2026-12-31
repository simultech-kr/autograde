"""Synthetic checks. No real Docker, package manager, port or installation is used."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import ubuntu_course_preflight as pre
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu installation host")
LOCAL = '["linux","x86_64",[["driver-type","io.containerd.snapshotter.v1"]]]'


@pytest.fixture
def host(monkeypatch):
    monkeypatch.setattr(pre, "_ubuntu", lambda: True)
    monkeypatch.setattr(pre, "_python", lambda: True)
    monkeypatch.setattr(pre.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(pre.os, "getuid", lambda: 1000)
    monkeypatch.setattr(pre.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(pre, "_tools", lambda archive: {key: "/bin/" + key
                        for key in ("node", "npm", "docker", "git", "openssl", "nginx")})
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setattr(pre, "SOCKET", SimpleNamespace(is_socket=lambda: True))
    monkeypatch.setattr(pre.shutil, "disk_usage", lambda path: SimpleNamespace(free=8 << 30))
    monkeypatch.setattr(pre, "_occupied", set)
    outputs = dict(node="v26.0.0", npm="11.1.2", docker=LOCAL)
    monkeypatch.setattr(pre, "_probe", lambda tools, name, *args: outputs[name])
    return outputs


def statuses(report):
    return {row["id"]: row["status"] for row in report["checks"]}


def test_without_archive_only_checks_host(host, capsys):
    assert pre.main(["--json"]) == 0
    r = json.loads(capsys.readouterr().out)
    assert r["ok"] and not r["archive_matched"] and not r["publisher_verified"]
    assert r["arch"] == "amd64" and r["edition"] is None
    assert not r["grading_verified"] and not r["production_approved"]


@pytest.mark.parametrize("machine,arch", [("x86_64", "amd64"), ("aarch64", "arm64")])
@pytest.mark.parametrize("edition", ["google", "standard"])
def test_outer_bytes_and_cpu_not_signature(host, monkeypatch, tmp_path, machine, arch, edition):
    monkeypatch.setattr(pre.platform, "machine", lambda: machine)
    host["docker"] = LOCAL.replace("x86_64", arch)
    path = tmp_path.resolve() / f"Autograde-Classroom-{pre.RELEASE}-{edition}-{arch}.zip"
    data = b"synthetic unopened data"
    monkeypatch.setitem(pre.KITS, (edition, arch), (len(data), sha256(data).hexdigest()))
    path.write_bytes(data)
    r = pre.check(path)
    assert r["ok"] and r["archive_matched"] and r["edition"] == edition
    assert not r["publisher_verified"]
    path.write_bytes(data[:-1] + b"?")
    assert not pre.check(path)["ok"]
    path.write_bytes(data[:-1])
    assert not pre.check(path)["ok"]
    path.rename(path.with_suffix(".saved"))
    path.symlink_to(path.with_suffix(".saved"))
    assert not pre.check(path)["ok"]
    path.unlink()
    os.mkfifo(path)
    assert not pre.check(path)["ok"]


@pytest.mark.parametrize("filename", ["unknown.zip", "Autograde-Classroom-ac34029ae9c2-google-arm64.zip"])
def test_bad_name_or_cpu_skips_read(host, monkeypatch, filename):
    monkeypatch.setattr(pre, "_matches", lambda *args: pytest.fail("ZIP must not be read"))
    assert statuses(pre.check(Path(filename)))["archive"] == "blocked"


@pytest.mark.parametrize("version,ok", [
    ("v24.14.9", False), ("v24.15.0", True), ("v25.0.0", False),
    ("v26.0.0", True), ("v26.1.0-beta.1", False), ("v27.0.0", False),
])
def test_stable_node_matches_installer(version, ok):
    assert pre._node(version) is ok


@pytest.mark.parametrize("key,value", [("DOCKER_HOST", "tcp://private:2376"),
                                       ("DOCKER_CONTEXT", "other"), ("DOCKER_HOST", "unix:///tmp/alt")])
def test_never_probe_foreign_docker(host, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    del host["docker"]  # KeyError if docker is probed
    report = pre.check()
    assert statuses(report)["docker"] == "blocked" and value not in json.dumps(report)


@pytest.mark.parametrize("response", [
    "", "not available", "{}", '["linux","amd64",[]]',
    LOCAL.replace("x86_64", "arm64"), LOCAL.replace("linux", "windows"),
    LOCAL.replace("io.containerd.snapshotter.v1", "classic"),
])
def test_unusable_engine(host, response):
    host["docker"] = response
    assert statuses(pre.check())["docker"] == "blocked"


def test_probe_explicit_unix_socket_clean_environment(monkeypatch):
    for key in ("NODE_OPTIONS", "DOCKER_CONFIG", "HTTPS_PROXY", "npm_config_registry"):
        monkeypatch.setenv(key, "secret")
    monkeypatch.setenv("DOCKER_HOST", pre.ENDPOINT)
    monkeypatch.setenv("DOCKER_CONTEXT", "default")
    monkeypatch.setattr(pre, "SOCKET", SimpleNamespace(is_socket=lambda: True))

    def fake_run(args, **kwargs):
        assert args == ["/usr/bin/docker", "--host", "unix:///var/run/docker.sock", "info", "--format", pre.INFO]
        assert kwargs["cwd"] == "/" and kwargs["timeout"] and kwargs["stdin"] == subprocess.DEVNULL
        assert "secret" not in str(kwargs["env"])
        return subprocess.CompletedProcess(args, 0, LOCAL.encode(), b"")

    monkeypatch.setattr(pre.subprocess, "run", fake_run)
    assert pre._docker({"docker": "/usr/bin/docker"}, "amd64") == ""


@pytest.mark.parametrize("issue", ["root", "setuid", "other_os"])
def test_unsupported_execution_never_runs_host_probes(host, monkeypatch, issue):
    if issue == "other_os":
        monkeypatch.setattr(pre, "_ubuntu", lambda: False)
    else:
        monkeypatch.setattr(pre.os, "geteuid", lambda: 0 if issue == "root" else 1001)
    monkeypatch.setattr(pre, "_tools", lambda *_: pytest.fail("unsupported host"))
    report = pre.check()
    assert not report["ok"] and statuses(report)["tools"] == "skipped"


def test_ipv4_ipv6_listeners_no_connections(monkeypatch):
    def fake_read(path, encoding):
        assert path.parent == Path("/proc/net")
        port = 18080 if path.name == "tcp" else 18082
        return f"sl local_address rem_address st\n0: 00000000:{port:04X} 0:0 0A\n1: 00000000:46A1 0:0 01"

    monkeypatch.setattr(Path, "read_text", fake_read)
    assert pre._occupied() == {18080, 18082}


def test_sanitized_failure_report(host, monkeypatch, capsys):
    host.update(node="private raw log", npm="private user", docker="private engine")
    monkeypatch.setattr(pre, "_occupied", lambda: {18081})
    assert pre.main(["--archive", "/home/private/bad.zip", "--json"]) == 1
    captured = capsys.readouterr()
    assert not captured.err and "private" not in captured.out and "/home/" not in captured.out
    rows = statuses(json.loads(captured.out))
    assert all(rows[key] == "blocked" for key in ("node", "npm", "docker", "port_18081", "archive"))
    assert rows["port_18080"] == rows["port_18082"] == "pass"


def test_disk_threshold_is_advisory(monkeypatch, tmp_path, host, capsys):
    assert not pre._space(tmp_path)
    monkeypatch.setattr(pre.shutil, "disk_usage", lambda path: SimpleNamespace(free=(8 << 30) - 1))
    report = pre.check(disk_dir=tmp_path)
    assert report["ok"] and statuses(report)["space"] == "warning"
    assert pre.main(["--disk-dir", str(tmp_path)]) == 0
    output = capsys.readouterr().out
    assert "권장 확인" in output and "8 GiB" in output and str(tmp_path) not in output


@pytest.mark.parametrize("identity,version,expected", [
    ("ubuntu", "24.04", True), ("debian", "24.04", False), ("ubuntu", "22.04", False),
])
def test_ubuntu_release(monkeypatch, identity, version, expected):
    monkeypatch.setattr(pre, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(pre.platform, "freedesktop_os_release", lambda: {"ID": identity, "VERSION_ID": version})
    assert pre._ubuntu() is expected


def test_python_requires_venv_and_ensurepip(monkeypatch):
    monkeypatch.setattr(pre, "sys", SimpleNamespace(implementation=sys.implementation, version_info=(3, 12)))
    monkeypatch.setitem(sys.modules, "venv", SimpleNamespace(EnvBuilder=object))
    monkeypatch.setitem(sys.modules, "ensurepip", SimpleNamespace(version=lambda: "24.0"))
    assert pre._python()
    monkeypatch.setitem(sys.modules, "ensurepip", None)
    assert not pre._python()


def test_do_not_select_executables_alongside_archive_or_under_cwd(monkeypatch, tmp_path):
    delivery = tmp_path.resolve() / "delivery"
    delivery.mkdir()
    for folder, tool in ((delivery, "docker"), (tmp_path.resolve(), "node")):
        file = folder / tool
        file.write_text("never execute")
        file.chmod(0o700)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join([str(delivery), str(tmp_path.resolve())]))
    assert pre._tools(delivery / "kit.zip") == {}


def test_failed_binary_is_sanitized(monkeypatch):
    tools = {"node": "/bin/node"}
    monkeypatch.setattr(pre.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(
        args, 1, b"private", b"private libatomic.so.1"))
    assert pre._probe(tools, "node", "--version") == "libatomic.so.1"

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("private", 12)

    monkeypatch.setattr(pre.subprocess, "run", timeout)
    assert not pre._probe(tools, "node", "--version")


def test_cli_does_not_depend_on_project_imports_or_local_startup(tmp_path):
    script = tmp_path / "ubuntu_course_preflight.py"
    script.write_bytes(Path(pre.__file__).read_bytes())
    (tmp_path / "platform.py").write_text("raise AssertionError('must not load')")
    result = subprocess.run([sys.executable, "-ISB", str(script), "--help"], cwd=tmp_path,
                            capture_output=True, check=True, timeout=5)
    assert b"--archive" in result.stdout and b"--json" in result.stdout


def test_zip_hardlink_and_parent_traversal_rejected(tmp_path):
    root = tmp_path.resolve()
    item = root / "delivery.zip"
    item.write_bytes(b"abc")
    (root / "sub").mkdir()
    digest = sha256(b"abc").hexdigest()
    assert pre._matches(item, 3, digest)
    assert not pre._matches(root / "sub/../delivery.zip", 3, digest)
    (root / "alias").hardlink_to(item)
    assert not pre._matches(item, 3, digest)


def test_nested_or_aliased_executables_in_delivery_tree_rejected(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    delivery = root / "delivery"
    nested = delivery / "bin"
    nested.mkdir(parents=True)
    target = nested / "node"
    target.write_text("do not execute")
    target.chmod(0o700)
    alias = root / "alias"
    alias.symlink_to(nested, target_is_directory=True)
    (root / "docker").symlink_to(target)
    for directory in (root, nested, alias):
        monkeypatch.setenv("PATH", str(directory))
        assert pre._tools(delivery / "kit.zip") == {}
