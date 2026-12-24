"""Exercise a fake source tree only. No live package, servers or signing keys."""
from hashlib import sha256
import os
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import sys
import zipfile

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build_recovery_trial.py"
SOURCES = ("restore_classroom_trial.py", "render_recovery_trial.py", "prepare_python_install_cache.py",
           "classroom_trial.py", "check_python_institution.py", "tests/isolated/semester_recovery.py",
           "tests/isolated/recovery_session.py")
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Recovery rehearsal targets macOS and Ubuntu")


@pytest.fixture()
def project(tmp_path):
    root = tmp_path.resolve() / "모의 서버"
    tools = root / "scripts"
    tools.mkdir(parents=True)
    (root / "tests/isolated").mkdir(parents=True)
    shutil.copyfile(SCRIPT, tools / SCRIPT.name)
    for name in SOURCES:
        path = root / name if name.startswith("tests/") else tools / name
        path.write_bytes(b"def main():\n    print('fixture')\n    return 17\n" if name == SOURCES[0]
                         else f"# {name}\n".encode())
    (tools / "signing.key").write_bytes(b"never include this private input")
    (root / "tests/isolated/extra.py").write_bytes(b"raise AssertionError()")
    return root, runpy.run_path(str(tools / SCRIPT.name))["build"]


def test_reproducible_fixed_file_set_and_isolated_entrypoint(project):
    root, build = project
    output = root / "Autograde-Recovery.pyz"
    digest = build(output)
    assert output.stat().st_mode & 0o777 == 0o600
    assert output.stat().st_nlink == 1 and sha256(output.read_bytes()).hexdigest() == digest
    with zipfile.ZipFile(output) as z:
        assert z.namelist() == sorted(("__main__.py", *SOURCES))
        for info in z.infolist():
            assert info.create_system == 3 and info.external_attr >> 16 == stat.S_IFREG | 0o600
            assert info.date_time == (1980, 1, 1, 0, 0, 0) and info.compress_type == zipfile.ZIP_STORED
            if info.filename != "__main__.py":
                base = root if info.filename.startswith("tests/") else root / "scripts"
                assert z.read(info) == (base / info.filename).read_bytes()
    source = root / "scripts/restore_classroom_trial.py"
    source.chmod(0o755)
    os.utime(source, (1, 1))
    second = root / "another.pyz"
    cli = subprocess.run([sys.executable, "-IB", root / "scripts" / SCRIPT.name, "--output", second],
                         cwd=root.parent, capture_output=True, timeout=10, check=True)
    assert cli.stdout.decode().strip() == digest and second.read_bytes() == output.read_bytes()
    shutil.rmtree(root / "scripts")
    shutil.rmtree(root / "tests")
    result = subprocess.run([sys.executable, "-IB", output], cwd=root.parent, capture_output=True, timeout=10)
    assert result.returncode == 17 and result.stdout.strip() == b"fixture"


@pytest.mark.parametrize("invalid", ("missing", "empty", "syntax", "directory", "symlink", "hardlink", "parent"))
def test_reject_unusable_or_linked_input_before_publication(project, invalid):
    root, build = project
    path = root / "tests/isolated/semester_recovery.py"
    if invalid == "parent":
        path.parent.rename(root / "other")
        path.parent.symlink_to(root / "other", target_is_directory=True)
    else:
        path.unlink()
        if invalid == "empty":
            path.write_bytes(b" ")
        elif invalid == "syntax":
            path.write_bytes(b"if :")
        elif invalid == "directory":
            path.mkdir()
        elif invalid == "symlink":
            path.symlink_to(root / "scripts/classroom_trial.py")
        elif invalid == "hardlink":
            path.hardlink_to(root / "scripts/classroom_trial.py")
    output = root / "recovery.pyz"
    with pytest.raises((ValueError, SyntaxError)):
        build(output)
    assert not output.exists()


@pytest.mark.parametrize("invalid", ("exists", "wrong-extension", "broken-link", "link-parent", "missing-parent"))
def test_only_a_new_explicit_file_in_a_real_directory_is_written(project, invalid):
    root, build = project
    keep = root / "keep.pyz"
    keep.write_bytes(b"do not touch")
    target = root / "other.pyz"
    if invalid == "exists":
        target = keep
    elif invalid == "wrong-extension":
        target = root / "not-a-zip.py"
    elif invalid == "broken-link":
        target.symlink_to(root / "absent.pyz")
    else:
        target = root / "alias/other.pyz"
        if invalid == "link-parent":
            target.parent.symlink_to(root, target_is_directory=True)
    before = set(root.iterdir())
    with pytest.raises(ValueError):
        build(target)
    assert set(root.iterdir()) == before and keep.read_bytes() == b"do not touch"


def test_racing_writer_keeps_its_file_and_staging_is_removed(project, monkeypatch):
    root, build = project
    output = root / "race.pyz"
    original = os.link

    def concurrent_create(src, dst):
        output.write_bytes(b"other process")
        original(src, dst)

    monkeypatch.setattr(os, "link", concurrent_create)
    before = set(root.iterdir())
    with pytest.raises(FileExistsError):
        build(output)
    assert set(root.iterdir()) == before | {output} and output.read_bytes() == b"other process"
