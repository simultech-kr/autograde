"""Synthetic installer boundaries. No Docker daemon, network or system install."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import plistlib
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial import install as installer
finally:
    sys.path.pop(0)

NODE = ".local/bin/node"
GUIDE = f"{installer.APP}/Contents/Resources/guide.html"


def package(names=(NODE, GUIDE), *, changed=False, extra=None, duplicate=False):
    data = BytesIO()
    files = {name: name.encode() for name in names}
    records = {name: [sha256(content).hexdigest(), name == NODE] for name, content in files.items()}
    raw = json.dumps(records).encode()
    with ZipFile(data, "w") as archive:
        archive.writestr("__main__.py", b"")
        archive.writestr("index.json", raw)
        for name, content in files.items():
            archive.writestr(name, b"changed" if changed and name == GUIDE else content)
        if extra:
            archive.writestr(extra, b"not listed")
        if duplicate:
            with pytest.warns(UserWarning, match="Duplicate name"):
                archive.writestr(GUIDE, files[GUIDE])
    return ZipFile(data), sha256(raw).hexdigest()


def test_pin_and_all_payload_hashes_are_verified_before_use():
    archive, _ = package()
    with archive, pytest.raises(installer.InstallationError):
        installer.inventory(archive, "0" * 64)
    archive, pin = package(changed=True)
    with archive, pytest.raises(installer.InstallationError):
        installer.transfer(archive, installer.inventory(archive, pin))


@pytest.mark.parametrize("changed", [False, True])
def test_default_cli_is_read_only_without_host_or_install_steps(monkeypatch, tmp_path, changed):
    archive, pin = package(changed=changed)
    path = tmp_path / "trial.pyz"
    with archive:
        path.write_bytes(archive.fp.getvalue())
    monkeypatch.setattr(installer, "INDEX", pin)
    monkeypatch.setattr(sys, "argv", [str(path)])
    monkeypatch.setattr(installer.os, "umask", Mock())
    monkeypatch.setattr(installer, "check_host", Mock(side_effect=AssertionError))
    monkeypatch.setattr(installer, "install", Mock(side_effect=AssertionError))
    assert installer.main() == int(changed)
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("names", [
    ("../outside.txt",), ("/absolute",), (".local/../outside",), ("wheels//file",),
    ("wheels/./file",), ("wheels/install:config",), ("notices/a\nfile",), (r".runtime/a\b",),
    ("unexpected/file",), ("notices/ABC", "notices/abc"), ("notices/é", "notices/e\u0301"),
    (".local/file", ".local/FILE/child"),
])
def test_even_pinned_paths_must_be_unique_and_contained(names):
    archive, pin = package(names)
    with archive, pytest.raises(installer.InstallationError):
        installer.inventory(archive, pin)


@pytest.mark.parametrize("options", [dict(duplicate=True), dict(extra=".local/extra")])
def test_exact_archive_membership(options):
    archive, pin = package(**options)
    with archive, pytest.raises(installer.InstallationError):
        installer.inventory(archive, pin)


def test_uncompressed_size_budget(monkeypatch):
    archive, pin = package()
    monkeypatch.setattr(installer, "LIMIT", len(NODE.encode()) + len(GUIDE.encode()) - 1)
    with archive, pytest.raises(installer.InstallationError):
        installer.inventory(archive, pin)


@pytest.fixture
def location(monkeypatch, tmp_path):
    monkeypatch.setattr(installer.shutil, "disk_usage", lambda _: SimpleNamespace(free=3 << 30))
    monkeypatch.setattr(installer, "provision", Mock())
    return tmp_path.resolve() / "trial"


@pytest.mark.skipif(os.name != "posix", reason="Mac private application directory")
def test_default_destination_preserves_the_previous_release_and_refuses_reinstall(location, monkeypatch):
    home = location.parent
    apps = home / "Applications"
    previous = apps / "AutogradeTrial-1049-0"
    previous.mkdir(parents=True)
    (previous / "keep").write_text("earlier release")
    archive, pin = package()
    path = home / "trial.pyz"
    with archive:
        path.write_bytes(archive.fp.getvalue())
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(installer, "INDEX", pin)
    monkeypatch.setattr(installer, "check_host", Mock())
    monkeypatch.setattr(installer.os, "umask", Mock())
    monkeypatch.setattr(sys, "argv", [str(path), "--install"])
    target = apps / "AutogradeTrial-1049-2"
    assert installer.main() == 0
    (target / "keep").write_text("current release")
    assert installer.main() == 1
    installer.provision.assert_called_once_with(target, False)
    assert (target / "keep").read_text() == "current release"
    assert (previous / "keep").read_text() == "earlier release"
    assert set(apps.iterdir()) == {previous, target}


def write_release(root, version=installer.VERSION, build=installer.BUILD):
    info = root / installer.APP / "Contents/Info.plist"
    info.parent.mkdir(parents=True)
    info.write_bytes(plistlib.dumps(dict(CFBundleShortVersionString=version, CFBundleVersion=build)))


@pytest.mark.parametrize("old", [{"version": "10.49.0"}, {"build": "1049.0"}])
def test_stale_installed_version_rejected_before_any_runtime_or_grader_change(tmp_path, monkeypatch, old):
    write_release(tmp_path, **old)
    monkeypatch.setattr(installer, "execute", Mock())
    monkeypatch.setattr(installer, "check_grader", Mock(side_effect=AssertionError))
    with pytest.raises(installer.InstallationError, match="버전"):
        installer.provision(tmp_path, True)
    assert [call.args[0][0] for call in installer.execute.call_args_list] == ["/usr/bin/codesign"]
    installer.check_grader.assert_not_called()


@pytest.mark.skipif(os.name != "posix", reason="Mac permission and symlink semantics")
@pytest.mark.parametrize("kind", ["existing", "linked", "linked-parent", "dangling", "missing-parent"])
def test_install_never_replaces_an_existing_folder_or_follows_aliases(location, kind):
    previous = location.parent / "prior"
    previous.mkdir()
    marker = previous / "original"
    marker.write_bytes(b"kept")
    if kind == "existing":
        location = previous
    elif kind == "missing-parent":
        location = location / "child"
    else:
        location.symlink_to(previous if kind != "dangling" else previous / "missing", target_is_directory=True)
        if kind == "linked-parent":
            location = location / "child"
    archive, pin = package()
    with archive, pytest.raises(installer.InstallationError):
        installer.install(archive, installer.inventory(archive, pin), location, False)
    assert marker.read_bytes() == b"kept" and list(previous.iterdir()) == [marker]
    if kind in ("linked", "dangling", "linked-parent"):
        assert (location.parent if kind == "linked-parent" else location).is_symlink()
    installer.provision.assert_not_called()


@pytest.mark.skipif(os.name != "posix", reason="Mac path semantics")
def test_bad_targets_and_low_disk_space_stop_before_writing(location, monkeypatch):
    for bad in ("has space", "has:colon", "new\nline"):
        with pytest.raises(installer.InstallationError):
            installer.check_target(location.with_name(bad))
    monkeypatch.setattr(installer.shutil, "disk_usage", lambda _: SimpleNamespace(free=1024))
    with pytest.raises(installer.InstallationError):
        installer.check_target(location)
    assert not location.exists()


@pytest.mark.skipif(os.name != "posix", reason="Mac permission semantics")
@pytest.mark.parametrize("stage", ["transfer", "provision", "interrupt"])
def test_partial_install_is_removed_without_affecting_siblings(location, stage):
    saved = location.parent / "MyLessons.zip"
    saved.write_bytes(b"preserve")
    failure = KeyboardInterrupt if stage == "interrupt" else installer.InstallationError

    def stop(root, register):
        assert root == location and not register
        assert (root / GUIDE).read_text() == GUIDE
        assert root.stat().st_mode & 0o777 == 0o700
        assert (root / NODE).stat().st_mode & 0o777 == 0o700
        assert (root / GUIDE).stat().st_mode & 0o777 == 0o600
        raise failure("stop")

    installer.provision.side_effect = stop
    archive, pin = package(changed=stage == "transfer")
    with archive, pytest.raises(failure):
        installer.install(archive, installer.inventory(archive, pin), location, False)
    assert installer.provision.call_count == int(stage != "transfer")
    assert not location.exists() and saved.read_bytes() == b"preserve"


@pytest.mark.skipif(os.name != "posix", reason="Mac venv layout")
@pytest.mark.parametrize("register", [False, True])
def test_provision_uses_only_local_sources_and_explicit_grader_registration(tmp_path, monkeypatch, register):
    root = tmp_path.resolve()
    write_release(root)
    local = root / ".local"
    venv = local / "venv"
    private = local / "python/bin/python3.12"
    private.parent.mkdir(parents=True)
    private.touch(mode=0o700)
    node = venv / "lib/python3.12/site-packages/playwright/driver/node"
    node.parent.mkdir(parents=True)
    node.touch(mode=0o700)
    wheel = root / "wheels/lesson.whl"
    wheel.parent.mkdir()
    wheel.touch()
    for key in ("DOCKER_HOST", "DOCKER_CONFIG", "PYTHONPATH", "PIP_INDEX_URL", "PIP_CONFIG_FILE", "NODE_OPTIONS"):
        monkeypatch.setenv(key, "untrusted")
    calls = []
    def execute(args, env, message, timeout=120):
        if args[0] == private and args[3] == "venv":
            (venv / "bin").mkdir()
            (venv / "bin/python").symlink_to(private)
        if len(args) > 3 and args[2] == "-c" and "exercise_python" in args[3]:
            assert timeout == 240 and "임시 폴더" in message
        calls.append((args, dict(env)))
    monkeypatch.setattr(installer, "execute", execute)
    def run(args, **kwargs):
        calls.append((args, dict(kwargs["env"])))
        return SimpleNamespace(returncode=0, stdout=b'{"ok": true, "probe": "ok"}')
    monkeypatch.setattr(installer.subprocess, "run", run)
    installer.provision(root, register)
    commands = [args for args, _ in calls]
    assert commands[0] == ["/usr/bin/codesign", "--verify", "--strict", root / installer.APP]
    assert [private, "-IB", "-m", "venv", venv] in commands
    assert not any(str(args[0]) == "git" for args in commands)
    assert all(str(args[0]) != sys.executable for args in commands)
    pip = [args for args in commands if "pip" in args]
    assert len(pip) == 2 and pip[1][-1] == "check"
    assert pip[0][:4] == [venv / "bin/python", "-IB", "-m", "pip"]
    assert {"--isolated", "--no-index", "--no-deps", "--no-cache-dir", "install", wheel} <= set(pip[0])
    assert not wheel.parent.exists() and (local / "bin/node").resolve() == node
    assert [args[-1] for args in commands if local / installer.GRADER in args] == [
        "--install" if register else "--check"
    ]
    for _, env in calls:
        assert "untrusted" not in env.values() and env["PIP_CONFIG_FILE"] == os.devnull
    assert calls[-1][1]["PATH"] == f"{local}/nginx/commands:{local}/bin:{installer.SYSTEM}"
    check = commands[-1]
    assert check[:3] == [venv / "bin/python", "-IB", "-c"]
    assert check[4:] == [root / installer.APP / "Contents/Resources", root]
    assert check[3].index("trial.docker_check()") < check[3].index("trial.verify_grading(exercise_python('docker', trial.IMAGE))")


@pytest.mark.parametrize("missing", [
    "version", "system", "chip", "os", "user", "chrome", "docker", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG",
])
def test_host_checks_fail_before_provisioning(monkeypatch, missing):
    host = dict(version=(3, 12), system="Darwin", chip="arm64", os="15.0", user=501, chrome=True, docker=True)
    monkeypatch.setattr(installer, "sys", SimpleNamespace(implementation=SimpleNamespace(name="cpython")))
    monkeypatch.setattr(installer, "platform", SimpleNamespace(
        system=lambda: host["system"], machine=lambda: host["chip"], mac_ver=lambda: (host["os"], "", "")))
    monkeypatch.setattr(installer, "os", SimpleNamespace(
        geteuid=lambda: host["user"], access=lambda *_: host["chrome"], X_OK=1, environ={}))
    monkeypatch.setattr(installer.shutil, "which", lambda cmd, path: host["docker"] if path == installer.SYSTEM else None)
    installer.sys.version_info = host["version"]
    installer.check_host()
    if missing.startswith("DOCKER_"):
        installer.os.environ[missing] = "unexpected"
    else:
        host[missing] = dict(version=(3, 11), system="Linux", chip="x86_64", os="14.8",
                             user=0, chrome=False, docker=False)[missing]
        installer.sys.version_info = host["version"]
    with pytest.raises(installer.InstallationError):
        installer.check_host()


def test_rollback_leaves_replacement_directory_untouched(location, monkeypatch):
    def replaced(root, register):
        root.rename(root.with_name("moved"))
        root.mkdir()
        (root / "unrelated").write_text("keep")
        raise installer.InstallationError("simulated")

    monkeypatch.setattr(installer, "provision", replaced)
    archive, pin = package()
    with archive, pytest.raises(installer.InstallationError, match="simulated"):
        installer.install(archive, installer.inventory(archive, pin), location, False)
    assert (location / "unrelated").read_text() == "keep"


def test_bad_digest_type_rejected():
    index = json.dumps({NODE: [123, True]}).encode()
    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        archive.writestr("index.json", index)
        archive.writestr("__main__.py", "")
        archive.writestr(NODE, "")
    with ZipFile(buf) as archive, pytest.raises(installer.InstallationError):
        installer.inventory(archive, sha256(index).hexdigest())


@pytest.mark.parametrize("code,hint", [
    ("remote", "원격 Docker"), ("missing", "--install-grader"), ("store", "containerd"),
    ("identity", "태그"), ("probe", "Python 채점"), ("other", "로컬 Linux")])
def test_grader_failure_gives_action_without_log_contents(monkeypatch, code, hint):
    result = SimpleNamespace(returncode=1, stdout=json.dumps({"error": code, "message": "private log text"}))
    monkeypatch.setattr(installer.subprocess, "run", Mock(return_value=result))
    with pytest.raises(installer.InstallationError, match=hint) as err:
        installer.check_grader("python", "grader", {}, False)
    assert "private" not in str(err.value)
