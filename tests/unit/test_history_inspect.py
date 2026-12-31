"""Verify the new-installation helper without executing any delivered server code."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest

if os.name != "posix":
    pytest.skip("The installer checks POSIX ownership.", allow_module_level=True)

from scripts import build_history_inspect as kit, build_portal_inspect as old
from scripts.portal_update import operations_history_release as history, readiness_release as readiness
from test_gradebook_site import _replace, _snapshot
from test_portal_inspect_media import _snapshot_install, PRIVATE

ZIP_PIN = "1f453b3df0e41e119031275e12ac09f802f367535757f8bc0616d0ec742d1d6c"


@pytest.fixture(scope="module")
def tool():
    with TemporaryDirectory(prefix="ag-inspect-") as tmp:
        folder = Path(tmp).resolve() / kit.FOLDER
        result = kit.build(folder)
        assert result == kit.build(folder, check=True)
        assert result["release"] == kit.VERSION and result["zip_sha256"] == ZIP_PIN
        assert result["cli_sha256"] == kit.PIN and result["production_approved"] is False
        media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", kit.ROOT.parent / "output"))
        actual = media.resolve() / kit.FOLDER
        if actual.exists() or actual.with_suffix(".zip").exists():
            assert kit.build(actual, check=True) == result
            folder = actual
        yield folder / kit.COMMAND
    assert not os.path.lexists(tmp)


def test_frozen_tool_and_help_do_not_share_policy(tool):
    previous = old.files()
    current = kit.files()
    assert old.files() == previous
    assert current[kit.COMMAND] == tool.read_bytes() != previous[kit.COMMAND]
    help_text = (tool.parent / "START-HERE.md").read_text()
    assert "release=" + kit.VERSION in help_text and "release=" + kit.PREVIOUS in help_text
    assert old.previous.RELEASE not in help_text and "record_mismatch" in help_text
    for block in help_text.split("```bash")[1:]:
        subprocess.run(["bash", "-n"], input=block.partition("```")[0], text=True, check=True)
    output = subprocess.check_output([sys.executable, "-ISB", tool, "inspect", "--help"], text=True)
    assert kit.VERSION in output and kit.PREVIOUS in output and old.previous.RELEASE not in output
    assert kit.manifests()[kit.PREVIOUS] == old.current.MANIFESTS


def test_changed_input_never_creates_output(tmp_path, monkeypatch):
    target = tmp_path.resolve() / kit.FOLDER
    copy = tmp_path.resolve() / "manifests.json"
    copy.write_bytes(kit.RECORD.read_bytes() + b" ")
    monkeypatch.setattr(kit, "RECORD", copy)
    with pytest.raises(ValueError):
        kit.build(target)
    assert not target.exists() and not target.with_suffix(".zip").exists()


def test_existing_and_changed_bundle_never_overwritten(tmp_path):
    target = tmp_path.resolve() / kit.FOLDER
    kit.build(target)
    archive = target.with_suffix(".zip")
    with _replace(archive, b"changed"):
        for check in (True, False):
            with pytest.raises(ValueError):
                kit.build(target, check=check)
            assert archive.read_bytes() == b"changed"
    with _replace(target / "START-HERE.md", b"changed"):
        with pytest.raises(ValueError):
            kit.build(target, check=True)


@pytest.mark.parametrize("release", [readiness, history], ids=["readiness", "history"])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_readonly_interrupted_source_pairs(tool, release, edition):
    # The profile paths must fit in a local Unix-domain socket address.
    with TemporaryDirectory(prefix="ag-", dir=Path("/tmp").resolve()) as tmp:
        home = Path(tmp)
        source, root, profile, record = _snapshot_install(home, release, edition)
        version = release.COMMITS[2][:12]
        canonical = sha256(json.dumps(record["source_manifest"], sort_keys=True).encode()).hexdigest()
        assert canonical == kit.manifests()[version][edition]

        def inspect(code, *, selected=version, variant=edition):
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
        inspect("record_mismatch", selected=kit.PREVIOUS if release is history else kit.VERSION)
        inspect("profile" if json.loads(profile.read_bytes())["google_client_enabled"] else "record_mismatch",
                variant="standard" if edition == "google" else "google")
        program = "src/autograde/operations_history.py" if release is history else "src/autograde/operations.py"
        for file, reason in ((source / program, "source"), (root / "source" / program, "snapshot")):
            with _replace(file, PRIVATE):
                inspect(reason)
        with _replace(root / "installation.json", json.dumps(dict(record, status="installed")).encode()):
            inspect("installed")
        (root / "data/gradebook").write_bytes(PRIVATE)
        inspect("data")
        (root / "run/upgrade.json").write_text("{}")
        inspect("upgrade")
    assert not os.path.lexists(tmp)


def test_npm_diagnostic_keeps_local_data_private(tool):
    proc = subprocess.run([sys.executable, "-ISB", tool, "diagnose", "--json"],
                          input=PRIVATE + b"\nnpm error ENOSPC\n", capture_output=True, check=True, timeout=10)
    assert not proc.stderr and PRIVATE not in proc.stdout
    record = json.loads(proc.stdout)
    assert record["code"] == "no_space"
    assert record["started"] is record["modified"] is record["production_approved"] is False
