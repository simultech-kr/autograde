"""Use both real installer generations to check interruption handling without starting a server."""
import ast
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The installation inspector requires POSIX descriptors", allow_module_level=True)

from scripts import build_deadlines_inspect as kit
from test_gradebook_site import _replace, _snapshot
from test_portal_inspect_media import _snapshot_install, PRIVATE

ZIP = "68b89a3032fc43ed306c101bb0e08ef47c87fb20a62ab3acc4f1983fa6b1da71"
DEPLOY = "scripts/deploy/deploy.py"
HELPERS = {"_service_config", "_check_build_tree"}


@pytest.fixture(scope="module")
def tool():
    with TemporaryDirectory(prefix="ag-new-install-") as tmp:
        folder = Path(tmp).resolve() / kit.FOLDER
        result = kit.build(folder)
        assert result == kit.build(folder, check=True)
        assert result["verified"] and result["production_approved"] is False
        assert result["zip_sha256"] == ZIP and result["cli_sha256"] == kit.PIN
        archive = folder.with_suffix(".zip")
        assert sha256(archive.read_bytes()).hexdigest() == ZIP
        with ZipFile(archive) as package:
            assert sorted(package.namelist()) == sorted(kit.FOLDER + "/" + name for name in kit.files())
            for name in kit.files():
                assert package.read(kit.FOLDER + "/" + name) == (folder / name).read_bytes()
        yield folder / kit.COMMAND
    assert not os.path.lexists(tmp)


def test_instructions_distinguish_interrupted_install_and_upgrade(tool):
    guide = (tool.parent / "START-HERE.md").read_text()
    help_text = subprocess.check_output([sys.executable, "-ISB", tool, "inspect", "--help"], text=True)
    for version in (kit.PREVIOUS, kit.VERSION):
        assert "release=" + version in guide and version in help_text
    for older in (kit.prior.original.previous.RELEASE, kit.prior.original.current.VERSION):
        assert older not in guide and older not in help_text
    assert "스키마 29로 이전한 DB는 구판으로 열 수 없습니다" in guide
    assert "record_mismatch" in guide and "recover-upgrade" in guide and "edition=google" in guide
    for block in guide.split("```bash")[1:]:
        code = block.partition("```")[0]
        assert "rollback" not in code and "recover-upgrade" not in code
        subprocess.run(["/bin/bash", "-n"], input=code, text=True, check=True)


def _functions(raw):
    text = raw.decode()
    return {node.name: ast.get_source_segment(text, node) for node in ast.parse(text).body
            if isinstance(node, ast.FunctionDef) and node.name in HELPERS}


@pytest.mark.parametrize("release", [kit.prior.release, kit.release], ids=["history", "deadlines"])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_inspect_interrupted_install_from_verified_media(tool, release, edition):
    # The installation profile must fit the OS path limit for a Unix socket.
    with TemporaryDirectory(prefix="ag-", dir=Path("/tmp").resolve()) as tmp:
        home = Path(tmp)
        source, root, profile, state = _snapshot_install(home, release, edition)
        version = release.COMMITS[2][:12]
        manifest = state["source_manifest"]
        assert sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest() == kit.manifests()[version][edition]
        encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
        assert kit.release.RELEASES[sha256(encoded).hexdigest()] == (edition, 2 if release is kit.release else 1)
        # Read the two installer helpers as text. A pin for the full new
        # deploy.py alone would not establish compatibility with the prior one.
        deployed = (source / DEPLOY).read_bytes()
        assert sha256(deployed).hexdigest() == (kit.DEPLOY_PIN if release is kit.release
                                                 else kit.prior.original.PINS[DEPLOY])
        with ZipFile(BytesIO(tool.read_bytes())) as cli:
            policy = _functions(cli.read("_policy.py"))
        assert set(policy) == HELPERS and policy == _functions(deployed)

        def inspect(code, selected=version, variant=edition):
            before = _snapshot(home)
            proc = subprocess.run([sys.executable, "-ISB", tool, "inspect", "--source", source,
                                   "--profile", profile, "--release", selected, "--expect", variant, "--json"],
                                  stdin=subprocess.DEVNULL, cwd=source, capture_output=True, timeout=30)
            assert _snapshot(home) == before
            assert not proc.stderr and PRIVATE not in proc.stdout and os.fsencode(home) not in proc.stdout
            row = json.loads(proc.stdout)
            assert (row["release"], row["edition"], row["code"]) == (selected, variant, code)
            assert row["ok"] is (code == "check_prerequisites")
            assert proc.returncode == (0 if row["ok"] else 1)
            assert row["started"] is row["modified"] is row["production_approved"] is False

        inspect("check_prerequisites")
        inspect("record_mismatch", selected=kit.PREVIOUS if release is kit.release else kit.VERSION)
        inspect("record_mismatch", variant="standard" if edition == "google" else "google")
        module = "student_deadlines.py" if release is kit.release else "operations_history.py"
        for tree, reason in ((source, "source"), (root / "source", "snapshot")):
            with _replace(tree / "src/autograde" / module, PRIVATE):
                inspect(reason)
        for status, code in (("restore-pending", "restore"), ("installed", "installed")):
            with _replace(root / "installation.json", json.dumps(dict(state, status=status)).encode()):
                inspect(code)
        (root / "data/gradebook").write_bytes(PRIVATE)
        inspect("data")
        (root / "run/upgrade.json").write_text("{}")
        inspect("upgrade")
    assert not os.path.lexists(tmp)


def test_bad_install_log_does_not_echo_private_fields(tool):
    proc = subprocess.run([sys.executable, "-ISB", tool, "diagnose", "--json"],
                          input=PRIVATE + b"\nnpm error ENOSPC\n", capture_output=True, check=True, timeout=10)
    assert not proc.stderr and PRIVATE not in proc.stdout
    row = json.loads(proc.stdout)
    assert row["code"] == "no_space" and row["modified"] is row["started"] is row["production_approved"] is False


@pytest.mark.parametrize("pin", ["DEPLOY_PIN", "MANIFEST_PIN", "PIN"])
def test_release_mismatch_never_publishes(tmp_path, monkeypatch, pin):
    folder = tmp_path.resolve() / kit.FOLDER
    previous = dict(kit.prior.original.PINS)
    monkeypatch.setattr(kit, pin, "0" * 64)
    with pytest.raises(ValueError):
        kit.build(folder)
    assert not folder.exists() and not folder.with_suffix(".zip").exists()
    assert kit.prior.original.PINS == previous


def test_changed_folder_and_archive_are_preserved(tmp_path):
    folder = tmp_path.resolve() / kit.FOLDER
    kit.build(folder)
    for path in (folder / kit.COMMAND, folder / "START-HERE.md", folder.with_suffix(".zip")):
        with _replace(path, PRIVATE):
            for check in (True, False):
                with pytest.raises((ValueError, FileExistsError)):
                    kit.build(folder, check=check)
                assert path.read_bytes() == PRIVATE
