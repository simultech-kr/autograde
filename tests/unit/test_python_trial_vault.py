"""Verify the private recovery transfer, provenance, and fail-closed checks."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Private reconstruction uses macOS or Linux", allow_module_level=True)

from scripts import build_trial_vault as build, verify_trial_vault as verify


def test_exact_allowlist_excludes_databases_and_credentials():
    inventory = build.inputs()
    assert len(inventory["extras"]) == 35 and len(inventory["runtime"]) == 10
    for name in inventory["extras"]:
        assert name.endswith((".py", ".md", ".js", ".css", ".json", ".html"))
        assert not any(word in name for word in (".local", "secret", "roster", "credentials"))
    assert set(build.CHANGES) == {
        "web/src/features/student/client.ts", "web/src/features/student/PracticeDraftPanel.tsx",
        "web/tests/student-client-retry.test.ts", "web/tests/practice-editor.test.ts",
        "config/nginx-autograde-portal.conf.example",
    }


def test_only_selected_inputs_can_enter_package(tmp_path):
    folder = tmp_path.resolve()
    (folder / "secret.env").write_text("DO NOT SHIP")
    code = folder / "release.py"
    code.write_bytes(b"reviewed")
    pins = {code.name: verify.sha(b"reviewed")}
    assert build.selected(folder, pins) == {"release.py": b"reviewed"}
    code.write_bytes(b"changed")
    with pytest.raises(ValueError):
        build.selected(folder, pins)


@pytest.mark.parametrize("name", build.CATALOG_RECIPES)
def test_historical_builder_restores_only_pinned_recipes_in_memory(tmp_path, name):
    folder = tmp_path.resolve()
    copy = folder / name
    copy.parent.mkdir(parents=True)
    current = (build.ROOT / name).read_bytes()
    copy.write_bytes(current)
    pins = {name: build.inputs()["extras"][name]}
    prior = build.selected(folder, pins, historical_recipes=True)
    assert verify.sha(prior[name]) == pins[name]
    assert copy.read_bytes() == current
    copy.write_bytes(prior[name])
    assert build.selected(folder, pins, historical_recipes=True) == prior
    copy.write_bytes(current + b"\n")
    with pytest.raises(ValueError):
        build.selected(folder, pins, historical_recipes=True)


def artifact(commit, modified, approved=False, payload=b"payload"):
    metadata = dict(source_commit=commit, modified=modified, trial=True, production_approved=approved)
    files = {"source/source.py": payload,
             "RELEASE.json": (json.dumps(metadata, indent=2) + "\n").encode()}
    files["SHA256SUMS"] = verify.checksums(files)
    return verify.pack(files)


def test_original_reconstructed_only_if_whole_archive_matches():
    original = artifact(verify.BASE, True)
    clean = artifact("new", False)
    recovered, report = verify.reconstruct(clean, "new", verify.sha(original))
    assert recovered == original and recovered != clean
    assert report["clean_receipt"]["modified"] is False
    assert report["clean_receipt"]["source_commit"] == "new"
    assert report["clean_sha256"] == verify.sha(clean)
    assert report["identical_to_issued"]


@pytest.mark.parametrize("bad", [
    artifact(verify.BASE, True), artifact("wrong", False), artifact("new", True),
    artifact("new", False, True), artifact("new", False, payload=b"unreviewed"),
    artifact("new", False) + b"hidden",
])
def test_never_convert_an_arbitrary_server_to_an_issued_release(bad):
    with pytest.raises(ValueError):
        verify.reconstruct(bad, "new", verify.sha(artifact(verify.BASE, True)))


@pytest.mark.parametrize("mode", ["changed", "symlink", "hardlink", "index", "helper"])
def test_payload_checks_precede_any_tool_execution(tmp_path, monkeypatch, mode):
    root = tmp_path.resolve()
    marker = root / "must-not-exist"
    script = f'open({str(marker)!r},"w").close()'.encode()
    helper = root / "python_trial_history.py"
    helper.write_bytes(script)
    target = root / "source.bundle"
    target.write_bytes(b"test")
    pins = {helper.name: verify.sha(script), target.name: verify.sha(b"test")}
    index = dict(schema=1, trial=True, production_approved=False, versions=dict.fromkeys(verify.VERSIONS),
                 files=pins)
    header = root / "CONTENTS.json"
    header.write_bytes(json.dumps(index).encode())
    monkeypatch.setattr(verify, "INDEX_PIN", verify.sha(header.read_bytes()))
    if mode == "changed":
        target.write_bytes(b"evil")
    elif mode == "helper":
        helper.write_bytes(script + b"\n")
    elif mode == "index":
        header.write_bytes(b"{}")
    elif mode == "symlink":
        target.rename(root / "outside")
        target.symlink_to(root / "outside")
    else:
        (root / "alias").hardlink_to(target)
    with pytest.raises(ValueError):
        verify.load_package(root)
    assert not marker.exists()


def test_bundle_and_head_match_all_issued_files(tmp_path):
    folder = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", build.ROOT.parent / "output")).absolute()
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not all([
        (folder / "Autograde-Python-Setup-R10.49.42.zip").is_file(), shutil.which("git"),
        (build.ROOT / "build/python-class-demo/python-browser-r10/runtime/pyodide-0.27.7.tgz").is_file(),
        (build.ROOT / ".cache/python-institution-build" / build.engine.SETUP).is_file(),
    ]):
        pytest.skip("Requires private historical kits and verified build tools")
    tmp = tmp_path.resolve()
    dest = tmp / "internal only"
    digest = build.build(folder, build.ROOT / "build/python-class-demo/python-browser-r10/runtime",
                         build.ROOT / ".cache/python-institution-build", dest)
    zip_path = dest / (build.NAME + ".zip")
    assert digest == verify.sha(zip_path.read_bytes())
    with ZipFile(zip_path) as package:
        assert not any(n.endswith((".tar.gz", ".zip", ".sqlite3", ".local", ".pem", ".key"))
                       or "school_autograde-" in n for n in package.namelist())
    kit = dest / build.NAME
    cmd = [sys.executable, "-ISB", kit / "verify.py"]
    repo = tmp / "복구 저장소"
    for release in build.RELEASES:
        subprocess.run([*cmd, "--checkout", repo, "--version", release.version], check=True)
        src = folder / ("Autograde-Python-Institution-" + release.version) / "server"
        files, _ = build.engine.reviewed_sources(src, release)
        commit, tree = build.engine.git_tree(repo, files, release)
        comparison = build.engine.compare(files, tree, commit)
        assert comparison["all_release_inputs_match"] and comparison["counts"]["matched"] == 422
        assert subprocess.run([*cmd, "--checkout", repo]).returncode == 1
        repo.rename(tmp / release.version)
    (kit / "runtime/pyodide-LICENSE.txt").write_text("altered")
    assert subprocess.run([*cmd, "--rebuild", repo]).returncode == 1
    assert not repo.exists()
