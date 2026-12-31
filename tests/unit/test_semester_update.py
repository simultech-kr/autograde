"""Guard the actual operator tools and their offline comparison of synthetic grades."""
from hashlib import sha256
from pathlib import Path
import json
import os
import runpy
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_classroom_update as builder, classroom_semester_policy as policy
from scripts.semester_restore_cli import GUARD_SHA, SERVER_SHA
from test_restore_students_publications import COURSE, STUDENT, _grades, portal
from autograde.course_gradebook import CourseGradebook
from autograde.deployment_backup import create_snapshot
from autograde.platform_state import PlatformStateStore

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT.parent / "output/Autograde-Python-Institution-R10.49.37/server"


def test_policy_registrations_match_issued_and_no_implicit_downgrades(tmp_path):
    kit = tmp_path.resolve() / "kit"
    builder.install_tool(kit, target=37)
    cli = runpy.run_path(str(kit / "maintain.py"))
    assert cli["SEMESTER"] == policy.SEMESTER and cli["SEMESTER"]["standard"] == SERVER_SHA
    assert set(cli["MANIFESTS"].values()) == set(policy.PAYLOADS) == {
        (edition, v) for edition in ("standard", "google") for v in range(32, 38)}
    assert len(set(policy.PAYLOADS.values())) == len(cli["MANIFESTS"]) == 12
    assert sha256((kit / "scripts/restore_students.py").read_bytes()).hexdigest() == GUARD_SHA
    for member, pin in cli["TOOLS"].items():
        assert sha256((kit / "scripts/deploy" / member).read_bytes()).hexdigest() == pin
    for start in range(32, 37):
        assert policy.transition(start) == f"semester-r10.49.{start}-r10.49.37"
        cli["check_route"](start, 37, "upgrade-plan", False)
        cli["check_route"](start, 37, "upgrade", True)
        with pytest.raises(ValueError, match="--backup"):
            cli["check_route"](start, 37, "upgrade", False)
    cli["check_route"](37, 37, "upgrade", False)
    for start in (True, "36", 36.0, 31, 37, 38):
        with pytest.raises(ValueError):
            policy.transition(start)
    for start, end in ((31, 37), (38, 37), (37, 36)):
        with pytest.raises(ValueError):
            cli["check_route"](start, end, "upgrade", True)
    with pytest.raises(ValueError, match="복귀 불가"):
        cli["check_route"](37, 37, "rollback-plan", True)


@pytest.fixture(scope="module")
def release(tmp_path_factory):
    if not SERVER.is_dir():
        pytest.skip("Needs the two reviewed R10.49.37 institution archives")
    directory = tmp_path_factory.mktemp("semester-operator").resolve()
    first, other = directory / "first.zip", directory / "other.zip"
    assert builder.build(SERVER, first, target=37) == builder.build(SERVER, other, target=37)
    assert first.read_bytes() == other.read_bytes()
    with pytest.raises(ValueError):
        builder.build(SERVER, first, target=37)
    kit = directory / "kit"
    with ZipFile(first) as files:
        assert all((i.external_attr >> 16) == 0o100600 for i in files.infolist())
        records = dict(line.split("  ", 1)[::-1] for line in files.read("SHA256SUMS").decode().splitlines())
        assert set(records) == set(files.namelist()) - {"SHA256SUMS"}
        for path, digest in records.items():
            assert digest == sha256(files.read(path)).hexdigest()
        files.extractall(kit)
    return kit


def test_restore_cli_retains_first_publication_and_blocks_old_backup(release, portal):
    if sys.version_info[:2] != (3, 12) or not hasattr(os, "geteuid") or os.geteuid() == 0:
        pytest.skip("Operator command requires an unprivileged Python 3.12 installation")
    paths, state, credential, backups = portal
    old = create_snapshot(paths, backups)
    _grades(CourseGradebook(state), 87)
    fresh = create_snapshot(paths, backups)
    reference = paths.root.rename(paths.root.with_name("preserved"))
    original = sha256((reference / "state.sqlite3").read_bytes()).digest()

    def check(snapshot, action, success):
        cmd = [sys.executable, "-IB", release / "restore-checked.py", action, snapshot["archive"],
               "--sha256", snapshot["sha256"], "--compare-data-root", reference]
        if action == "restore":
            cmd.extend(("--target", paths.root))
        result = subprocess.run(cmd, cwd=backups, capture_output=True, timeout=30)
        assert result.returncode == (0 if success else 1), result.stderr
        assert STUDENT.encode() not in result.stdout and not result.stderr
        reply = json.loads(result.stdout)
        assert reply["ok"] is success
        assert sha256((reference / "state.sqlite3").read_bytes()).digest() == original
        return reply

    for action in ("rehearse-restore", "restore"):
        assert check(old, action, False)["error"] == "student_publication_mismatch"
        assert not paths.root.exists()
    assert check(fresh, "rehearse-restore", True)["result"]["restored"] is False
    assert not paths.root.exists()
    assert check(fresh, "restore", True)["result"]["restored"] is True
    book = CourseGradebook(PlatformStateStore(paths.database)).student_view(COURSE, credential)
    assert book["items"][0]["value"] == 87


@pytest.mark.parametrize("member", ["scripts/restore_students.py", "server/standard.tar.gz"])
def test_restore_tool_refuses_changed_guard_or_archive(release, tmp_path, member):
    cli = runpy.run_path(str(release / "restore-checked.py"))
    kit, stage = tmp_path.resolve() / "kit", tmp_path.resolve() / "stage"
    for path in ("scripts/restore_students.py", "server/standard.tar.gz"):
        (kit / path).parent.mkdir(parents=True, exist_ok=True)
        (kit / path).write_bytes(b"altered" if path == member else (release / path).read_bytes())
    with pytest.raises(ValueError):
        cli["prepare"](kit, stage)
    assert not stage.exists()
