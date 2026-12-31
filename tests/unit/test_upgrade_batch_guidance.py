"""R10.49.14 through .30 preserve schema 28, including browser-only upgrades."""
import json
import re
import shutil
import sys

import pytest

if sys.platform == 'win32':
    pytest.skip('Institution upgrades run in Linux on WSL2', allow_module_level=True)

from test_upgrade_compatibility import (
    ROOT, _MANIFEST, _VERIFIER, _dashboard_pin, _pack, _put, check, dashboard_pair,
    module, pair, reviewed_feedback,
)
from test_upgrade_release import _intact, _switch, campus, change
from test_upgrade_student_seat import SEAT, _seat_plan, seat_pair


BATCH = 'batch-r10.49.14-r10.49.15'
FOLLOWUP = 'followup-r10.49.15-r10.49.16'
GUIDED = 'guided-r10.49.16-r10.49.17'
MAINTENANCE = 'maintenance-r10.49.17-r10.49.18'
WEB_VENDOR = 'web-vendor-r10.49.18-r10.49.19'
LEARNER = 'learner-save-r10.49.19-r10.49.20'
OPENING = 'first-course-r10.49.20-r10.49.21'
READINESS = 'course-readiness-r10.49.21-r10.49.22'
DELIVERY = 'student-delivery-r10.49.22-r10.49.23'
COHORT = 'feedback-cohort-r10.49.23-r10.49.24'
BULK = 'bulk-studio-r10.49.24-r10.49.25'
RECEIPT = 'receipt-recovery-r10.49.27-r10.49.28'
PORTAL = 'portal-r10.49.28-r10.49.29'
FEEDBACK = 'feedback-r10.49.29-r10.49.30'
SAME_SERVER = (GUIDED, RECEIPT)
SCHEMA_28_UPGRADES = (BATCH, FOLLOWUP, GUIDED, MAINTENANCE, WEB_VENDOR, LEARNER, OPENING, READINESS,
                      DELIVERY, COHORT, BULK, RECEIPT, PORTAL, FEEDBACK)
GUIDED_UI = tuple('web/src/features/student/' + item for item in (
    'PracticeEditor.tsx', 'PracticeLaunch.tsx', 'PythonSubmission.tsx', 'StudentPortal.tsx',
    'StudentScores.tsx', 'SubmissionGuidance.tsx', 'practiceEditor.module.css',
))
WRITER = 'src/autograde/batch_guidance.py'
HANDLER = 'src/autograde/instructor_batch_guidance.py'
DASHBOARD = 'web/src/features/results/InstructorDashboard.tsx'


