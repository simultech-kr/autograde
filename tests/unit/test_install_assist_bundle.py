"""The optional helper may use trusted media, never operator code or diagnostic lines."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu operator CLI", allow_module_level=True)
from scripts import build_course_install_assist as packaging
from scripts.portal_installer import install_assist as tool
from scripts.ubuntu_release import COURSE, PROFILES, resolve


@pytest.fixture
def kit(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    for folder in ("handout", "setup", "tools"):
        (base / folder).mkdir(mode=0o700)
    monkeypatch.setenv("PATH", str(base / "tools"))
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("TEST_CREDENTIAL", "must-stay-on-host")
    return tool.Kit(b"trusted", base / "handout/portal", base / "handout/runtime", "standard", "amd64",
                    "approved", "hash", b'{"id":1}', {"source/main": b"reviewed"}, b"seal")


@pytest.mark.parametrize("name", ["node", "npm", "git", "docker", "openssl", "nginx", "python3.12"])
def test_tools_may_not_link_back_into_delivery(kit, tmp_path, name):
    executable = kit.archive.parent / name
    executable.write_bytes(b"never run")
    executable.chmod(0o700)
    (tmp_path / "tools" / name).symlink_to(executable)
    with pytest.raises(tool.Interrupted, match="path"):
        tool._environment(kit, None, None)


@pytest.mark.parametrize("name,value", [("PATH", ".:/usr/bin"), ("PATH", ":/bin"),
                                        ("DOCKER_CONTEXT", "remote"), ("DOCKER_HOST", "tcp://invalid")])
def test_forbidden_base_environment(kit, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(tool.Interrupted):
        tool._environment(kit, None, None)


@pytest.mark.parametrize("receipt", ["ok", "other_release", "not_ok", "wrong_bool", "unconfirmed_cleanup"])
def test_installer_gets_immutable_profile_and_trusted_files(kit, tmp_path, monkeypatch, receipt):
    folder = tmp_path.resolve() / "setup"
    live = folder / tool.original.PROFILE
    live.write_bytes(kit.config)
    (folder / "main").write_bytes(b"never execute")
    seen = []

    def child(command, env, fds):
        assert fds == [] and set(env) == {"PATH", "HOME", "TMPDIR", "LANG", "LC_ALL"}
        stage = Path(command[-1])
        assert stage != folder and stage.parent == Path(env["HOME"]) == Path(env["TMPDIR"])
        seen.append(stage.parent)
        live.write_bytes(b'{"id":2}')
        assert (stage / tool.original.PROFILE).read_bytes() == kit.config
        assert (stage / tool.original.SEAL).read_bytes() == kit.seal
        assert (stage / tool.original.portal.ROOT / "source/main").read_bytes() == b"reviewed"
        assert Path(command[2]).read_bytes() == kit.launcher
        reply = dict(ok=True, action="install", release=tool.original.media.RELEASE, edition=kit.edition,
                     arch=kit.arch, image=kit.image, installed=True, offline=True, ready=True, temporary_removed=True,
                     status="installed", service_started=False, production_approved=False)
        reply.update(dict(ok={}, other_release={"release": "other"}, not_ok={"ok": False}, wrong_bool={"ready": 1},
                          unconfirmed_cleanup={"temporary_removed": False})[receipt])
        return reply

    monkeypatch.setattr(tool, "_stream", child)
    args = kit, "install", folder, tmp_path.resolve() / "server", []
    if receipt == "ok":
        tool.invoke(*args)
    else:
        with pytest.raises(tool.Interrupted, match="receipt"):
            tool.invoke(*args)
    assert len(seen) == 1 and not seen[0].exists() and live.read_bytes() == b'{"id":2}'
    with pytest.raises(tool.Interrupted, match="profile_changed"):
        tool.invoke(*args)
    assert len(seen) == 1


def test_caller_never_sees_private_output_even_when_pipes_fill(capsys):
    program = """import sys
for _ in range(24):
    print('private-student' * 5000, flush=True)
    print('private-student' * 5000, file=sys.stderr, flush=True)
print('Next.js build worker exited with code: null and signal: SIGSEGV',file=sys.stderr)
sys.exit(1)"""
    with pytest.raises(tool.Interrupted) as error:
        tool._stream([sys.executable, "-ISB", "-c", program], {}, [])
    assert error.value.detail["code"] == "web_signal" and "private" not in str(error.value.detail)
    out, err = capsys.readouterr()
    assert not out and not err


@pytest.mark.parametrize("expression", ["pass", "print('Z'*65536)", "print('[]')", """print('{"x":1,"x":2}')"""])
def test_missing_oversize_or_ambiguous_receipt(expression):
    with pytest.raises((ValueError, tool.Interrupted)):
        tool._stream([sys.executable, "-ISB", "-c", expression], {}, [])


def test_build_fingerprint_only_permits_runtime_links_inside_package_or_native_venv(tmp_path):
    base = tmp_path.resolve()
    venv = base / ".venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "lib").mkdir()
    (venv / "lib64").symlink_to("lib")
    (venv / "bin/python").symlink_to(sys.executable)
    npm = base / "source/web/node_modules"
    (npm / ".bin").mkdir(parents=True)
    (npm / "tool").write_text("synthetic")
    (npm / ".bin/tool").symlink_to("../tool")
    assert tool._workspace(base) == tool._workspace(base)
    (npm / ".bin/extra").symlink_to(venv / "lib")
    with pytest.raises(tool.Interrupted, match="build_changed"):
        tool._workspace(base)


@pytest.mark.parametrize("release", tuple(PROFILES))
def test_build_destination_cannot_pollute_review_inputs(tmp_path, release):
    base = tmp_path.resolve()
    for prefix in ("Autograde-Portal-Review-", "Autograde-Ubuntu-Delivery-"):
        folder = base / (prefix + release) / "candidate/portal"
        folder.mkdir(parents=True)
        with pytest.raises(ValueError):
            packaging._new(base, folder / packaging.NAME)
        assert not list(folder.iterdir())


def test_standalone_bundle(tmp_path):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS") or not shutil.which("python3.12"):
        pytest.skip("Needs reviewed offline originals and Python 3.12")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    helper = tmp_path.resolve() / packaging.NAME
    data = packaging.build(media)
    assert data == packaging.build(media)
    with ZipFile(BytesIO(data)) as bundle:
        assert resolve(COURSE).installer.encode() in bundle.read("__main__.py")
        assert not any(n.endswith((".tar.gz", ".zip")) for n in bundle.namelist())
    helper.write_bytes(data)
    kit = helper.parent / "private-id"
    kit.mkdir()
    (kit / "Autograde-Install.pyz").write_bytes(b"secret")
    result = subprocess.run(["python3.12", "-ISB", helper, "build-check", "--kit", kit, "--json"],
                            capture_output=True, timeout=10)
    assert result.returncode == 1 and not result.stderr
    assert b"private-id" not in result.stdout and b"secret" not in result.stdout
    reply = json.loads(result.stdout)
    assert reply["release"] == COURSE and not reply["ok"] and reply["code"] == "installer_changed"
    assert sha256(helper.read_bytes()).digest() == sha256(data).digest()
