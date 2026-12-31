"""Verify the supply-side restore helper offline. Never run an installation."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest


if os.name != "posix" or sys.version_info[:2] != (3, 12):
    pytest.skip("Isolated Ubuntu setup helper uses POSIX Python 3.12", allow_module_level=True)

from scripts import build_board_restore_setup as packaging
from scripts.ubuntu_release import BOARD, COURSE, resolve

BUILDER = Path(packaging.__file__).resolve()
NAME = "Autograde-Restore-Setup-f199b2ad85c3.pyz"
RELEASE = ("--release", BOARD)


def invoke(cwd, program, *options):
    # No deployment tools, network credentials, real media, source report or profile.
    return subprocess.run([sys.executable, "-ISB", program, *options], cwd=cwd, timeout=30,
                          stdin=subprocess.DEVNULL, capture_output=True,
                          env={"PATH": str(cwd), "HOME": str(cwd), "TMPDIR": str(cwd), "LC_ALL": "C"})


@pytest.fixture(scope="module")
def bundle():
    return packaging.build()


def test_build_is_reproducible_and_only_includes_syntax_checked_sources(bundle):
    assert isinstance(bundle, bytes) and bundle == packaging.build()
    with ZipFile(BytesIO(bundle)) as package:
        names = package.namelist()
        assert "__main__.py" in names and names == sorted(set(names))
        assert package.testzip() is None
        for entry in package.infolist():
            path = Path(entry.filename)
            assert not path.is_absolute() and ".." not in path.parts and path.suffix == ".py"
            assert entry.date_time == (1980, 1, 1, 0, 0, 0)
            compile(package.read(entry), entry.filename, "exec", dont_inherit=True)


def test_restore_helper_uses_exact_approved_installer_and_board_manifests(bundle):
    profile = resolve(BOARD)
    approved = packaging.installer.build(release=BOARD)
    assert sha256(approved).hexdigest() == profile.installer
    extra = "scripts/portal_installer/restore_setup.py"
    with ZipFile(BytesIO(approved)) as original, ZipFile(BytesIO(bundle)) as tool:
        assert extra not in original.namelist()
        assert set(tool.namelist()) == set(original.namelist()) | {extra}
        assert all(tool.read(name) == original.read(name) for name in original.namelist() if name != "__main__.py")
        assert tool.read(extra) == (BUILDER.parents[1] / extra).read_bytes()
        entry = tool.read("__main__.py")
        assert b"scripts.portal_installer.restore_setup" in entry and BOARD.encode() in entry
        assert all(pin.encode() in entry for pin in profile.manifests.values())
        assert COURSE.encode() not in entry


def test_builder_rejects_changed_installer_before_packaging(monkeypatch):
    reviewed = packaging.installer.build(release=BOARD)
    monkeypatch.setattr(packaging.installer, "build", lambda *, release: reviewed + b"extra")
    with pytest.raises(ValueError):
        packaging.build()


def test_builder_and_read_only_verifier_reproduce_the_same_bytes(tmp_path, bundle):
    folder = tmp_path.resolve()
    target = folder / NAME
    result = invoke(folder, BUILDER, *RELEASE, "--output", target)
    assert result.returncode == 0 and target.read_bytes() == bundle
    assert not target.stat().st_mode & 0o077
    identity = target.stat()
    check = invoke(folder, BUILDER, *RELEASE, "--verify", target)
    pin = sha256(bundle).hexdigest().encode()
    assert check.returncode == 0 and pin in check.stdout and pin in result.stdout
    assert os.path.samestat(identity, target.stat()) and identity.st_mtime_ns == target.stat().st_mtime_ns
    assert list(folder.iterdir()) == [target]


@pytest.mark.parametrize("options", [
    (), ("--release", COURSE), RELEASE + RELEASE, ("--rel", BOARD),
    RELEASE + ("--media", "."), RELEASE + ("--verify", NAME),
])
def test_builder_requires_one_explicit_release_and_mode(tmp_path, options):
    folder = tmp_path.resolve()
    result = invoke(folder, BUILDER, *options, "--output", NAME)
    assert result.returncode == 2
    assert not list(folder.iterdir())


@pytest.mark.parametrize("mode", ["--output", "--verify"])
@pytest.mark.parametrize("problem", ["modified", "appended", "wrong-name", "symlink", "alias"])
def test_builder_rejects_modified_existing_or_aliased_tool(tmp_path, bundle, mode, problem):
    folder = tmp_path.resolve()
    target = folder / NAME
    if problem == "wrong-name":
        target = folder / NAME.replace(BOARD, COURSE)
    if problem == "alias":
        (folder / "alias").symlink_to(folder, target_is_directory=True)
        target = folder / "alias" / NAME
    if problem == "symlink":
        target.symlink_to(folder / "original")
    data = bundle
    if problem == "modified":
        data = bytes([data[0] ^ 1]) + data[1:]
    if problem == "appended":
        data += b"extra"
    target.write_bytes(data)
    before, linked = target.stat(), target.is_symlink()
    result = invoke(folder, BUILDER, *RELEASE, mode, target)
    assert result.returncode != 0
    assert target.read_bytes() == data and target.is_symlink() == linked
    assert os.path.samestat(before, target.stat()) and target.stat().st_mtime_ns == before.st_mtime_ns


@pytest.mark.parametrize("problem", [
    "missing-action", "unknown", "missing-pin", "missing-directory", "unexpected",
    "--archive", "--runtime", "--directory", "--source-report", "--source-sha256",
])
def test_bundled_tool_rejects_bad_input_before_action(tmp_path, bundle, problem):
    folder = tmp_path.resolve()
    target = folder / NAME
    target.write_bytes(bundle)
    options = ["inspect", "--archive", "Autograde-Portal-standard.zip", "--runtime", "Autograde-Runtime-arm64.zip",
               "--directory", "classroom-setup", "--source-report", "source.json", "--source-sha256", "0" * 64]
    if problem == "missing-action":
        del options[0]
    elif problem == "unknown":
        options[0] = "deploy"
    elif problem == "missing-pin":
        options[0] = "install"
        del options[-2:]
    elif problem == "missing-directory":
        del options[5:7]
    elif problem == "unexpected":
        options.append("--force")
    else:
        options.extend((problem, options[options.index(problem) + 1]))
    result = invoke(folder, target, *options)
    assert result.returncode == 2 and b"Traceback" not in result.stderr
    assert target.read_bytes() == bundle and list(folder.iterdir()) == [target]


def test_inspection_stops_at_invalid_record_without_leaking_the_path_or_record(tmp_path, bundle):
    folder = tmp_path.resolve()
    target = folder / NAME
    target.write_bytes(bundle)
    record = folder / "private-filename.json"
    data = b'{"private-test-field":"sample-only"}'
    record.write_bytes(data)
    record.chmod(0o600)
    result = invoke(folder, target, "inspect", "--archive", "Autograde-Portal-standard.zip",
                    "--runtime", "Autograde-Runtime-arm64.zip", "--directory", "classroom-setup",
                    "--source-report", record, "--source-sha256", sha256(data).hexdigest())
    assert result.returncode == 1 and not result.stderr
    response = json.loads(result.stdout)
    assert response["ok"] is False and response["error"] == "source" and response["production_approved"] is False
    assert response["message"] and b"private-" not in result.stdout and os.fsencode(folder) not in result.stdout
    assert record.read_bytes() == data and set(folder.iterdir()) == {target, record}
