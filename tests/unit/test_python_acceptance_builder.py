"""Offline construction and execution of an institution test runner with a fixture launcher."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import tarfile
from types import SimpleNamespace
import zipfile

import pytest

tomllib = pytest.importorskip("tomllib")
ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/build_python_acceptance.py"
builder = SimpleNamespace(**runpy.run_path(str(SCRIPT)))


@pytest.fixture
def fixture(tmp_path):
    root = tmp_path.resolve() / "source"
    for name in builder.QA_FILES + (builder.LAUNCHER,):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"print({name!r})\n".encode())
    (root / "uv.lock").write_bytes((ROOT / "uv.lock").read_bytes())
    (root / "scripts/build_python_acceptance.py").write_bytes(SCRIPT.read_bytes())
    (root / "tests/isolated/synthetic.json").write_bytes(b"never ship credentials")
    return root


def test_offline_runner_is_reproducible_and_runs_outside_the_checkout(fixture):
    root = fixture
    first, second = (root.parent / "out" / name for name in ("one.pyz", "two.pyz"))
    result = subprocess.check_output([sys.executable, "-IB", root / "scripts/build_python_acceptance.py",
                                      "--output", first], cwd=root.parent)
    receipt = json.loads(result)
    for path in root.rglob("*.py"):
        os.utime(path, (1_700_000_000, 1_700_000_000))
    builder.build(second, root=root)
    assert first.read_bytes() == second.read_bytes()
    assert receipt["archive"] == str(first)
    assert receipt["sha256"] == hashlib.sha256(first.read_bytes()).hexdigest()
    assert subprocess.check_output([sys.executable, "-IB", first], cwd=root.parent).strip() == builder.LAUNCHER.encode()
    with zipfile.ZipFile(first) as archive:
        names = {"__main__.py", "qa-requirements.txt", "scripts/demo_python_class.py"}
        names.update(f"tests/isolated/{name}.py" for name in (
            "conftest", "test_python_institution_install", "classroom_https", "recovered_python_class",
            "test_python_https_classroom", "python_class_load", "institution_handover", "institution_case_review",
            "institution_capacity", "institution_capacity_export", "institution_web_capacity",
            "test_institution_semester_upgrade", "python_web_classroom"))
        assert receipt["files"] == len(names)
        assert archive.namelist() == sorted(names)
        for entry in archive.infolist():
            assert stat.S_ISREG(entry.external_attr >> 16)
            if entry.filename.endswith(".py"):
                src = builder.LAUNCHER if entry.filename == "__main__.py" else entry.filename
                assert archive.read(entry) == (root / src).read_bytes()
        requirements = archive.read("qa-requirements.txt")
        assert receipt["requirements_sha256"] == hashlib.sha256(requirements).hexdigest()
        packages = tomllib.loads((root / "uv.lock").read_text())["package"]
        names = {"iniconfig", "packaging", "pluggy", "pygments", "pytest"}
        pins = [f"{p['name']}=={p['version']} --hash={p['wheels'][0]['hash']}"
                for p in packages if p["name"] in names]
        assert len(pins) == 5 and requirements.decode().splitlines() == sorted(pins)


@pytest.mark.skipif(os.name != "posix" or sys.version_info[:2] != (3, 12),
                    reason="The institution runner targets POSIX Python 3.12")
def test_real_runner_loads_classroom_and_handover_without_checkout_helpers(tmp_path):
    """Exercise the same extraction layout as the installation QA virtual environment."""
    stage = tmp_path.resolve()
    runner = stage / "check-python-institution.pyz"
    builder.build(runner)
    qa = runpy.run_path(str(runner))
    kit = stage / "kit.tar.gz"
    with tarfile.open(kit, "w:gz") as archive:
        for script in sorted((ROOT / "scripts/deploy").glob("*.py")):
            archive.add(script, f"{qa['ROOT']}/source/scripts/deploy/{script.name}")
    source = qa["unpack"](kit, runner, stage)
    # Only the server package is provided by the host. Run in isolated mode
    # so a missing classroom helper cannot be found via PYTHONPATH or cwd.
    subprocess.run([sys.executable, "-IB", "-c", """
