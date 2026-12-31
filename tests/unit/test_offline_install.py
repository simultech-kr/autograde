"""Installer boundary tests. Use only synthetic profiles and in-memory release data."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("POSIX operator toolkit", allow_module_level=True)

from scripts import build_ubuntu_install as builder
from scripts.portal_installer import offline_install as tool


def test_build_is_deterministic_and_contains_only_installer_sources(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / "classroom.local").write_text("private")
    (root / "scripts.py").write_text("raise SystemExit(1)")
    monkeypatch.chdir(root)
    data = builder.build()
    assert data == builder.build()
    sources = {
        "scripts/portal_installer/offline_install.py", "scripts/portal_installer/offline_inputs.py",
        "scripts/portal_installer/prepare.py", "scripts/delivery_signature/verify.py",
        "scripts/institution_receiving/receive.py",
    }
    packages = {str(parent / "__init__.py") for name in sources for parent in Path(name).parents if parent.name}
    with ZipFile(BytesIO(data)) as bundle:
        assert bundle.namelist() == sorted({"__main__.py", *sources, *packages})
        for item in bundle.infolist():
            assert item.date_time == (1980, 1, 1, 0, 0, 0)
            assert item.external_attr >> 16 == 0o100600
            if item.filename in sources:
                assert bundle.read(item) == (builder.ROOT / item.filename).read_bytes()
            if item.filename in packages:
                assert bundle.read(item) == b""
        assert b"from scripts.portal_installer.offline_install import main" in bundle.read("__main__.py")


def test_builder_validates_output_and_never_overwrites(tmp_path, monkeypatch, capsys):
    path = tmp_path.resolve() / builder.NAME
    monkeypatch.setattr(sys, "argv", ["build", "--output", str(path)])
    builder.main()
    data = path.read_bytes()
    assert capsys.readouterr().out.split() == [sha256(data).hexdigest(), builder.NAME]
    with pytest.raises((FileExistsError, ValueError)):
        builder.main()
    monkeypatch.setattr(sys, "argv", ["build", "--verify", str(path)])
    builder.main()
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    with pytest.raises(ValueError):
        builder.main()
    assert path.read_bytes() != data


def _media(edition="standard"):
    return tool.media.Inputs(arch="amd64", edition=edition, image="local@sha256:" + "1" * 64,
                             archive_sha256="2" * 64, checker_sha256="3" * 64,
                             server=b"server", grader=b"grader", _packages=b"packages")


def _files():
    profile = dict(deployment="institution", platform="ubuntu", http_server="uvicorn-asgi",
                   instructor_assignment_languages="python", web_url="https://classroom.example.edu",
                   api_url="https://api.classroom.example.edu", runner_image="placeholder")
    return {tool.EXAMPLE: tool._encode(profile), "START-HERE.md": b"Read me", "source/scripts/deploy/deploy.py":
            b'raise AssertionError("Do not run an operator-editable file")'}


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_preparation_seals_both_inputs_and_allows_site_changes(tmp_path, edition):
    folder, inputs, files = tmp_path.resolve() / "준비 경로", _media(edition), _files()
    tool.prepare(inputs, files, folder)
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert json.loads((folder / tool.SEAL).read_bytes()) == dict(
        arch="amd64", edition=edition, release=tool.media.RELEASE,
        archive_sha256=inputs.archive_sha256, checker_sha256=inputs.checker_sha256)
    raw = tool._read_setup(folder, inputs, files)
    assert raw["runner_image"] == inputs.image and raw["google_client_enabled"] is (edition == "google")
    assert json.loads(files[tool.EXAMPLE])["runner_image"] == "placeholder"
    root = folder.parent / "server"
    raw.update(install_dir=str(root), web_url="https://lesson.invalid", api_url="https://api.lesson.invalid",
               tls_certificate="/certs/server.pem", tls_key="/certs/key.pem")
    (folder / tool.PROFILE).write_bytes(tool._encode(raw))
    assert tool._check_config(tool._read_setup(folder, inputs, files), inputs, folder) == root
    with pytest.raises(ValueError):
        tool.prepare(inputs, files, folder)
    assert tool._read_setup(folder, inputs, files) == raw and not root.exists()


@pytest.mark.parametrize("change", [
    "arch", "edition", "archive_sha256", "checker_sha256", "seal", "source", "missing", "added",
    "profile-link", "source-link", "source-hardlink", "profile-duplicate", "public",
])
def test_setup_rejects_replacement_or_mismatched_media(tmp_path, change):
    folder, inputs, files = tmp_path.resolve() / "setup", _media(), _files()
    tool.prepare(inputs, files, folder)
    profile = folder / tool.PROFILE
    source = folder / tool.portal.ROOT / "START-HERE.md"
    if change in ("arch", "edition", "archive_sha256", "checker_sha256"):
        inputs = replace(inputs, **{change: {"arch": "arm64", "edition": "google"}.get(change, "8" * 64)})
    elif change == "seal":
        (folder / tool.SEAL).write_text("{}")
    elif change == "source":
        source.write_bytes(b"Read Me")
    elif change == "missing":
        source.unlink()
    elif change == "added":
        (source.parent / "extra.py").write_bytes(b"extra")
    elif change.endswith("-link"):
        path = source if change == "source-link" else profile
        path.symlink_to(path.rename(folder.parent / "outside"))
    elif change == "source-hardlink":
        os.link(source, folder.parent / "copy")
    elif change == "profile-duplicate":
        profile.write_text('{"deployment":"institution","deployment":"cloud"}')
    else:
        folder.chmod(0o755)
    with pytest.raises((ValueError, OSError)):
        tool._read_setup(folder, inputs, files)


def test_failed_preparation_never_publishes_partial_files(tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "new"

    def fail(*_):
        raise OSError("no space")

    monkeypatch.setattr(tool, "_read_setup", fail)
    with pytest.raises(OSError, match="no space"):
        tool.prepare(_media(), _files(), folder)
    assert not list(folder.parent.iterdir())


@pytest.mark.parametrize("key,bad", [
    ("deployment", "cloud"), ("platform", "macos"), ("http_server", "pilot"),
    ("instructor_assignment_languages", "cpp"), ("runner_image", "local:latest"),
    ("google_client_enabled", True), ("google_client_enabled", 0), ("web_url", "https://CLASSROOM.EXAMPLE.EDU"),
    ("api_url", "https://api.classroom.example.edu"), ("tls_key", ""), ("tls_certificate", None),
    ("install_dir", "relative"), ("install_dir", None), ("install_dir", "same"),
    ("install_dir", "child"), ("install_dir", "parent"), ("install_dir", "alias"),
])
def test_config_rejects_wrong_release_settings_and_overlapping_paths(tmp_path, key, bad):
    base = tmp_path.resolve()
    folder = base / "inputs"
    folder.mkdir()
    inputs = _media()
    raw = tool._profile(_files(), inputs)
    raw.update(install_dir=str(base / "server"), web_url="https://lesson.invalid", api_url="https://api.lesson.invalid",
               tls_certificate="/certs/server.pem", tls_key="/certs/key.pem")
    if bad == "alias":
        (base / "alias").symlink_to(folder, target_is_directory=True)
    raw[key] = {"same": str(folder), "child": str(folder / "server"), "parent": str(base),
                "alias": str(base / "alias/server")}.get(bad, bad)
    with pytest.raises(ValueError):
        tool._check_config(raw, inputs, folder)


@pytest.mark.parametrize("case", [
    "valid", "arm", "build-check", "darwin", "root", "mixed", "release", "distribution",
    "cpu", "no-socket", "host", "context",
])
def test_host_checks_are_local_and_build_check_needs_no_docker(monkeypatch, case):
    monkeypatch.setattr(sys, "platform", "darwin" if case == "darwin" else "linux")
    monkeypatch.setattr(os, "getuid", lambda: 0 if case == "root" else 1000)
    monkeypatch.setattr(os, "geteuid", lambda: 0 if case in ("root", "mixed") else 1000)
    monkeypatch.setattr(tool.platform, "freedesktop_os_release",
                        lambda: {"ID": "debian" if case == "distribution" else "ubuntu",
                                 "VERSION_ID": "22.04" if case == "release" else "24.04"})
    monkeypatch.setattr(tool.platform, "machine", lambda: "aarch64" if case in ("cpu", "arm") else "x86_64")
    monkeypatch.setenv("DOCKER_HOST", "tcp://unreachable.invalid:1234" if case == "host" else "unix:///var/run/docker.sock")
    monkeypatch.setenv("DOCKER_CONTEXT", "remote" if case == "context" else "default")

    def socket_exists(path):
        assert case != "build-check" and path == Path("/var/run/docker.sock")
        return case != "no-socket"

    monkeypatch.setattr(Path, "is_socket", socket_exists)
    if case in ("arm", "valid", "build-check"):
        tool._host("arm64" if case == "arm" else "amd64", "build-check" if case == "build-check" else "install")
    else:
        with pytest.raises(ValueError):
            tool._host("amd64", "preflight")


def test_environment_does_not_inherit_network_or_build_hooks(tmp_path, monkeypatch):
    temp = tmp_path.resolve() / "scratch path"
    blocked = ("DOCKER_HOST", "DOCKER_CONTEXT", "PIP_TARGET", "PIP_INDEX_URL", "NODE_OPTIONS",
               "NPM_CONFIG_PREFIX", "npm_config_registry", "HTTP_PROXY", "PYTHONPATH")
    for name in blocked:
        monkeypatch.setenv(name, "untrusted")
    values = tool._environment(temp)
    assert set(blocked).isdisjoint(values)
    assert values["PIP_NO_INDEX"] == "1" and values["PIP_CONFIG_FILE"] == os.devnull
    assert values["PIP_FIND_LINKS"] == (temp / "cache/wheels").as_uri()
    assert values["npm_config_cache"] == str(temp / "cache/npm")
    assert values["npm_config_offline"] == "true" and values["npm_config_userconfig"] == os.devnull
    assert values["HOME"] == values["TMPDIR"] == str(temp)


@pytest.mark.parametrize("fail", [True, False])
def test_build_only_uses_a_private_temporary_cache(tmp_path, monkeypatch, fail):
    args = SimpleNamespace(action="build-check", archive=tmp_path / "server", checker=tmp_path / "checker",
                           directory=None)
    visited = []
    monkeypatch.setattr(tool.media, "load", lambda *_: _media())
    monkeypatch.setattr(tool, "_host", lambda *_: None)
    monkeypatch.setenv("PIP_TARGET", "original")

    def operate(action, inputs, temp, folder):
        assert action == "build-check" and folder is None and "PIP_TARGET" not in os.environ
        visited.append(temp)
        (temp / "cache").mkdir()
        if fail:
            raise RuntimeError("stop build")
        return "built"

    monkeypatch.setattr(tool, "_operate", operate)
    if fail:
        with pytest.raises(RuntimeError, match="stop build"):
            tool.execute(args)
    else:
        receipt = tool.execute(args)
        assert receipt["offline"] and receipt["temporary_removed"] and not receipt["installed"]
    assert len(visited) == 1 and not visited[0].exists() and os.environ["PIP_TARGET"] == "original"
