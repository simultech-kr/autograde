"""Exercise the portable receiver without an image, Docker daemon or host configuration."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import zipfile

import pytest


ENTRY = Path(__file__).resolve().parents[2] / "scripts/grading/prepare_runtime.py"
FILES = {"python.tar": b"synthetic image", "notices/LICENSE": b"notice"}
MANIFEST = sha256(b"synthetic manifest").hexdigest()
REPO = "autograde-kit-python-312-" + MANIFEST[:16]
TAG = REPO + ":offline"
PIN = "docker.io/library/" + REPO + "@sha256:" + MANIFEST
PRIVATE = "private-campus.invalid"
SOCKET = f"unix:///tmp/{PRIVATE}/docker.sock"
DRIVERS = [["driver-type", "io.containerd.snapshotter.v1"]]


def packed(value):
    return json.dumps(value).encode()


def write_kit(path, files, compression=zipfile.ZIP_STORED):
    with zipfile.ZipFile(path, "w", compression=compression) as archive:
        archive.writestr("__main__.py", b"# fixture")
        for name, content in files.items():
            archive.writestr(name, content)


class FakeDocker:
    """Strict subprocess stub. No command can reach a real engine."""

    def __init__(self):
        self.present = False
        self.calls = []
        self.replies = {}

    def __call__(self, argv, *, input, stdin, timeout, check, capture_output, **kwargs):
        assert argv[0] == "docker" and check and capture_output and not kwargs.get("shell")
        if argv[1:3] == ["context", "inspect"]:
            op, reply = "context", SOCKET.encode()
        else:
            assert argv[1:3] == ["--host", SOCKET]
            args = argv[3:]
            if args[0] == "info":
                op, reply = "info", packed(["linux", "x86_64", DRIVERS])
            elif args[:2] == ["image", "ls"]:
                assert "--all" in args and "reference=" + TAG in args
                op, reply = "ls", b"present" if self.present else b""
            elif args[:2] == ["image", "load"]:
                assert not self.present and timeout == 180
                image = Path(args[args.index("--input") + 1])
                assert image.is_absolute() and image.read_bytes() == FILES["python.tar"]
                assert list(image.parent.iterdir()) == [image]
                op, reply = "load", b""
            elif args[:2] == ["image", "inspect"]:
                assert self.present
                op = {TAG: "tag", PIN: "pin"}[args[2]]
                reply = packed(["linux", "amd64", [PIN]])
            elif args[0] == "run":
                assert self.present and timeout == 40 and input == b"41\n" and stdin is None
                assert {"--rm", "--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
                        "--security-opt=no-new-privileges", "--user=65534:65534", "--pids-limit=16",
                        "--memory=96m", "--cpus=1", "--entrypoint=/usr/local/bin/python3", "-i"} <= set(args)
                assert args[-4:-1] == [PIN, "-ISB", "-c"] and "sys.stdin" in args[-1]
                op, reply = "run", b"python-3.12.14 1000\n"
            else:
                pytest.fail(f"unexpected Docker operation: {args}")
        if op != "run":
            assert input is None and stdin == subprocess.DEVNULL
        self.calls.append(op)
        reply = self.replies.get(op, reply)
        if isinstance(reply, Exception):
            raise reply
        if op == "load":
            self.present = True
        return subprocess.CompletedProcess(argv, 0, reply, PRIVATE.encode())


@pytest.fixture
def docker(monkeypatch):
    for name in ("DOCKER_HOST", "DOCKER_CONTEXT"):
        monkeypatch.delenv(name, raising=False)
    fake = FakeDocker()
    monkeypatch.setattr(subprocess, "run", fake)
    return fake


@pytest.fixture
def package(tmp_path):
    path = tmp_path / "채점 도구.pyz"
    write_kit(path, FILES)
    return path


@pytest.fixture
def cli(monkeypatch, capsys, package, docker):
    main = runpy.run_path(str(ENTRY))["main"]
    main.__globals__.update(MANIFEST=MANIFEST, EXPECTED={
        name: (len(data), sha256(data).hexdigest()) for name, data in FILES.items()
    })
    monkeypatch.setattr(tempfile, "tempdir", str(package.parent))

    def invoke(*args, error=None, arch="amd64"):
        main.__globals__["ARCH"] = arch
        monkeypatch.setattr(sys, "argv", [str(package), *args, "--json"])
        rc = main()
        output = capsys.readouterr()
        assert not output.err and PRIVATE not in output.out and str(package.parent) not in output.out
        assert list(package.parent.iterdir()) == [package]
        report = json.loads(output.out)
        if error:
            assert rc == 1 and report["ok"] is False and report["error"] == error
            assert report["message"] and set(report) == {"ok", "error", "message"}
        else:
            assert rc == 0 and report["ok"] is True and report["arch"] == arch
            assert report["production_approved"] is False
        return report

    return invoke


@pytest.mark.parametrize("args", [(), ("--verify-only",)])
def test_file_check_does_not_even_query_docker(cli, docker, args):
    result = cli(*args)
    assert result["status"] == "verified" and "runner_image" not in result
    assert not docker.calls


@pytest.mark.parametrize("args", [("--i",), ("--instal",), ("--install", "--verify-only"),
                                   ("--check", "--install"), ("--install", "--host=" + PRIVATE)])
def test_install_requires_explicit_unambiguous_mode(cli, docker, capsys, args):
    with pytest.raises(SystemExit) as exit_info:
        cli(*args)
    assert exit_info.value.code == 2 and not docker.calls
    output = capsys.readouterr()
    assert not output.out and "--install" in output.err and PRIVATE not in output.err


@pytest.mark.parametrize("change", ["content", "notice", "missing", "extra", "compressed", "broken"])
def test_exact_archive_allowlist_checked_before_engine_access(cli, package, docker, change):
    files = dict(FILES)
    if change == "content":
        files["python.tar"] = b"x" * len(files["python.tar"])
    elif change == "notice":
        files["notices/LICENSE"] = b"tampered"
    elif change == "missing":
        del files["python.tar"]
    elif change == "extra":
        files["../unexpected.txt"] = b"never extract"
    write_kit(package, files, zipfile.ZIP_DEFLATED if change == "compressed" else zipfile.ZIP_STORED)
    if change == "broken":
        package.write_bytes(b"bad zip")
    cli("--install", error="integrity")
    assert not docker.calls


def test_check_never_installs_and_install_requires_supported_store(cli, docker):
    cli("--check", error="missing")
    docker.replies["info"] = packed(["linux", "amd64", []])
    cli("--install", error="store")
    assert docker.calls == ["context", "info", "ls"] * 2


@pytest.mark.parametrize("endpoint", ["tcp://private-campus.invalid:2376", "ssh://private-campus.invalid", "unix:///",
                                      "unix://relative", SOCKET + "?token=secret", SOCKET + "\nother"])
def test_remote_or_ambiguous_endpoint_stops_before_engine_info(cli, docker, monkeypatch, endpoint):
    monkeypatch.setenv("DOCKER_HOST", endpoint)
    cli("--install", error="remote")
    assert not docker.calls
    monkeypatch.setenv("DOCKER_HOST", SOCKET)
    monkeypatch.setenv("DOCKER_CONTEXT", "classroom")
    docker.replies["context"] = endpoint.encode()
    cli("--install", error="remote")
    assert docker.calls == ["context"]


@pytest.mark.parametrize("info,error", [
    (packed(["windows", "amd64", DRIVERS]), "platform"),
    (packed(["linux", "aarch64", DRIVERS]), "platform"),
    (packed(["linux", "unknown", DRIVERS]), "platform"),
    (PRIVATE.encode(), "engine"),
    pytest.param(b"[" * 16000, "engine", id="deep-engine-json"),
    (PermissionError(PRIVATE), "docker"),
])
def test_incompatible_or_unavailable_engine_does_not_touch_images(cli, docker, info, error):
    docker.replies["info"] = info
    cli("--install", error=error)
    assert docker.calls == ["context", "info"]


@pytest.mark.parametrize("step,reply", [
    ("tag", packed(["linux", "amd64", [PIN.replace(MANIFEST, "a" * 64)]])),
    ("tag", packed(["linux", "arm64", [PIN]])),
    ("tag", packed(["windows", "amd64", [PIN]])),
    ("tag", packed(["linux", "amd64", None])),
    ("pin", packed(["linux", "amd64", []])),
    pytest.param("pin", b"[" * 16000, id="deep-inspect-json"),
    ("pin", subprocess.CalledProcessError(1, PRIVATE, stderr=PRIVATE.encode())),
])
def test_unidentified_existing_tag_or_pin_is_never_overwritten_or_run(cli, docker, step, reply):
    docker.present = True
    docker.replies[step] = reply
    cli("--install", error="identity")
    assert docker.calls == ["context", "info", "ls", "tag"] + (["pin"] if step == "pin" else [])


def test_install_stages_only_verified_tar_then_reuses_pinned_image(cli, docker, monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", SOCKET)
    for option, status in [("--install", "installed"), ("--install", "reused"), ("--check", "reused")]:
        docker.calls.clear()
        result = cli(option)
        assert result["runner_image"] == PIN and result["status"] == status and result["probe"] == "ok"
        assert docker.calls == ["info", "ls"] + (["load"] if status == "installed" else []) + ["tag", "pin", "run"]


def test_arm64_engine_and_short_docker_hub_digest(cli, docker):
    docker.present = True
    docker.replies["info"] = packed(["linux", "aarch64", []])
    docker.replies["tag"] = docker.replies["pin"] = packed(
        ["linux", "arm64", [PIN.removeprefix("docker.io/library/")]])
    assert cli("--check", arch="arm64")["runner_image"] == PIN
    assert docker.calls == ["context", "info", "ls", "tag", "pin", "run"]


@pytest.mark.parametrize("step,reply,error", [
    ("ls", subprocess.CalledProcessError(1, PRIVATE, stderr=PRIVATE.encode()), "docker"),
    ("load", subprocess.TimeoutExpired(PRIVATE, 180, stderr=PRIVATE.encode()), "load"),
    ("tag", PRIVATE.encode(), "identity"),
    ("run", subprocess.TimeoutExpired(PRIVATE, 40, stderr=PRIVATE.encode()), "probe"),
    ("run", subprocess.CalledProcessError(1, PRIVATE, stderr=PRIVATE.encode()), "probe"),
    ("run", b"python-3.12.14 1000\n" + PRIVATE.encode(), "probe"),
])
def test_docker_failures_are_sanitized_without_retrying_or_removing_images(cli, docker, step, reply, error):
    docker.replies[step] = reply
    cli("--install", error=error)
    steps = ["context", "info", "ls", "load", "tag", "pin", "run"]
    assert docker.calls == steps[:steps.index(step) + 1]
