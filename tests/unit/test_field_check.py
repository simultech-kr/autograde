"""Exercise the field checker without starting a service or using release media."""
from contextlib import nullcontext
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("POSIX rehearsal", allow_module_level=True)

from scripts.portal_installer import field_check as app
from test_field_report import fixture as sample


def _zip(files):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        for name, raw in files.items():
            z.writestr(name, raw)
    return data.getvalue()


def _forbidden(*args, **kwargs):
    pytest.fail("This mode must not start a process or perform a host check")


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(app.subprocess, "Popen", _forbidden)
    monkeypatch.setattr(app, "sys", SimpleNamespace(
        flags=SimpleNamespace(isolated=1, no_site=1), dont_write_bytecode=True,
        platform="linux", version_info=(3, 12), argv=[]))
    monkeypatch.setattr(app.os, "umask", lambda mask: None)
    guard = SimpleNamespace(GuardError=type("GuardError", (Exception,), {}), exclusive_rehearsal=nullcontext)
    monkeypatch.setitem(sys.modules, "institution_guard", guard)


@pytest.fixture
def cli(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    archive, kit = root / "portal.zip", root / "checker.pyz"
    archive.write_bytes(_zip({"standard.tar.gz": b"server"}))
    monkeypatch.setitem(app.PINS, "standard", sha256(archive.read_bytes()).hexdigest())

    def server(stream, edition, pin):
        assert edition == "standard" and pin == sha256(b"server").hexdigest()
        assert stream.read() == archive.read_bytes()
        return {}

    monkeypatch.setattr(app, "verified_server", server)
    monkeypatch.setitem(app.field_cache.PINS, "amd64", {"packages.zip": sha256(b"cache").hexdigest()})
    monkeypatch.setitem(app.GRADERS, "amd64", sha256(b"grader").hexdigest())
    sources = {key: b"# example" for key in (*app.trial.DRIVER, "__main__.py")}
    manifest = app.trial._encode({key: sha256(val).hexdigest() for key, val in sources.items()})
    files = {**sources, "target": b"amd64", "grader.pyz": b"grader", "code.json": manifest, "packages.zip": b"cache"}
    kit.write_bytes(_zip(files))

    def call(*options):
        app.sys.argv = [str(kit), "--archive", str(archive), *map(str, options)]
        monkeypatch.setattr(sys, "argv", app.sys.argv)
        app.main()

    return SimpleNamespace(root=root, kit=kit, archive=archive, files=files, call=call,
                           out=root / "result", pin=sha256(kit.read_bytes()).hexdigest())


@pytest.mark.parametrize("options", [
    (), ("--verify",), ("--run",), ("--check", "--run"), ("--verify-only", "--install-grader"),
    ("--check", "--install-grader"), ("--verify-report", "dir", "--install-grader"),
    ("--check", "--output", "dir"), ("--verify-only", "--verify-report", "dir"),
])
def test_invalid_arguments_rejected_before_reads(cli, monkeypatch, options):
    monkeypatch.setattr(app, "_read", _forbidden)
    with pytest.raises(SystemExit) as exc:
        cli.call(*options)
    assert exc.value.code == 2


def test_run_refuses_existing_directory_and_aliases_before_docker(cli, monkeypatch):
    monkeypatch.setattr(app, "environment", _forbidden)
    alias = cli.root / "alias"
    alias.symlink_to(cli.root)
    for target in (alias / "child", cli.root, cli.kit, cli.root / "absent" / "child"):
        with pytest.raises(app.Stop):
            cli.call("--run", "--output", target, "--install-grader")
    assert not (cli.root / "child").exists()


@pytest.mark.parametrize("key", ["target", "packages.zip", "grader.pyz", "code.json", "__main__.py", "extra"])
def test_changed_cache_grader_or_driver_rejected_offline(cli, monkeypatch, key):
    monkeypatch.setattr(app, "environment", _forbidden)
    cli.call("--verify-only")
    cli.kit.write_bytes(_zip({**cli.files, key: b"changed"}))
    with pytest.raises((ValueError, app.Stop)):
        cli.call("--verify-only")


def test_wrong_archive_precedes_host_check(cli, monkeypatch):
    monkeypatch.setattr(app, "environment", _forbidden)
    cli.archive.write_bytes(b"older release")
    with pytest.raises(app.Stop, match="d833beb51633"):
        cli.call("--check")


@pytest.fixture
def ubuntu(monkeypatch):
    monkeypatch.setattr(app.os, "getuid", lambda: 1000)
    monkeypatch.setattr(app.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(app.platform, "freedesktop_os_release", lambda: {"ID": "ubuntu", "VERSION_ID": "24.04"})
    monkeypatch.setattr(app.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(Path, "is_socket", lambda p: str(p) == "/var/run/docker.sock")
    monkeypatch.setattr(app.shutil, "which", lambda tool: tool)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.delenv("DOCKER_HOST", raising=False)


@pytest.mark.parametrize("cpu,arch,hint", [
    ("aarch64", "amd64", "Autograde-Check-ubuntu-arm64.pyz"),
    ("x86_64", "arm64", "Autograde-Check-ubuntu-amd64.pyz"), ("riscv64", "arm64", "x86-64"),
])
def test_wrong_cpu_names_required_checker(ubuntu, monkeypatch, cpu, arch, hint):
    monkeypatch.setattr(app.platform, "machine", lambda: cpu)
    with pytest.raises(app.Stop) as exc:
        app.environment(arch)
    assert hint in str(exc.value)


@pytest.mark.parametrize("key,value", [
    ("DOCKER_HOST", "tcp://test.invalid:1234"), ("DOCKER_HOST", "unix:///tmp/other.sock"),
    ("DOCKER_CONTEXT", "remote"),
])
def test_remote_docker_refused_even_when_default_socket_exists(ubuntu, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(app.Stop, match="Docker"):
        app.environment("amd64")


@pytest.mark.parametrize("reason", ["root", "effective", "version", "platform", "missing", "socket"])
def test_invalid_environment_rejected_without_subprocess(ubuntu, monkeypatch, reason):
    if reason == "root":
        monkeypatch.setattr(app.os, "getuid", lambda: 0)
        monkeypatch.setattr(app.os, "geteuid", lambda: 0)
    elif reason == "effective":
        monkeypatch.setattr(app.os, "geteuid", lambda: 2000)
    elif reason == "version":
        monkeypatch.setattr(app.platform, "freedesktop_os_release", lambda: {"ID": "ubuntu", "VERSION_ID": "22.04"})
    elif reason == "platform":
        app.sys.platform = "darwin"
    elif reason == "missing":
        monkeypatch.setattr(app.shutil, "which", lambda n: None if n == "nginx" else n)
    else:
        monkeypatch.setattr(Path, "is_socket", lambda _: False)
    with pytest.raises(app.Stop):
        app.environment("amd64")


@pytest.mark.parametrize("status", ["ok", "missing", "busy"])
def test_dry_run_never_installs_and_releases_private_home(ubuntu, cli, monkeypatch, status):
    monkeypatch.setenv("DOCKER_CONTEXT", "default")
    monkeypatch.setenv("DOCKER_HOST", "unix:///var/run/docker.sock")
    monkeypatch.setenv("DOCKER_CONFIG", "/tmp/shared")
    monkeypatch.setenv("SECRET", "do not pass")
    monkeypatch.setattr(app, "run", _forbidden)
    homes = []

    def tools(out, env):
        assert out is None and env["npm_config_offline"] == "true" and env["PIP_NO_INDEX"] == "1"
        assert not {"SECRET", "DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT"} & env.keys()
        homes.append(Path(env["HOME"]))
        assert homes[0].is_dir()

    def prepare(folder, arch, install, env):
        assert arch == "amd64" and install is False and folder == homes[0]
        assert (folder / "grader.pyz").read_bytes() == b"grader"
        if status == "missing":
            raise app.Stop("missing")

    monkeypatch.setattr(app, "check_tools", tools)
    monkeypatch.setattr(app, "prepare", prepare)
    if status == "busy":
        guard = sys.modules["institution_guard"]

        def busy():
            raise guard.GuardError("busy")

        guard.exclusive_rehearsal = busy
    if status == "ok":
        cli.call("--check")
    else:
        with pytest.raises(app.Stop, match=status):
            cli.call("--check")
    assert len(homes) == (0 if status == "busy" else 1)
    assert not any(folder.exists() for folder in homes)
    assert not cli.out.exists()


@pytest.mark.parametrize("changed", ["verified.json", "summary.json", "RESULT.html", "checker", "link"])
def test_offline_result_binds_all_three_files_and_current_checker(cli, monkeypatch, changed):
    monkeypatch.setattr(app, "environment", _forbidden)
    record = sample("standard", "amd64")
    record.update(kit_sha256=cli.pin, archive_sha256=app.PINS["standard"])
    record["trial"]["archive_sha256"] = app.PINS["standard"]
    with app.qa_run.attempt(cli.out, cli.archive) as (_, log):
        log.update({k: v for k, v in record.items() if k != "scratch_removed"})
    (cli.out / "RESULT.html").write_bytes(app.report.render(record))
    before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in cli.out.iterdir()}
    cli.call("--verify-report", cli.out)
    assert {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in cli.out.iterdir()} == before
    if changed == "checker":
        cli.kit.write_bytes(cli.kit.read_bytes() + b"modified")
    elif changed == "link":
        page = cli.out / "RESULT.html"
        page.symlink_to(page.rename(cli.root / "saved"))
    else:
        path = cli.out / changed
        path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises((app.Stop, ValueError)):
        cli.call("--verify-report", cli.out)


@pytest.mark.parametrize("scenario", ["reuse", "register", "archive", "kit", "incomplete"])
def test_run_requires_unchanged_inputs_and_complete_child_before_cleanup(ubuntu, cli, monkeypatch, scenario):
    short = cli.root / "child"
    short.mkdir()
    registrations = []

    def exercise(command, work, env):
        assert command[0] == "synthetic" and "--replacement" in command
        assert command[command.index("--image") + 1] == app.report.image("amd64")
        assert command[command.index("--sha256") + 1] == app.PINS["standard"]
        assert (work / "input/server.zip").read_bytes() == cli.archive.read_bytes()
        assert Path(env["HOME"]).is_dir() and command[-1] == short / "run"
        receipt = sample("standard", "amd64")["trial"]
        receipt["archive_sha256"] = app.PINS["standard"]
        if scenario == "incomplete":
            receipt["published"] = 79
        with app.qa_run.attempt(command[-1], cli.archive) as (_, log):
            log.update({k: v for k, v in receipt.items() if k != "scratch_removed"})
        if scenario in ("archive", "kit"):
            getattr(cli, scenario).write_bytes(b"changed")

    monkeypatch.setattr(app, "mkdtemp", lambda **kw: short)
    monkeypatch.setattr(app, "check_tools", lambda *_: None)
    monkeypatch.setattr(app, "prepare", lambda work, arch, install, env: registrations.append((arch, install)))
    monkeypatch.setattr(app.field_cache, "extract", lambda files, folder, arch: folder.mkdir())
    monkeypatch.setattr(app.trial, "_driver", lambda *_: ["synthetic"])
    monkeypatch.setattr(app.trial, "_exercise", exercise)
    args = ["--run", "--output", cli.out]
    if scenario == "register":
        args.append("--install-grader")
    if scenario in ("reuse", "register"):
        cli.call(*args)
        assert not short.exists()
        assert {p.name for p in cli.out.iterdir()} == {"verified.json", "summary.json", "RESULT.html"}
        cli.call("--verify-report", cli.out)
    else:
        with pytest.raises((ValueError, app.Stop)):
            cli.call(*args)
        assert list(cli.out.glob("work-*/input/server.zip"))
        assert (short / "run/summary.json").exists()
        assert not (cli.out / "RESULT.html").exists() and not (cli.out / "summary.json").exists()
    assert registrations == [("amd64", scenario == "register")]
