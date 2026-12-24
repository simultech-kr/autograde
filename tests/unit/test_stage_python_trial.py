"""Tiny, fully inspectable release. No IDE execution, extraction of installers, or Docker."""
from datetime import date
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from test_python_evaluation_profile import source, trial as samples


SCRIPT = samples.HERE / "stage-python-trial.py"
SPEC = importlib.util.spec_from_file_location("stage_trial", SCRIPT)
stage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage)
trial = stage.trial
BASE = "d" * 40
IMAGE = "example.org/test/python@sha256:" + "c" * 64


def reseal(release, *, omit=None):
    hashes = {path.relative_to(release).as_posix(): stage.sha(path.read_bytes())
              for path in release.rglob("*") if path.is_file() and path != release / "SHA256SUMS"
              and (trial.LINUX not in path.parts or path.name in ("SHA256SUMS", Path(trial.TAR).name))}
    if omit:
        del hashes[omit]
    raw = stage.sums(hashes)
    (release / "SHA256SUMS").write_bytes(raw)
    return stage.sha(raw)


def dump(path, payload):
    path.write_text(json.dumps(payload, sort_keys=True) + "\n")


@pytest.fixture
def release(source, tmp_path, monkeypatch):
    # Reuse the archive-level inspector's synthetic VSIX, real notice inventory
    # and Mac/Linux candidates. Turn only their layout into the release layout.
    monkeypatch.setattr(trial, "RUNTIME", samples.RUNTIME)
    root = tmp_path / "release"
    qa = root / stage.MAC
    qa.mkdir(parents=True)
    (root / "teacher").mkdir()
    for key in (trial.KIT, trial.MAC_ZIP, trial.VSIX):
        shutil.copyfile(source / key, root / stage.SOURCES[key])
    shutil.copytree(source / trial.LINUX, root / trial.LINUX)
    receipt = json.loads((source / trial.RECEIPT).read_bytes())
    when = date.today().isoformat()
    dump(root / stage.TEACHER, dict(kit_sha256=receipt["packages"][trial.KIT],
                                   kit_members_verified=len(trial.KIT_FILES),
                                   image=IMAGE, tested_on=when, kit=receipt["kit"]))
    mac = receipt["mac_graphical"]
    del mac["gui_submission_version"]
    dump(root / stage.GRAPHICAL, dict(mac, archiveSha256=receipt["packages"][trial.MAC_ZIP]))
    dump(root / stage.ROTATION, dict(receipt["mac_seat_rotation"], fresh_claims=4, saved_versions_each=2,
                                    duplicate_launch_blocked=True, cold_material_downloads=4, export_preserved=True))
    shutil.copyfile(source / trial.ARCHIVE_LOG, qa / trial.ARCHIVE_LOG)
    lines = (source / trial.SEAT_LOG).read_text().splitlines(keepends=True)
    (qa / trial.SEAT_LOG).write_text("".join(lines[-3:]))
    linux = receipt["ubuntu_container"]
    linux["result"].update(feedback=["main.py:1:8", "main.py:3"], practiceExamples=True)
    linux.update(client="Ubuntu 24.04.5 LTS Docker amd64", image=IMAGE, ubuntuImage="sha256:" + "3" * 64,
                 date=when, readyChecks=3, launch="x11",
                 synthetic=True, deployment_ready=False, installation="fresh-and-recheck",
                 portScope="loopback-fixture", httpRequests=22, classroomSha256=receipt["packages"][stage.LINUX_SUMS])
    dump(root / stage.UBUNTU, linux)
    reseal(root)
    return root


def test_stage_matches_inspector_and_only_copies_requested_inventory(release, tmp_path):
    dst = tmp_path / "evaluation"
    pin = reseal(release)
    before = {file: file.read_bytes() for file in release.rglob("*") if file.is_file()}
    result = stage.stage(release, dst, pin, BASE)
    assert result["valid"] and not result["deployment_ready"] and not result["evidence_verified"]
    assert result["receipt_sha256"] == stage.sha((dst / trial.RECEIPT).read_bytes())
    check = trial.evaluate(dst, receipt_sha256=result["receipt_sha256"], verify=True)
    assert check["valid"] and not check["deployment_ready"]
    receipt = json.loads((dst / trial.RECEIPT).read_bytes())
    assert receipt["base_commit"] == BASE and receipt["source_manifest_sha256"] == pin
    assert receipt["scope"] == stage.SCOPE and receipt["image"] == IMAGE
    assert receipt["source_evidence_sha256"] == {p: stage.sha((release / p).read_bytes()) for p in stage.EVIDENCE}
    assert set(receipt["packages"]) == trial.PACKAGES
    assert (dst / "materials/starter.zip").read_bytes() == b"sample"
    assert not (dst / trial.MAC_ZIP).samefile(release / stage.SOURCES[trial.MAC_ZIP])
    assert all(file.read_bytes() == content for file, content in before.items())
    with pytest.raises(trial.InvalidTrial, match="new output"):
        stage.stage(release, dst, pin, BASE)
    again = stage.stage(release, tmp_path / "again", pin, BASE)
    assert again == result


