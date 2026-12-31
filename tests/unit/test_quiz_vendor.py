"""Private recovery requires only reviewed inputs and never replaces a checkout."""
from argparse import Namespace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_quiz_vendor as build, build_workbook_institution as workbook
from scripts import verify_quiz_vendor as verify


def digest(blob):
    return sha256(blob).hexdigest()


def package(tmp_path, monkeypatch, parts=None):
    folder = tmp_path.resolve() / "source"
    folder.mkdir()
    parts = parts or {"source.bundle": b"fake bundle", "scripts/worker.py": b"reviewed"}
    contents = dict(schema=1, version=verify.VERSION, trial=True, production_approved=False,
                    files={path: digest(data) for path, data in parts.items()}, versions={verify.VERSION: {}})
    (folder / "CONTENTS.json").write_bytes(json.dumps(contents).encode())
    monkeypatch.setattr(verify, "INDEX_PIN", digest((folder / "CONTENTS.json").read_bytes()))
    for name, data in parts.items():
        if not Path(name).is_absolute() and ".." not in Path(name).parts:
            path = folder / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
    return folder


def test_ignores_unlisted_siblings_and_python_startup_files(monkeypatch, tmp_path):
    folder = package(tmp_path, monkeypatch)
    for name in ("secrets.csv", "sitecustomize.py", "scripts/__init__.py"):
        (folder / name).write_bytes(b"must not ship")
    target = folder.parent / "staged"
    data = verify.stage(folder, target)
    assert {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()} == {
        "CONTENTS.json", "source.bundle", "scripts/worker.py"}
    assert len(data["files"]) == 2
    for key in ("GIT_DIR", "NODE_OPTIONS", "PYTHONPATH", "UV_INDEX_URL", "PIP_INDEX_URL", "HTTPS_PROXY"):
        monkeypatch.setenv(key, "secret")
    assert "secret" not in verify.environment(target).values()


@pytest.mark.parametrize("bad", ["index", "script", "bundle", "symlink", "hardlink", "parent", "missing"])
def test_mutation_aborts_before_running_code(monkeypatch, tmp_path, bad):
    folder = package(tmp_path, monkeypatch)
    helper = folder / "scripts/worker.py"
    outside = folder.parent / "external"
    if bad == "index":
        (folder / "CONTENTS.json").write_bytes(b"{}")
    if bad == "script":
        helper.write_bytes(b"other")
    if bad == "bundle":
        (folder / "source.bundle").write_bytes(b"other")
    if bad == "symlink":
        helper.rename(outside)
        helper.symlink_to(outside)
    if bad == "hardlink":
        outside.hardlink_to(helper)
    if bad == "parent":
        helper.parent.rename(outside)
        helper.parent.symlink_to(outside)
    if bad == "missing":
        helper.unlink()
    with pytest.raises((ValueError, FileNotFoundError)):
        verify.stage(folder, folder.parent / "staged")


@pytest.mark.parametrize("path", ["../out", "nested/../../oops", "/tmp/other-input"])
def test_reviewed_paths_must_be_local(monkeypatch, tmp_path, path):
    folder = package(tmp_path, monkeypatch, {path: b"payload"})
    with pytest.raises(ValueError):
        verify.stage(folder, folder.parent / "target")


def test_relative_and_linked_siblings(monkeypatch, tmp_path):
    base = tmp_path.resolve()
    folder = base / "복구 도구"
    folder.mkdir()
    monkeypatch.chdir(folder)
    assert verify.absolute(Path("../새 결과")) == base / "새 결과"
    (base / "linked").symlink_to(folder)
    with pytest.raises(ValueError):
        verify.absolute(Path("../linked/../새 결과"))


def test_compare_does_not_accept_mixed_server_editions(tmp_path):
    base = tmp_path.resolve()
    files = {"google": digest(b"g"), "standard": digest(b"s")}
    for name in files:
        (base / name).write_bytes(name[:1].encode())
    assert verify.compare(base, files) == files
    (base / "google").write_bytes(b"s")
    with pytest.raises(ValueError, match="google"):
        verify.compare(base, files)


def test_recovery_and_issuance_cannot_silently_skip_install(tmp_path):
    for extra in (dict(wheels=tmp_path), dict(wheels=None, extra_smoke=lambda: None)):
        with pytest.raises(ValueError, match="설치 검증"):
            workbook._package(None, None, None, tmp_path, None, version=verify.VERSION, parent=None,
                              intro="", verify=None, reproduce_only=True, **extra)


def test_publish_refuses_an_existing_destination_and_preserves_its_contents(tmp_path):
    base = tmp_path.resolve()
    source, dest = base / "source", base / "existing"
    for path, text in ((source, "new"), (dest, "saved")):
        path.mkdir()
        (path / "file").write_text(text)
    with pytest.raises(FileExistsError):
        verify.publish(source, dest)
    assert (dest / "file").read_text() == "saved"
    assert (source / "file").read_text() == "new"


@pytest.mark.parametrize("option", ["wheelhouse", "npm_cache", "version", "checkout"])
def test_conflicting_options_fail_before_staging(tmp_path, monkeypatch, option):
    root = tmp_path.resolve()
    args = Namespace(check=option in ("npm_cache", "wheelhouse"), checkout=None, rebuild=None,
                     wheelhouse=None, npm_cache=None, compare=None,
                     version=verify.VERSION)
    if option == "version":
        args.version, args.compare = "R10.49.42", root
    else:
        setattr(args, option, root / "cache")
    monkeypatch.setattr(verify, "stage", lambda *a: pytest.fail("unexpected staging"))
    with pytest.raises(ValueError):
        verify.run(args, root)


def test_recovery_archive_recreates_all_entries_from_new_inputs(tmp_path):
    issued = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", build.HERE.parents[1] / "output")).absolute()
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (issued / "Autograde-Private-Recovery-41-42").is_dir():
        pytest.skip("Private previous source kit is required")
    if sys.version_info[:2] != (3, 12):
        pytest.skip("This reference kit requires CPython 3.12")
    base = tmp_path.resolve()
    result = build.build(issued, base / "private")
    source = base / build.NAME
    archive = base / "private" / result["archive"]
    assert digest(archive.read_bytes()) == result["sha256"]
    with ZipFile(archive) as package:
        assert len(package.namelist()) == len(set(package.namelist())) == 50
        assert not any(path.endswith((".zip", ".tar.gz", ".sqlite", ".env", ".csv")) for path in package.namelist())
        package.extractall(base)
    index = json.loads((source / "CONTENTS.json").read_bytes())
    assert index["products"] == build.PRODUCTS and len(index["products"]) == 7
    assert list(index["versions"]) == list(build.history.VERSIONS)
    assert not set(index["files"].values()).intersection(index["products"].values())

    def cli(*args, ok=True):
        proc = subprocess.run([sys.executable, "-ISB", "verify.py", *args], cwd=source, capture_output=True, timeout=90)
        record = json.loads(proc.stdout)
        assert (proc.returncode == 0) == ok and record["ok"] == ok, record
        return record

    assert cli("--checkout", "../review-44")["repository"]["files"] == 461
    cli("--checkout", "../review-44", ok=False)
    assert cli("--check", "--version", "R10.49.41")["repository"]["files"] == 458
    assert cli("--compare", issued)["products"] == build.PRODUCTS
    (source / "scripts/quiz_vendor_rebuild.py").write_text("raise Exception()")
    cli("--rebuild", "../failed", ok=False)
    assert not (base / "failed").exists()
