"""Protect the previous offline kit and the reviewed updater's distribution boundary."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The classroom server requires POSIX", allow_module_level=True)

from scripts import build_login_update as kit
from scripts import build_progress_update as builder
from scripts.portal_update import login_release as release, progress_release as prior


def test_distinct_offline_kits_rebuild_without_replacing_existing_files(tmp_path):
    parent = tmp_path.resolve()
    first = parent / "받은 파일"
    second = parent / "rebuilt"
    kit.build(first)
    cmd = [sys.executable, "-ISB", builder.ROOT / "scripts/build_login_update.py", "--output", second]
    result = subprocess.run(cmd, capture_output=True, check=True)
    assert result.stdout.decode() == kit.PIN + "  " + kit.NAME + "\n"
    assert subprocess.run(cmd, capture_output=True).returncode != 0
    published = kit.files()
    assert set(published) == {"START.html", "SHA256SUMS", kit.NAME}
    assert not (second.stat().st_mode & 0o077)
    for folder in (first, second):
        assert {f.name: f.read_bytes() for f in folder.iterdir()} == published
        assert all(not (f.stat().st_mode & 0o077) for f in folder.iterdir())
    assert sha256(builder.package()).hexdigest() == "b70eb666cfea9c9ee5da92ab626c4b5eda841932f9e8d9c4f2f764e8728f4283"
    assert sha256(published[kit.NAME]).hexdigest() == kit.PIN
    with ZipFile(io.BytesIO(published[kit.NAME])) as archive:
        assert all(key.endswith(".py") for key in archive.namelist())
        assert not any(prior.COMMITS[1][:12].encode() in archive.read(k) for k in archive.namelist())
        assert archive.read("progress_release.py") == Path(release.__file__).read_bytes()


def test_unapproved_generator_input_cannot_write_into_existing_class(tmp_path):
    parent = tmp_path.resolve()
    target = parent / "installation"
    target.mkdir()
    (target / kit.NAME).write_bytes(b"original")
    alias = parent / "alias"
    alias.symlink_to(target, target_is_directory=True)
    with pytest.raises(FileExistsError):
        kit.build(target)
    with pytest.raises(ValueError):
        kit.build(alias / "kit")
    assert [(p.name, p.read_bytes()) for p in target.iterdir()] == [(kit.NAME, b"original")]


@pytest.mark.parametrize("key", ["PAYLOADS", "EXAMPLES", "INSTALLERS"])
def test_reject_modified_predecessor(monkeypatch, key):
    monkeypatch.setitem(getattr(release, key), ("google", 1), "a" * 64)
    with pytest.raises(ValueError, match="직전 설치판"):
        builder.package(release)


def test_cannot_reverse_or_relabel_transition(monkeypatch):
    monkeypatch.setattr(release, "TRANSITION", release.REVERSE)
    with pytest.raises(ValueError, match="갱신·복귀"):
        kit.package()


def test_reject_an_unreviewed_program_before_creating_output(tmp_path, monkeypatch):
    target = tmp_path.resolve() / "unverified"
    monkeypatch.setattr(kit.builder, "package", lambda _: b"not the approved updater")
    with pytest.raises(ValueError, match="검증된 버전"):
        kit.build(target)
    assert not target.exists()


def test_cli_declines_non_installation_or_unpaired_backup(tmp_path):
    home = tmp_path.resolve()
    tool = home / kit.NAME
    tool.write_bytes(kit.package())
    campus = home / "teacher"
    campus.mkdir()
    original = b"unmodified"
    (campus / "student.work").write_bytes(original)
    cmd = [sys.executable, "-ISB", tool, "--root", campus, "--installer", home / "missing.zip"]
    for action in (["upgrade-plan"], ["upgrade", "--backup", home / "missing"], ["rollback"], ["recover-upgrade"]):
        result = subprocess.run([*cmd, *action], capture_output=True)
        assert result.returncode != 0 and not result.stdout and not json.loads(result.stderr)["ok"]
    assert list(campus.iterdir()) == [campus / "student.work"]
    assert (campus / "student.work").read_bytes() == original
