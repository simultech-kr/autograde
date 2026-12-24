"""Fail closed before emitting instructor evidence on partial or unrelated runs."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import stat
from types import SimpleNamespace
import zipfile

import pytest


TRIAL = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/ide/check-python-teacher-trial.py"))
TrialError = TRIAL["TrialError"]


def sample(tmp_path, issue=None):
    kit = tmp_path / "copy.zip"
    contents = {name: b"fixture" for name in TRIAL["KIT_PATHS"]}
    manifest = {name: hashlib.sha256(contents["server/" + name]).hexdigest() for name in TRIAL["KIT_INPUTS"]}
    if issue == "manifest":
        manifest.pop(TRIAL["WHEEL"])
    contents["server/KIT-SHA256.json"] = json.dumps(manifest).encode()
    if issue == "unexpected":
        contents["../outside"] = b"unexpected"
    if issue == "wheel":
        contents["server/" + TRIAL["WHEEL"]] = b"another wheel"
    with zipfile.ZipFile(kit, "w") as archive:
        for name, data in contents.items():
            item = zipfile.ZipInfo(name)
            mode = stat.S_IFREG | (0o700 if name.endswith(".command") else 0o600)
            if name == "server/scripts/author-python.command":
                if issue == "symlink":
                    mode = stat.S_IFLNK | 0o777
                if issue == "nonexec":
                    mode = stat.S_IFREG | 0o600
            item.external_attr = mode << 16
            archive.writestr(item, data)
    digest = hashlib.sha256(kit.read_bytes()).hexdigest()
    return kit, ("0" * 64 if issue == "digest" else digest)


def test_trial_only_extracts_the_verified_normal_kit(tmp_path):
    kit, sha = sample(tmp_path)
    dest = tmp_path / "fresh"
    assert TRIAL["unpack"](kit, sha, dest) == 10
    assert (dest / "server/scripts/teach-python.command").is_file()
    assert not (dest / "server/.venv").exists()


@pytest.mark.parametrize("issue", ["manifest", "unexpected", "wheel", "digest", "symlink", "nonexec"])
def test_damaged_kit_rejected_before_installation(tmp_path, issue):
    kit, sha = sample(tmp_path, issue)
    dest = tmp_path / "fresh"
    with pytest.raises(TrialError):
        TRIAL["unpack"](kit, sha, dest)
    assert not dest.exists()


def test_backup_success_alone_is_not_revival_denial():
    milestones = [TRIAL[key] for key in ("EXPORT", "RESTORED", "RESUMED", "DENIED")]
    TRIAL["restore_results"]("\n".join(milestones))
    for index in range(len(milestones)):
        with pytest.raises(TrialError):
            TRIAL["restore_results"]("\n".join(milestones[:index] + milestones[index + 1:]))
    with pytest.raises(TrialError):
        TRIAL["restore_results"]("\n".join(reversed(milestones)))


def test_rejects_remote_socket_before_any_docker_command(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "tcp://example.invalid:2376")
    with pytest.raises(TrialError, match="remote Docker"):
        TRIAL["local_environment"](tmp_path, "example.invalid/grader@sha256:" + "a" * 64)


@pytest.mark.skipif(os.name != "posix" or os.sys.version_info[:2] != (3, 12), reason="QA Python 3.12 on POSIX")
def test_exception_cannot_publish_or_print_private_child_output(tmp_path, monkeypatch):
    kit, digest = sample(tmp_path)
    output = tmp_path / "receipt.json"
    args = SimpleNamespace(kit=kit, sha256=digest, output=output, image="unused")

    def fail(*_):
        raise RuntimeError("DO_NOT_DISCLOSE")

    monkeypatch.setitem(TRIAL["verify"].__globals__, "local_environment", fail)
    with pytest.raises(TrialError) as info:
        TRIAL["verify"](args)
    assert "DO_NOT_DISCLOSE" not in str(info.value)
    assert not output.exists()
    output.write_bytes(b"earlier proof")
    with pytest.raises(TrialError, match="new output"):
        TRIAL["verify"](args)
    assert output.read_bytes() == b"earlier proof"
