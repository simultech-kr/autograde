from hashlib import sha256
from pathlib import Path
import runpy
from shutil import copyfile
import subprocess
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
tool = runpy.run_path(str(ROOT / "scripts/build_python_upgrade_tool.py"))
build = tool["build"]
FILES = {"scripts/deploy/" + stem + ".py" for stem in (
    "deploy", "deployment_config", "supervisor", "upgrade_backup", "upgrade_compatibility", "upgrade_release")}


def test_archive_is_reproducible_and_usable_without_checkout_or_site_packages(tmp_path):
    first = tmp_path / "a.zip"
    second = tmp_path / "b.zip"
    assert build(first) == build(second) == sha256(first.read_bytes()).hexdigest()
    snapshot = first.read_bytes()
    unpacked = tmp_path / "clean"
    with ZipFile(first) as archive:
        assert sorted(archive.namelist()) == sorted(FILES | {"README.md", "SHA256SUMS"})
        lines = archive.read("SHA256SUMS").decode().splitlines()
        assert lines == [f"{sha256(archive.read(path)).hexdigest()}  {path}" for path in sorted(FILES | {"README.md"})]
        assert b"rollback-plan" in archive.read("README.md")
        assert b"tests/isolated" not in archive.read("README.md")
        assert b"](../" not in archive.read("README.md")
        assert b"previous-restored" in archive.read("README.md")
        for path in FILES:
            assert (ROOT / path).read_bytes() == archive.read(path)
        archive.extractall(unpacked)
    result = subprocess.run([sys.executable, "-ESB", "scripts/deploy/deploy.py", "--help"],
                            cwd=unpacked, capture_output=True, check=True)
    assert all(cmd in result.stdout for cmd in (b"upgrade-plan", b"rollback-plan", b"recover-upgrade"))
    with pytest.raises(ValueError):
        build(first)
    assert first.read_bytes() == snapshot


def test_new_build_ignores_runtime_state_and_refuses_linked_sources(tmp_path, monkeypatch):
    monkeypatch.setitem(build.__globals__, "ROOT", tmp_path)
    for name in FILES | {tool["GUIDE"]}:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        copyfile(ROOT / name, path)
    (tmp_path / "scripts/deploy/deployment.json").write_bytes(b"not for export")
    output = tmp_path / "normal.zip"
    build(output)
    with ZipFile(output) as bundle:
        assert len(bundle.namelist()) == 8
    path = tmp_path / "scripts/deploy/upgrade_compatibility.py"
    path.unlink()
    path.hardlink_to(tmp_path / "scripts/deploy/deployment.json")
    with pytest.raises(ValueError, match="원본"):
        build(tmp_path / "linked.zip")
    assert not (tmp_path / "linked.zip").exists()