@pytest.fixture
def batch_pair(seat_pair, monkeypatch):
    _, _, _, seat, start = seat_pair
    batch = shutil.copytree(seat, seat.parent / 'batch')
    verifier = b'original .15 batch verifier'
    _put(batch, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104915_VERIFIER', module['_sha'](verifier))
    for name in (WRITER, HANDLER, DASHBOARD, 'scripts/deploy/upgrade_release.py'):
        _put(batch, name, (ROOT / name).read_bytes())
    _pack(batch)
    end, pin = _dashboard_pin(batch)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_BATCH_RELEASES', {end: ('standard', pin)})
    return seat, batch, start, end


@pytest.fixture
def followup_pair(batch_pair, monkeypatch):
    _, existing, _, start = batch_pair
    target = shutil.copytree(existing, existing.parent / 'followup')
    verifier = b'original .16 follow-up verifier'
    _put(target, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104916_VERIFIER', module['_sha'](verifier))
    for name in ('src/autograde/guidance_followup.py',
                 'src/autograde/instructor_guidance_followup.py', 'web/src/lib/contracts/instructor.ts',
                 'web/src/features/results/downloads.ts'):
        _put(target, name, (ROOT / name).read_bytes())
    _pack(target)
    end, pin = _dashboard_pin(target)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_FOLLOWUP_RELEASES', {end: ('standard', pin)})
    return existing, target, start, end


@pytest.fixture
def guided_pair(followup_pair, monkeypatch):
    _, previous, _, backend = followup_pair
    target = shutil.copytree(previous, previous.parent / 'guided')
    verifier = b'original .17 verifier'
    _put(target, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104917_VERIFIER', module['_sha'](verifier))
    for name in GUIDED_UI:
        _put(target, name, (ROOT / name).read_bytes())
    same, pin = _dashboard_pin(target)
    assert backend == same
    monkeypatch.setitem(check.__globals__, '_GUIDED_RELEASES', {same: pin})
    return previous, target, same


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_guided_pins_separate_portals_for_one_server(seat_pair, followup_pair, guided_pair, edition):
    old, new, digest = guided_pair
    releases = check.__globals__['_FOLLOWUP_RELEASES']
    releases[digest] = (edition, releases[digest][1])
    for operation in ('upgrade-plan', 'upgrade'):
        result = check(old, new, operation)
        assert result['reviewed_transition'] == GUIDED and result['edition'] == edition
        assert result['storage_sha256'] == result['target_sha256'] == digest
        assert result['platform_schema'] == result['source_platform_schema'] == 28
        assert result['migration_required'] is result['rollback_supported'] is False
        assert result['target_manifest_sha256'] != result['source_manifest_sha256']
        for source, label in ((old, 'source'), (new, 'target')):
            assert result[label + '_manifest_sha256'] == module['_fingerprint'](json.loads((source / _MANIFEST).read_bytes()))
            assert 'reviewed_transition' not in check(source, source, operation)
    for operation in ('upgrade-plan', 'upgrade', 'rollback-plan', 'rollback'):
        for earlier in (*seat_pair[:4], followup_pair[0]):
            with pytest.raises(ValueError, match='복귀 불가|같은 판'):
                check(earlier, new, operation)
        with pytest.raises(ValueError, match='복귀 불가'):
            check(new, old, operation)
        if operation.startswith('rollback'):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(old, new, operation)


def test_guided_denies_mixing_two_pinned_editions(guided_pair):
    old, new, _ = guided_pair
    _put(new, 'release/server-requirements.txt', b'google lock')
    digest, pin = _dashboard_pin(new)
    check.__globals__['_FOLLOWUP_RELEASES'][digest] = ('google', '0' * 64)
    check.__globals__['_GUIDED_RELEASES'][digest] = pin
    with pytest.raises(ValueError, match='같은 판'):
        check(old, new)


@pytest.mark.parametrize('side', ['source', 'target'])
@pytest.mark.parametrize('name', [_VERIFIER, 'scripts/deploy/upgrade_release.py', *GUIDED_UI])
def test_guided_rejects_changed_files_even_after_rehash(guided_pair, side, name):
    old, new, _ = guided_pair
    changed, other = (old, new) if side == 'source' else (new, old)
    _put(changed, name, (other / name).read_bytes() if name == _VERIFIER else b'not approved')
    _dashboard_pin(changed)
    with pytest.raises(ValueError, match='스키마 28'):
        check(old, new)


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_followup_only_accepts_original_batch_and_matching_edition(seat_pair, followup_pair, edition):
    batch, current, start, end = followup_pair
    for registry, digest in (('_BATCH_RELEASES', start), ('_FOLLOWUP_RELEASES', end)):
        releases = check.__globals__[registry]
        releases[digest] = (edition, releases[digest][1])
    for operation in ('upgrade-plan', 'upgrade'):
        evidence = check(batch, current, operation)
        assert evidence['reviewed_transition'] == FOLLOWUP and evidence['edition'] == edition
        assert (evidence['storage_sha256'], evidence['target_sha256']) == (start, end)
        assert evidence['migration_required'] is evidence['rollback_supported'] is False
        assert evidence['platform_schema'] == evidence['source_platform_schema'] == 28
        for source, side in ((batch, 'source'), (current, 'target')):
            manifest = json.loads((source / _MANIFEST).read_bytes())
            assert evidence[side + '_manifest_sha256'] == module['_fingerprint'](manifest)
            assert 'reviewed_transition' not in check(source, source, operation)
    for operation in ('upgrade-plan', 'upgrade', 'rollback-plan', 'rollback'):
        for earlier in seat_pair[:4]:
            with pytest.raises(ValueError, match='복귀 불가|같은 판'):
                check(earlier, current, operation)
        with pytest.raises(ValueError, match='복귀 불가'):
            check(current, batch, operation)
        if operation.startswith('rollback'):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(batch, current, operation)
    targets = check.__globals__['_FOLLOWUP_RELEASES']
    targets[end] = ('google' if edition == 'standard' else 'standard', targets[end][1])
    with pytest.raises(ValueError, match='같은 판'):
        check(batch, current)


@pytest.mark.parametrize('side,name', [
    ('source', _VERIFIER), ('target', _VERIFIER), ('source', WRITER),
    ('target', 'src/autograde/guidance_followup.py'), ('target', 'src/autograde/instructor_guidance_followup.py'),
    ('target', 'web/src/lib/contracts/instructor.ts'), ('target', 'web/src/features/results/downloads.ts'),
    ('target', DASHBOARD), ('target', 'scripts/deploy/upgrade_release.py'),
])
def test_followup_rejects_replaced_verifier_server_or_ui_even_with_updated_manifest(followup_pair, side, name):
    old, new, *_ = followup_pair
    source, other = (old, new) if side == 'source' else (new, old)
    _put(source, name, (other / name).read_bytes() if name == _VERIFIER else b'unreviewed')
    if name.startswith('src/'):
        _pack(source)
    _dashboard_pin(source)
    with pytest.raises(ValueError, match='스키마 28'):
        check(old, new)


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_batch_checks_both_payloads_manifests_and_edition(batch_pair, edition):
    old, new, start, end = batch_pair
    for registry, digest in (('_DASHBOARD_RELEASES', start), ('_BATCH_RELEASES', end)):
        releases = check.__globals__[registry]
        releases[digest] = (edition, releases[digest][1])
    for operation in ('upgrade-plan', 'upgrade'):
        proof = check(old, new, operation)
        assert proof['reviewed_transition'] == BATCH and proof['edition'] == edition
        assert proof['source_platform_schema'] == proof['platform_schema'] == 28
        assert proof['rollback_supported'] is proof['migration_required'] is False
        assert (proof['storage_sha256'], proof['target_sha256']) == (start, end)
        for source, side in ((old, 'source'), (new, 'target')):
            manifest = json.loads((source / _MANIFEST).read_bytes())
            assert proof[side + '_manifest_sha256'] == module['_fingerprint'](manifest)
        repeat = check(new, new, operation)
        assert repeat['storage_sha256'] == end and repeat['edition'] == edition
        assert 'reviewed_transition' not in repeat and 'target_sha256' not in repeat
    targets = check.__globals__['_BATCH_RELEASES']
    targets[end] = ('google' if edition == 'standard' else 'standard', targets[end][1])
    with pytest.raises(ValueError, match='같은 판'):
        check(old, new)


def test_cannot_skip_seat_even_with_the_identical_server_payload(seat_pair, batch_pair):
    earlier, previous, dashboard, seat, _ = seat_pair
    new = batch_pair[1]
    assert check(dashboard, seat)['reviewed_transition'] == SEAT
    for operation in ('upgrade-plan', 'upgrade', 'rollback-plan', 'rollback'):
        for source, target in ((earlier, new), (previous, new), (dashboard, new), (new, seat), (new, dashboard)):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(source, target, operation)
        if operation.startswith('rollback'):
            for source in (seat, new):
                with pytest.raises(ValueError, match='복귀 불가'):
                    check(source, new, operation)


@pytest.mark.parametrize('side,name', [
    ('source', _VERIFIER), ('target', _VERIFIER), ('source', DASHBOARD), ('target', DASHBOARD),
    ('target', WRITER), ('target', HANDLER), ('target', 'scripts/deploy/upgrade_release.py'),
    ('target', 'release/server-requirements.txt'),
])
def test_manifest_rehash_cannot_approve_substituted_batch_files(batch_pair, side, name):
    old, new, *_ = batch_pair
    source, other = (old, new) if side == 'source' else (new, old)
    _put(source, name, (other / name).read_bytes() if name == _VERIFIER else b'unreviewed')
    if name.startswith('src/'):
        _pack(source)
    with pytest.raises(ValueError, match='스키마 28'):
        check(old, new)
    _dashboard_pin(source)
    with pytest.raises(ValueError, match='스키마 28'):
        check(old, new)


def _batch_plan(campus, monkeypatch, sql='', *, step=BATCH):
    db, proof = _seat_plan(campus, monkeypatch, sql)
    proof.update(reviewed_transition=step, target_sha256=proof['storage_sha256'] if step in SAME_SERVER else 'b' * 64)
    return db, proof


@pytest.mark.parametrize('step', SCHEMA_28_UPGRADES)
@pytest.mark.parametrize('field,value', [
    ('source_manifest_sha256', 'c' * 64), ('target_manifest_sha256', 'd' * 64),
    ('storage_sha256', 'b' * 64), ('target_sha256', 'a' * 64),
    ('storage_sha256', 'A' * 64), ('target_sha256', 'Z' * 64),
    ('storage_sha256', 'a' * 63), ('target_sha256', 'b' * 65),
    ('storage_sha256', None), ('target_sha256', 123),
    ('source_platform_schema', 27), ('platform_schema', 29),
    ('migration_required', True), ('rollback_supported', True),
])
def test_batch_rejects_inconsistent_evidence_before_backup(campus, monkeypatch, field, value, step):
    database, proof = _batch_plan(campus, monkeypatch, step=step)
    original = database.read_bytes()
    proof[field] = 'b' * 64 if step in SAME_SERVER and field == 'target_sha256' and value == 'a' * 64 else value
    monkeypatch.setattr(change, '_verify_backup', lambda *_: pytest.fail('must reject before backup'))
    for operation in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match=re.escape('R' + step.split('-r')[-1])):
            _switch(campus, operation)
    assert database.read_bytes() == original and not (campus[0] / 'releases').exists()
    _intact(campus)


@pytest.mark.parametrize('step', SCHEMA_28_UPGRADES)
def test_batch_requires_complete_guidance_tables(campus, monkeypatch, step):
    database, _ = _batch_plan(campus, monkeypatch, 'DROP TRIGGER trg_submission_guidance_receipt', step=step)
    original = database.read_bytes()
    monkeypatch.setattr(change, '_verify_backup', lambda *_: pytest.fail('must inspect schema first'))
    with pytest.raises(ValueError, match='schema_source_unverified'):
        _switch(campus)
    assert database.read_bytes() == original
    _intact(campus)


@pytest.mark.parametrize('failure', ['portal', 'backup', 'schema'])
@pytest.mark.parametrize('step', SCHEMA_28_UPGRADES[1:])
def test_followup_interrupted_before_commit_restores_prior_program_and_database(campus, monkeypatch, failure, step):
    db, _ = _batch_plan(campus, monkeypatch, step=step)
    before = db.read_bytes()
    if failure == 'portal':
        def incomplete(*_):
            raise ValueError('portal check failed')

        monkeypatch.setattr(change, '_runtime_check', incomplete)
    elif failure == 'backup':
        snapshots = iter(['fresh', 'changed'])
        monkeypatch.setattr(change, '_verify_backup', lambda *_: next(snapshots))
    else:
        check_source = change._check_migration_source

        def fail_before_commit(root, *, schema):
            if change._read(root / change.RECORD)['status'] == 'switching':
                raise ValueError('schema_source_unverified')
            check_source(root, schema=schema)

        monkeypatch.setattr(change, '_check_migration_source', fail_before_commit)
    with pytest.raises(RuntimeError, match='기존 버전을 복구'):
        _switch(campus)
    assert db.read_bytes() == before and not (campus[0] / change.JOURNAL).exists()
    _intact(campus)


@pytest.mark.parametrize('step', SCHEMA_28_UPGRADES)
def test_batch_switch_preserves_acknowledged_feedback_and_is_repeatable(campus, monkeypatch, step):
    database, proof = _batch_plan(campus, monkeypatch, """
        CREATE TABLE admin_courses(course_key TEXT PRIMARY KEY);
        CREATE TABLE bundle_assignment_releases(assignment_id TEXT PRIMARY KEY);
        CREATE TABLE platform_students(id INTEGER PRIMARY KEY);
        CREATE TABLE bundle_submission_receipts(submission_id TEXT PRIMARY KEY, course_key TEXT,
                                                 assignment_id TEXT, student_id INTEGER);
        INSERT INTO admin_courses VALUES ('demo');
        INSERT INTO bundle_assignment_releases VALUES ('bicycle');
        INSERT INTO platform_students VALUES (1);
        INSERT INTO bundle_submission_receipts VALUES ('first', 'demo', 'bicycle', 1);
        INSERT INTO submission_guidance VALUES ('first', 'demo', 'bicycle', 1, 'teacher', 2, '31분을 확인하세요.',
                                                 '2026-01-01T00:00:00Z', '2026-01-01T00:05:00Z');
    """, step=step)
    original = database.read_bytes()
    backups = []
    monkeypatch.setattr(change, '_verify_backup', lambda *_: backups.append('checked') or 'fresh')
    plan = _switch(campus, 'upgrade-plan')
    assert plan['compatibility'] == proof and plan['backup_required'] and not backups
    assert plan['will_change'] is plan['rollback_supported'] is False
    assert all(re.fullmatch('[0-9a-f]{64}', proof[key]) for key in ('storage_sha256', 'target_sha256'))
    result = _switch(campus)
    assert result['status'] == 'upgraded' and result['data_restored'] is False
    notice = {BATCH: '공통 피드백', FOLLOWUP: '피드백 이후 변화', GUIDED: '입력 비교',
              MAINTENANCE: '과제 검증 화면', WEB_VENDOR: '내장 semver', LEARNER: 'main.py 저장',
              OPENING: '기존 공개 과제', READINESS: '수업 시작 준비', DELIVERY: '배포 전 파일 확인',
              COHORT: '이번 대상 목록', BULK: '여러 테스트 추가', RECEIPT: '접수번호만 조회',
              PORTAL: '수정한 main.py', FEEDBACK: '첫 차이 위치'}[step]
    assert len(backups) == 2 and any(notice in action for action in result['next_steps'])
    if step == DELIVERY:
        assert any('기존 과제는 자동으로 수정되지 않습니다' in action for action in result['next_steps'])
    if step == BULK:
        assert any('피드백' in action for action in result['next_steps'])
    for evidence in (result, change._read(campus[0] / change.RECORD)):
        assert evidence['reviewed_transition'] == step
        assert evidence['migration_required'] is evidence['rollback_supported'] is False
        assert evidence['schema_verification'] == dict(verified=True, from_schema=28, to_schema=28,
                                                       data_changed=False)
    digest = proof['target_sha256']
    proof.clear()
    proof.update(rollback_supported=False, migration_required=False, storage_sha256=digest,
                 source_platform_schema=28, platform_schema=28)
    repeat = _switch(campus)
    assert repeat['status'] == 'up-to-date' and repeat['backup_required'] is False
    assert len(backups) == 2 and database.read_bytes() == original
    _intact(campus, 'new')


@pytest.fixture
def maintenance_pair(guided_pair, monkeypatch):
    _, previous, _ = guided_pair
    target = shutil.copytree(previous, previous.parent / 'maintenance')
    verifier = b'original .18 verifier'
    _put(target, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104918_VERIFIER', module['_sha'](verifier))
    for name in ('src/autograde/instructor_check_feedback.py', 'web/package-lock.json'):
        _put(target, name, (ROOT / name).read_bytes())
    _pack(target)
    end, pin = _dashboard_pin(target)
    monkeypatch.setitem(check.__globals__, '_MAINTENANCE_RELEASES', {end: ('standard', pin)})
    return previous, target, end


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_maintenance_requires_guided_predecessor_and_exact_matching_edition(
        guided_pair, maintenance_pair, edition):
    earlier, _, previous = guided_pair
    old, new, digest = maintenance_pair
    releases = check.__globals__['_MAINTENANCE_RELEASES']
    previous_editions = check.__globals__['_FOLLOWUP_RELEASES']
    previous_editions[previous] = edition, previous_editions[previous][1]
    releases[digest] = edition, releases[digest][1]
    for operation in ('upgrade-plan', 'upgrade'):
        result = check(old, new, operation)
        assert result['reviewed_transition'] == MAINTENANCE
        assert result['edition'] == edition
        assert result['platform_schema'] == result['source_platform_schema'] == 28
        assert result['rollback_supported'] is result['migration_required'] is False
        assert result['storage_sha256'] != result['target_sha256']
        assert result['target_sha256'] == digest
        assert 'reviewed_transition' not in check(new, new, operation)
        for src, dest in ((earlier, new), (new, old)):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(src, dest, operation)
    for operation in ('rollback-plan', 'rollback'):
        with pytest.raises(ValueError, match='복귀 불가'):
            check(old, new, operation)
    releases[digest] = ('standard' if edition == 'google' else 'google'), releases[digest][1]
    with pytest.raises(ValueError, match='같은 판'):
        check(old, new)


@pytest.mark.parametrize('side', [0, 1])
@pytest.mark.parametrize('name', [_VERIFIER, 'web/package-lock.json', 'src/autograde/instructor_check_feedback.py'])
def test_maintenance_declines_rewritten_receipt_and_source(maintenance_pair, side, name):
    old, new, _ = maintenance_pair
    source = maintenance_pair[side]
    _put(source, name, b'replaced')
    if name.startswith('src/'):
        if side == 1:
            with pytest.raises(ValueError, match='서버 wheel'):
                check(old, new)
        # Even repacking the changed source and matching its local manifest
        # cannot make it one of the two verified edition pairs.
        _pack(source)
    _dashboard_pin(source)
    with pytest.raises(ValueError):
        check(old, new)


_VENDOR_INPUTS = (
    'scripts/deploy/web_vendor/provenance.json', 'scripts/deploy/web_vendor/semver/index.js',
    'scripts/deploy/web_vendor/semver/package.json', 'scripts/deploy/web_vendor/semver/LICENSE',
    'scripts/next_semver_rebuild.py',
)


@pytest.fixture
def web_vendor_pair(maintenance_pair, monkeypatch):
    _, old, start = maintenance_pair
    new = shutil.copytree(old, old.parent / 'web-vendor')
    verifier = b'original .19 vendor verifier'
    _put(new, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104919_VERIFIER', module['_sha'](verifier))
    for name in ('src/autograde/pilot_portal_cli.py', 'scripts/deploy/upgrade_release.py'):
        _put(new, name, (ROOT / name).read_bytes())
    for name in _VENDOR_INPUTS:
        _put(new, name, b'reviewed trial component')
    _pack(new)
    end, pin = _dashboard_pin(new)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_WEB_VENDOR_RELEASES', {end: ('standard', pin)})
    return old, new, start, end


@pytest.fixture
def learner_pair(web_vendor_pair, monkeypatch):
    _, old, _, start = web_vendor_pair
    new = shutil.copytree(old, old.parent / 'learner-save')
    verifier = b'original .20 verifier'
    _put(new, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104920_VERIFIER', module['_sha'](verifier))
    _put(new, 'src/autograde/restore_students.py', b'legacy student restore')
    for name in ('src/autograde/python_lab_browser.py', 'src/autograde/python_faculty_studio.py'):
        _put(new, name, (ROOT / name).read_bytes())
    _pack(new)
    end, pin = _dashboard_pin(new)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_LEARNER_RELEASES', {end: ('standard', pin)})
    return old, new, start, end


@pytest.fixture
def opening_pair(learner_pair, monkeypatch):
    _, old, _, start = learner_pair
    new = shutil.copytree(old, old.parent / 'first-course')
    verifier = b'original .21 verifier'
    _put(new, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104921_VERIFIER', module['_sha'](verifier))
    for name in ('src/autograde/restore_students.py', 'src/autograde/instructor_course_start.py',
                 'src/autograde/student_registration.py', 'web/src/features/student/StudentPortal.tsx'):
        _put(new, name, (ROOT / name).read_bytes())
    _pack(new)
    end, pin = _dashboard_pin(new)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_OPENING_RELEASES', {end: ('standard', pin)})
    return old, new, start, end


_READINESS_INPUTS = tuple(f'src/autograde/{name}.py' for name in (
    'google_membership', 'instructor_course_start', 'instructor_python_readiness',
    'instructor_students', 'instructor_web', 'student_registration',
))


@pytest.fixture
def readiness_pair(opening_pair, monkeypatch):
    _, old, _, start = opening_pair
    new = shutil.copytree(old, old.parent / 'course-readiness')
    verifier = b'original .22 verifier'
    _put(new, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104922_VERIFIER', module['_sha'](verifier))
    for name in ('scripts/deploy/upgrade_release.py', *_READINESS_INPUTS):
        _put(new, name, (ROOT / name).read_bytes())
    _pack(new)
    end, pin = _dashboard_pin(new)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_READINESS_RELEASES', {end: ('standard', pin)})
    return old, new, start, end


_DELIVERY_INPUTS = (
    'src/autograde/assignment_admin.py', 'src/autograde/assignment_case_review.py',
    'src/autograde/instructor_browser.py', 'src/autograde/instructor_import_browser.py',
    'src/autograde/python_faculty_studio.py', 'src/autograde/workshops/faculty/author_draft.js',
    'src/autograde/workshops/faculty/faculty_studio.js', 'web/src/features/student/workbench.ts',
    'web/tests/student-continuity.test.ts',
)


@pytest.fixture
def delivery_pair(readiness_pair, monkeypatch):
    _, old, _, start = readiness_pair
    new = shutil.copytree(old, old.parent / 'student-delivery')
    verifier = b'original .23 verifier'
    _put(new, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104923_VERIFIER', module['_sha'](verifier))
    for name in ('scripts/deploy/upgrade_release.py', *_DELIVERY_INPUTS):
        _put(new, name, (ROOT / name).read_bytes())
    _put(new, 'src/autograde/platform_http.py', b'original .23 portal routes')
    _pack(new)
    end, pin = _dashboard_pin(new)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_DELIVERY_RELEASES', {end: ('standard', pin)})
    return old, new, start, end


_COHORT_INPUTS = tuple(f'src/autograde/{name}.py' for name in (
    'batch_guidance', 'instructor_batch_guidance', 'guidance_followup', 'instructor_guidance_followup',
    'instructor_web', 'platform_http',
))


@pytest.fixture
def cohort_pair(delivery_pair, monkeypatch):
    _, old, _, start = delivery_pair
    new = shutil.copytree(old, old.parent / 'feedback-cohort')
    verifier = b'original .24 verifier'
    _put(new, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104924_VERIFIER', module['_sha'](verifier))
    for name in ('scripts/deploy/upgrade_release.py', *_COHORT_INPUTS):
        _put(new, name, (ROOT / name).read_bytes())
    _put(new, 'src/autograde/instructor_web.py', b'original .24 web routes')
    _put(new, 'src/autograde/python_faculty_studio.py', b'original .24 faculty studio')
    _pack(new)
    end, pin = _dashboard_pin(new)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_COHORT_RELEASES', {end: ('standard', pin)})
    return old, new, start, end


def test_original_delivery_verifier_and_payloads_are_not_relabelled():
    assert module['_R104923_VERIFIER'] == 'eef902a3bd880255afcae11248cf6b1ec265ebd6a21762b5333f0ff7d02d7c50'
    assert set(module['_DELIVERY_RELEASES']) == {
        '229d7cf5e51e1e940c4a96e83c29ff27a3321e70c987e57893b2a378d6656704',
        '1b47e3825ae1b9809c5cbfe95818c1bf062ea21bc3c1624e4c5a648ec023a161',
    }
    assert set(module['_DELIVERY_RELEASES']).isdisjoint(module['_COHORT_RELEASES'])
    assert sorted(edition for edition, _ in module['_COHORT_RELEASES'].values()) == ['google', 'standard']


_BULK_INPUTS = (
    'src/autograde/instructor_web.py', 'src/autograde/python_faculty_studio.py',
    'src/autograde/workshops/faculty/bulk_cases.html', 'src/autograde/workshops/faculty/bulk_cases.css',
    'src/autograde/workshops/faculty/bulk_cases.js', 'pyproject.toml',
)


@pytest.fixture
def bulk_pair(cohort_pair, monkeypatch):
    _, old, _, start = cohort_pair
    new = shutil.copytree(old, old.parent / 'bulk-studio')
    for name in (_VERIFIER, 'scripts/deploy/upgrade_release.py', *_BULK_INPUTS):
        _put(new, name, (ROOT / name).read_bytes())
    _pack(new)
    end, pin = _dashboard_pin(new)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_BULK_RELEASES', {end: ('standard', pin)})
    monkeypatch.setitem(check.__globals__, '_R104925_VERIFIER', module['_sha']((new / _VERIFIER).read_bytes()))
    return old, new, start, end


def test_original_cohort_verifier_and_payloads_are_not_relabelled():
    assert module['_R104924_VERIFIER'] == 'a1d0abc9de73a877daf02539397cb9522b1d7e18866e1f04d6ff0fb23c051d8c'
    assert set(module['_COHORT_RELEASES']) == {
        '46a68081bd24f1a68e7de41956086c2c7d08b044af248387eeb9b2c57975ec6d',
        '91b385de07b8bd19f97cc7d273250e044c09382cd8b00b4f071e256347907f71',
    }
    assert module['_BULK_TRANSITION'] == BULK
    assert set(module['_COHORT_RELEASES']).isdisjoint(module['_BULK_RELEASES'])
    assert sorted(edition for edition, _ in module['_BULK_RELEASES'].values()) == ['google', 'standard']


@pytest.mark.parametrize('asset', [name for name in _BULK_INPUTS if 'bulk_cases.' in name])
def test_bulk_rejects_missing_packaged_editor_asset_even_with_rewritten_manifest(bulk_pair, asset):
    old, new, *_ = bulk_pair
    (new / asset).unlink()
    with pytest.raises(ValueError):
        check(old, new)
    _pack(new)
    _dashboard_pin(new)
    for operation in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='스키마 28'):
            check(old, new, operation)


@pytest.mark.parametrize('edition', ['standard', 'google'])
@pytest.mark.parametrize('step,previous,current', [
    (WEB_VENDOR, 'maintenance', 'web_vendor'), (LEARNER, 'web_vendor', 'learner'),
    (OPENING, 'learner', 'opening'), (READINESS, 'opening', 'readiness'),
    (DELIVERY, 'readiness', 'delivery'), (COHORT, 'delivery', 'cohort'), (BULK, 'cohort', 'bulk'),
])
def test_upgrade_only_accepts_same_edition_and_exact_predecessor(request, step, previous, current, edition):
    old, new, start, end = request.getfixturevalue(current + '_pair')
    earlier = request.getfixturevalue(previous + '_pair')[0]
    source_registry, target_registry = f'_{previous.upper()}_RELEASES', f'_{current.upper()}_RELEASES'
    for registry, digest in ((source_registry, start), (target_registry, end)):
        releases = check.__globals__[registry]
        releases[digest] = edition, releases[digest][1]
    for operation in ('upgrade-plan', 'upgrade'):
        result = check(old, new, operation)
        assert result['reviewed_transition'] == step and result['edition'] == edition
        assert result['source_platform_schema'] == result['platform_schema'] == 28
        assert result['rollback_supported'] is result['migration_required'] is False
        assert (result['storage_sha256'], result['target_sha256']) == (start, end)
        for root, side in ((old, 'source'), (new, 'target')):
            manifest = json.loads((root / _MANIFEST).read_bytes())
            assert result[side + '_manifest_sha256'] == module['_fingerprint'](manifest)
            assert 'reviewed_transition' not in check(root, root, operation)
        with pytest.raises(ValueError, match='복귀 불가'):
            check(new, old, operation)
    for operation in ('rollback-plan', 'rollback'):
        for src, dest in ((new, old), (old, new), (new, new)):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(src, dest, operation)
    releases[end] = 'standard' if edition == 'google' else 'google', releases[end][1]
    for operation in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='같은 판'):
            check(old, new, operation)
    releases[end] = 'standard', releases[end][1]
    for operation in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='복귀 불가'):
            check(earlier, new, operation)


@pytest.mark.parametrize('name', [*_VENDOR_INPUTS, _VERIFIER, 'scripts/deploy/upgrade_release.py',
                                  'src/autograde/pilot_portal_cli.py', 'web/package-lock.json'])
@pytest.mark.parametrize('remove', [False, True])
def test_vendor_refuses_pruned_or_rewritten_installer_even_after_rehash(web_vendor_pair, name, remove):
    old, new, _, _ = web_vendor_pair
    if remove:
        (new / name).unlink()
    else:
        _put(new, name, b'unreviewed')
    if name.startswith('src/'):
        _pack(new)
    if remove and name == _VERIFIER:
        manifest = json.loads((new / _MANIFEST).read_bytes())
        manifest.pop(name)
        _put(new, _MANIFEST, json.dumps(manifest).encode())
    else:
        _dashboard_pin(new)
    with pytest.raises(ValueError):
        check(old, new)


@pytest.mark.parametrize('name', [
    'src/autograde/python_lab_browser.py', 'src/autograde/python_faculty_studio.py',
    'scripts/deploy/upgrade_release.py', 'scripts/deploy/web_vendor/semver/index.js',
    'web/package-lock.json',
])
def test_learner_refuses_repacked_or_rewritten_files(learner_pair, name):
    old, new, _, _ = learner_pair
    _put(new, name, b'changed after review')
    if name.startswith('src/'):
        with pytest.raises(ValueError, match='서버 wheel'):
            check(old, new)
        _pack(new)
    _dashboard_pin(new)
    with pytest.raises(ValueError, match='스키마 28'):
        check(old, new)


@pytest.mark.parametrize('side', [0, 1])
def test_learner_pins_distinct_verifiers_on_both_sides_of_upgrade(learner_pair, side):
    old, new, _, _ = learner_pair
    source, other = learner_pair[side], learner_pair[1 - side]
    _put(source, _VERIFIER, (other / _VERIFIER).read_bytes())
    _dashboard_pin(source)
    with pytest.raises(ValueError, match='스키마 28'):
        check(old, new)


@pytest.mark.parametrize('side', [0, 1])
@pytest.mark.parametrize('name', [_VERIFIER, 'src/autograde/restore_students.py',
                                  'web/src/features/student/StudentPortal.tsx',
                                  'src/autograde/instructor_course_start.py'])
def test_opening_rejects_repacked_restore_or_classroom_and_swapped_verifier(opening_pair, side, name):
    old, new, *_ = opening_pair
    source, other = opening_pair[side], opening_pair[1 - side]
    content = (other / name).read_bytes() if name == _VERIFIER else b'unreviewed content'
    _put(source, name, content)
    if name.startswith('src/'):
        _pack(source)
    _dashboard_pin(source)
    for operation in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='스키마 28'):
            check(old, new, operation)


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_missing_opening_pins_deny_both_directions_and_noop(opening_pair, edition):
    old, new, start, end = opening_pair
    original = check.__globals__['_LEARNER_RELEASES']
    original[start] = (edition, original[start][1])
    del check.__globals__['_OPENING_RELEASES'][end]
    for source, target in ((old, new), (new, old), (new, new)):
        with pytest.raises(ValueError):
            check(source, target)


@pytest.mark.parametrize('side', [0, 1])
@pytest.mark.parametrize('pair_name,name', [
    (pair_name, name)
    for pair_name, files in (('readiness_pair', _READINESS_INPUTS), ('delivery_pair', _DELIVERY_INPUTS),
                             ('cohort_pair', _COHORT_INPUTS), ('bulk_pair', _BULK_INPUTS))
    for name in (_VERIFIER, 'scripts/deploy/upgrade_release.py', *files)
])
def test_upgrade_rejects_repacked_files_and_swapped_verifiers(request, pair_name, side, name):
    old, new, *_ = request.getfixturevalue(pair_name)
    source, other = (old, new) if side == 0 else (new, old)
    _put(source, name, (other / name).read_bytes() if name == _VERIFIER else b'unreviewed')
    if name.startswith('src/'):
        _pack(source)
    _dashboard_pin(source)
    for operation in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='스키마 28'):
            check(old, new, operation)


@pytest.mark.parametrize('side', [0, 1])
@pytest.mark.parametrize('previous,current', [('opening', 'readiness'), ('readiness', 'delivery'),
                                              ('delivery', 'cohort'), ('cohort', 'bulk')])
def test_upgrade_requires_both_pins_even_for_repeated_installations(request, previous, current, side):
    old, new, start, end = request.getfixturevalue(current + '_pair')
    registry, digest = ((f'_{previous.upper()}_RELEASES', start), (f'_{current.upper()}_RELEASES', end))[side]
    del check.__globals__[registry][digest]
    unknown = (old, new)[side]
    for source, target in ((old, new), (new, old), (unknown, unknown)):
        for operation in ('upgrade-plan', 'upgrade'):
            with pytest.raises(ValueError):
                check(source, target, operation)


@pytest.fixture
def points_kits(bulk_pair, monkeypatch):
    _, bulk, _, first = bulk_pair
    handoff = shutil.copytree(bulk, bulk.parent / 'handoff')
    _put(handoff, 'src/autograde/assignment_import_help.py', b'approved handoff')
    _pack(handoff)
    second, pin = _dashboard_pin(handoff)
    monkeypatch.setitem(check.__globals__, '_HANDOFF_RELEASES', {second: ('standard', pin)})
    target = shutil.copytree(handoff, bulk.parent / 'points')
    notice = 'src/autograde/workshops/faculty/score_notice.js'
    _put(target, notice, (ROOT / notice).read_bytes())
    _pack(target)
    third, pin = _dashboard_pin(target)
    monkeypatch.setitem(check.__globals__, '_POINTS_RELEASES', {third: ('standard', pin)})
    return bulk, handoff, target


@pytest.mark.parametrize('source_index', [0, 1])
def test_points_compatibility_is_one_way_for_each_origin(points_kits, source_index):
    src, dst = points_kits[source_index], points_kits[2]
    for operation in ('upgrade-plan', 'upgrade'):
        transition = check(src, dst, operation)
        assert transition['reviewed_transition'] == f'points-r10.49.{25 + source_index}-r10.49.27'
        assert transition['storage_sha256'] != transition['target_sha256']
        assert transition['source_platform_schema'] == transition['platform_schema'] == 28
        assert transition['migration_required'] is transition['rollback_supported'] is False
        assert 'reviewed_transition' not in check(dst, dst, operation)
        with pytest.raises(ValueError, match='복귀 불가'):
            check(dst, src, operation)
        with pytest.raises(ValueError, match='복귀 불가'):
            check(points_kits[0], points_kits[1], operation)
    for operation in ('rollback-plan', 'rollback'):
        with pytest.raises(ValueError, match='복귀 불가'):
            check(dst, src, operation)


@pytest.mark.parametrize('rel', [0, 1, 2])
@pytest.mark.parametrize('name', [_VERIFIER, 'web/src/features/student/StudentPortal.tsx'])
def test_points_rejects_tamper_even_if_source_manifest_is_rewritten(points_kits, rel, name):
    _put(points_kits[rel], name, b'unapproved replacement')
    _dashboard_pin(points_kits[rel])
    with pytest.raises(ValueError, match='스키마 28'):
        check(points_kits[rel if rel < 2 else 0], points_kits[2], 'upgrade-plan')


def test_points_declines_cross_edition_and_unknown_origin(points_kits):
    marked = check.__globals__['_POINTS_RELEASES']
    key, (_, pin) = next(iter(marked.items()))
    marked[key] = ('google', pin)
    for source in points_kits[:2]:
        with pytest.raises(ValueError, match='Google'):
            check(source, points_kits[2])
    marked.clear()
    with pytest.raises(ValueError, match='스키마 28'):
        check(points_kits[0], points_kits[2])


_RECEIPT_INPUTS = tuple('web/src/features/student/' + name for name in
                        ('PythonSubmission.tsx', 'StudentPortal.tsx', 'webSubmission.ts'))


@pytest.fixture
def receipt_kits(points_kits, monkeypatch):
    bulk, handoff, old = points_kits
    historic = b'original .25 through .27 verifier'
    monkeypatch.setitem(check.__globals__, '_R104925_VERIFIER', module['_sha'](historic))
    for root in points_kits:
        _put(root, _VERIFIER, historic)
        _dashboard_pin(root)
    new = shutil.copytree(old, old.parent / 'receipt')
    verifier = b'original .28 receipt verifier'
    _put(new, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104928_VERIFIER', module['_sha'](verifier))
    _put(new, 'scripts/deploy/upgrade_release.py', b'original .28 upgrade script')
    _put(new, _RECEIPT_INPUTS[0], b'original .28 receipt submission')
    for name in _RECEIPT_INPUTS[1:]:
        _put(new, name, (ROOT / name).read_bytes())
    digest, pin = _dashboard_pin(new)
    assert digest in check.__globals__['_POINTS_RELEASES']
    assert pin != check.__globals__['_POINTS_RELEASES'][digest][1]
    monkeypatch.setitem(check.__globals__, '_RECEIPT_RELEASES', {digest: pin})
    return bulk, handoff, old, new, digest


def test_receipt_keeps_the_original_points_server_and_verifier():
    assert module['_R104925_VERIFIER'] == '5b45aac55b998daec8bd7a0a411e2879e0c3ca2c278b7cca74bfcdfc1532605e'
    assert module['_RECEIPT_RELEASES'].keys() == module['_POINTS_RELEASES'].keys()
    assert {edition for edition, _ in module['_POINTS_RELEASES'].values()} == {'standard', 'google'}
    for digest, pin in module['_RECEIPT_RELEASES'].items():
        assert re.fullmatch('[0-9a-f]{64}', pin) and module['_POINTS_RELEASES'][digest][1] != pin


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_receipt_only_accepts_points_to_receipt_with_matching_pins(receipt_kits, edition):
    bulk, handoff, old, new, digest = receipt_kits
    known = check.__globals__['_POINTS_RELEASES']
    known[digest] = (edition, known[digest][1])
    for operation in ('upgrade-plan', 'upgrade'):
        result = check(old, new, operation)
        assert result['reviewed_transition'] == RECEIPT and result['edition'] == edition
        assert result['storage_sha256'] == result['target_sha256'] == digest
        assert result['source_manifest_sha256'] != result['target_manifest_sha256']
        assert result['migration_required'] is result['rollback_supported'] is False
        for origin in (old, new):
            assert 'reviewed_transition' not in check(origin, origin, operation)
        for earlier in (bulk, handoff):
            with pytest.raises(ValueError, match='같은 판|Google'):
                check(earlier, new, operation)
        with pytest.raises(ValueError, match='복귀 불가'):
            check(new, old, operation)
    for operation in ('rollback-plan', 'rollback'):
        for start, end in ((old, new), (new, old), (new, new)):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(start, end, operation)


def test_receipt_rejects_google_target_for_standard_origin(receipt_kits):
    _, _, old, new, _ = receipt_kits
    _put(new, 'release/server-requirements.txt', b'google lock')
    digest, pin = _dashboard_pin(new)
    check.__globals__['_POINTS_RELEASES'][digest] = ('google', '0' * 64)
    check.__globals__['_RECEIPT_RELEASES'][digest] = pin
    with pytest.raises(ValueError, match='Google'):
        check(old, new, 'upgrade-plan')


@pytest.mark.parametrize('target', [False, True])
@pytest.mark.parametrize('name', [_VERIFIER, 'scripts/deploy/upgrade_release.py', *_RECEIPT_INPUTS])
def test_receipt_rejects_rewritten_manifest_and_swapped_verifier(receipt_kits, target, name):
    _, _, old, new, _ = receipt_kits
    root, other = (new, old) if target else (old, new)
    _put(root, name, (other / name).read_bytes() if name == _VERIFIER else b'unreviewed')
    _dashboard_pin(root)
    for operation in ('upgrade', 'upgrade-plan'):
        with pytest.raises(ValueError, match='스키마 28'):
            check(old, new, operation)


_PORTAL_INPUTS = (
    'scripts/deploy/upgrade_release.py', 'scripts/deploy/deploy.py',
    'web/src/features/student/PythonSubmission.tsx', 'web/src/app/error.tsx',
    'web/src/app/not-found.tsx', 'web/src/components/PortalRecovery.tsx',
    'web/src/components/portalRecovery.module.css',
)
_PORTAL_SERVER = 'src/autograde/instructor_results_settings.py'
_PORTAL_LOCK = 'release/server-requirements.txt'


@pytest.fixture
def portal_kits(receipt_kits, monkeypatch):
    _, _, points, receipt, start = receipt_kits
    portal = shutil.copytree(receipt, receipt.parent / 'portal')
    verifier = b'original .29 portal verifier'
    _put(portal, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104929_VERIFIER', module['_sha'](verifier))
    for name in (*_PORTAL_INPUTS, _PORTAL_SERVER):
        _put(portal, name, (ROOT / name).read_bytes())
    _put(portal, _PORTAL_LOCK, b'.29 portal server lock')
    _pack(portal)
    end, pin = _dashboard_pin(portal)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_PORTAL_RELEASES', {end: ('standard', pin)})
    return points, receipt, portal, start, end


def test_portal_pins_distinguish_server_payloads_and_keep_receipt_verifier():
    assert module['_R104928_VERIFIER'] == 'aa1840f6cd96a70edb96eaf3e1856c94449af514a2a6148937e3f66251c46884'
    pins = module['_PORTAL_RELEASES']
    assert pins.keys().isdisjoint(module['_RECEIPT_RELEASES'])
    assert sorted(edition for edition, _ in pins.values()) == ['google', 'standard']
    for digest, (_, pin) in pins.items():
        assert re.fullmatch('[0-9a-f]{64}', digest) and re.fullmatch('[0-9a-f]{64}', pin)


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_portal_upgrades_matching_receipt_once_and_repeats_safely(portal_kits, edition):
    points, receipt, portal, start, end = portal_kits
    for key, digest in (('_POINTS_RELEASES', start), ('_PORTAL_RELEASES', end)):
        known = check.__globals__[key]
        known[digest] = (edition, known[digest][1])
    for operation in ('upgrade-plan', 'upgrade'):
        result = check(receipt, portal, operation)
        assert result['reviewed_transition'] == PORTAL and result['edition'] == edition
        assert result['source_platform_schema'] == result['platform_schema'] == 28
        assert result['storage_sha256'] == start and result['target_sha256'] == end
        assert result['source_manifest_sha256'] != result['target_manifest_sha256']
        assert result['migration_required'] is result['rollback_supported'] is False
        repeat = check(portal, portal, operation)
        assert 'reviewed_transition' not in repeat and repeat['storage_sha256'] == end
        # .27 and .28 share their backend. Only .28 has the receipt manifest.
        for origin, target in ((points, portal), (portal, receipt), (portal, points)):
            with pytest.raises(ValueError, match=r'R10\.49\.28에서 같은 판의 R10\.49\.29'):
                check(origin, target, operation)
    for operation in ('rollback-plan', 'rollback'):
        for origin, target in ((receipt, portal), (portal, receipt), (portal, portal)):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(origin, target, operation)


@pytest.mark.parametrize('google_target', [True, False])
def test_portal_blocks_both_edition_switches(portal_kits, google_target):
    _, receipt, portal, start, end = portal_kits
    key, digest = ('_PORTAL_RELEASES', end) if google_target else ('_POINTS_RELEASES', start)
    known = check.__globals__[key]
    known[digest] = ('google', known[digest][1])
    for operation in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='Google'):
            check(receipt, portal, operation)


@pytest.fixture
def feedback_kits(portal_kits, monkeypatch):
    _, receipt, portal, _, start = portal_kits
    current = shutil.copytree(portal, portal.parent / 'feedback')
    for name in (_VERIFIER, 'src/autograde/assignment_admin_grader.py',
                 'web/src/features/student/StudentScores.tsx'):
        _put(current, name, (ROOT / name).read_bytes())
    _put(current, _PORTAL_LOCK, b'.30 feedback server lock')
    _pack(current)
    end, pin = _dashboard_pin(current)
    assert start != end
    monkeypatch.setitem(check.__globals__, '_FEEDBACK_RELEASES', {end: ('standard', pin)})
    return receipt, portal, current, start, end


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_feedback_only_updates_matching_portal_or_repeats(feedback_kits, edition):
    old, portal, current, start, end = feedback_kits
    for key, digest in (('_POINTS_RELEASES', next(iter(check.__globals__['_RECEIPT_RELEASES']))),
                        ('_PORTAL_RELEASES', start), ('_FEEDBACK_RELEASES', end)):
        registry = check.__globals__[key]
        registry[digest] = (edition, registry[digest][1])
    for operation in ('upgrade-plan', 'upgrade'):
        proof = check(portal, current, operation)
        assert proof['reviewed_transition'] == FEEDBACK and proof['edition'] == edition
        assert proof['source_platform_schema'] == proof['platform_schema'] == 28
        assert proof['storage_sha256'] == start and proof['target_sha256'] == end
        assert proof['migration_required'] is proof['rollback_supported'] is False
        assert 'reviewed_transition' not in check(current, current, operation)
        for source, target in ((old, current), (current, portal)):
            with pytest.raises(ValueError, match=r'R10\.49\.29에서 같은 판의 R10\.49\.30'):
                check(source, target, operation)
    for operation in ('rollback-plan', 'rollback'):
        with pytest.raises(ValueError, match='복귀 불가'):
            check(current, portal, operation)


@pytest.mark.parametrize('side', ['_PORTAL_RELEASES', '_FEEDBACK_RELEASES'])
def test_feedback_rejects_edition_switch(feedback_kits, side):
    _, portal, current, start, end = feedback_kits
    digest = start if side == '_PORTAL_RELEASES' else end
    registry = check.__globals__[side]
    registry[digest] = ('google', registry[digest][1])
    with pytest.raises(ValueError, match='Google'):
        check(portal, current, 'upgrade')


@pytest.mark.parametrize('name', [_VERIFIER, 'src/autograde/assignment_admin_grader.py',
                                  'web/src/features/student/StudentScores.tsx', _PORTAL_LOCK])
def test_feedback_blocks_swapped_grader_and_regenerated_manifest(feedback_kits, name):
    _, portal, current, _, _ = feedback_kits
    _put(current, name, (portal / name).read_bytes() if name == _VERIFIER else b'unreviewed')
    if name.startswith('src/'):
        _pack(current)
    _dashboard_pin(current)
    for operation in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='스키마 28'):
            check(portal, current, operation)


@pytest.mark.parametrize('target', [False, True])
@pytest.mark.parametrize('name', [_VERIFIER, *_PORTAL_INPUTS, _PORTAL_LOCK, _PORTAL_SERVER])
def test_portal_rejects_rehashed_payloads_and_swapped_verifier(portal_kits, target, name):
    _, receipt, portal, _, _ = portal_kits
    root, other = (portal, receipt) if target else (receipt, portal)
    _put(root, name, (other / name).read_bytes() if name == _VERIFIER else b'unreviewed')
    if name == _PORTAL_SERVER:
        _pack(root)
    _dashboard_pin(root)
    for operation in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='스키마 28'):
            check(receipt, portal, operation)
