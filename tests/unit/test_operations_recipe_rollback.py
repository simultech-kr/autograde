"""Generated updater, real offline locks and SQL. No published .61 installer is implied."""
from hashlib import sha256
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

if sys.platform == "win32":
    pytest.skip("Institution maintenance runs on POSIX", allow_module_level=True)

import fcntl
import test_fast_update_recovery as recovery
import test_fixed_stdio_grader as recipes
import test_upgrade_recipe_guard as guard
from autograde.course_admin import initialize_course_admin
from autograde.fixed_stdio_grader import RECIPE
from autograde.platform_state import CourseRosterImportEntry, PlatformStateStore, StudentIdentityKind
from scripts import build_operations_update as update


def _future_builder(monkeypatch):
    # Do not register a version, use real student data or alter any issued pins.
    prior = update.field_release
    monkeypatch.setitem(update.PREDECESSORS, 61, prior)
    release = SimpleNamespace(
        VERSION="R10.49.61", previous=prior, TRANSITION="portal-r10.49.60-r10.49.61",
        REVERSE="portal-r10.49.61-r10.49.60", ARCHIVES={"standard": "a" * 64, "google": "b" * 64},
        RELEASES={pin: pair for pin, pair in prior.RELEASES.items() if pair[1] == 60},
        PAYLOADS={pair: pin for pair, pin in prior.PAYLOADS.items() if pair[1] == 60},
        EXAMPLES={pair: pin for pair, pin in prior.EXAMPLES.items() if pair[1] == 60},
    )
    for edition, digit in (("standard", "1"), ("google", "2")):
        release.RELEASES[digit * 64] = (edition, 61)
        release.PAYLOADS[edition, 61] = digit * 64
        release.EXAMPLES[edition, 61] = digit * 64
    guide = SimpleNamespace(ARCHIVE="Autograde-Portal-Update-R10.49.61.zip", render=lambda _: "test")
    return update.OperationsUpdate(release, guide, 60, 61)


@pytest.fixture
def trial(tmp_path, monkeypatch):
    builder = _future_builder(monkeypatch)
    site = recovery._campus(tmp_path, monkeypatch, builder)
    for source, version in ((site.root / "source", 60), (site.root.parent / "new-release", 61)):
        site.policy.PAYLOADS["standard", version] = site.ops._manifest_digest(site.ops._wheel_payload(source))
    # Replace the harness's migration-only DB with a complete synthetic schema.
    db = site.root / "data/state.sqlite3"
    db.rename(db.with_suffix(".fixture"))
    store = PlatformStateStore(db)
    initialize_course_admin(store, seed_pilot_courses=False)
    store.initialize_course_rosters({"synthetic": [
        CourseRosterImportEntry("s002", "local:s002", StudentIdentityKind.LOCAL, None, None, True),
    ]})
    assert site.run("upgrade-plan")["status"] == "upgrade-available"
    assert site.run("upgrade")["status"] == "upgraded"
    return site


def test_rollback_preserves_previous_assignments_and_queued_receipts(trial):
    accepted = trial.ops._RECIPES_BY_TARGET["R10.49.60"]
    assert len(accepted) == 13 and sha256(RECIPE).hexdigest() not in accepted
    for item in (recipes.LEGACY_C_RECIPE, recipes.FIRST_PYTHON_RECIPE, recipes.PRE_WORKSPACE_RECIPE,
                 recipes.R95_RECIPE, recipes.PRE_BUDGET_RECIPE, recipes.PRE_STARTUP_RECIPE,
                 recipes.PRE_OUTPUT_LOCATION_RECIPE, recipes.R104938_RECIPE, recipes.R104945_RECIPE,
                 recipes.R104948_RECIPE, recipes.R104959_RECIPE, recipes.R104960_RECIPE):
        assert sha256(item).hexdigest() in accepted
    guard._register(trial.root, recipes.R104959_RECIPE)
    store, sid, queued, receipt = guard._queued_assignment(trial.root, recipes.R104960_RECIPE)
    # An unreferenced newer tree is not proof of a new assignment.
    guard._assessment(trial.root, RECIPE)
    before = recovery._private(trial.root)
    assert trial.run("rollback-plan")["status"] == "rollback-available"
    assert trial.run("rollback")["status"] == "rolled-back"
    assert recovery._private(trial.root) == before
    assert store.get_bundle_submission(sid) == queued and store.get_bundle_receipt(sid) == receipt


@pytest.mark.parametrize("draft", [True, False])
def test_new_recipe_blocks_preview_and_switch_before_backup_or_rename(trial, monkeypatch, draft):
    if draft:
        guard._register(trial.root, RECIPE)
    else:
        guard._queued_assignment(trial.root, RECIPE)
    monkeypatch.setattr(trial.ops, "_verify_backup", lambda *_: pytest.fail("late rejection"))
    before = recovery._private(trial.root)
    record = (trial.root / trial.ops.RECORD).read_bytes()
    for action in ("rollback-plan", "rollback"):
        with pytest.raises(ValueError, match=r"incompatible_grading_recipe .*R10\.49\.60"):
            trial.run(action)
        assert (trial.root / trial.ops.RECORD).read_bytes() == record
        assert recovery._private(trial.root) == before
        assert not (trial.root / trial.ops.JOURNAL).exists()


def test_rollback_rechecks_before_commit_and_recovers_newer_program(trial, monkeypatch):
    _, _, _, receipt = guard._queued_assignment(trial.root, recipes.R104960_RECIPE)
    recipe = Path(receipt.assessment_path) / "fixed-stdio.json"
    record = (trial.root / trial.ops.RECORD).read_bytes()
    monkeypatch.setattr(trial.ops, "_runtime_check", lambda *_: recipe.write_bytes(RECIPE))
    with pytest.raises(RuntimeError, match=r"incompatible_grading_recipe .*R10\.49\.60"):
        trial.run("rollback")
    assert (trial.root / trial.ops.RECORD).read_bytes() == record
    assert trial.installed(trial.root, "upgrade-plan") == ("standard", 61)
    assert not (trial.root / trial.ops.JOURNAL).exists()


def test_rollback_cannot_inspect_a_live_database(trial, monkeypatch):
    monkeypatch.setattr(trial.ops, "_offline_state", lambda *_: pytest.fail("read before lock"))
    with (trial.root / "run/supervisor.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for action in ("rollback-plan", "rollback"):
            with pytest.raises(ValueError, match="중지"):
                trial.run(action)


def test_unreviewed_rollback_target_cannot_generate_a_switcher(monkeypatch, tmp_path):
    builder = _future_builder(monkeypatch)
    monkeypatch.delitem(update.ROLLBACK_RECIPES, 60)
    with pytest.raises(ValueError, match="채점 규칙"):
        builder.install_tool(tmp_path.resolve() / "kit")
