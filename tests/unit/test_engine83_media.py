"""Offline tests. No Docker process, daemon, or live classroom is needed."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from zipfile import ZipFile, ZipInfo

import pytest

from scripts import build_classroom62 as classroom
from scripts import engine83_media as media


HOST = "unix:///run/autograde-grader/docker.sock"
ENV = {"DOCKER_HOST": HOST, "PATH": "/usr/bin"}
NAME = "Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip"
GRADER = b"synthetic grader only"


def test_exact_release_pins():
    manifest = classroom.DELIVERY.read_bytes()
    assert sha256(manifest).hexdigest() == classroom.DELIVERY_PIN
    assert media._SERVERS == {
        row["name"]: (row["size"], row["sha256"])
        for row in json.loads(manifest)["artifacts"] if "-ubuntu-" in row["name"]
    }
    assert len(media._SERVERS) == 4
    assert media._GRADERS == classroom.GRADERS
    for cpu in ("arm64", "amd64"):
        assert media.image(cpu) == classroom.image_for("ubuntu-" + cpu)
    with pytest.raises(media.MediaError, match="^media$"):
        media.image("arm")


@pytest.fixture
def kit(tmp_path, monkeypatch):
    source = tmp_path / NAME
    entry = ZipInfo("grader/Autograde-Python-Grader-linux-arm64.pyz")
    entry.external_attr = 0o100600 << 16
    with ZipFile(source, "x") as stream:
        stream.writestr(entry, GRADER)
        stream.writestr("server/untouched", b"unrelated")
    data = source.read_bytes()
    monkeypatch.setitem(media._SERVERS, NAME, (len(data), sha256(data).hexdigest()))
    monkeypatch.setitem(media._GRADERS, "arm64", sha256(GRADER).hexdigest())
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unverified grader invocation"))
    return source


def _response(status):
    if status in ("verified", "installed", "reused"):
        body = dict(ok=True, arch="arm64", production_approved=False, status=status)
        if status != "verified":
            body.update(runner_image=media.image("arm64"), probe="ok")
        return 0, body
    return 1, dict(ok=False, error=status, message="sensitive details")


def _calls(monkeypatch, replies):
    seen, paths = [], []
    monkeypatch.setenv("DOCKER_CONTEXT", "untrusted")
    monkeypatch.setenv("TMPDIR", "/missing")

    def launch(argv, *, cwd, env, stdin, capture_output, timeout):
        seen.append(argv[-2])
        paths.append(cwd)
        assert cwd.parent == Path("/tmp").resolve()
        assert stat.S_IMODE(cwd.stat().st_mode) == 0o700
        tool, = cwd.iterdir()
        assert stat.S_IMODE(tool.stat().st_mode) == 0o600 and tool.read_bytes() == GRADER
        assert argv == [sys.executable, "-ISB", str(tool), seen[-1], "--json"]
        assert env == dict(ENV, TMPDIR=str(cwd)) and stdin == subprocess.DEVNULL
        assert capture_output and 0 < timeout <= 480
        reply = replies[len(seen) - 1]
        if isinstance(reply, Exception):
            raise reply
        rc, body = _response(reply) if isinstance(reply, str) else reply
        return subprocess.CompletedProcess(
            argv, rc, body if isinstance(body, bytes) else json.dumps(body).encode(), b"",
        )

    monkeypatch.setattr(subprocess, "run", launch)
    return seen, paths


@pytest.mark.parametrize("status,expected", [
    ("reused", "present"), ("installed", "installed"), ("concurrent", "present"),
])
def test_only_missing_can_install(kit, monkeypatch, status, expected):
    replies, modes = ["verified"], ["--verify-only", "--check"]
    if status != "reused":
        replies.extend(["missing", "reused" if status == "concurrent" else "installed"])
        modes += ["--install", "--check"]
    seen, paths = _calls(monkeypatch, replies + ["reused"])
    snapshot = kit.read_bytes()
    assert media.prepare(kit, "arm64", ENV.copy()) == expected
    assert seen == modes and len(set(paths)) == 1 and not paths[0].exists()
    assert kit.read_bytes() == snapshot


@pytest.mark.parametrize("change", [
    "filename", "size", "zip_digest", "grader_digest", "symlink", "hardlink", "parent_link", "wrong_cpu",
])
def test_reject_bad_source_before_execution(kit, monkeypatch, change):
    source = kit
    if change == "filename":
        source = kit.rename(kit.with_name("renamed.zip"))
    elif change == "size":
        kit.write_bytes(kit.read_bytes()[:-1])
    elif change == "zip_digest":
        kit.write_bytes(kit.read_bytes().replace(b"unrelated", b"UNRELATED"))
    elif change == "grader_digest":
        monkeypatch.setitem(media._GRADERS, "arm64", "0" * 64)
    elif change in ("hardlink", "symlink"):
        existing = kit.rename(kit.with_name("original"))
        (os.link if change == "hardlink" else os.symlink)(existing, kit)
    elif change == "parent_link":
        alias = kit.parent / "alias"
        alias.symlink_to(kit.parent, target_is_directory=True)
        source = alias / NAME
    with pytest.raises(media.MediaError, match="^media$"):
        media.prepare(source, "amd64" if change == "wrong_cpu" else "arm64", ENV)


@pytest.mark.parametrize("env", [
    {}, dict(ENV, DOCKER_HOST="unix:///var/run/docker.sock"), dict(ENV, DOCKER_HOST="tcp://other"),
    dict(ENV, DOCKER_CONTEXT="default"), dict(ENV, DOCKER_TLS_VERIFY="1"), dict(ENV, DOCKER_CERT_PATH="/tmp"),
])
def test_refuse_context_fallback_and_other_sockets(kit, env):
    with pytest.raises(media.MediaError, match="^engine$"):
        media.prepare(kit, "arm64", env)


def test_private_temp_permission_failure_is_redacted(kit, monkeypatch):
    def denied(**_):
        raise PermissionError("private path")

    monkeypatch.setattr(media, "mkdtemp", denied)
    with pytest.raises(media.MediaError, match="^storage$"):
        media.prepare(kit, "arm64", ENV)


@pytest.mark.parametrize("replies,code", [
    (["missing"], "grader"),
    (["verified", "identity"], "identity"),
    (["verified", "docker"], "docker"),
    (["verified", "probe"], "probe"),
    (["verified", "unknown private text"], "grader"),
    (["verified", "installed"], "grader"),
    (["verified", (0, _response("missing")[1])], "grader"),
    (["verified", (1, b'{"ok":false,"ok":false,"error":"missing","message":"x"}')], "grader"),
    (["verified", (0, dict(_response("reused")[1], runner_image="another"))], "grader"),
    (["verified", (0, dict(_response("reused")[1], production_approved=0))], "grader"),
    (["verified", subprocess.TimeoutExpired("private command", 480)], "grader"),
    (["verified", "missing", "store"], "store"),
    (["verified", "missing", "installed", "missing"], "grader"),
    (["verified", "missing", "installed", "probe"], "probe"),
])
def test_errors_do_not_trigger_install_or_retry(kit, monkeypatch, replies, code):
    seen, paths = _calls(monkeypatch, replies)
    with pytest.raises(media.MediaError) as exc:
        media.prepare(kit, "arm64", ENV)
    assert str(exc.value) == code
    assert seen == ["--verify-only", "--check", "--install", "--check"][:len(replies)]
    assert not paths[0].exists()
