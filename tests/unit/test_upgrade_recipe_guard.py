"""Offline downgrade checks against assignment and receipt records, never student filenames."""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3
import sys

import pytest

if sys.platform == 'win32':
    pytest.skip('Institution upgrades run in Linux on WSL2', allow_module_level=True)

import fcntl

from autograde.fixed_stdio_grader import ENTRYPOINT, RECIPE
from autograde.platform_state import PlatformStateStore
from autograde.workspace import WorkspaceBuilder
from test_bundle_platform_state import BundleFixture, COURSE, NOW
from test_fixed_stdio_grader import LEGACY_C_RECIPE, FIRST_PYTHON_RECIPE, PRE_WORKSPACE_RECIPE, R95_RECIPE, PRE_BUDGET_RECIPE
from test_upgrade_release import _intact, _switch, campus, change
from upgrade_compatibility import check_compatibility


TABLES = ('bundle_assignment_releases', 'bundle_submission_receipts', 'platform_assignments', 'submission_receipts')
BACKWARD = {'reviewed_transition': 'python-first-case-r9.5-r9.6', 'requires_legacy_recipe_check': True}
BUDGET_BACKWARD = {'reviewed_transition': 'grading-budget-r10.47-r10.48', 'requires_r1047_recipe_check': True}


def _assessment(root, recipe=R95_RECIPE):
    data = root / 'data'
    path = data / 'instructor-inputs/assessment' / hashlib.sha256(recipe).hexdigest()
    path.mkdir(parents=True)
    (path / 'grade.py').write_bytes(ENTRYPOINT)
    (path / 'fixed-stdio.json').write_bytes(recipe)
    digest = WorkspaceBuilder(data / 'workspaces').digest_instructor_tree(path).sha256
    return path, digest


def _sql(root, statement, args=()):
    with closing(sqlite3.connect(root / 'data/state.sqlite3')) as db, db:
        db.execute(statement, args)


def _reference(root, path, digest, *, table=TABLES[0]):
    _sql(root, f'INSERT INTO {table} VALUES (?, ?, 0)', (str(path), digest))


@pytest.fixture
def site(tmp_path):
    (tmp_path / 'data').mkdir(mode=0o700)
    for table in TABLES:
        _sql(tmp_path, f'CREATE TABLE {table}(assessment_path TEXT, assessment_digest TEXT, active INTEGER)')
    return tmp_path


@pytest.mark.parametrize('recipe', [R95_RECIPE, LEGACY_C_RECIPE, FIRST_PYTHON_RECIPE, PRE_WORKSPACE_RECIPE])
def test_older_records_and_non_fixed_grader_preserved(site, recipe):
    path, digest = _assessment(site, recipe)
    for table in TABLES:
        _reference(site, path, digest, table=table)
    custom = site / 'data/custom'
    custom.mkdir()
    (custom / 'grade.py').write_text('raise RuntimeError("must not execute")')
    _reference(site, custom, 'sha256:' + 'a' * 64, table='platform_assignments')
    db = site / 'data/state.sqlite3'
    before = db.read_bytes(), db.stat().st_mtime_ns
    change._verify_legacy_recipes(site)
    assert (db.read_bytes(), db.stat().st_mtime_ns) == before
    assert list(db.parent.glob('state.sqlite3*')) == [db]


@pytest.mark.parametrize('table', TABLES)
@pytest.mark.parametrize('target', ['R9.5', 'R10.47'])
def test_inactive_releases_and_immutable_receipts_guarded_independently(site, table, target):
    _reference(site, *_assessment(site))
    _reference(site, *_assessment(site, RECIPE), table=table)
    with pytest.raises(ValueError, match='incompatible_grading_recipe') as error:
        change._verify_legacy_recipes(site, target=target)
    assert target in str(error.value)
    # After a privacy purge neither orphaned storage nor a student file in a
    # different subtree may be mistaken for an assessment still in use.
    _sql(site, f'DELETE FROM {table} WHERE assessment_path=?', (
        str(site / 'data/instructor-inputs/assessment' / hashlib.sha256(RECIPE).hexdigest()),))
    work = site / 'data/workspaces/old/submission'
    work.mkdir(parents=True)
    (work / 'fixed-stdio.json').write_bytes(RECIPE)
    change._verify_legacy_recipes(site, target=target)


