"""Failure checks around a fresh guided installation. No system services are changed."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import build_server_setup as build
from scripts.portal_setup import driver, host, page


def test_candidate_editor_is_separate_from_frozen_offline_setup_pages():
    assert sha256(page.render()).hexdigest() == "d5d7bb1eca39e6bcd7052b3fb0a190803656c78cf21a2d9ae613c8d5f64ad22c"
    assert sha256(page.render("R10.49.63")).hexdigest() == "79afa6e3dff699e11c41edb985975d8f2ffff8970564adf3d9fb8e6944c989e9"
    html = page.render_source().decode()
    assert 'id="instructor_rubric_web_enabled"' in html
    assert 'deploy.py plan --profile classroom.json' in html
    assert 'Autograde-Setup.pyz' not in html and 'Autograde-Compact-' not in html
    assert 'href="README.md"' not in html and 'href="SHA256SUMS"' not in html
    script = html.split('<script>', 1)[1].split('</script>', 1)[0]
    assert f"script-src '{page.guide._hash(script)}'" in html


def test_deterministic_archive_is_self_contained_and_uses_pinned_kits(tmp_path):
    folder = tmp_path.resolve() / "setup"
    created = build.build(folder)
    assert not created["signed"] and not created["production_approved"]
    assert created["sha256"] == build.build(folder, check=True)["sha256"]
    with ZipFile(folder / build.ZIP) as outer:
        assert set(outer.namelist()) == {"SHA256SUMS", "README.md", "START.html", build.TOOL}
        assert all(outer.read(name) == (folder / name).read_bytes() for name in outer.namelist())
        with ZipFile(BytesIO(outer.read(build.TOOL))) as tool:
            pins = driver.pins(tool.read("archives.sha256"))
            assert len([name for name in pins if name.endswith(".zip")]) == 6
            with pytest.raises(ValueError):
                driver.pins(tool.read("archives.sha256") + b"\n")
            for name in tool.namelist():
                if name.endswith(".py"):
                    compile(tool.read(name), name, "exec")
        for name in ("README.md", "START.html"):
            assert sha256(outer.read(name)).hexdigest() + "  " + name in outer.read("SHA256SUMS").decode()
    with pytest.raises(FileExistsError):
        build.build(folder)
    (folder / "README.md").write_bytes(b"test")
    with pytest.raises(ValueError):
        build.build(folder, check=True)


def test_proxy_uses_nginx_wildcard_without_listening(monkeypatch):
    bound = []

    class Probe:
        def setsockopt(self, *args):
            pass

        def bind(self, addr):
            bound.append(addr)

        def close(self):
            pass

    monkeypatch.setattr(socket, "socket", lambda family: Probe())
    host.listener([18080])
    host.listener([443, 443], proxy=True)
    assert bound == [("127.0.0.1", 18080), ("0.0.0.0", 443)]


def test_refuse_existing_or_aliased_directories_and_overlong_sockets(tmp_path):
    base = tmp_path.resolve()
    with pytest.raises(ValueError, match="이미"):
        host.location(base)
    with pytest.raises(ValueError, match="100"):
        host.location(base / ("한" * 40))
    alias = base / "alias"
    alias.symlink_to(base, target_is_directory=True)
    # Some platforms allocate very long pytest roots. Both guards must prevent installation.
    with pytest.raises(ValueError, match="링크|100"):
        host.location(alias / "new")
    assert not (base / "new").exists()


@pytest.mark.parametrize("state", [
    {}, {"status": "preparing"}, {"status": "failed", "web_runtime_sha256": "a"*64},
    {"status": "installed", "web_runtime_sha256": 1}, {"status": "installed"},
    {"status": "installed", "web_runtime_sha256": "z"*64}, [], None
])
def test_incomplete_installations_cannot_be_reported_as_verified(tmp_path, state):
    root = tmp_path.resolve()
    (root / "deployment.json").write_text("{}")
    (root / "installation.json").write_text(json.dumps(state))
    with pytest.raises(ValueError, match="설치"):
        driver._inspect(root, {}, root, {})


def test_inspection_reads_only_verified_code_and_detects_changed_build(tmp_path, monkeypatch):
    root, media = tmp_path.resolve() / "server", tmp_path.resolve() / "media"
    root.mkdir()
    (root / "deployment.json").write_text("{}")
    (root / "installation.json").write_text(json.dumps(dict(status="installed", web_runtime_sha256="a"*64)))
    calls = []

    def execute(command, directory, env, *, timeout):
        assert not directory.is_relative_to(root)
        calls.append(command)
        if command[2] == "prepare.py":
            return SimpleNamespace(stdout=json.dumps({"ok": True, "release": driver.VERSION}).encode(), returncode=0)
        assert directory == media.parent / "class-kit/Autograde-Institution-Python/source/scripts/deploy"
        assert command[1:3] == ["-ISB", "-c"] and command[-1] == root
        return SimpleNamespace(stdout=b"b"*64, returncode=0)

    monkeypatch.setattr(driver, "invoke", execute)
    with pytest.raises(ValueError, match="설정"):
        driver._inspect(media, {}, root, {"worker_count": 2})
    assert not calls
    with pytest.raises(ValueError, match="웹 빌드"):
        driver._inspect(media, {}, root, {})
    assert calls[0][3] == "--inspect" and calls[1][3] == "--output" and len(calls) == 3


@pytest.mark.skipif(os.name != "posix", reason="Setup targets macOS and Ubuntu")
def test_timeout_terminates_a_grandchild_holding_a_lock(tmp_path):
    import fcntl
    # The child holds the lock until the process group is stopped. It cannot
    # keep writing after the installer has reported that it timed out.
    child = ("import fcntl, time\nfrom pathlib import Path\n"
             "f = open('lock', 'w')\nfcntl.flock(f, fcntl.LOCK_EX)\n"
             "Path('ready').touch()\ntime.sleep(10)\n")
    parent = ("import subprocess, sys\n"
              f"subprocess.run([sys.executable, '-ISB', '-c', {child!r}])")
    with pytest.raises(subprocess.TimeoutExpired):
        driver.invoke([sys.executable, "-ISB", "-c", parent], tmp_path, driver.environment(tmp_path), timeout=1.5)
    assert (tmp_path / "ready").is_file()
    with (tmp_path / "lock").open("rb") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
