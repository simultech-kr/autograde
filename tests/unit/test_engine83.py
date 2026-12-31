"""The engine selector must never change a Docker context or use a default fallback."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu grading service", allow_module_level=True)

from scripts import engine83 as app

PIN = app.media.image("arm64")
TAG = PIN.split("@")[0].split("/")[-1] + ":offline"
ID = "sha256:" + "4"*64


def test_run_requires_a_delimiter_and_preserves_argv():
    words = ["/bin/echo", "a b", "--server", "$HOME", "--"]
    assert app.parse(["run", "--", *words]).command == words
    for invalid in (["run"], ["run", "--"], ["run", "tool"], ["prepare"], ["run", "--", ""],
                    ["prepare", "--server", "one", "--server", "two"], ["status", "--js"]):
        with pytest.raises(SystemExit):
            app.parse(invalid)


def test_child_scope_never_leaks_saved_engine_or_untrusted_path():
    src = dict(DOCKER_CONTEXT="evil", DOCKER_HOST="tcp://bad", DOCKER_TLS="yes",
               DOCKER_CONFIG="/somewhere", DOCKER_CERT_PATH="/etc",
               DOCKER_API_VERSION="1.99", BUILDKIT_HOST="foo", BUILDX_CONFIG="x",
               COMPOSE_FILE="bad", PATH=".:/outside::/bin:tools:/usr/bin:/outside",
               LANG="ko_KR.UTF-8")
    src["BASH_FUNC_docker%%"] = "bad"
    assert app.environment(src) == {"PATH": "/outside:/bin:/usr/bin", "LANG": src["LANG"],
                                    "DOCKER_CONFIG": str(app.CLIENT), "DOCKER_HOST": app.HOST}
    assert src["DOCKER_HOST"] == "tcp://bad"


def test_pin_docker_without_overriding_site_node(tmp_path, monkeypatch):
    system = tmp_path.resolve() / "system"
    local = tmp_path.resolve() / "other"
    system.mkdir()
    local.mkdir()
    binary = system / "docker"
    binary.write_bytes(b"")
    binary.chmod(0o700)
    node = local / "node"
    node.write_bytes(b"")
    node.chmod(0o700)
    monkeypatch.setattr(app, "DOCKER", str(binary))
    env = app.environment({"PATH": f"./bin:{local}:/etc/../tmp:{system}:"})
    assert env["PATH"] == f"{local}:{system}:/usr/bin:/bin"
    assert app.shutil.which("node", path=env["PATH"]) == str(node)
    app.check_cli(env)
    other = local / "docker"
    other.write_bytes(b"")
    other.chmod(0o700)
    with pytest.raises(app.Failure, match="docker"):
        app.check_cli(env)


@pytest.mark.parametrize("problem", ("root", "setuid", "sudo", "system", "vendor", "arch", None))
def test_reject_privilege_and_wrong_platform(monkeypatch, problem):
    m = monkeypatch.setattr
    m(sys, "version_info", (3, 12))
    m(sys, "flags", SimpleNamespace(isolated=True, no_site=True))
    m(sys, "platform", "linux")
    m(sys, "dont_write_bytecode", True)
    m(app.platform, "freedesktop_os_release",
      lambda: dict(ID="debian" if problem == "vendor" else "ubuntu",
                   VERSION_ID="24.10" if problem == "system" else "24.04"))
    for k in ("SUDO_GID", "SUDO_UID", "SUDO_USER"):
        monkeypatch.delenv(k, raising=False)
    if problem == "sudo":
        monkeypatch.setenv("SUDO_UID", "1000")
    m(os, "getuid", lambda: 0 if problem == "root" else 1000)
    m(os, "geteuid", lambda: 0 if problem in ("root", "setuid") else 1000)
    m(os, "getgid", lambda: 1000)
    m(os, "getegid", lambda: 1000)
    if problem:
        category = "account" if problem in ("root", "sudo", "setuid") else "platform"
        with pytest.raises(app.Failure, match=category):
            app.local(None if problem == "arch" else "arm64")
    else:
        app.local("arm64")


@pytest.mark.parametrize("problem", ("group", "socket", "owner", "other", "symlink", "context",
                                    "binary", "config", "changed", "missing", None))
def test_endpoint_permissions_and_content(monkeypatch, problem):
    import grp
    m = monkeypatch.setattr
    m(os, "getgroups", lambda: [] if problem == "group" else [1100])
    m(os, "getegid", lambda: 1000)
    m(grp, "getgrnam", lambda name: SimpleNamespace(gr_gid=1100) if name == "autograde-engine" else None)
    raw = b"original"
    m(app, "_read", lambda *_: b"modified" if problem == "changed" else raw)
    m(app, "CONFIG_SHA", sha256(raw).hexdigest())
    m(Path, "iterdir", lambda _: iter(["hidden"] if problem == "context" else []))

    def lstat(path):
        mode, uid = stat.S_IFDIR | 0o755, 0
        if path == app.SOCKET:
            if problem == "missing":
                raise FileNotFoundError
            mode = (stat.S_IFREG if problem == "socket" else stat.S_IFSOCK) | (
                0o666 if problem == "other" else 0o660)
            uid = 1000 if problem == "owner" else 0
        if path == app.RUNTIME and problem == "symlink":
            mode = stat.S_IFLNK | 0o755
        if path in (app.CONFIG, Path(app.DOCKER)):
            mode = stat.S_IFREG | 0o755
            if (path == app.CONFIG and problem == "config") or (str(path) == app.DOCKER and problem == "binary"):
                mode |= 0o020
        return SimpleNamespace(st_mode=mode, st_uid=uid, st_gid=1100, st_nlink=1,
                               st_dev=5, st_ino=12, st_ctime_ns=444)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "lstat", lstat)
        if problem:
            with pytest.raises(app.Failure):
                app.endpoint()
        else:
            assert app.endpoint() == (5, 12, 5, 12, 444)


@pytest.mark.parametrize("problem", ("path", "cpu", "labels", "driver", "status", "logger",
                                     "security", "socket", "duplicate", "truncated", None))
def test_engine_identity(monkeypatch, problem):
    row = dict(OSType="linux", Architecture="aarch64", Driver="overlayfs", ID="private",
               DriverStatus=[["driver-type", "io.containerd.snapshotter.v1"]],
               DockerRootDir="/run/autograde-grader/data/docker", Labels=["io.autograde.engine=classroom-62"],
               LoggingDriver="none", SecurityOptions=["name=seccomp,profile=builtin"])
    row.update({"path": {"DockerRootDir": "/var/lib/docker"}, "cpu": {"Architecture": "x86_64"},
                "labels": {"Labels": []}, "driver": {"Driver": "overlay2"}, "status": {"DriverStatus": []},
                "logger": {"LoggingDriver": "json-file"}, "security": {"SecurityOptions": ["name=userns"]}}.get(problem, {}))
    data = json.dumps(row)
    if problem == "duplicate":
        data = '{"ID":"other",' + data[1:]
    monkeypatch.setattr(app, "docker", lambda *_: data[:20] if problem == "truncated" else data)
    monkeypatch.setattr(app, "endpoint", iter([1, 2 if problem == "socket" else 1]).__next__)
    if problem:
        with pytest.raises(app.Failure):
            app.info("arm64", {})
    else:
        assert app.info("arm64", {}) == (1, "private")


@pytest.mark.parametrize("problem", ("extra", "wrong", "pin", "tag", "cpu", "other", "empty", None))
def test_check_image_without_changing_anything(monkeypatch, problem):
    calls = []

    def docker(env, sub, action, *args):
        assert sub == "image"
        if action == "ls":
            if "--filter" in args:
                assert args[-1] == "reference=" + TAG
                return "" if problem == "wrong" else ID
            return "" if problem == "empty" else ID + ("\nother" if problem == "extra" else "")
        assert action == "inspect"
        ref = args[0]
        calls.append(ref)
        return json.dumps(["linux", "amd64" if problem == "cpu" else "arm64",
                           [] if problem == ("pin" if ref == PIN else "tag") else [PIN],
                           ID.replace("4", "3") if ref == PIN and problem == "other" else ID])

    monkeypatch.setattr(app, "docker", docker)
    if problem not in (None, "empty"):
        with pytest.raises(app.Failure):
            app.image_ready("arm64", {})
    else:
        assert app.image_ready("arm64", {}) == (problem is None)
        assert calls == ([] if problem else [TAG, PIN])


@pytest.mark.parametrize("issue", ("off", "missing", "changed", "execution", None))
def test_run_without_fallback_or_shell(monkeypatch, issue):
    args = app.parse(["run", "--", "test program", "$secret"])
    calls = []
    monkeypatch.setattr(app, "local", lambda _: None)
    monkeypatch.setattr(app, "check_cli", lambda _: None)
    monkeypatch.setattr(app, "image_ready", lambda *_: issue != "missing")
    checks = iter([1, 2 if issue == "changed" else 1])

    def identity(*_):
        if issue == "off":
            raise app.Failure("unavailable")
        return next(checks)

    def child(binary, argv, env):
        assert binary == argv[0] and env["DOCKER_HOST"] == app.HOST
        calls.append(argv)
        if issue == "execution":
            raise OSError
        raise SystemExit(19)

    monkeypatch.setattr(app, "info", identity)
    monkeypatch.setattr(os, "execvpe", child)
    with pytest.raises(app.Failure if issue else SystemExit):
        app.act(args, "arm64")
    assert calls == ([args.command] if issue in ("execution", None) else [])


@pytest.mark.parametrize("issue", ("busy", "changed", "wrong", "missing", "present", "installed"))
def test_prepare_only_in_an_idle_verified_engine(monkeypatch, issue):
    args = app.parse(["prepare", "--server", "/test.zip"])
    calls = []
    checks = iter([1, 2 if issue == "changed" else 1, 1])
    monkeypatch.setattr(app, "local", lambda _: None)
    monkeypatch.setattr(app, "check_cli", lambda _: None)
    monkeypatch.setattr(app, "info", lambda *_: next(checks))
    monkeypatch.setattr(app, "docker", lambda *_: "active" if issue == "busy" else "")
    monkeypatch.setattr(app, "image_ready", lambda *_: issue == "present" or (bool(calls) and issue != "missing"))

    def prepare(server, cpu, env):
        calls.append((server, cpu, env["DOCKER_HOST"]))
        return "present" if issue == "present" else ("other" if issue == "wrong" else "installed")

    monkeypatch.setattr(app.media, "prepare", prepare)
    if issue in ("present", "installed"):
        assert app.act(args, "arm64") == issue
    else:
        with pytest.raises(app.Failure):
            app.act(args, "arm64")
    assert calls == ([] if issue in ("busy", "changed") else [(Path("/test.zip"), "arm64", app.HOST)])


@pytest.mark.parametrize("issue", ("wrong", "exception", None))
def test_probe_cleanup_on_failure(monkeypatch, tmp_path, issue):
    from tempfile import TemporaryDirectory
    base = tmp_path.resolve()
    monkeypatch.setattr(app, "TemporaryDirectory", lambda **kwargs: TemporaryDirectory(dir=base))

    def run(env, *args, timeout):
        assert args[0] == "run" and PIN in args and "--rm" in args and timeout == 45
        assert {"--network=none", "--read-only", "--pull=never", "--cap-drop=ALL"} <= set(args)
        source = Path(args[args.index("--mount") + 1].split(",")[1].removeprefix("src="))
        assert source.parent == base and (source / "input").read_bytes() == b"41"
        if issue == "exception":
            raise app.Failure("docker")
        return "43" if issue else "42"

    monkeypatch.setattr(app, "docker", run)
    if issue:
        with pytest.raises(app.Failure, match="probe"):
            app.probe("arm64", {})
    else:
        app.probe("arm64", {})
    assert not list(base.iterdir())


@pytest.mark.parametrize("issue", (app.Failure("secret /path"), app.Failure("ready"),
                                   app.media.MediaError("identity"), KeyboardInterrupt(), TypeError()))
def test_failure_outputs_only_public_codes(issue, monkeypatch, capsys):
    def fail(*args):
        raise issue
    monkeypatch.setattr(sys, "argv", ["engine", "status", "--json"])
    monkeypatch.setattr(app, "act", fail)
    assert app.main() == 1
    out, err = capsys.readouterr()
    info = json.loads(out)
    assert not err and not info["ok"] and not info["production_approved"] and "secret" not in out
    assert info["code"] in {"identity", "internal", "interrupted"}
