"""Recovery tests with real rubric records. All students and credentials are synthetic."""
import json
from pathlib import Path
import shutil

import pytest

from autograde.backup_integrity import SnapshotCheckError
from autograde.course_privacy_files import _cleanup_rubric
from autograde.restore_rubrics import CATALOG, inspect_rubrics
from autograde.rubric_store import RubricStore
from autograde.settings import AppPaths
from test_connected_rubric_assessment import connected  # noqa: F401
from test_course_portal import portal  # noqa: F401
from test_rubric_case_evidence import COURSE, grade, lab, save  # noqa: F401
from test_rubric_local_workflow import approve, assess, setup  # noqa: F401


def check(c, previous=None, closed=None, *, catalog=None):
    path = catalog or c["catalog"].store.path
    manifest = dict(files={}, databases=["data/" + CATALOG])
    with c["state"]._connection() as db:
        return inspect_rubrics(AppPaths(path.parent), db, closed or {}, manifest, previous)


def snapshot(c, tmp_path):
    folder = tmp_path / "saved"
    folder.mkdir()
    path = c["catalog"].store.path
    assert path.name == CATALOG
    return Path(shutil.copyfile(path, folder / CATALOG))


def test_official_result_stays_current_but_review_added_later_blocks_restore(lab, tmp_path):
    grade(lab)
    earlier = snapshot(lab, tmp_path)
    assert check(lab, earlier.parent)["rubric_history_compared"]
    saved = save(lab)
    assert check(lab)["rubric_web_assessments"] == 1
    assert not check(lab)["rubric_history_compared"]
    with pytest.raises(SnapshotCheckError) as err:
        check(lab, lab["catalog"].store.path.parent, catalog=earlier)
    assert err.value.code == "rubric_history_mismatch"
    assert saved["assessment_id"] not in str(err.value)
    with pytest.raises(SnapshotCheckError) as err:
        check(lab, earlier.parent)
    assert err.value.code == "rubric_history_mismatch"


@pytest.mark.parametrize("change", ["version", "approval", "source", "decision", "score", "reason",
                                     "actor", "tests", "digest", "schema", "privacy", "offline-reference",
                                     "source_snapshot_id", "test_evidence_status", "level_description", "ratio"])
def test_conflicting_evidence_cannot_certify_a_snapshot(lab, tmp_path, change):
    grade(lab)
    save(lab)
    path = snapshot(lab, tmp_path)
    result = check(lab, path.parent)
    assert result["rubric_web_assessments"] == 1 and result["rubric_history_compared"]
    assert result["rubric_versions"] >= 1 and result["rubric_offline_assessments"] == 0
    assert "수동 근거 보존" not in json.dumps(result, ensure_ascii=False)
    if change == "privacy":
        with pytest.raises(SnapshotCheckError) as err:
            check(lab, closed={COURSE: ("archived", "example")})
        assert err.value.code == "rubric_privacy_conflict"
        return
    if change == "offline-reference":
        path.with_name(CATALOG + "-wal").write_bytes(b"pending")
        with pytest.raises(SnapshotCheckError) as err:
            check(lab, path.parent)
        assert err.value.code == "offline_database_required"
        return
    with RubricStore(path)._connect() as db:
        command = {
            "version": "UPDATE rubric_versions SET digest='wrong'",
            "approval": "DELETE FROM rubric_web_approvals",
            "actor": "UPDATE rubric_web_assessments SET actor='other'",
            "digest": "UPDATE rubric_web_assessments SET request_digest='changed'",
            "schema": "PRAGMA application_id=123",
        }
        if change in command:
            db.execute(command[change])
        else:
            raw = json.loads(db.execute("SELECT result_json FROM rubric_web_assessments").fetchone()[0])
            if change == "source":
                raw["source_digest"] = "0" * 64
            if change == "decision":
                raw["decisions"][0]["earned"] = "999"
            if change == "score":
                raw["total"] = "111"
            if change == "reason":
                raw["decisions"][1]["reason"] = "PRIVATE-MARKER"
            if change == "tests":
                raw["decisions"][0]["tests"][0]["status"] = "failed"
            if change in ("source_snapshot_id", "test_evidence_status"):
                raw[change] = "unavailable"
            if change in ("level_description", "ratio"):
                raw["decisions"][1][change] = "mismatched"
            db.execute("UPDATE rubric_web_assessments SET result_json=?", (json.dumps(raw),))
    with pytest.raises(SnapshotCheckError) as err:
        check(lab, catalog=path)
    assert err.value.code == "rubric_history_invalid"
    assert "PRIVATE-MARKER" not in str(err.value)


def test_reference_is_not_initialized_and_disabled_legacy_install_stays_compatible(lab, tmp_path):
    empty = tmp_path / "no-catalog"
    empty.mkdir()
    assert check(lab, catalog=empty / CATALOG) == {}
    with pytest.raises(SnapshotCheckError) as err:
        check(lab, empty)
    assert err.value.code == "rubric_history_mismatch"
    with pytest.raises(SnapshotCheckError) as err:
        check(lab, lab["catalog"].store.path.parent, catalog=empty / CATALOG)
    assert err.value.code == "rubric_catalog_missing"
    assert list(empty.iterdir()) == []