@pytest.mark.parametrize("name", [*stage.EVIDENCE, *stage.SOURCES.values(), trial.LINUX + "/check-linux-workbench.mjs"])
def test_modified_input_never_publishes(name, release, tmp_path):
    pin = reseal(release)
    with (release / name).open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(trial.InvalidTrial, match="SHA-256"):
        stage.stage(release, tmp_path / "failed", pin, BASE)
    assert not (tmp_path / "failed").exists()
    assert not list(tmp_path.glob(".python-evaluation-*"))


@pytest.mark.parametrize("name,field,bad", [
    (stage.GRAPHICAL, "archiveSha256", "1" * 64),
    (stage.GRAPHICAL, "workspace_trust_control", 1),
    (stage.ROTATION, "export_preserved", False),
    (stage.ROTATION, "extension", "0.0.1"),
    (stage.TEACHER, "kit_sha256", "1" * 64),
    (stage.TEACHER, "kit_members_verified", False),
    (stage.TEACHER, "tested_on", "2001-01-01"),
    (stage.UBUNTU, "image", "example.org/test/linux@sha256:" + "1" * 64),
    (stage.UBUNTU, "classroomSha256", "2" * 64),
    (stage.UBUNTU, "deployment_ready", True),
    (stage.UBUNTU, "httpRequests", True),
    (stage.UBUNTU, "result", {"scores": [60, 100]}),
    (stage.UBUNTU, "notes", "unexpected"),
])
def test_disagreeing_reports_even_with_new_manifest_fail_closed(name, field, bad, release, tmp_path):
    path = release / name
    data = json.loads(path.read_bytes())
    data[field] = bad
    dump(path, data)
    with pytest.raises(trial.InvalidTrial):
        stage.stage(release, tmp_path / "failed", reseal(release), BASE)
    assert not (tmp_path / "failed").exists()
    assert not list(tmp_path.glob(".python-evaluation-*"))


def test_missing_and_duplicate_manifest_pins(release, tmp_path):
    dest = tmp_path / "bad"
    with pytest.raises(trial.InvalidTrial, match="missing package"):
        stage.stage(release, dest, reseal(release, omit=stage.ROTATION), BASE)
    sums = release / "SHA256SUMS"
    duplicate = sums.read_bytes() * 2
    sums.write_bytes(duplicate)
    with pytest.raises(trial.InvalidTrial, match="duplicate"):
        stage.stage(release, dest, stage.sha(duplicate), BASE)
    with pytest.raises(trial.InvalidTrial, match="SHA-256"):
        stage.stage(release, dest, "1" * 64, BASE)
    assert not dest.exists()


def test_exclusive_directory_publication_even_if_target_appears_after_check(tmp_path):
    staged = tmp_path / "proposed"
    dest = tmp_path / "already-exists"
    staged.mkdir()
    dest.mkdir()
    (staged / "proof").write_bytes(b"valid")
    with pytest.raises(FileExistsError):
        stage.publish(staged, dest)
    assert not any(dest.iterdir()) and (staged / "proof").read_bytes() == b"valid"


def test_cli_uses_no_defaults_for_sources_and_never_exposes_input(release, tmp_path, capsys):
    result = subprocess.run([sys.executable, "-I", "-B", SCRIPT, "--help"],
                            cwd=tmp_path, check=True, capture_output=True)
    assert b"--manifest-sha256" in result.stdout and b"--base-commit" in result.stdout
    (release / stage.TEACHER).write_text("not-a-real-secret")
    assert stage.main(["--release", str(release), "--output", str(tmp_path / "failed"),
                       "--manifest-sha256", reseal(release), "--base-commit", BASE]) == 1
    output = capsys.readouterr().out
    assert not json.loads(output)["valid"] and "not-a-real-secret" not in output
