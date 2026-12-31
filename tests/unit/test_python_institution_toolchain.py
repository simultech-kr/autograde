"""The institution kit must build with just the approved build wheel, not user state."""
import hashlib
import os
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build_python_institution.py"


@pytest.fixture
def kit(monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    return SimpleNamespace(**runpy.run_path(str(SCRIPT)))


@pytest.fixture
def folders(tmp_path):
    root = tmp_path.resolve() / "강의 자료"
    tools, scratch = root / "공용 빌드 도구", root / "새 빌드"
    tools.mkdir(parents=True)
    scratch.mkdir()
    (scratch / "build").mkdir()
    return tools, scratch


@pytest.mark.parametrize("bad", ["missing", "symlink", "changed", "oversize"])
def test_unapproved_tools_never_reach_uv(kit, folders, monkeypatch, bad):
    tools, scratch = folders
    wheel = tools / kit.SETUPTOOLS_WHEEL
    if bad == "symlink":
        target = tools / "unapproved.whl"
        target.write_bytes(b"other")
        try:
            wheel.symlink_to(target)
        except PermissionError:
            if os.name == "nt":
                pytest.skip("Test user cannot create links")
            raise
    elif bad != "missing":
        wheel.write_bytes(b"changed" if bad == "changed" else bytes((1 << 20) + 1))
    pattern = "--build-tools" if bad in ("missing", "symlink") else "Expected SHA-256"
    with pytest.raises(ValueError, match=pattern):
        kit.stage_build_tools(scratch, tools)
    assert not (scratch / "build-tools").exists()


def test_only_one_pinned_wheel_is_staged(kit, folders, monkeypatch):
    tools, scratch = folders
    assert kit.SETUPTOOLS_WHEEL == "setuptools-84.2.1-py3-none-any.whl"
    assert kit.SETUPTOOLS_SHA256 == "ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2"
    wheel = tools / kit.SETUPTOOLS_WHEEL
    wheel.write_bytes(b"valid fixture")
    (tools / "private.csv").write_text("DO-NOT-COPY")
    (tools / "setuptools-100.0-py3-none-any.whl").write_bytes(b"other")
    pin = hashlib.sha256(wheel.read_bytes()).hexdigest()
    monkeypatch.setitem(kit.stage_build_tools.__globals__, "SETUPTOOLS_SHA256", pin)
    staged, lock = kit.stage_build_tools(scratch, tools)
    wheel.write_bytes(b"modified afterwards")
    assert [item.name for item in staged.iterdir()] == [kit.SETUPTOOLS_WHEEL]
    assert (staged / kit.SETUPTOOLS_WHEEL).read_bytes() == b"valid fixture"
    assert lock.read_text().splitlines() == [f"setuptools==84.2.1 --hash=sha256:{pin}"]


@pytest.mark.parametrize("fault", ["uv", "generator", "export", "missing-google", None, "google"])
def test_build_and_export_do_not_inherit_credentials_or_caches(kit, folders, monkeypatch, fault):
    tools, scratch = folders
    source = scratch / "build"
    (tools / kit.SETUPTOOLS_WHEEL).write_bytes(b"fixture")
    monkeypatch.setitem(kit.stage_build_tools.__globals__, "SETUPTOOLS_SHA256", hashlib.sha256(b"fixture").hexdigest())
    monkeypatch.setitem(kit.build_artifacts.__globals__, "sys",
                        SimpleNamespace(version_info=(3, 12), executable=sys.executable))
    for name in ("UV_INDEX_URL", "UV_CACHE_DIR", "UV_NO_VERIFY_HASHES", "PIP_CONFIG_FILE",
                 "PYTHONPATH", "APP_TOKEN", "HOME", "PYTHONHOME", "SETUPTOOLS_SCM_PRETEND_VERSION"):
        monkeypatch.setenv(name, "PRIVATE-FIXTURE")
    monkeypatch.setattr(kit.shutil, "which", lambda name: sys.executable)
    calls = []

    def run(cmd, *, cwd, env, **kwargs):
        calls.append(cmd[1])
        assert cwd == source
        assert "PRIVATE-FIXTURE" not in env.values()
        assert Path(env["HOME"]).parent == scratch and Path(env["TMPDIR"]).parent == scratch
        assert env["SOURCE_DATE_EPOCH"] == "946684800"
        if cmd[1] == "--version":
            return "uv 0.10.90" if fault == "uv" else "uv 0.10.9 (test build)"
        assert set(("--offline", "--no-python-downloads", "--no-config", "--no-cache")) <= set(cmd)
        assert cmd[cmd.index("--python") + 1] == sys.executable
        if cmd[1] == "export":
            assert "--locked" in cmd
            assert ("google" in cmd) == (fault in {"google", "missing-google"})
            if fault == "google":
                return b"uvicorn==1 --hash=sha256:abc\ngoogle-auth==2 --hash=sha256:abc\nrequests==2 --hash=sha256:abc"
            return b"bad" if fault == "export" else b"uvicorn==1 --hash=sha256:abc"
        assert cmd[1] == "build" and "--require-hashes" in cmd and "--no-index" in cmd
        for flag in ("--find-links", "--build-constraints"):
            value = cmd[cmd.index(flag) + 1]
            assert " " not in value and (source / value).resolve().parent == scratch
        out = Path(cmd[cmd.index("--out-dir") + 1])
        out.mkdir()
        tool = "different" if fault == "generator" else "setuptools (84.2.1)"
        with zipfile.ZipFile(out / "server.whl", "x") as archive:
            archive.writestr("server.dist-info/WHEEL", f"Generator: {tool}\n")

    monkeypatch.setattr(subprocess, "check_output", run)
    monkeypatch.setattr(subprocess, "run", run)
    if fault == "missing-google":
        with pytest.raises(ValueError, match="Google runtime dependencies"):
            kit.build_artifacts(source, scratch, tools, with_google=True)
    elif fault and fault != "google":
        errors = dict(uv="reviewed uv", generator="wheel generator", export="locked server dependencies")
        with pytest.raises(ValueError, match=errors[fault]):
            kit.build_artifacts(source, scratch, tools)
        expected = dict(uv=1, generator=2, export=3)
        assert len(calls) == expected[fault]
    else:
        wheel, exported = kit.build_artifacts(source, scratch, tools, with_google=fault == 'google')
        assert wheel.name == "server.whl" and exported.startswith(b"uvicorn==")
        assert calls == ["--version", "build", "export"]