def test_pre_budget_recipe_is_allowed_only_on_the_newer_target(site):
    for recipe in (R95_RECIPE, PRE_BUDGET_RECIPE):
        path, digest = _assessment(site, recipe)
        for table in TABLES:
            _reference(site, path, digest, table=table)
    change._verify_downgrade(site, BUDGET_BACKWARD)
    with pytest.raises(ValueError, match=r'incompatible_grading_recipe .*R9\.5'):
        change._verify_downgrade(site, BACKWARD)
    # Even a supported recipe swapped into a different receipt's tree fails.
    (path / 'fixed-stdio.json').write_bytes(R95_RECIPE)
    with pytest.raises(ValueError, match=r'grading_recipe_unverified .*R10\.47'):
        change._verify_downgrade(site, BUDGET_BACKWARD)


@pytest.mark.parametrize('damage', [
    'missing-directory', 'missing-recipe', 'partial', 'mixed', 'missing-driver', 'unexpected-asset',
    'wrong-digest', 'linked', 'hardlinked', 'dir-link', 'traversal', 'outside', 'noncanonical',
    'student-tree', 'empty', 'malformed', 'unreadable',
])
def test_invalid_references_cannot_certify_a_downgrade(site, damage, monkeypatch):
    path, digest = _assessment(site)
    recipe = path / 'fixed-stdio.json'
    if damage == 'missing-directory':
        path.rename(site / 'missing')
    elif damage == 'missing-recipe':
        recipe.unlink()
    elif damage == 'partial':
        recipe.write_bytes(R95_RECIPE.rstrip())
    elif damage == 'mixed':
        recipe.write_bytes(R95_RECIPE.replace(b'453669cb', b'053669cb'))
    elif damage == 'missing-driver':
        (path / 'grade.py').unlink()
    elif damage == 'unexpected-asset':
        (path / 'other').write_text('extra')
    elif damage == 'wrong-digest':
        digest = 'sha256:' + '0' * 64
    elif damage in ('linked', 'hardlinked'):
        original = recipe.rename(site / 'other')
        if damage == 'linked':
            recipe.symlink_to(original)
        else:
            os.link(original, recipe)
    elif damage == 'dir-link':
        real = path.rename(site / 'real')
        path.symlink_to(real, target_is_directory=True)
    elif damage == 'traversal':
        path = path / '..' / path.name
    elif damage == 'outside':
        path = path.rename(site / 'outside')
    elif damage == 'noncanonical':
        path = str(path) + '/.'
    elif damage == 'student-tree':
        path = path.rename(site / 'data/submission')
    elif damage == 'empty':
        path = ''
    elif damage == 'malformed':
        path = 'student-private\0folder'
    elif damage == 'unreadable':
        def inaccessible(_):
            raise PermissionError("private details")
        monkeypatch.setattr(change, '_hash', inaccessible)
    _reference(site, path, digest)
    with pytest.raises(ValueError, match='grading_recipe') as error:
        change._verify_legacy_recipes(site)
    assert str(site) not in str(error.value) and 'private' not in str(error.value)


@pytest.mark.parametrize('damage', ['missing', 'damaged', 'wrong-schema', 'db-link', 'wal', 'journal', 'shm-link'])
def test_rejects_missing_damaged_or_unsettled_database(site, damage):
    db = site / 'data/state.sqlite3'
    if damage == 'missing':
        db.unlink()
    elif damage == 'damaged':
        db.write_bytes(b'not sqlite')
    elif damage == 'wrong-schema':
        _sql(site, 'DROP TABLE bundle_submission_receipts')
    elif damage == 'db-link':
        db.symlink_to(db.rename(site / 'moved'))
    elif damage == 'shm-link':
        Path(str(db) + '-shm').symlink_to(site / 'missing')
    else:
        Path(str(db) + '-' + damage).write_bytes(b'uncheckpointed')
    with pytest.raises(ValueError, match='grading_recipe_unverified'):
        change._verify_legacy_recipes(site)
    if damage == 'missing':
        assert not db.exists()