def test_enabled_profile_must_have_catalog_even_without_reference(tmp_path):
    paths = AppPaths(tmp_path / "data").ensure()
    config = tmp_path / "config"
    config.mkdir()
    (config / "pilot.csv").write_text("key,value\ninstructor_rubric_web_enabled, true \n"
                                      "instructor_auth_mode, personal \n", encoding="utf-8-sig")
    manifest = dict(files={"config/pilot.csv": {}}, databases=[])
    with pytest.raises(SnapshotCheckError) as err:
        inspect_rubrics(paths, None, {}, manifest, None)
    assert err.value.code == "rubric_catalog_missing"
    assert not (paths.root / CATALOG).exists()


def test_removed_local_evidence_has_no_student_footprint_and_criteria_survive(setup):
    store, rubric, evidence, profile, row = setup
    approve(store, row)
    assess(store, rubric, evidence, profile)
    paths = AppPaths(store.path.parent)
    store.path.rename(paths.root / CATALOG)
    manifest = dict(files={}, databases=["data/" + CATALOG])
    closed = {rubric["course_key"]: ("archived", "erased")}
    assert inspect_rubrics(paths, None, {}, manifest, None)["rubric_offline_assessments"] == 1
    with pytest.raises(SnapshotCheckError) as err:
        inspect_rubrics(paths, None, closed, manifest, None)
    assert err.value.code == "rubric_privacy_conflict"
    _cleanup_rubric(paths, rubric["course_key"])
    counts = inspect_rubrics(paths, None, closed, manifest, None)
    assert counts["rubric_offline_assessments"] == 0 and counts["rubric_versions"] == 1


def _check_offline_result(setup, result):
    store = setup[0]
    with store._connect() as db:
        db.execute("UPDATE rubric_assessments SET result_json=?", (json.dumps(result),))
    paths = AppPaths(store.path.parent)
    store.path.rename(paths.root / CATALOG)
    manifest = dict(files={}, databases=["data/" + CATALOG])
    return inspect_rubrics(paths, None, {}, manifest, None)


@pytest.mark.parametrize("change", [
    "total", "display_total", "partial_earned", "partial_maximum", "maximum_points",
    "status", "evidence_provenance", "missing_decision", "criterion_id", "level_id",
    "earned", "case_ids", "reason_code", "review_reason", "review_line", "criterion_maximum",
])
def test_offline_result_corruption_fails_without_a_comparison_copy(setup, change):
    store, rubric, evidence, profile, row = setup
    approve(store, row)
    result = assess(store, rubric, evidence, profile)
    automatic, manual, _ = result["decisions"]
    if change == "missing_decision":
        result["decisions"].pop()
    elif change == "level_id":
        manual["level_id"] = "met"  # A real level, inconsistent with the awarded points.
    elif change == "review_reason":
        del manual["reason"]
    elif change == "review_line":
        manual["references"][0]["start_line"] = 0
    elif change == "criterion_maximum":
        automatic["maximum_points"] = "0"
    elif change in ("criterion_id", "earned", "case_ids", "reason_code"):
        automatic[change] = "0"
    else:
        result[change] = "0"
    with pytest.raises(SnapshotCheckError) as err:
        _check_offline_result(setup, result)
    assert err.value.code == "rubric_history_invalid"


@pytest.mark.parametrize("status", ["review_required", "pending", "blocked"])
@pytest.mark.parametrize("falsify_total", [False, True])
def test_offline_review_in_progress_never_has_a_final_score(setup, status, falsify_total):
    store, rubric, evidence, profile, row = setup
    approve(store, row)
    evidence["reviews"] = []
    if status != "review_required":
        evidence["tests"][0]["status"] = "pending" if status == "pending" else "infrastructure_error"
    result = assess(store, rubric, evidence, profile)
    assert result["status"] == status
    if falsify_total:
        result.update(total="0", display_total="0.00")
        with pytest.raises(SnapshotCheckError) as err:
            _check_offline_result(setup, result)
        assert err.value.code == "rubric_history_invalid"
    else:
        assert _check_offline_result(setup, result)["rubric_offline_assessments"] == 1


def test_offline_restore_rounds_half_up_only_for_the_display(setup):
    store, rubric, evidence, profile, _ = setup
    rubric["version"] = 2
    rubric["scoring"]["decimal_places_display"] = 0
    row = store.register(rubric, "operator")
    approve(store, row)
    evidence["rubric_digest"] = row["digest"]
    result = assess(store, rubric, evidence, profile)
    assert (result["total"], result["display_total"]) == ("82.5", "83")
    assert _check_offline_result(setup, result)["rubric_offline_assessments"] == 1
