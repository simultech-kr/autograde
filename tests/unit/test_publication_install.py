"""Exercise only the new frozen launcher and small in-memory stand-ins for its inputs."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu installer requires POSIX", allow_module_level=True)

from scripts import build_publication_install as kit
from scripts.portal_installer import offline_inputs as original


@pytest.fixture
def inputs(monkeypatch):
    name = "scripts.portal_installer.offline_inputs"
    with ZipFile(BytesIO(kit.build())) as z:
        code = z.read(name.replace(".", "/") + ".py")
    module = ModuleType(name)
    monkeypatch.setitem(sys.modules, name, module)
    exec(compile(code, name, "exec"), module.__dict__)
    return module


def test_independent_release_pins_and_reproducibility(inputs):
    assert kit.build() == kit.build()
    assert inputs.RELEASE == "43753621c90a"
    assert inputs.ARCHIVES == kit.release.ARCHIVES
    assert inputs.SERVERS == kit.SERVER_PINS
    assert inputs.RUNTIMES == kit.PINS
    assert inputs.IMAGES == original.IMAGES and inputs.PACKAGES == original.PACKAGES
    assert inputs.GRADERS == original.GRADERS
    assert set(inputs.ARCHIVES) == {"standard", "google"} and set(inputs.RUNTIMES) == {"arm64", "amd64"}
    data = kit.build()
    for tag in [original.RELEASE, "Autograde-Check-", "checker_sha256", *original.ARCHIVES.values(),
                *original.SERVERS.values(), *original.CHECKERS.values()]:
        assert tag.encode() not in data


def test_frozen_help_and_rejected_checker(tmp_path):
    launcher = tmp_path / kit.NAME
    launcher.write_bytes(kit.build())
    command = [sys.executable, "-ISB", launcher]
    help_text = subprocess.check_output([*command, "--help"])
    assert b"--runtime" in help_text and b"--checker" not in help_text and kit.RELEASE.encode() in help_text
    denied = subprocess.run([*command, "build-check", "--archive", "no-access", "--checker", "old"],
                            capture_output=True)
    assert denied.returncode == 2 and b"--runtime" in denied.stderr


def _fixture(tmp_path, monkeypatch, inputs, edition, arch):
    def pin(target, key, body):
        monkeypatch.setitem(target, key, sha256(body).hexdigest())
        return body

    store = tmp_path.resolve()
    raw = b"raise RuntimeError('never run this checker')"
    cache = pin(original.PACKAGES, arch, kit._bundle({"wheels/h11-synthetic.whl": arch.encode()}))
    grader = pin(original.GRADERS, arch, b"opaque " + arch.encode())
    old = kit._bundle({"__main__.py": raw, "grader.pyz": grader, "packages.zip": cache})
    folder = store / "Autograde-Ubuntu-Check-08ca712571a0"
    folder.mkdir()
    (folder / f"Autograde-Check-ubuntu-{arch}.pyz").write_bytes(pin(original.CHECKERS, arch, old))
    runtime = store / kit.RUNTIME.format(arch)
    expected = kit._bundle({"grader.pyz": grader, "packages.zip": cache})
    pin(kit.PINS, arch, expected)
    runtime.write_bytes(kit.runtime(store, arch))
    assert runtime.read_bytes() == expected and raw not in expected
    server = pin(inputs.SERVERS, edition, edition.encode())
    archive = store / f"Autograde-Portal-{edition}.zip"
    archive.write_bytes(pin(inputs.ARCHIVES, edition, kit._bundle({edition + ".tar.gz": server})))
    for name in ("PACKAGES", "GRADERS"):
        monkeypatch.setitem(getattr(inputs, name), arch, getattr(original, name)[arch])
    monkeypatch.setitem(inputs.RUNTIMES, arch, kit.PINS[arch])
    return archive, runtime


@pytest.mark.parametrize("arch", ["amd64", "arm64"])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_loader_and_dependency_extraction(tmp_path, monkeypatch, inputs, edition, arch):
    archive, runtime = _fixture(tmp_path, monkeypatch, inputs, edition, arch)
    result = inputs.load(archive, runtime)
    assert result.arch == arch and result.edition == edition
    assert result.server == edition.encode() and result.image.endswith(original.IMAGES[arch])
    assert result.runtime_sha256 == kit.PINS[arch] and result.archive_sha256 == inputs.ARCHIVES[edition]
    cache = runtime.parent / "cache"
    result.extract_cache(cache)
    assert (cache / "wheels/h11-synthetic.whl").read_bytes() == arch.encode()
    assert all(not p.stat().st_mode & 0o077 for p in cache.rglob("*"))
    with pytest.raises(FileExistsError):
        result.extract_cache(cache)
    for path in (archive, runtime):
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        with pytest.raises(ValueError):
            inputs.load(archive, runtime)
        path.write_bytes(raw)


@pytest.mark.parametrize("damage", ["extra", "packages", "grader", "server", "alias", "rename"])
def test_bad_media_fails_even_with_substituted_outer_digest(tmp_path, monkeypatch, inputs, damage):
    archive, runtime = _fixture(tmp_path, monkeypatch, inputs, "standard", "amd64")
    if damage == "extra":
        with ZipFile(runtime, "a") as z:
            z.writestr("__main__.py", b"untrusted")
        monkeypatch.setitem(inputs.RUNTIMES, "amd64", sha256(runtime.read_bytes()).hexdigest())
    elif damage == "alias":
        runtime.symlink_to(runtime.rename(runtime.with_suffix(".other")))
    elif damage == "rename":
        runtime = runtime.rename(runtime.with_name(kit.RUNTIME.format("arm64")))
    else:
        pins = {"server": inputs.SERVERS, "packages": inputs.PACKAGES, "grader": inputs.GRADERS}
        monkeypatch.setitem(pins[damage], "standard" if damage == "server" else "amd64", "a" * 64)
    with pytest.raises(ValueError):
        inputs.load(archive, runtime)


def test_builder_rejects_changed_installer_and_bad_arch(tmp_path, monkeypatch):
    monkeypatch.setattr(kit.template, "build", lambda: b"modified")
    with pytest.raises(ValueError):
        kit.build()
    with pytest.raises(ValueError):
        kit.runtime(tmp_path, "../amd64")