def _register(root, recipe):
    state = PlatformStateStore(root / 'data/state.sqlite3')
    path, digest = _assessment(root, recipe)
    state.register_bundle_assignment_release(
        assignment_id='basn_signal', course_key='python', assignment_key='signal', title='Signal',
        release_id='r1', starter_path=str(root / 'data/starter'), starter_digest='a' * 64,
        starter_size_bytes=100, assessment_path=str(path), assessment_digest=digest,
        runner_image='example.invalid/python@sha256:' + 'b' * 64, rubric_version='r1',
        max_score=100, result_policy='immediate', ready=False)


def _queued_assignment(root, recipe):
    state = PlatformStateStore(root / 'data/state.sqlite3')
    student = BundleFixture(state)
    path, digest = _assessment(root, recipe)
    state.register_bundle_assignment_release(
        assignment_id='bundle_asn_01', course_key=COURSE, assignment_key='budget', title='Python',
        release_id='r1', starter_path=str(root / 'data/starter'), starter_digest='a' * 64,
        starter_size_bytes=100, assessment_path=str(path), assessment_digest=digest,
        runner_image='example.invalid/python@sha256:' + 'b' * 64, rubric_version='fixed-stdio-oci-v1',
        max_score=100, result_policy='immediate', ready=True, at=NOW)
    sid = student.submit().request.submission_id
    queued = state.transition_bundle_submission(sid, 'queued')
    receipt = state.get_bundle_receipt(sid)
    assert receipt.assessment_path == str(path) and receipt.assessment_digest == digest
    return state, sid, queued, receipt


@pytest.mark.parametrize('command', ['rollback-plan', 'rollback', 'upgrade-plan', 'upgrade'])
@pytest.mark.parametrize('reviewed', [False, True], ids=['unknown-wheel-pair', 'r1048-to-r1047'])
def test_grader_switch_preserves_unsupported_queued_receipt_and_installed_server(campus, monkeypatch, command, reviewed):
    """A reader for R10.47 recipes does not make an older server a safe rollback target."""
    root, _, _ = campus
    rollback = command.startswith('rollback')
    if rollback:
        # Establish a previous slot with the synthetic campus installer only.
        assert _switch(campus)['status'] == 'upgraded'
    (root / 'run/supervisor.lock').touch()
    _register(root, PRE_BUDGET_RECIPE)
    database = root / 'data/state.sqlite3'
    state, sid, queued, receipt = _queued_assignment(root, RECIPE)

    # An unreviewed wheel pair must still be rejected before reading the DB.
    if reviewed:
        monkeypatch.setattr(change, 'check_compatibility', lambda *_: BUDGET_BACKWARD)
        message = r'incompatible_grading_recipe .*R10\.47'
    else:
        monkeypatch.setattr(change, 'check_compatibility', check_compatibility)
        monkeypatch.setattr(change, '_offline_state', lambda *_: pytest.fail('database opened'))
        message = '별도 이전'
    monkeypatch.setattr(change, '_verify_backup', lambda *_: pytest.fail('must refuse before backup'))
    before = database.read_bytes(), (root / 'installation.json').read_bytes()
    with pytest.raises(ValueError, match=message):
        _switch(campus, command)
    assert (database.read_bytes(), (root / 'installation.json').read_bytes()) == before
    assert (Path(receipt.assessment_path) / 'fixed-stdio.json').read_bytes() == RECIPE
    assert state.get_bundle_receipt(sid) == receipt and state.get_bundle_submission(sid) == queued
    _intact(campus, 'new' if rollback else 'old')


def test_r1047_downgrade_keeps_supported_receipt_and_validation_draft(campus, monkeypatch):
    root, _, _ = campus
    _register(root, R95_RECIPE)
    state, sid, queued, receipt = _queued_assignment(root, PRE_BUDGET_RECIPE)
    assert _switch(campus)['status'] == 'upgraded'
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: BUDGET_BACKWARD)
    db = root / 'data/state.sqlite3'
    before = db.read_bytes(), db.stat().st_mtime_ns
    assert _switch(campus, 'rollback-plan')['compatibility'] == BUDGET_BACKWARD
    assert _switch(campus, 'rollback')['status'] == 'rolled-back'
    assert (db.read_bytes(), db.stat().st_mtime_ns) == before
    assert state.get_bundle_receipt(sid) == receipt and state.get_bundle_submission(sid) == queued
    _intact(campus)


