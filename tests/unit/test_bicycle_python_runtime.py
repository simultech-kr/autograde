"""Exercise the movable Python packaging contract without running any binary."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import bicycle_python_runtime as runtime
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Apple Silicon staging uses POSIX permissions")


def _command(name, field):
    return f"Load command 1\n          cmd LC_{name}\n      cmdsize 48\n         {field} (offset 24)\n"


_BUILD = "Load command 0\n          cmd LC_BUILD_VERSION\n    minos 13.5\n"


@pytest.mark.parametrize(("name", "field"), [
    ("RPATH", "path /opt/homebrew"),
    ("RPATH", "path @executable_path/../../elsewhere"),
    ("LOAD_DYLIB", "name /usr/lib/../../outside.dylib"),
    ("LOAD_WEAK_DYLIB", "name @rpath/unknown.so"),
    ("LOAD_DYLINKER", "name /usr/local/bin/loader"),
    ("LOAD_DYLIB", "name /Users/test/private.dylib"),
    ("LOAD_DYLIB", "missing name"),
])
def test_external_native_paths_are_rejected(name, field):
    with pytest.raises(ValueError, match="외부 경로"):
        runtime._check_load_commands(_BUILD + _command(name, field), 1)


def test_native_ids_are_distinct_from_imported_libraries():
    good = (_BUILD + _command("ID_DYLIB", "name @rpath/example.so")
            + _command("LOAD_DYLIB", "name /usr/lib/libSystem.B.dylib")
            + _command("LOAD_DYLINKER", "name /usr/lib/dyld")
            + _command("RPATH", "path @loader_path/../.."))
    runtime._check_load_commands(good, 1)
    with pytest.raises(ValueError, match="arm64"):
        runtime._check_load_commands(good, 2)


@pytest.fixture
def bundle(monkeypatch, tmp_path):
    dest = tmp_path.resolve() / "Python 실습"
    py = runtime.cpython
    files = [
        (py.RUNTIME + py.EXE, b"synthetic interpreter", True),
        (py.RUNTIME + py.LIB + "stdlib.py", b"standard library", False),
        (py.NOTICES + "licenses/LICENSE.cpython.txt", b"NOTICE", False),
    ]
    monkeypatch.setattr(py, "files", lambda archive: iter(files))
    monkeypatch.setattr(py, "TREE_SHA256", py.tree_digest(
        {name: [sha256(raw).hexdigest(), flag] for name, raw, flag in files}))
    monkeypatch.setattr(runtime.shutil, "which", lambda name: "/test/uv")
    monkeypatch.setattr(runtime, "NODE_SHA256", sha256(b"synthetic node").hexdigest())

    def command(argv, **kwargs):
        assert "PYTHONPATH" not in kwargs["env"]
        if "--version" in argv:
            return "uv 0.10.9"
        assert {"--offline", "--no-config", "--no-python-downloads", "--locked", "--no-cache"} <= set(argv)
        return b"locked server dependencies"

    def packages(work, source, offline_zip):
        assert (source / "release/server-requirements.txt").read_bytes() == b"locked server dependencies"
        node = work / "python-packages" / runtime.deps.NODE
        node.parent.mkdir(parents=True)
        node.write_bytes(b"synthetic node")
        node.with_name("LICENSE").write_text("test notices")

    def probe(folder):
        assert folder.name == "이동 확인" and not dest.exists()
        assert (folder / runtime.EXE).read_bytes() == b"synthetic interpreter"
        assert (folder / runtime.NODE).read_bytes() == b"synthetic node"

    monkeypatch.setattr(runtime.subprocess, "check_output", command)
    monkeypatch.setattr(runtime.deps, "stage", packages)
    monkeypatch.setattr(runtime, "_native", lambda root: 2)
    monkeypatch.setattr(runtime, "probe", probe)
    return dest, files


def test_notice_retention_and_relocation_before_publish(bundle):
    dest, _ = bundle
    report = runtime.stage(dest)
    assert report["native_files_checked"] == 2
    assert (dest / "bin/python3").stat().st_mode & 0o777 == 0o700
    assert not (dest / "bin/python3").is_symlink()
    assert not (dest / "bin/python3.12").exists()
    assert (dest / runtime.NODE).with_name("LICENSE").read_text() == "test notices"
    notices = dest / runtime.NOTICE
    assert (notices / "licenses/LICENSE.cpython.txt").read_bytes() == b"NOTICE"
    data = (notices / "runtime.json").read_text()
    assert json.loads(data) == report and str(dest.parent) not in data
    assert list(dest.parent.iterdir()) == [dest]


@pytest.mark.parametrize("fault", ["interpreter", "driver", "probe", "native", "invalid_member"])
def test_setup_error_never_leaves_a_partial_runtime(bundle, monkeypatch, fault):
    dest, files = bundle

    def failure(_):
        raise ValueError("synthetic failure")

    if fault == "interpreter":
        files.pop()
    elif fault == "driver":
        monkeypatch.setattr(runtime, "NODE_SHA256", "0" * 64)
    elif fault == "invalid_member":
        files.append((runtime.NOTICE + "../outside", b"not allowed", False))
    else:
        monkeypatch.setattr(runtime, "probe" if fault == "probe" else "_native", failure)
    with pytest.raises(ValueError):
        runtime.stage(dest)
    assert not list(dest.parent.iterdir())


def test_existing_or_symlink_destination_is_untouched(tmp_path):
    parent = tmp_path.resolve()
    existing = parent / "file"
    existing.write_bytes(b"keep")
    dangling = parent / "broken"
    dangling.symlink_to(parent / "missing")
    alias = parent / "alias"
    alias.symlink_to(parent)
    for path in (parent, existing, dangling, alias / "new"):
        with pytest.raises(ValueError):
            runtime.stage(path)
    assert existing.read_bytes() == b"keep"
    assert not (parent / "new").exists()
