"""Checks for the aggregate receipt embedded in both offline snapshot readers."""
import inspect
import json
from pathlib import Path

import pytest

from autograde import deployment_backup as backup
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService
from autograde.google_membership import SCHEMA as GOOGLE_SCHEMA
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.restore_rubrics import CATALOG
from autograde.rubric_store import RubricStore
from autograde.settings import AppPaths
from scripts.portal_update.progress_preservation import preservation


BASE = dict(assignments=1, submission_receipts=3, material_objects=0, reference_closures=0,
            learning_checkpoints=4, ide_extension_releases=2, ide_extensions_published=1,
            external_digest_checked=True, closure_history_source="installation", legacy_roster_omitted=False,
            assignment_history_compared=True, submission_history_compared=True, identity_history_compared=True,
            seat_history_compared=True, closure_history_compared=True, checkpoint_history_compared=True,
            extension_history_compared=True)
REPORT = dict(report_templates=1, report_revisions=0, report_history_compared=True)
RUBRIC = dict(rubric_versions=2, rubric_offline_assessments=1, rubric_web_assessments=0,
              rubric_history_compared=True)
FULL = BASE | REPORT | RUBRIC
PRIVATE = "private@example.invalid"


@pytest.mark.parametrize("extra", [{}, REPORT, RUBRIC, REPORT | RUBRIC])
def test_standalone_aggregate_receipt(extra):
    namespace = {}
    exec(inspect.getsource(preservation), namespace)
    expected = BASE | extra
    checks = dict(expected, private=PRIVATE, google_student_links=[PRIVATE])
    result = namespace["preservation"](checks)
    assert result == expected and PRIVATE not in json.dumps(result)
    assert preservation(result) == expected


@pytest.mark.parametrize("key", FULL)
def test_partial_or_mistyped_comparison_stops_upgrade(key):
    partial = FULL.copy()
    value = partial.pop(key)
    with pytest.raises(ValueError):
        preservation(partial)
    bad = [None, PRIVATE]
    if type(value) is int:
        bad += [-1, 2**53, True, False, float(value)]
    elif type(value) is bool:
        bad += [int(value), not value]
    else:
        bad += ["record", "none"]
    for wrong in bad:
        with pytest.raises(ValueError) as exc:
            preservation({**partial, key: wrong})
        assert PRIVATE not in str(exc.value)


@pytest.mark.parametrize("checks", [None, [], {}, dict(BASE, unknown_history_compared=False),
                                    dict(BASE, assignments=0),
                                    dict(BASE, ide_extensions_published=3), dict(FULL, rubric_versions=0),
                                    dict(FULL, report_templates=0)])
def test_invalid_or_inconsistent_receipts_are_rejected(checks):
    with pytest.raises(ValueError):
        preservation(checks)


@pytest.mark.parametrize("google", [False, True])
def test_actual_snapshot_reader_and_changed_classroom_permissions(tmp_path, google):
    paths = AppPaths(tmp_path.resolve() / "school").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    state = PlatformStateStore(paths.database)
    course = CourseAdminService(state).create_course(code="lab", name="Lab", year=2026, semester=1)
    if google:
        with state._write() as db:
            db.executescript(GOOGLE_SCHEMA)
            db.execute("INSERT INTO google_classrooms VALUES (?, 'class', 'Lab', 'now')", (course["course_key"],))
            db.execute("INSERT INTO google_classroom_students VALUES (?, ?)", (course["course_key"], PRIVATE))
        RubricStore(paths.root / CATALOG).initialize()
    vault = paths.root.parent / "vault"
    vault.mkdir(mode=0o700)
    snapshot = backup.create_snapshot(paths, vault)

    def compare(name):
        stage = vault / name
        stage.mkdir(mode=0o700)
        _, checks = backup._prepare_restore(Path(snapshot["archive"]), stage, sha256=snapshot["sha256"],
                                            compare_data_root=paths.root)
        return preservation(checks)

    result = compare("first")
    assert set(result) == (set(BASE) | set(RUBRIC) if google else set(BASE))
    assert result["learning_checkpoints"] == result["ide_extension_releases"] == 0
    assert PRIVATE not in json.dumps(result)
    if google:
        assert result["rubric_versions"] == 0
        with state._write() as db:
            db.execute("DELETE FROM google_classroom_students")
        with pytest.raises(SnapshotCheckError) as exc:
            compare("changed")
        assert exc.value.code == "student_authority_mismatch" and PRIVATE not in str(exc.value)