import runpy
import sys
from pathlib import Path

sys.path[:0] = [str(Path("tests/isolated").resolve()), sys.argv[1]]
from institution_handover import run_trial
from institution_web_capacity import exercise_web_capacity
from python_web_classroom import rehearse
from test_institution_semester_upgrade import test_semester_schedule_round_trip
from recovered_python_class import TrialClass, read_handover, write_handover

demo = runpy.run_path("scripts/demo_python_class.py")
assert callable(demo["seed_members"])
sample = TrialClass("owner", "seed", 1, "password", "course", "assignment", "s1", "x", "s2", "y")
path = Path("synthetic.json")
write_handover(sample, path)
assert read_handover(path) == sample and not path.exists()
""", str(ROOT / "src")], cwd=source, check=True, timeout=30)


@pytest.mark.parametrize("member", [builder.LAUNCHER, "uv.lock", "scripts/demo_python_class.py",
                                    "tests/isolated", "output", "dangling", "parent"])
def test_symlinks_are_refused(fixture, member):
    output = fixture.parent / "out.pyz"
    if member == "parent":
        link, target = fixture.parent / "link", fixture.parent / "target"
        target.mkdir()
        output = link / output.name
    elif member in {"output", "dangling"}:
        link, target = output, fixture.parent / "target"
        if member == "output":
            target.write_bytes(b"keep")
    else:
        link = fixture / member
        target = link.rename(fixture.parent / "target")
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except PermissionError:
        if os.name == "nt":
            pytest.skip("Windows test host cannot create symbolic links")
        raise
    with pytest.raises(ValueError):
        builder.build(output, root=fixture)
    assert link.is_symlink()
    if member == "output":
        assert target.read_bytes() == b"keep"
    else:
        assert not output.exists()


def test_existing_output_and_incomplete_runner_are_never_replaced(fixture):
    existing = fixture.parent / "existing.pyz"
    existing.write_bytes(b"keep")
    with pytest.raises(ValueError, match="new"):
        builder.build(existing, root=fixture)
    assert existing.read_bytes() == b"keep"
    (fixture / "tests/isolated/institution_handover.py").unlink()
    with pytest.raises(FileNotFoundError):
        builder.build(fixture.parent / "missing.pyz", root=fixture)
    assert not (fixture.parent / "missing.pyz").exists()


@pytest.mark.parametrize("damage", ["missing", "duplicate", "unsupported", "sdist_only", "bad_hash"])
def test_missing_or_ambiguous_wheel_pins_stop_the_build(fixture, damage):
    lock = fixture / "uv.lock"
    chunks = lock.read_text().split("[[package]]")
    index, = [n for n, chunk in enumerate(chunks) if chunk.strip().startswith('name = "pytest"')]
    if damage == "missing":
        chunks.pop(index)
    elif damage == "duplicate":
        chunks.append(chunks[index])
    elif damage == "unsupported":
        chunks[index] = chunks[index].replace("8.", "9.")
    elif damage == "sdist_only":
        chunks[index] = chunks[index].replace("-py3-none-any.whl", ".tar.gz")
    else:
        chunks[index] = chunks[index].replace("sha256:", "bad:")
    lock.write_text("[[package]]".join(chunks))
    output = fixture.parent / "failed.pyz"
    with pytest.raises(ValueError, match="pytest"):
        builder.build(output, root=fixture)
    assert not output.exists()


def test_issued_qa3_preserves_approved_install_check_and_never_masks_unknown_edits():
    path = "tests/isolated/test_python_institution_install.py"
    live = (ROOT / path).read_bytes()
    assert b"with _running_installation(run, source):" in live
    issued = builder.issued_files(ROOT)
    assert hashlib.sha256(builder._archive(issued)).hexdigest() == builder._REVIEWED
    assert b"_running_installation" not in issued[path]
    assert builder._issued_install_test(issued[path]) == issued[path]
    unreviewed = live + b"\n# unreviewed\n"
    assert builder._issued_install_test(unreviewed) == unreviewed
