"""Verify the .49 → .50 updater separately from the live TLS installation trial.

The archive and compatibility checks use original release files. Crash tests
use real filesystem transactions, locks and a populated SQLite database, but
substitute package builds, runtime probes and backup evidence. No listeners.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import shutil
import sqlite3
import sys
import tarfile
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("Institution maintenance runs on POSIX, including Ubuntu WSL2", allow_module_level=True)

import test_fast_update_recovery as recovery
from scripts import build_portal_update as pack
from scripts.portal_update import lab_release, ux_release

KITS = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", pack.ROOT.parent / "output")).resolve()
EDITIONS = ("standard", "google")
ARCHIVE = "Autograde-Portal-Update-R10.49.50.zip"
TRANSITION = "portal-r10.49.49-r10.49.50"


def test_generated_updater_limits_version_and_requires_backup(tmp_path):
    builder = pack.TARGETS["R10.49.50"]
    assert (builder.start, builder.end, builder.release, builder.guide.ARCHIVE) == (49, 50, ux_release, ARCHIVE)
    directory = tmp_path.resolve() / "tool"
    builder.install_tool(directory)
    tool = runpy.run_path(str(directory / "maintain.py"))
    classroom = runpy.run_path(str(directory / "classroom.py"))
    assert classroom["PREVIOUS"] == "R10.49.49" and classroom["CURRENT"] == "R10.49.50"
    assert classroom["TRANSITION"] == TRANSITION == ux_release.TRANSITION
    assert classroom["PINNED"]["maintain.py"] == sha256((directory / "maintain.py").read_bytes()).hexdigest()
    assert tool["TARGET"] == ux_release.ARCHIVES
    assert tool["MANIFESTS"] == ux_release.RELEASES
    assert set(ux_release.RELEASES.values()) == set(ux_release.PAYLOADS) == {
        (edition, version) for edition in EDITIONS for version in (49, 50)
    }
    for manifest, pair in lab_release.RELEASES.items():
        if pair[1] == 49:
            assert ux_release.RELEASES[manifest] == pair
            assert ux_release.PAYLOADS[pair] == lab_release.PAYLOADS[pair]
        else:
            assert manifest not in ux_release.RELEASES
    route = tool["check_route"]
    for source, target in [(48, 50), (51, 50), (49, 49), (50, 49), ("49", 50), (49, 50.0), (True, 50)]:
        with pytest.raises(ValueError):
            route(source, target, "upgrade", True)
    with pytest.raises(ValueError, match="backup"):
        route(49, 50, "upgrade", False)
    with pytest.raises(ValueError):
        route(50, 50, "rollback-plan", True)
    route(49, 50, "upgrade-plan", False)
    route(49, 50, "upgrade", True)
    route(50, 50, "upgrade", False)


@pytest.fixture(scope="module")
def issued(tmp_path_factory):
    """Pin operator bytes before extracting anything; never use a live installation."""
    previous = KITS / "Autograde-Portal-R10.49.49"
    target = KITS / "Autograde-Portal-R10.49.50"
    review = KITS / "Autograde-Portal-UX50-Review"
    if not target.exists() and review.is_dir():
        target = review
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (previous.is_dir() and target.is_dir()):
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the directory containing .49 and .50 operator kits")
    work = tmp_path_factory.mktemp("ux-releases").resolve()
    kit, output = work / "kit", work / ARCHIVE
    builder = pack.TARGETS["R10.49.50"]
    pin = builder.build(target, output, operators=True)
    assert sha256(output.read_bytes()).hexdigest() == pin
    if target != review:
        assert output.read_bytes() == (target / ARCHIVE).read_bytes()
    with ZipFile(output) as archive:
        names = archive.namelist()
        assert len(set(names)) == len(names) == 12
        assert all(not Path(name).is_absolute() and ".." not in Path(name).parts for name in names)
        assert all(info.external_attr >> 16 == 0o100600 for info in archive.infolist())
        checks = {name: h for h, name in (line.split("  ") for line in archive.read("SHA256SUMS").decode().splitlines())}
        assert set(checks) == set(names) - {"SHA256SUMS"}
        assert all(sha256(archive.read(name)).hexdigest() == digest for name, digest in checks.items())
        archive.extractall(kit)
    assert builder.build(kit / "server", work / "copy.zip") == pin
    old = {}
    for edition in EDITIONS:
        raw = (previous / f"Autograde-Portal-{edition}.zip").read_bytes()
        assert sha256(raw).hexdigest() == lab_release.OPERATORS[edition]
        with ZipFile(BytesIO(raw)) as operator:
            payload = operator.read(edition + ".tar.gz")
        assert sha256(payload).hexdigest() == lab_release.ARCHIVES[edition]
        with tarfile.open(fileobj=BytesIO(payload), mode="r:gz") as server:
            server.extractall(work / edition, filter="data")
        old[edition] = work / edition / "Autograde-Institution-Python/source"
    return kit, old, previous, target


@pytest.mark.parametrize("edition,other", [EDITIONS, EDITIONS[::-1]])
def test_real_operator_archives_preserve_schema_and_reject_cross_edition(issued, edition, other, tmp_path, monkeypatch):
    kit, old, _, _ = issued
    launcher, _, policy = recovery._load(kit, monkeypatch)
    source = kit / "server" / (edition + ".tar.gz")
    assert sha256(source.read_bytes()).hexdigest() == ux_release.ARCHIVES[edition]
    with pytest.raises(ValueError):
        launcher["target_version"](source.read_bytes(), other)
    _, candidate, version = launcher["stage"](kit, edition, tmp_path.resolve())
    assert version == 50
    report = policy.check_compatibility(old[edition], candidate)
    assert report["reviewed_transition"] == TRANSITION
    assert report["source_platform_schema"] == report["platform_schema"] == 28
    assert report["storage_sha256"] == ux_release.PAYLOADS[edition, 49]
    assert report["target_sha256"] == ux_release.PAYLOADS[edition, 50]
    assert report["migration_required"] is report["rollback_supported"] is False
    assert report["proxy_policy"] == "manual-review-required"
    assert "reviewed_transition" not in policy.check_compatibility(candidate, candidate)
    for start, end, action in ((old[other], candidate, "upgrade"), (candidate, old[edition], "upgrade"),
                               (old[edition], candidate, "rollback")):
        with pytest.raises(ValueError):
            policy.check_compatibility(start, end, action)
    # A valid manifest is insufficient if individual portal files have changed.
    menu = candidate / "web/src/features/navigation.ts"
    assert b"selectionIssue" in menu.read_bytes()
    menu.write_text("// modified during hand-off\n")
    with pytest.raises(ValueError):
        policy.check_compatibility(old[edition], candidate)


@pytest.mark.parametrize("fault", ["older", "swapped", "modified"])
def test_packaging_rejects_substitution_without_publishing(issued, tmp_path, fault):
    _, _, old, current = issued
    work = tmp_path.resolve()
    for edition in EDITIONS:
        name = f"Autograde-Portal-{edition}.zip"
        shutil.copyfile(current / name, work / name)
    standard = work / "Autograde-Portal-standard.zip"
    if fault == "older":
        shutil.copyfile(old / standard.name, standard)
    elif fault == "swapped":
        shutil.copyfile(current / "Autograde-Portal-google.zip", standard)
    else:
        with standard.open("ab") as output:
            output.write(b"\n")
    output = work / ARCHIVE
    with pytest.raises(ValueError):
        pack.TARGETS["R10.49.50"].build(work, output, operators=True)
    assert not output.exists()


@pytest.fixture(scope="module")
def populated(tmp_path_factory):
    """Use real enrollment, submission and publication services without opening HTTP ports."""
    root = tmp_path_factory.mktemp("synthetic-class").resolve()
    return class_bytes(root)


def class_bytes(root, *, assessment=None):
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(pack.ROOT / "scripts"))
        from check_student_portal_fixture import pilot, seed
        from autograde import platform_state
        from autograde.platform_state import CourseRosterImportEntry, StudentIdentityKind

        # The reviewed portal updates and their rollback slots both use v28.
        # Seed that schema directly, without rewriting a newer database's ledger.
        patch.setattr(platform_state, "_LATEST_SCHEMA_VERSION", 28)
        # Today's enrollment service also looks for individual extensions.
        # A v28 class has none. This view lives only on the seeding connection
        # and is never part of the database exercised by the offline updater.
        connect = platform_state.PlatformStateStore._connection

        @contextmanager
        def seed_connection(store):
            with connect(store) as db:
                db.execute("""CREATE TEMP VIEW IF NOT EXISTS bundle_student_deadline_changes AS
                              SELECT NULL AS assignment_id, NULL AS student_id, NULL AS new_due_at WHERE 0""")
                yield db

        patch.setattr(platform_state.PlatformStateStore, "_connection", seed_connection)
        patch.setattr(pilot, "STUDENTS", 2)
        if assessment is not None:
            from autograde.platform_state import PlatformStateStore
            register = PlatformStateStore.register_bundle_assignment_release

            def register_with_assessment(store, **fields):
                fields.update(assessment_path=str(assessment[0]), assessment_digest=assessment[1])
                return register(store, **fields)

            patch.setattr(PlatformStateStore, "register_bundle_assignment_release", register_with_assessment)
        trial = pilot.PilotFixture(root)
        assert trial.state.schema_version() == 28
        seed(trial, scenario="roles")
        if not trial.state.roster_bootstrap_status():
            trial.state.initialize_course_rosters({pilot.COURSE: [
                CourseRosterImportEntry("trial03", "local:trial03", StudentIdentityKind.LOCAL, None, None, True)
            ]})
        with closing(sqlite3.connect(root / "synthetic.sqlite3")) as source, closing(sqlite3.connect(root / "copy.db")) as copy:
            source.backup(copy)
            assert not copy.execute("SELECT 1 FROM sqlite_master WHERE name='bundle_student_deadline_changes'").fetchone()
    return (root / "copy.db").read_bytes()


@pytest.fixture
def school(tmp_path, monkeypatch, populated):
    campus = recovery._campus(tmp_path, monkeypatch, pack.TARGETS["R10.49.50"])
    (campus.root / "data/state.sqlite3").write_bytes(populated)
    campus.original = recovery._private(campus.root)
    return campus


def verify_class(campus):
    assert recovery._private(campus.root) == campus.original
    with campus.ops._offline_state(campus.root) as (db, _):
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT count(*) FROM platform_enrollments").fetchone()[0] >= 2
        assert db.execute("SELECT count(*) FROM student_material_files").fetchone()[0] >= 1
        scores = db.execute("SELECT score FROM bundle_submission_results "
                            "WHERE result_id IN ('qa_result_feedback_1','qa_result_feedback_2') "
                            "AND published_at IS NOT NULL ORDER BY result_id").fetchall()
        assert scores == [(95,), (35,)]


@pytest.mark.parametrize("pause_after", [1, 2, 3])
def test_retry_recovery_after_a_second_interruption(school, monkeypatch, pause_after):
    recovery._crash(school, "place-source")
    moved = []
    move = school.ops._move

    def pause(src, dst):
        move(src, dst)
        moved.append(dst)
        if len(moved) == pause_after:
            raise InterruptedError("paused after moving program directory")

    with monkeypatch.context() as patch:
        patch.setattr(school.ops, "_move", pause)
        with pytest.raises(InterruptedError, match="paused after"):
            school.run("recover-upgrade")
    assert (school.root / school.ops.JOURNAL).is_file()
    verify_class(school)
    assert school.run("recover-upgrade")["status"] == "previous-restored"
    assert school.installed(school.root, "upgrade-plan") == ("standard", 49)
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    verify_class(school)


def test_backup_proof_changed_before_commit_cancels_switch(school, monkeypatch):
    receipts = iter([("same-id", {"assignments": 7}), ("same-id", {"assignments": 8})])
    monkeypatch.setattr(school.ops, "_verify_backup", lambda *_: next(receipts))
    with pytest.raises(RuntimeError, match="backup_mismatch"):
        school.run("upgrade")
    assert school.installed(school.root, "upgrade-plan") == ("standard", 49)
    assert school.run("upgrade-plan")["status"] == "upgrade-available"
    verify_class(school)


@pytest.mark.parametrize("step", ["journal", "switching", "park-source", "park-.venv", "place-source", "installed"])
def test_killed_update_reopens_same_sqlite_records_and_retries_once(school, step):
    recovery._crash(school, step)
    verify_class(school)
    result = school.run("recover-upgrade")
    completed = step == "installed"
    assert result["status"] == ("switch-completed" if completed else "previous-restored")
    assert result["started"] is False
    assert school.installed(school.root, "upgrade-plan") == ("standard", 50 if completed else 49)
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    verify_class(school)
    result = school.run("upgrade")
    assert result["status"] == ("up-to-date" if completed else "upgraded")
    if not completed:
        assert result["backup_checks"] == 2
        assert result["schema_verification"]["data_changed"] is False
    assert school.installed(school.root, "upgrade-plan") == ("standard", 50)
    assert school.run("upgrade")["status"] == "up-to-date"
    verify_class(school)


@pytest.mark.parametrize("step", ["place-source", "installed"])
def test_recovery_refuses_mismatched_target_without_discarding_the_journal(school, step):
    recovery._crash(school, step)
    journal = school.root / school.ops.JOURNAL
    record = school.root / school.ops.RECORD
    original = journal.read_bytes()
    transaction = json.loads(original)
    transaction["target_release"] = "math-" + "0" * 16
    journal.write_text(json.dumps(transaction))
    before = journal.read_bytes(), record.read_bytes()
    with pytest.raises(ValueError, match="다른 전환 기록"):
        school.run("recover-upgrade")
    assert (journal.read_bytes(), record.read_bytes()) == before
    verify_class(school)
    journal.write_bytes(original)
    assert school.run("recover-upgrade")["status"] in {"switch-completed", "previous-restored"}
    verify_class(school)
