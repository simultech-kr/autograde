"""No live engine, production server or machine changes in these station runner tests."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts import station61_trial as trial
from scripts.portal_setup import host
from scripts.portal_update import ide_release

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu child needs POSIX paths and descriptors")


@pytest.fixture
def args(tmp_path):
    root = tmp_path.resolve()
    return ["--work", str(root / "work"), "--output", str(root / "receipt"),
            "--media", str(root / "media"), "--edition", "standard", "--target", "ubuntu-amd64"]


@pytest.mark.parametrize("extra", [["--work", "/private/student"], ["--preflight", "--preflight"],
                                   ["--help"], ["--debug", "private"]])
def test_bad_options_only_return_a_single_bounded_response(args, extra):
    child = subprocess.run([sys.executable, "-IB", trial.__file__, *args, *extra],
                           capture_output=True, timeout=15, stdin=subprocess.DEVNULL)
    assert child.returncode == 1
    assert child.stderr == b""
    assert child.stdout == b'{"ok":false,"code":"usage"}\n'


@pytest.mark.parametrize("kind", ["wsl", "emulation", "container", "sudo", "service", "wrong_cpu", "vm"])
def test_host_boundary_allows_full_ubuntu_vm_but_not_containers(monkeypatch, tmp_path, kind):
    monkeypatch.setattr(trial, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(trial, "ROOT", tmp_path.resolve())
    monkeypatch.setattr(trial, "platform", SimpleNamespace(
        machine=lambda: "x86_64", version=lambda: "generic",
        release=lambda: "6.8.0-microsoft-standard-WSL2" if kind == "wsl" else "6.8.0-generic",
        freedesktop_os_release=lambda: {"ID": "ubuntu", "VERSION_ID": "24.04"}))
    env = {"emulation": {"AG_QA_X86_TCG": "1"}, "sudo": {"SUDO_USER": "user"},
           "service": {"AUTOGRADE_CONFIG": "/private"}}.get(kind, {})
    monkeypatch.setattr(trial, "os", SimpleNamespace(
        environ=env, path=SimpleNamespace(lexists=lambda p: kind == "container" and p == "/.dockerenv")))
    monkeypatch.setattr(Path, "read_text", lambda *_: "0::/")
    if kind == "vm":
        trial.host_check("ubuntu-amd64")
    else:
        reason = "station" if kind in ("sudo", "service") else "target"
        with pytest.raises(trial.Stop, match=reason):
            trial.host_check("ubuntu-arm64" if kind == "wrong_cpu" else "ubuntu-amd64")


@pytest.mark.parametrize("kind", ["target", "remote", "context", "containers", "tag_only", "ok"])
def test_unrelated_containers_and_remote_or_unpinned_graders_are_refused(monkeypatch, kind):
    image = "docker.io/library/fake@sha256:" + "a" * 64
    monkeypatch.setitem(sys.modules, "check_fast_classroom_upgrade", SimpleNamespace(grader_for=lambda *_: image))
    monkeypatch.setenv("DOCKER_HOST", "tcp://invalid" if kind == "remote" else "unix:///run/docker.sock")
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    if kind == "context":
        monkeypatch.setenv("DOCKER_CONTEXT", "other")
    monkeypatch.setattr(host, "local_engine", lambda env: None)
    read = []

    def command(env, program, action, *arguments):
        assert program == "docker" and action in {"info", "ps", "image"}
        read.append(action)
        if action == "info":
            return "linux/aarch64" if kind == "target" else "linux/x86_64"
        if action == "ps":
            return "occupied" if kind == "containers" else ""
        assert arguments[0] == "inspect" and arguments[-1] == image
        return json.dumps(["linux", "amd64", [] if kind == "tag_only" else [image]])

    monkeypatch.setattr(trial, "command", command)
    if kind == "ok":
        trial.engine("ubuntu-amd64", {})
        assert read == ["info", "ps", "image"]
    else:
        with pytest.raises(trial.Stop, match={"tag_only": "grader", "containers": "station"}.get(kind, "engine")):
            trial.engine("ubuntu-amd64", {})
        if kind in ("remote", "context"):
            assert not read


@pytest.mark.parametrize("member", ["server", "setup_sums", "tool", "hardlink"])
def test_original_transfer_required_even_in_preflight(monkeypatch, args, member):
    opts = trial.arguments(args)
    tree = opts.media.parent / "tree"
    monkeypatch.setattr(trial, "ROOT", tree)
    server = opts.media / "Autograde-Server-R10.49.61" / "Autograde-Server-R10.49.61-standard-ubuntu-amd64.zip"
    files = {"server": server, "setup_sums": tree / "docs/testing/assets/compact61/SHA256SUMS",
             "tool": opts.media / "Autograde-Continuity.pyz"}
    for key, path in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(key.encode())
    monkeypatch.setattr(trial, "TOOL", sha256(b"tool").hexdigest())
    monkeypatch.setitem(ide_release.DELIVERIES, server.name, sha256(b"server").hexdigest())
    monkeypatch.setattr(ide_release, "SUMS_PIN", sha256(b"setup_sums").hexdigest())
    trial.media(opts)
    if member == "hardlink":
        (opts.media / "alias").hardlink_to(server)
    else:
        files[member].write_bytes(b"swapped")
    with pytest.raises(trial.Stop, match="media"):
        trial.media(opts)


@pytest.mark.parametrize("phase", ["install", "trial", "restore", "receipt", "passed"])
def test_failed_work_is_retained_without_publishing_partial_results(args, phase):
    opts = trial.arguments(args)

    def exercise(selected, folder):
        assert selected is opts and opts.work == folder and folder.is_dir()
        assert not (folder.stat().st_mode & 0o077)
        stage = folder / "install"
        stage.mkdir()
        if phase != "install":
            (stage / "s").mkdir()
            (stage / "s/deployment.json").write_bytes(b"diagnosis")
        if phase == "restore":
            (stage / "offline").mkdir()
        if phase not in ("passed", "receipt"):
            raise RuntimeError("/private/forbidden")
        return dict(ok=True, release="R10.49.61", target=opts.target, edition=opts.edition, restored=True,
                    production_approved=phase == "receipt", synthetic=True)

    if phase == "passed":
        trial.run_trial(opts, SimpleNamespace(run=exercise))
        assert json.loads(opts.output.read_bytes())["production_approved"] is False
    else:
        with pytest.raises(trial.Stop, match=f"^{phase}$"):
            trial.run_trial(opts, SimpleNamespace(run=exercise))
        assert not opts.output.exists()
    assert (opts.work / "install").is_dir()


def test_preflight_holds_the_lease_and_runs_no_lesson_or_output_writer(monkeypatch, args):
    events = []

    @contextmanager
    def lock():
        events.append("lease")
        yield
        events.append("released")

    monkeypatch.setattr(trial, "sys", SimpleNamespace(flags=SimpleNamespace(isolated=True),
                                                     dont_write_bytecode=True, version_info=(3, 12)))
    monkeypatch.setattr(trial, "os", SimpleNamespace(getuid=lambda: 1000, geteuid=lambda: 1000))
    monkeypatch.setattr(trial, "host_check", lambda *_: events.append("host"))
    monkeypatch.setattr(trial, "paths", lambda *_: events.append("paths"))
    monkeypatch.setattr(trial, "media", lambda *_: events.append("media"))
    monkeypatch.setattr(trial, "tools", lambda: events.append("tools"))
    monkeypatch.setattr(trial, "engine", lambda *_: events.append("engine"))
    monkeypatch.setitem(sys.modules, "institution_guard", SimpleNamespace(exclusive_rehearsal=lock))
    monkeypatch.setitem(sys.modules, "ide_vm_install", SimpleNamespace())
    monkeypatch.setattr("importlib.import_module", lambda name: None)
    assert trial.main([*args, "--preflight"]) == {"ok": True, "code": "ready"}
    assert events == ["host", "paths", "media", "tools", "lease", "engine", "released"]
    assert not Path(args[1]).exists() and not Path(args[3]).exists()


@pytest.mark.parametrize("error,code", [(RuntimeError("private"), "internal"), (KeyboardInterrupt(), "interrupted"),
                                         (trial.Stop("private"), "internal")])
def test_no_exception_details_leak(args, monkeypatch, error, code):
    def fail(*_):
        raise error

    monkeypatch.setattr(trial, "execute", fail)
    assert trial.main(args) == {"ok": False, "code": code}