@pytest.mark.parametrize('command', ['rollback', 'rollback-plan', 'upgrade', 'upgrade-plan'])
@pytest.mark.parametrize('backward', [BACKWARD, BUDGET_BACKWARD])
def test_backward_switch_refuses_new_draft_before_any_program_changes(campus, monkeypatch, command, backward):
    root, _, _ = campus
    (root / 'run/supervisor.lock').touch()
    if command.startswith('rollback'):
        assert _switch(campus)['status'] == 'upgraded'
    _register(root, RECIPE)
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: backward)
    monkeypatch.setattr(change, '_verify_backup', lambda *_: pytest.fail('must reject before backup'))
    before = (root / 'installation.json').read_bytes()
    with pytest.raises(ValueError, match='incompatible_grading_recipe'):
        _switch(campus, command)
    _intact(campus, 'new' if command.startswith('rollback') else 'old')
    assert (root / 'installation.json').read_bytes() == before


def test_rollback_after_only_legacy_receipts(campus, monkeypatch):
    root, _, _ = campus
    _register(root, R95_RECIPE)
    assert _switch(campus)['status'] == 'upgraded'
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: BACKWARD)
    assert _switch(campus, 'rollback')['status'] == 'rolled-back'
    _intact(campus)


@pytest.mark.parametrize('backward', [BACKWARD, BUDGET_BACKWARD])
def test_rollback_rechecks_recipe_before_commit_and_recovers_current_release(campus, monkeypatch, backward):
    root, _, _ = campus
    _register(root, R95_RECIPE)
    assert _switch(campus)['status'] == 'upgraded'
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: backward)
    recipe = next((root / 'data/instructor-inputs/assessment').glob('*/fixed-stdio.json'))
    monkeypatch.setattr(change, '_runtime_check', lambda *_: recipe.write_bytes(RECIPE))
    with pytest.raises(RuntimeError, match='incompatible_grading_recipe'):
        _switch(campus, 'rollback')
    _intact(campus, 'new')
    assert recipe.read_bytes() == RECIPE


def test_offline_plan_validates_legacy_recipes_without_modifying_state(campus, monkeypatch):
    root, _, _ = campus
    _register(root, R95_RECIPE)
    (root / 'run/supervisor.lock').touch()
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: BACKWARD)
    database = root / 'data/state.sqlite3'
    before = database.read_bytes(), database.stat().st_mtime_ns
    assert _switch(campus, 'upgrade-plan')['compatibility'] == BACKWARD
    assert (database.read_bytes(), database.stat().st_mtime_ns) == before
    _intact(campus)


@pytest.mark.parametrize('backward', [BACKWARD, BUDGET_BACKWARD])
def test_live_plan_only_needs_downtime_for_downgrade(campus, monkeypatch, backward):
    root, _, _ = campus
    with (root / 'run/supervisor.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        monkeypatch.setattr(change, '_verify_legacy_recipes', lambda *_: pytest.fail('live database opened'))
        assert _switch(campus, 'upgrade-plan')['status'] == 'upgrade-available'
        monkeypatch.setattr(change, 'check_compatibility', lambda *_: backward)
        with pytest.raises(ValueError, match='중지'):
            _switch(campus, 'upgrade-plan')
    _intact(campus)


@pytest.mark.parametrize('backward,target', [(BACKWARD, 'R9.5'), (BUDGET_BACKWARD, 'R10.47')])
def test_downgrade_plan_without_supervisor_lock_leaves_run_directory_empty(campus, monkeypatch, backward, target):
    root, _, _ = campus
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: backward)
    with pytest.raises(ValueError, match='grading_recipe_unverified') as error:
        _switch(campus, 'upgrade-plan')
    assert target in str(error.value)
    assert not list((root / 'run').iterdir())
