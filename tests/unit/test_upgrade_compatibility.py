"""Reversible institution updates must compare the packaged server, not its version string."""
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
module = runpy.run_path(str(ROOT / 'scripts/deploy/upgrade_compatibility.py'))
check = module['check_compatibility']


def _put(root, name, content):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


# Freeze historical wheel inputs instead of rewriting the current state and
# bundle implementation every time its admission, feedback or query code changes.
# State and backup retain their exact pre-guidance fixture checksums. Bundle is
# the unchanged original from the reviewed .38 archive. Never import these files.
_V27 = {
    "platform_state.py": "3fe83251fc09edb55d7fa5ff84c790334abeb0526ec20af4d267b90f2772effc",
    "deployment_backup.py": "23538e432ecbc510848f7b2a14a2283631c620507137badae2866a62e636e1c3",
    "platform_bundle.py": "bf9504a396ae4157fadc487569b923a95509eb4005021226050d95c854b91206",
}


def _v27_bytes(name):
    with zipfile.ZipFile(ROOT / 'tests/fixtures/upgrade/schema27.zip') as archive:
        assert sorted(archive.namelist()) == sorted(_V27)
        source = archive.read(name)
    assert hashlib.sha256(source).hexdigest() == _V27[name]
    return source


def _support_v27():
    # The six other declarations belong to the same reviewed R10.49.3
    # standard installer, including its instructor identity and rubric store.
    # Do not combine a historical wheel with live declarations from src/.
    path = ROOT / 'tests/fixtures/upgrade/schema27-support.zip'
    assert hashlib.sha256(path.read_bytes()).hexdigest() == 'b7e2d00dfee6855e9fbb118a978f9371746e944ce31c7f5cd32cd3e0da9082f9'
    with zipfile.ZipFile(path) as archive:
        keys = [key for key in module['_DECLARATIONS'] if Path(key).name not in _V27]
        assert sorted(archive.namelist()) == sorted(keys)
        return {key: archive.read(key) for key in keys}


def _pack(root, version='0.1.0', *, override=None, extra=None):
    path = root / 'release' / f'school_autograde-{version}-py3-none-any.whl'
    for old in path.parent.glob('*.whl'):
        old.unlink()
    prefix = f'school_autograde-{version}.dist-info/'
    data = {p.relative_to(root / 'src').as_posix(): p.read_bytes() for p in (root / 'src').rglob('*')
            if p.is_file()}
    data.update({
        prefix + 'METADATA': f'Name: school-autograde\nVersion: {version}\n\nNotes for {version}'.encode(),
        prefix + 'entry_points.txt': b'[console_scripts]\nautograde = autograde.cli:main\n',
        prefix + 'top_level.txt': b'autograde\n',
        prefix + 'WHEEL': b'Wheel-Version: 1.0\n',
        prefix + 'RECORD': f'fixture-record-{version}'.encode(),
    })
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, value in (data | (override or {})).items():
            archive.writestr(name, value)
        if extra:
            archive.writestr(extra, b'unexpected')
    return path


@pytest.fixture
def pair(tmp_path):
    old, new = tmp_path / 'current', tmp_path / 'candidate'
    support = _support_v27()
    for key in module['_CONFIG']:
        if key.startswith('release/'):
            data = b'hash-locked fixture'
        else:
            data = support[key] if key in support else (ROOT / key).read_bytes()
        _put(old, key, data)
    for key in module['_DECLARATIONS']:
        if key.startswith('autograde/'):
            if Path(key).name in _V27:
                data = _v27_bytes(Path(key).name)
            else:
                data = support[key]
            _put(old, 'src/' + key, data)
    for name in ('pilot_config.py', 'student_registration.py', 'learning_checkpoints.py', 'assignment_admin.py',
                 'student_material_batch_schema.py', 'web_tokens.css'):
        _put(old, 'src/autograde/' + name, (ROOT / 'src/autograde' / name).read_bytes())
    # Neither release may be imported during a compatibility check.
    _put(old, 'src/autograde/__init__.py', b'raise AssertionError("release imported")')
    _pack(old)
    payload = module['_inspect'](old)
    declared = {key: payload[key] for key in module['_DECLARATIONS']}
    assert module['_fingerprint'](declared) == module['_R1049_DECLARATIONS']
    shutil.copytree(old, new)
    return old, new


@pytest.mark.parametrize('name, module_name, transition', [
    ('_PREVIEW_PAIR', 'instructor_student_preview', 'python-preview-r5-r8.1'),
    ('_PUBLIC_CHECK_PAIR', 'operations_public', 'public-tls-r8.2-r8.3'),
    ('_RESTORE_REVIEW_PAIR', 'restore_students', 'restore-review-r8.3-r8.4'),
    ('_CLASSROOM_PROXY_PAIR', 'classroom_proxy', 'classroom-proxy-r8.4-r8.5'),
    ('_TEACHING_PAIR', 'instructor_teaching', 'instructor-teaching-r8.5-r8.6'),
    ('_CLASSROOM_START_PAIR', 'instructor_assignment_handoff', 'classroom-start-r8.6-r8.9'),
    ('_INSTRUCTOR_PRACTICE_PAIR', 'instructor_check_feedback', 'instructor-practice-r8.9-r9.0'),
    ('_CASE_COMPARISON_PAIR', 'instructor_case_insights', 'case-comparison-r9.0-r9.1'),
    ('_GRADING_PROGRESS_PAIR', 'instructor_results_query', 'grading-progress-r9.1-r9.2'),
    ('_WORKSHOP_CATALOG_PAIR', 'python_workshop', 'workshop-catalog-r9.2-r9.3'),
    ('_RECEIPT_FEEDBACK_PAIR', 'instructor_feedback', 'receipt-feedback-r9.3-r9.5'),
    ('_PYTHON_FIRST_CASE_PAIR', 'fixed_stdio_grader', 'python-first-case-r9.5-r9.6'),
    ('_RESULTS_SCOPE_PAIR', 'instructor_results_settings', 'results-scope-r9.6-r9.8'),
    ('_PORTAL_PRACTICE_PAIR', 'python_lab_sharing', 'python-portal-practice-r9.8-r10.4'),
    ('_PYTHON_PRECHECK_PAIR', 'instructor_teaching', 'python-precheck-r10.4-r10.8'),
    ('_PYTHON_TABLE_PAIR', 'instructor_case_table', 'python-table-r10.8-r10.10'),
    ('_RECOVERY_PUBLICATIONS_PAIR', 'restore_students', 'restore-publications-r10.10-r10.11'),
    ('_ASSIGNMENT_TRANSFER_PAIR', 'instructor_import_browser', 'assignment-transfer-r10.11-r10.13'),
    ('_SEMESTER_PAIR', 'python_semester', 'python-semester-r10.13-r10.21'),
    ('_SEMESTER_BATCH_PAIR', 'instructor_semester_picker', 'python-semester-r10.13-r10.22'),
    ('_SEMESTER_PLANNING_PAIR', 'instructor_assignment_catalog', 'semester-planning-r10.21-r10.22'),
    ('_OPENING_PAIR', 'instructor_results_query', 'semester-opening-r10.22-r10.23'),
    ('_STUDENT_FEEDBACK_PAIR', 'student_attempt_view', 'student-feedback-r10.23-r10.27'),
    ('_PYTHON_WEB_PAIR', 'python_web_submission', 'python-web-r10.27-r10.30'),
    ('_WEB_CLASS_PAIR', 'instructor_web', 'web-class-r10.30-r10.31'),
])
def test_reviewed_transition_requires_both_exact_backend_fingerprints(pair, monkeypatch, name, module_name, transition):
    old, new = pair
    key = f'src/autograde/{module_name}.py'
    _put(new, key, b'PREVIEW = 1\n')
    _pack(new)
    with pytest.raises(ValueError, match='별도 이전'):
        check(old, new)
    pins = frozenset(module['_fingerprint'](module['_inspect'](p)) for p in pair)
    monkeypatch.setitem(check.__globals__, name, pins)
    if name == '_PYTHON_FIRST_CASE_PAIR':
        monkeypatch.setitem(check.__globals__, '_R95_SERVER', module['_fingerprint'](module['_inspect'](old)))
    if name in ('_SEMESTER_PAIR', '_SEMESTER_BATCH_PAIR'):
        monkeypatch.setitem(check.__globals__, '_R1013_SERVER', module['_fingerprint'](module['_inspect'](old)))
    if name == '_OPENING_PAIR':
        monkeypatch.setitem(check.__globals__, '_R1022_SERVER', module['_fingerprint'](module['_inspect'](old)))
    if name == '_STUDENT_FEEDBACK_PAIR':
        monkeypatch.setitem(check.__globals__, '_R1023_SERVER', module['_fingerprint'](module['_inspect'](old)))
    if name == '_PYTHON_WEB_PAIR':
        monkeypatch.setitem(check.__globals__, '_R1027_SERVER', module['_fingerprint'](module['_inspect'](old)))
    forward = check(old, new)
    reverse = check(new, old)
    assert 'requires_feedback_check' not in forward and 'student_rollback_notice' not in forward
    if name == '_STUDENT_FEEDBACK_PAIR':
        assert reverse['requires_feedback_check'] is True
        assert 'R10.23' in reverse['student_rollback_notice'] and '직전' in reverse['student_rollback_notice']
    elif name == '_PYTHON_WEB_PAIR':
        assert 'R10.28' in reverse['student_rollback_notice'] and '웹 공식 제출' in reverse['student_rollback_notice']
    else:
        assert 'requires_feedback_check' not in reverse and 'student_rollback_notice' not in reverse
    assert 'semester_rollback_notice' not in forward
    if name in ('_SEMESTER_PAIR', '_SEMESTER_BATCH_PAIR'):
        assert '수령 예정 과제' in reverse['semester_rollback_notice']
        assert '개별 일정' in reverse['semester_rollback_notice']
    elif name == '_OPENING_PAIR':
        assert '미제출' in reverse['semester_rollback_notice']
    else:
        assert 'semester_rollback_notice' not in reverse
    assert 'requires_legacy_recipe_check' not in forward
    assert reverse.get('requires_legacy_recipe_check') is (True if name == '_PYTHON_FIRST_CASE_PAIR' else None)
    assert forward['reviewed_transition'] == transition
    assert reverse['reviewed_transition'] == transition
    assert forward['migration_required'] is reverse['migration_required'] is False
    if name in ('_CLASSROOM_PROXY_PAIR', '_CLASSROOM_START_PAIR', '_WEB_CLASS_PAIR'):
        assert forward['proxy_policy'] == reverse['proxy_policy'] == 'manual-review-required'
    else:
        assert 'proxy_policy' not in forward and 'proxy_policy' not in reverse
    assert forward['target_sha256'] == reverse['storage_sha256']
    assert forward['storage_sha256'] == reverse['target_sha256']
    _put(new, key, b'PREVIEW = 2\n')
    _pack(new)
    for paths in ((old, new), (new, old)):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)


def test_browser_handoff_requires_the_editor_and_both_reviewed_server_modules(pair, monkeypatch):
    previous, handoff = pair
    changes = ('instructor_assignment_handoff', 'instructor_web')
    for name in changes:
        _put(handoff, f'src/autograde/{name}.py', b'BROWSER_HANDOFF = True\n')
    _pack(handoff)
    fingerprint = module['_fingerprint']
    old, new = (fingerprint(module['_inspect'](root)) for root in pair)
    pins = frozenset((old, new))
    monkeypatch.setitem(check.__globals__, '_R1031_SERVER', old)
    monkeypatch.setitem(check.__globals__, '_BROWSER_HANDOFF_PAIR', pins)
    directions = ((previous, handoff), (handoff, previous))
    # R10.31 shares the R10.32 server pin. Even a complete R10.33 frontend
    # on the other side must not allow a direct switch to or from R10.31.
    assets = {key: key.encode() for key in module['_R1032_BROWSER']}
    monkeypatch.setitem(check.__globals__, '_R1032_BROWSER',
                        {key: module['_sha'](value) for key, value in assets.items()})
    for path, content in assets.items():
        _put(handoff, path, content)
    for paths in directions:
        with pytest.raises(ValueError, match='R10.32'):
            check(*paths)
    for path, content in assets.items():
        _put(previous, path, content)
    for paths, start, end in ((directions[0], old, new), (directions[1], new, old)):
        assert check(*paths) == dict(module['_FORMATS'], migration_required=False, storage_sha256=start,
                                    target_sha256=end, reviewed_transition='browser-handoff-r10.32-r10.33')
    for path, content in assets.items():
        _put(previous, path, b'wrong asset')
        for paths in directions:
            with pytest.raises(ValueError, match='R10.32'):
                check(*paths)
        _put(previous, path, content)
    for name in (*changes, 'unrelated'):
        key = f'src/autograde/{name}.py'
        _put(handoff, key, b'UNREVIEWED = True\n')
        _pack(handoff)
        for paths in directions:
            with pytest.raises(ValueError, match='별도 이전'):
                check(*paths)
        if name in changes:
            _put(handoff, key, b'BROWSER_HANDOFF = True\n')


def test_faculty_upgrade_requires_the_matching_student_decoder_in_both_directions(pair, monkeypatch):
    old, new = pair
    _put(new, 'src/autograde/python_faculty.py', b'EDITOR = True\n')
    _pack(new)
    pins = [module['_fingerprint'](module['_inspect'](source)) for source in pair]
    monkeypatch.setitem(check.__globals__, '_R1035_SERVER', pins[1])
    monkeypatch.setitem(check.__globals__, '_FACULTY_PAIR', frozenset(pins))
    monkeypatch.setitem(check.__globals__, '_COURSE_DECODER', module['_sha'](b'paired decoder'))
    file = 'web/src/features/student/practicePackage.ts'
    _put(old, file, b'paired decoder')
    for value in (None, b'unknown version', b'paired decoder'):
        if value:
            _put(new, file, value)
        for paths in ((old, new), (new, old)):
            if value == b'paired decoder':
                assert check(*paths)['reviewed_transition'] == 'faculty-editor-r10.34-r10.35'
            else:
                with pytest.raises(ValueError, match='학생 포털 버전'):
                    check(*paths)


@pytest.mark.parametrize(("profile", "transition"), [
    ("_DRAFT_PAIR", "faculty-draft-r10.35-r10.36"),
    ("_DRAIN_PAIR", "portal-drain-r10.36-r10.37"),
    ("_STUDIO_PAIR", "faculty-studio-r10.37-r10.38"),
    ("_SEMESTER_CHECK_PAIR", "semester-check-r10.38-r10.39"),
])
def test_draft_upgrade_pairs_shared_pc_files_with_each_server_and_checks_rollback(
        pair, monkeypatch, profile, transition):
    old, new = pair
    _put(new, 'src/autograde/python_faculty.py', b'EDITOR = 2\n')
    _pack(new)
    pins = [module['_fingerprint'](module['_inspect'](source)) for source in pair]
    if profile == '_DRAFT_PAIR':
        monkeypatch.setitem(check.__globals__, '_R1035_SERVER', pins[0])
    monkeypatch.setitem(check.__globals__, profile, frozenset(pins))
    ui = {name: tuple(module['_sha'](str(i).encode()) for i in range(2)) for name in module['_DRAFT_UI']}
    monkeypatch.setitem(check.__globals__, '_DRAFT_UI', ui)
    monkeypatch.setitem(check.__globals__, '_COURSE_DECODER', module['_sha'](b'decoder'))
    prefix = 'web/src/features/student/'
    for index, source in enumerate(pair):
        for name in ui:
            _put(source, prefix + name, str(index if profile == '_DRAFT_PAIR' else 1).encode())
        _put(source, prefix + 'practicePackage.ts', b'decoder')
    for paths in (pair, (new, old)):
        assert check(*paths)['reviewed_transition'] == transition
        for root in paths:
            for name in (*ui, 'practicePackage.ts'):
                path = root / (prefix + name)
                expected = path.read_bytes()
                path.write_bytes(b'other release')
                with pytest.raises(ValueError, match='학생 포털 버전'):
                    check(*paths)
                path.write_bytes(expected)


@pytest.fixture
def r1047_ui():
    """Reviewed R10.47 sources from 2faf7b91b626e0e998918b09a47a8465c6dddc54.

    The current report editor is a newer product. Verify the historical files
    against the actual release pins independently of the checkout under test.
    """
    pins = module['_R1047_UI']
    with zipfile.ZipFile(ROOT / 'tests/fixtures/upgrade/r1047-student-ui.zip') as archive:
        assert sorted(archive.namelist()) == sorted(pins)
        sources = {name: archive.read(name) for name in pins}
    assert {name: module['_sha'](raw) for name, raw in sources.items()} == pins
    return sources


@pytest.fixture
def receipt_ui(monkeypatch, r1047_ui):
    """Model the earlier versions of UI files edited since R10.44."""
    historic = {}
    for group, names in (
        ('_RECEIPT_UI', ('StudentPortal.tsx',)),
        ('_DRAFT_UI', ('PracticeEditor.tsx', 'student.module.css')),
        ('_RESUME_UI', ('PracticeLaunch.tsx', 'PythonSubmission.tsx')),
    ):
        for name in names:
            old, pinned = module[group][name]
            if name == 'StudentPortal.tsx':
                assert pinned == '36867beccabbb86ec769e168a6822215b2556b63749fc1f176529e2d2e54eb52'
            else:
                assert pinned == module['_R1045_UI'][name]
            historic[name] = ('R10.44 fixture ' + name).encode()
            monkeypatch.setitem(module[group], name, (old, module['_sha'](historic[name])))
    return lambda key: historic[key] if key in historic else r1047_ui[key]


def test_receipt_recovery_requires_the_matching_student_portal_in_both_directions(pair, monkeypatch, receipt_ui):
    previous, current = pair
    prefix = 'web/src/features/student/'
    # Current unmodified components, historical portal fixture and synthetic prior UI.
    pins = {}
    for name, (_, expected) in module['_RECEIPT_UI'].items():
        original = _put(previous, prefix + name, name.encode())
        new = _put(current, prefix + name, receipt_ui(name))
        assert module['_sha'](new.read_bytes()) == expected
        pins[name] = (module['_sha'](original.read_bytes()), expected)
    monkeypatch.setitem(check.__globals__, '_COURSE_DECODER', module['_sha'](b'R10.40 decoder'))
    for root in pair:
        for name in ('PracticeEditor.tsx', 'student.module.css', 'practicePackage.ts'):
            raw = b'R10.40 decoder' if name == 'practicePackage.ts' else receipt_ui(name)
            _put(root, prefix + name, raw)
    _put(current, 'src/autograde/instructor_assignment_handoff.py', b'RECEIPT = True\n')
    _pack(current)
    servers = [module['_fingerprint'](module['_inspect'](p)) for p in pair]
    monkeypatch.setitem(check.__globals__, '_RECEIPT_RECOVERY_PAIR', frozenset(servers))
    monkeypatch.setitem(check.__globals__, '_R1040_SERVER', servers[1])
    monkeypatch.setitem(check.__globals__, '_RECEIPT_UI', pins)
    for paths in (pair, pair[::-1]):
        result = check(*paths)
        assert result['reviewed_transition'] == 'receipt-recovery-r10.39-r10.40'
        assert not result['migration_required'] and 'proxy_policy' not in result
        for name in pins:
            path = paths[0] / prefix / name
            expected = path.read_bytes()
            path.write_bytes((paths[1] / prefix / name).read_bytes())
            with pytest.raises(ValueError, match='학생 포털 버전'):
                check(*paths)
            path.write_bytes(expected)


def test_resume_practice_requires_both_decoder_and_file_picker_for_upgrade_and_rollback(pair, monkeypatch, receipt_ui):
    previous, current = pair
    prefix = 'web/src/features/student/'
    for name in set(module['_DRAFT_UI']) | set(module['_RECEIPT_UI']):
        for root in pair:
            _put(root, prefix + name, receipt_ui(name))
    pins = {}
    for name, (_, expected) in module['_RESUME_UI'].items():
        before = _put(previous, prefix + name, name.encode())
        after = _put(current, prefix + name, receipt_ui(name))
        assert module['_sha'](after.read_bytes()) == expected
        pins[name] = (module['_sha'](before.read_bytes()), expected)
    _put(current, 'src/autograde/python_lab_browser.py', b'NOTICE_COUNT = 14\n')
    _pack(current)
    servers = [module['_fingerprint'](module['_inspect'](p)) for p in pair]
    monkeypatch.setitem(check.__globals__, '_RESUME_PRACTICE_PAIR', frozenset(servers))
    monkeypatch.setitem(check.__globals__, '_R1041_SERVER', servers[1])
    monkeypatch.setitem(check.__globals__, '_RESUME_UI', pins)
    for a, b in (pair, pair[::-1]):
        result = check(a, b)
        assert result['reviewed_transition'] == 'resume-practice-r10.40-r10.41'
        assert not result['migration_required'] and 'proxy_policy' not in result
        for name in pins:
            path = a / prefix / name
            original = path.read_bytes()
            path.write_bytes((b / prefix / name).read_bytes())
            with pytest.raises(ValueError, match='학생 포털 버전'):
                check(a, b)
            path.write_bytes(original)


def test_term_schedule_preserves_dates_and_requires_matching_portal_without_proxy_change(pair, monkeypatch, receipt_ui):
    previous, current = pair
    prefix = 'web/src/features/student/'
    for root in pair:
        for name in {**module['_DRAFT_UI'], **module['_RECEIPT_UI'], **module['_RESUME_UI']}:
            _put(root, prefix + name, receipt_ui(name))
    name = 'src/autograde/python_term_import.py'
    _put(current, name, (ROOT / name).read_bytes())
    _pack(current)
    servers = [module['_fingerprint'](module['_inspect'](p)) for p in pair]
    monkeypatch.setitem(check.__globals__, '_SCHEDULE_PAIR', frozenset(servers))
    monkeypatch.setitem(check.__globals__, '_R1043_SERVER', servers[0])
    for a, b in (pair, pair[::-1]):
        result = check(a, b)
        assert result['reviewed_transition'] == 'term-schedule-r10.43-r10.44'
        assert not result['migration_required'] and 'proxy_policy' not in result
        assert ('일정' in result.get('semester_rollback_notice', '')) == (b == previous)
    (current / prefix / 'StudentPortal.tsx').write_bytes((ROOT / prefix / 'StudentPortal.tsx').read_bytes())
    with pytest.raises(ValueError, match='학생 포털 버전'):
        check(previous, current)


@pytest.fixture
def r1046_ui(monkeypatch, r1047_ui):
    """Only StudentPortal has changed since the reviewed R10.46 web build."""
    previous = module['_R1046_UI']
    current = module['_R1047_UI']
    assert current.keys() == previous.keys()
    assert [key for key in current if current[key] != previous[key]] == ['StudentPortal.tsx']
    assert previous['StudentPortal.tsx'] == '770b62e95b5941ff6bfffb275cf39938aae0a209e26ad9ffcc445f50dd475a1b'
    source = r1047_ui.copy()
    assert {name: module['_sha'](raw) for name, raw in source.items()} == current
    source['StudentPortal.tsx'] = b'R10.46 student portal fixture'
    monkeypatch.setitem(previous, 'StudentPortal.tsx', module['_sha'](source['StudentPortal.tsx']))
    return source


def test_practice_guidance_requires_matching_editors_for_upgrade_and_rollback(pair, monkeypatch, r1046_ui):
    previous, current = pair
    prefix = 'web/src/features/student/'
    prior = module['_R1045_UI']
    candidate = module['_R1046_UI']
    assert candidate.keys() - prior.keys() == {'SubmissionDeadline.tsx'}
    assert prior['StudentPortal.tsx'] != module['_RECEIPT_UI']['StudentPortal.tsx'][1]
    for name, expected in candidate.items():
        raw = r1046_ui[name]
        assert module['_sha'](raw) == expected
        _put(current, prefix + name, raw)
        if name in prior:
            if prior[name] != expected:
                raw = ('R10.45 fixture ' + name).encode()
                monkeypatch.setitem(prior, name, module['_sha'](raw))
            _put(previous, prefix + name, raw)
    for name in ('src/autograde/instructor_browser.py', 'src/autograde/instructor_check_feedback.py'):
        _put(current, name, (ROOT / name).read_bytes())
    _pack(current)
    servers = [module['_fingerprint'](module['_inspect'](p)) for p in pair]
    monkeypatch.setitem(check.__globals__, '_GUIDANCE_PAIR', frozenset(servers))
    monkeypatch.setitem(check.__globals__, '_R1046_SERVER', servers[1])
    for paths in (pair, pair[::-1]):
        result = check(*paths)
        assert result['reviewed_transition'] == 'practice-guidance-r10.45-r10.46'
        assert not result['migration_required'] and 'proxy_policy' not in result
        for root, pins in ((previous, prior), (current, candidate)):
            for name in pins:
                path = root / prefix / name
                original = path.read_bytes()
                path.write_bytes(b'different portal')
                with pytest.raises(ValueError, match='학생 포털 버전'):
                    check(*paths)
                path.write_bytes(original)
    _put(current, 'src/autograde/instructor_check_feedback.py', b'unreviewed')
    _pack(current)
    for paths in (pair, pair[::-1]):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)


def test_grade_continuity_binds_both_portals_and_warns_only_on_rollback(pair, monkeypatch, r1046_ui, r1047_ui):
    previous, current = pair
    prefix = 'web/src/features/student/'
    for name, raw in r1046_ui.items():
        _put(previous, prefix + name, raw)
        _put(current, prefix + name, r1047_ui[name])
    grader = 'src/autograde/platform_grader.py'
    _put(current, grader, (ROOT / grader).read_bytes())
    _pack(current)
    servers = [module['_fingerprint'](module['_inspect'](p)) for p in pair]
    assert module['_GRADE_CONTINUITY_PAIR'] == {module['_R1046_SERVER'], module['_R1047_SERVER']}
    assert module['_R1044_SERVER'] not in module['_GRADE_CONTINUITY_PAIR']
    monkeypatch.setitem(check.__globals__, '_GRADE_CONTINUITY_PAIR', frozenset(servers))
    monkeypatch.setitem(check.__globals__, '_R1046_SERVER', servers[0])
    monkeypatch.setitem(check.__globals__, '_R1047_SERVER', servers[1])
    for a, b in (pair, pair[::-1]):
        result = check(a, b)
        assert result['reviewed_transition'] == 'grade-continuity-r10.46-r10.47'
        assert result['storage_sha256'] == servers[pair.index(a)]
        assert result['target_sha256'] == servers[pair.index(b)]
        assert not result['migration_required'] and 'proxy_policy' not in result
        if b == previous:
            notice = result['student_rollback_notice']
            assert '로그인 연장' in notice and '평가 항목' in notice and '기존 점수' in notice
        else:
            assert 'student_rollback_notice' not in result
        for source, other in ((a, b), (b, a)):
            for name in r1046_ui:
                path = source / prefix / name
                original = path.read_bytes()
                path.write_bytes((other / prefix / name).read_bytes() if name == 'StudentPortal.tsx' else b'unreviewed')
                with pytest.raises(ValueError, match='학생 포털 버전'):
                    check(a, b)
                path.write_bytes(original)
    _put(current, grader, b'unreviewed grading patch')
    _pack(current)
    for paths in (pair, pair[::-1]):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)


def test_grading_budget_transition_requires_reviewed_portals_and_directional_recipe_review(pair, monkeypatch, r1047_ui):
    previous, current = pair
    prefix = 'web/src/features/student/'
    for root in pair:
        for name in module['_R1047_UI']:
            _put(root, prefix + name, r1047_ui[name])
    worker = 'src/autograde/platform_bundle_worker.py'
    _put(current, worker, (ROOT / worker).read_bytes())
    _pack(current)
    servers = [module['_fingerprint'](module['_inspect'](p)) for p in pair]
    assert module['_GRADING_BUDGET_PAIR'] == {module['_R1047_SERVER'], module['_R1048_SERVER']}
    assert module['_R1046_SERVER'] not in module['_GRADING_BUDGET_PAIR']
    monkeypatch.setitem(check.__globals__, '_GRADING_BUDGET_PAIR', frozenset(servers))
    monkeypatch.setitem(check.__globals__, '_R1047_SERVER', servers[0])
    monkeypatch.setitem(check.__globals__, '_R1048_SERVER', servers[1])
    for a, b in (pair, pair[::-1]):
        result = check(a, b)
        assert result['reviewed_transition'] == 'grading-budget-r10.47-r10.48'
        assert result['storage_sha256'] == servers[pair.index(a)]
        assert result['target_sha256'] == servers[pair.index(b)]
        assert not result['migration_required'] and 'proxy_policy' not in result
        assert 'requires_legacy_recipe_check' not in result
        if b == previous:
            assert result['requires_r1047_recipe_check'] is True
            assert '전체 채점 시간' in result['student_rollback_notice']
        else:
            assert 'requires_r1047_recipe_check' not in result and 'student_rollback_notice' not in result
        for root in pair:
            page = root / prefix / 'StudentPortal.tsx'
            original = page.read_bytes()
            page.write_bytes(b'other version')
            with pytest.raises(ValueError, match='학생 포털 버전'):
                check(a, b)
            page.write_bytes(original)
    # Installing a new portal on an older approved server pair is still denied,
    # in either direction. This test does not authorize a new upgrade path.
    for name in r1047_ui:
        _put(current, prefix + name, (ROOT / prefix / name).read_bytes())
    for a, b in (pair, pair[::-1]):
        with pytest.raises(ValueError, match='학생 포털 버전'):
            check(a, b)
    for name, raw in r1047_ui.items():
        _put(current, prefix + name, raw)
    _put(current, worker, b'unreviewed worker')
    _pack(current)
    for paths in (pair, pair[::-1]):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)


def test_term_transfer_requires_reviewed_upload_route_and_student_ui(pair, monkeypatch, receipt_ui):
    previous, current = pair
    prefix = 'web/src/features/student/'
    for root in pair:
        for name in {**module['_DRAFT_UI'], **module['_RECEIPT_UI'], **module['_RESUME_UI']}:
            _put(root, prefix + name, receipt_ui(name))
    route = 'config/nginx-autograde-portal.conf.example'
    _put(current, route, (ROOT / route).read_bytes())
    name = 'src/autograde/python_term_import.py'
    _put(current, name, (ROOT / name).read_bytes())
    _pack(current)
    servers = [module['_fingerprint'](module['_inspect'](p)) for p in pair]
    monkeypatch.setitem(check.__globals__, '_TRANSFER_PAIR', frozenset(servers))
    monkeypatch.setitem(check.__globals__, '_R1042_SERVER', servers[0])
    for a, b in (pair, pair[::-1]):
        result = check(a, b)
        assert result['reviewed_transition'] == 'python-term-import-r10.42-r10.43'
        assert not result['migration_required'] and result['proxy_policy'] == 'manual-review-required'
        assert ('semester_rollback_notice' in result) == (b == previous)
    page = current / prefix / next(iter(module['_RESUME_UI']))
    original = page.read_bytes()
    page.write_bytes(b'other portal build')
    with pytest.raises(ValueError, match='학생 포털 버전'):
        check(previous, current)
    page.write_bytes(original)
    _put(current, route, b'other proxy')
    with pytest.raises(ValueError, match='별도 이전'):
        check(previous, current)


def test_cafe_transition_pins_the_same_student_runtime_and_preserves_existing_drafts(pair, monkeypatch, receipt_ui):
    previous, current = pair
    prefix = 'web/src/features/student/'
    pins = {**module['_DRAFT_UI'], **module['_RECEIPT_UI'], **module['_RESUME_UI']}
    for root in pair:
        for name, (_, expected) in pins.items():
            page = _put(root, prefix + name, receipt_ui(name))
            assert module['_sha'](page.read_bytes()) == expected
    bank = 'src/autograde/workshops/python_cafe.json'
    _put(current, bank, (ROOT / bank).read_bytes())
    _pack(current)
    servers = [module['_fingerprint'](module['_inspect'](p)) for p in pair]
    monkeypatch.setitem(check.__globals__, '_CAFE_PAIR', frozenset(servers))
    monkeypatch.setitem(check.__globals__, '_R1041_SERVER', servers[0])
    for a, b in (pair, pair[::-1]):
        result = check(a, b)
        assert result['reviewed_transition'] == 'cafe-review-r10.41-r10.42'
        assert not result['migration_required'] and 'proxy_policy' not in result
        assert ('semester_rollback_notice' in result) == (b == previous)
        if b == previous:
            assert '기존 초안' in result['semester_rollback_notice']
        for name in pins:
            path = a / prefix / name
            original = path.read_bytes()
            path.write_bytes(b'other portal build')
            with pytest.raises(ValueError, match='학생 포털 버전'):
                check(a, b)
            path.write_bytes(original)
    _pack(current, override={bank[4:]: b'[]'})
    with pytest.raises(ValueError, match='wheel과 설치본'):
        check(previous, current)
    _put(current, bank, b'[]')
    _pack(current)
    for a, b in (pair, pair[::-1]):
        with pytest.raises(ValueError, match='별도 이전'):
            check(a, b)


def test_semester_check_pair_requires_all_assets_and_manual_proxy_review_in_both_directions(pair, monkeypatch):
    previous, checker = pair
    prefix = 'web/src/features/student/'
    ui = {name: (None, module['_sha'](name.encode())) for name in module['_DRAFT_UI']}
    monkeypatch.setitem(check.__globals__, '_DRAFT_UI', ui)
    monkeypatch.setitem(check.__globals__, '_COURSE_DECODER', module['_sha'](b'practicePackage.ts'))
    for root in pair:
        for name in (*ui, 'practicePackage.ts'):
            _put(root, prefix + name, name.encode())
    files = ('src/autograde/semester_check.py', 'src/autograde/instructor_submission_downloads.py',
             'src/autograde/instructor_semester_web.py', 'src/autograde/platform_http.py',
             *(f'src/autograde/workshops/semester/{name}' for name in
               ('check.css', 'check.html', 'check.js', 'worker.js', 'zip.js', 'reconcile.js')))
    for name in files:
        _put(checker, name, (ROOT / name).read_bytes())
    proxy = 'config/nginx-autograde-portal.conf.example'
    _put(previous, proxy, b'prior proxy template')
    _pack(checker)
    pins = [module['_fingerprint'](module['_inspect'](source)) for source in pair]
    monkeypatch.setitem(check.__globals__, '_R1038_SERVER', pins[0])
    monkeypatch.setitem(check.__globals__, '_SEMESTER_CHECK_PAIR', frozenset(pins))
    directions = (pair, (checker, previous))
    for paths, start, end in ((directions[0], pins[0], pins[1]), (directions[1], pins[1], pins[0])):
        result = check(*paths)
        assert result['storage_sha256'] == start and result['target_sha256'] == end
        assert result['reviewed_transition'] == 'semester-check-r10.38-r10.39'
        assert result['proxy_policy'] == 'manual-review-required'
        assert result['migration_required'] is False
        if start == pins[0]:
            assert 'semester_rollback_notice' not in result
        else:
            assert all(word in result['semester_rollback_notice'] for word in ('R10.38', '대조 도구', '500건'))
    for name in (*files, proxy):
        original = (checker / name).read_bytes()
        _put(checker, name, b'unreviewed')
        _pack(checker)
        for paths in directions:
            with pytest.raises(ValueError, match='별도 이전'):
                check(*paths)
        _put(checker, name, original)
    # Even granting the exact pair does not permit a new storage format.
    _put(checker, 'src/autograde/platform_state.py', b'UNREVIEWED = True\n')
    _pack(checker)
    pins = frozenset(module['_fingerprint'](module['_inspect'](source)) for source in pair)
    monkeypatch.setitem(check.__globals__, '_SEMESTER_CHECK_PAIR', pins)
    for paths in directions:
        with pytest.raises(ValueError, match='저장 형식 선언'):
            check(*paths)


def test_browser_setup_requires_the_handoff_release_and_all_six_reviewed_modules(pair, monkeypatch):
    prior, setup = pair
    handoff = prior.parent / 'handoff'
    shutil.copytree(prior, handoff)
    changes = ('instructor_assignment_handoff', 'instructor_web', 'python_lab_sharing',
               'python_web_policy', 'python_web_submission', 'student_portal_api')
    for name in changes:
        key = f'src/autograde/{name}.py'
        _put(handoff, key, b'BROWSER_HANDOFF = True\n')
        _put(setup, key, b'BROWSER_SETUP = True\n')
    _pack(handoff)
    _pack(setup)
    pins = [module['_fingerprint'](module['_inspect'](p)) for p in (prior, handoff, setup)]
    monkeypatch.setitem(check.__globals__, '_BROWSER_HANDOFF_PAIR', frozenset(pins[:2]))
    monkeypatch.setitem(check.__globals__, '_BROWSER_SETUP_PAIR', frozenset(pins[1:]))
    for paths in ((prior, setup), (setup, prior)):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)
    directions = ((handoff, setup), (setup, handoff))
    for paths, start, end in ((directions[0], pins[1], pins[2]), (directions[1], pins[2], pins[1])):
        assert check(*paths) == dict(module['_FORMATS'], migration_required=False, storage_sha256=start,
                                    target_sha256=end, reviewed_transition='browser-setup-r10.33-r10.34')
    for name in (*changes, 'unrelated'):
        key = f'src/autograde/{name}.py'
        _put(setup, key, b'BROWSER_HANDOFF = True\n')
        _pack(setup)
        for paths in directions:
            with pytest.raises(ValueError, match='별도 이전'):
                check(*paths)
        if name in changes:
            _put(setup, key, b'BROWSER_SETUP = True\n')


def test_feedback_review_does_not_authorize_a_direct_deployment_from_r1022(pair, monkeypatch):
    batch, opening = pair
    feedback = batch.parent / 'feedback'
    _put(opening, 'src/autograde/instructor_results_query.py', b'OPENING = True')
    _pack(opening)
    shutil.copytree(opening, feedback)
    _put(feedback, 'src/autograde/student_attempt_view.py', b'FEEDBACK = True')
    _pack(feedback)
    pins = [module['_fingerprint'](module['_inspect'](p)) for p in (batch, opening, feedback)]
    monkeypatch.setitem(check.__globals__, '_OPENING_PAIR', frozenset(pins[:2]))
    monkeypatch.setitem(check.__globals__, '_STUDENT_FEEDBACK_PAIR', frozenset(pins[1:]))
    assert check(batch, opening)['reviewed_transition'] == 'semester-opening-r10.22-r10.23'
    assert check(opening, feedback)['reviewed_transition'] == 'student-feedback-r10.23-r10.27'
    for paths in ((batch, feedback), (feedback, batch)):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)


def test_semester_compatibility_cannot_skip_the_assignment_transfer_or_omit_lessons(pair, monkeypatch):
    before, semester = pair
    transfer = before.parent / 'transfer'
    shutil.copytree(before, transfer)
    for root in (transfer, semester):
        _put(root, 'src/autograde/instructor_import_browser.py', b'TRANSFER = True\n')
    _pack(transfer)
    _put(semester, 'src/autograde/python_semester.py', b'SEMESTER = True\n')
    _put(semester, 'src/autograde/instructor_semester_picker.py', b'SCHEDULE = True\n')
    lessons = _put(semester, 'src/autograde/workshops/python_semester.json', b'{"lessons":10}')
    _pack(semester)
    pins = [module['_fingerprint'](module['_inspect'](p)) for p in (before, transfer, semester)]
    monkeypatch.setitem(check.__globals__, '_ASSIGNMENT_TRANSFER_PAIR', frozenset(pins[:2]))
    monkeypatch.setitem(check.__globals__, '_SEMESTER_PAIR', frozenset(pins[1:]))
    assert check(before, transfer)['reviewed_transition'] == 'assignment-transfer-r10.11-r10.13'
    assert check(transfer, semester)['reviewed_transition'] == 'python-semester-r10.13-r10.21'
    for paths in ((before, semester), (semester, before)):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)
    lessons.unlink()
    _pack(semester)
    for paths in ((transfer, semester), (semester, transfer)):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)


def test_semester_batch_requires_a_reviewed_direct_pair_for_each_origin(pair, monkeypatch):
    transfer, batch = pair
    schedule = transfer.parent / 'scheduled'
    shutil.copytree(transfer, schedule)
    for root in (schedule, batch):
        _put(root, 'src/autograde/python_semester.py', b'SEMESTER = True\n')
        _put(root, 'src/autograde/workshops/python_semester.json', b'{"lessons":10}')
        _put(root, 'src/autograde/instructor_semester_picker.py', b'SCHEDULE = True\n')
    _put(batch, 'src/autograde/instructor_semester_picker.py', b'VALIDATE_BATCH = True\n')
    _pack(schedule)
    _pack(batch)
    pins = [module['_fingerprint'](module['_inspect'](p)) for p in (transfer, schedule, batch)]
    monkeypatch.setitem(check.__globals__, '_R1013_SERVER', pins[0])
    monkeypatch.setitem(check.__globals__, '_SEMESTER_PAIR', frozenset(pins[:2]))
    monkeypatch.setitem(check.__globals__, '_SEMESTER_PLANNING_PAIR', frozenset(pins[1:]))
    assert check(transfer, schedule)['reviewed_transition'] == 'python-semester-r10.13-r10.21'
    assert check(schedule, batch)['reviewed_transition'] == 'semester-planning-r10.21-r10.22'
    for paths in ((transfer, batch), (batch, transfer)):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)
    monkeypatch.setitem(check.__globals__, '_SEMESTER_BATCH_PAIR', frozenset((pins[0], pins[2])))
    assert check(transfer, batch)['reviewed_transition'] == 'python-semester-r10.13-r10.22'
    assert 'semester_rollback_notice' in check(batch, transfer)
    assert 'semester_rollback_notice' not in check(batch, schedule)
    _put(batch, 'src/autograde/assignment_admin.py', b'NEW_QUEUE_FORMAT = True\n')
    _pack(batch)
    for origin in (transfer, schedule):
        for paths in ((origin, batch), (batch, origin)):
            with pytest.raises(ValueError, match='별도 이전'):
                check(*paths)


def test_practice_upgrade_cannot_skip_the_direct_claim_release(pair, monkeypatch):
    """Two reviewed adjacent pairs do not authorize their composite transition."""
    before, after = pair
    handoff = before.parent / 'handoff'
    shutil.copytree(before, handoff)
    _put(handoff, 'src/autograde/instructor_assignment_handoff.py', b'DIRECT_CLAIM = True\n')
    _pack(handoff)
    _put(after, 'src/autograde/instructor_assignment_handoff.py', b'DIRECT_CLAIM = True\n')
    _put(after, 'src/autograde/instructor_check_feedback.py', b'PRACTICE = True\n')
    _pack(after)
    pins = [module['_fingerprint'](module['_inspect'](p)) for p in (before, handoff, after)]
    monkeypatch.setitem(check.__globals__, '_CLASSROOM_START_PAIR', frozenset(pins[:2]))
    monkeypatch.setitem(check.__globals__, '_INSTRUCTOR_PRACTICE_PAIR', frozenset(pins[1:]))
    assert check(before, handoff)['proxy_policy'] == 'manual-review-required'
    assert check(handoff, after)['reviewed_transition'] == 'instructor-practice-r8.9-r9.0'
    for paths in ((before, after), (after, before)):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)


def test_receipt_feedback_requires_the_lesson_bank_server(pair, monkeypatch):
    prior, feedback = pair
    catalog = prior.parent / 'catalog'
    shutil.copytree(prior, catalog)
    for root in (catalog, feedback):
        _put(root, 'src/autograde/workshops/python_lessons.json', b'[]')
    _put(feedback, 'src/autograde/instructor_feedback.py', b'PUBLIC_REVIEW = True\n')
    _pack(catalog)
    _pack(feedback)
    pins = [module['_fingerprint'](module['_inspect'](p)) for p in (prior, catalog, feedback)]
    monkeypatch.setitem(check.__globals__, '_WORKSHOP_CATALOG_PAIR', frozenset(pins[:2]))
    monkeypatch.setitem(check.__globals__, '_RECEIPT_FEEDBACK_PAIR', frozenset(pins[1:]))
    assert check(prior, catalog)['reviewed_transition'] == 'workshop-catalog-r9.2-r9.3'
    assert check(catalog, feedback)['reviewed_transition'] == 'receipt-feedback-r9.3-r9.5'
    for paths in ((prior, feedback), (feedback, prior)):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)


def test_table_authoring_requires_precheck_and_both_table_modules(pair, monkeypatch):
    practice, table = pair
    precheck = practice.parent / 'precheck'
    shutil.copytree(practice, precheck)
    for root in (precheck, table):
        _put(root, 'src/autograde/instructor_teaching.py', b'SYNTAX_LESSON = True\n')
    for name in ('instructor_case_table', 'instructor_case_batch'):
        _put(table, f'src/autograde/{name}.py', b'SCRIPT = ""\n')
    _pack(precheck)
    _pack(table)
    pins = [module['_fingerprint'](module['_inspect'](p)) for p in (practice, precheck, table)]
    monkeypatch.setitem(check.__globals__, '_PYTHON_PRECHECK_PAIR', frozenset(pins[:2]))
    monkeypatch.setitem(check.__globals__, '_PYTHON_TABLE_PAIR', frozenset(pins[1:]))
    assert check(practice, precheck)['reviewed_transition'] == 'python-precheck-r10.4-r10.8'
    assert check(precheck, table)['reviewed_transition'] == 'python-table-r10.8-r10.10'
    for paths in ((practice, table), (table, practice)):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)
    (table / 'src/autograde/instructor_case_batch.py').unlink()
    _pack(table)
    for paths in ((precheck, table), (table, precheck)):
        with pytest.raises(ValueError, match='별도 이전'):
            check(*paths)


@pytest.mark.parametrize('transition', ['_PREVIEW_PAIR', '_INSTRUCTOR_PRACTICE_PAIR', '_RECEIPT_FEEDBACK_PAIR',
                                        '_PYTHON_FIRST_CASE_PAIR', '_RESULTS_SCOPE_PAIR', '_PORTAL_PRACTICE_PAIR',
                                        '_PYTHON_PRECHECK_PAIR', '_PYTHON_TABLE_PAIR', '_RECOVERY_PUBLICATIONS_PAIR',
                                        '_ASSIGNMENT_TRANSFER_PAIR', '_SEMESTER_PAIR',
                                        '_SEMESTER_BATCH_PAIR', '_SEMESTER_PLANNING_PAIR', '_OPENING_PAIR',
                                        '_STUDENT_FEEDBACK_PAIR', '_BROWSER_SETUP_PAIR'])
def test_reviewed_transition_cannot_override_unknown_storage_declarations(pair, monkeypatch, transition):
    old, new = pair
    _put(new, 'src/autograde/platform_state.py', b'UNREVIEWED = 1\n')
    _pack(new)
    pins = frozenset(module['_fingerprint'](module['_inspect'](p)) for p in pair)
    monkeypatch.setitem(check.__globals__, transition, pins)
    for paths in ((old, new), (new, old)):
        with pytest.raises(ValueError, match='저장 형식 선언'):
            check(*paths)


def test_repackaging_the_same_runtime_is_reversible_and_read_only(pair):
    old, new = pair
    _put(new, 'web/src/app/page.tsx', b'new portal')
    _put(new, 'scripts/deploy/deploy.py', b'new installer')
    _put(new, 'src/autograde/web_tokens.css', b'body { color: black }')
    _pack(new, '0.2.0')
    paths = [p for folder in pair for p in folder.rglob('*') if p.is_file()]
    stamps = {p: p.stat().st_mtime_ns for p in paths}
    evidence = check(old, new)
    assert evidence == check(new, old)
    assert evidence['migration_required'] is False
    assert (evidence['platform_schema'], evidence['collector_schema']) == (27, 6)
    assert evidence['instructor_schema'] == evidence['rubric_schema'] == 1
    assert evidence['backup_schema'] == 'autograde-backup-v1'
    assert len(evidence['storage_sha256']) == 64 and str(old.parent) not in json.dumps(evidence)
    assert stamps == {p: p.stat().st_mtime_ns for folder in pair for p in folder.rglob('*') if p.is_file()}


@pytest.mark.parametrize('name', [
    'platform_state.py', 'state.py', 'instructor_identity.py', 'rubric_store.py',
    'assignment_admin.py', 'student_registration.py', 'student_material_batch_schema.py',
    'pilot_config.py', 'learning_checkpoints.py', 'platform_bundle.py', 'closure_history.py',
])
def test_same_version_different_data_code_is_not_a_reversible_update(pair, name):
    old, new = pair
    path = new / 'src/autograde' / name
    path.write_bytes(path.read_bytes() + b'\nDATA_LAYOUT = 2\n')
    _pack(new)
    for sources in ((old, new), (new, old)):
        with pytest.raises(ValueError, match=name):
            check(*sources)


@pytest.mark.parametrize('key', module['_CONFIG'])
def test_configuration_and_locked_dependencies_cannot_drift(pair, key):
    old, new = pair
    _put(new, key, b'not the original configuration')
    with pytest.raises(ValueError, match='별도 이전'):
        check(old, new)


def test_unknown_but_matching_database_declarations_are_not_reported_as_r4(pair):
    for folder in pair:
        _put(folder, 'src/autograde/platform_state.py', b'_MIGRATIONS = {28: ""}\n')
        _pack(folder)
    with pytest.raises(ValueError, match='저장 형식 선언'):
        check(*pair)


def test_guidance_schema_requires_explicit_migration_and_recovery_evidence(pair):
    previous, candidate = pair
    for name in ('platform_state.py', 'submission_guidance_schema.py'):
        path = 'src/autograde/' + name
        _put(candidate, path, (ROOT / path).read_bytes())
    _pack(candidate, '0.2.0')
    for current, target, operation in (
        (previous, candidate, 'upgrade-plan'), (previous, candidate, 'upgrade'),
        (candidate, previous, 'rollback-plan'), (candidate, previous, 'rollback'),
        (candidate, candidate, 'upgrade-plan'),
    ):
        with pytest.raises(ValueError, match='스키마 28'):
            check(current, target, operation)
    assert check(previous, previous)['platform_schema'] == 27


@pytest.mark.parametrize('source_only', [True, False])
def test_changed_module_must_not_hide_behind_the_other_copy(pair, source_only):
    old, new = pair
    if source_only:
        _put(new, 'src/autograde/platform_state.py', b'changed')
    else:
        _pack(new, override={'autograde/platform_state.py': b'changed'})
    with pytest.raises(ValueError, match='wheel과 설치본'):
        check(old, new)


@pytest.mark.parametrize('failure', ['missing', 'damaged', 'two', 'duplicate', 'entry', 'traversal', 'link'])
def test_missing_or_ambiguous_installed_code_fails_closed(pair, failure):
    old, new = pair
    path = next((new / 'release').glob('*.whl'))
    if failure == 'missing':
        path.unlink()
    elif failure == 'damaged':
        path.write_bytes(b'not a wheel')
    elif failure == 'two':
        shutil.copy(path, path.with_name('second.whl'))
    elif failure == 'duplicate':
        with pytest.warns(UserWarning, match='Duplicate name'):
            _pack(new, extra='autograde/platform_state.py')
    elif failure == 'entry':
        _pack(new, override={'school_autograde-0.1.0.dist-info/entry_points.txt': b'new launcher'})
    elif failure == 'traversal':
        _pack(new, extra='autograde/../../outside')
    elif failure == 'link':
        path.unlink()
        try:
            path.symlink_to(old / 'release' / path.name)
        except PermissionError:
            pytest.skip('Host does not permit symbolic links')
    with pytest.raises(ValueError):
        check(old, new)


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_case_review_exact_edition_both_directions(pair, monkeypatch, edition):
    old, new = pair
    _put(new, 'src/' + module['_CASE_REVIEW'], b'CASE_REVIEW = True')
    _pack(new)
    releases = {}
    for root in pair:
        _put(root, 'web/src/test.tsx', b'matching portal')
        verifier = 'scripts/deploy/upgrade_compatibility.py'
        _put(root, verifier, b'old' if root == old else b'new')
        manifest = {p.relative_to(root).as_posix(): module['_sha'](p.read_bytes())
                    for p in root.rglob('*') if p.is_file()}
        _put(root, '.autograde-source-manifest.json', json.dumps(manifest).encode())
        manifest.pop(verifier)
        releases[module['_fingerprint'](module['_inspect'](root))] = edition, module['_fingerprint'](manifest)
    monkeypatch.setitem(check.__globals__, '_CASE_RELEASES', releases)
    for source, target in (pair, pair[::-1]):
        proof = check(source, target)
        assert proof['reviewed_transition'] == 'python-case-review-r10.49.2-r10.49.3'
        assert proof['edition'] == edition and not proof['migration_required']
        assert 'proxy_policy' not in proof
        assert ('semester_rollback_notice' in proof) == (target == old)
        if target == old:
            assert '배점' in proof['semester_rollback_notice']
        for key in ('web/src/test.tsx', '.autograde-source-manifest.json',
                    'scripts/deploy/upgrade_compatibility.py'):
            path = target / key
            original = path.read_bytes()
            path.write_bytes(b'mismatched file')
            with pytest.raises(ValueError, match='서버·웹·배포'):
                check(source, target)
            path.write_bytes(original)
    key = module['_fingerprint'](module['_inspect'](new))
    releases[key] = ('standard' if edition == 'google' else 'google', releases[key][1])
    for source, target in (pair, pair[::-1]):
        with pytest.raises(ValueError, match='같은 판'):
            check(source, target)
    del releases[key]
    with pytest.raises(ValueError, match='같은 판'):
        check(old, new)


@pytest.mark.parametrize('edition', ('standard', 'google'))
def test_lesson_upgrade_requires_pinned_manifest_and_saved_rollback(pair, monkeypatch, edition):
    old, new = pair
    _put(new, 'src/autograde/lesson.py', b'lesson = True')
    _pack(new)
    releases = {}
    verifier = 'scripts/deploy/upgrade_compatibility.py'
    proof = '.autograde-source-manifest.json'
    ui = 'web/src/student.tsx'
    for root, version in ((old, 6), (new, 7)):
        _put(root, ui, b'portal')
        _put(root, verifier, b'frozen switcher')
        manifest = {p.relative_to(root).as_posix(): module['_sha'](p.read_bytes())
                    for p in root.rglob('*') if p.is_file()}
        _put(root, proof, json.dumps(manifest).encode())
        key = module['_fingerprint'](module['_inspect'](root))
        releases[key] = edition, version, module['_fingerprint'](manifest)
    monkeypatch.setitem(check.__globals__, '_LESSON_RELEASES', releases)
    for command in ('upgrade-plan', 'upgrade', 'rollback-plan', 'rollback'):
        source, target = pair if command.startswith('upgrade') else pair[::-1]
        evidence = check(source, target, command)
        assert evidence['reviewed_transition'] == 'python-live-room-r10.49.6-r10.49.7'
        assert evidence['edition'] == edition and not evidence['migration_required']
        assert 'proxy_policy' not in evidence
        with pytest.raises(ValueError, match='rollback|upgrade'):
            check(target, source, command)
    with pytest.raises(ValueError, match='rollback'):
        check(new, old)
    for root in pair:
        assert 'reviewed_transition' not in check(root, root)
        original_manifest = (root / proof).read_bytes()
        for key in (verifier, ui):
            original = (root / key).read_bytes()
            (root / key).write_bytes(b'modified')
            with pytest.raises(ValueError, match='서버·웹·배포'):
                check(old, new)
            # Even a freshly recalculated manifest cannot authorize this change.
            changed = json.loads(original_manifest)
            changed[key] = module['_sha'](b'modified')
            (root / proof).write_text(json.dumps(changed))
            with pytest.raises(ValueError, match='서버·웹·배포'):
                check(old, new)
            (root / proof).write_bytes(original_manifest)
            (root / key).write_bytes(original)
    key = module['_fingerprint'](module['_inspect'](old))
    releases[key] = ('google' if edition == 'standard' else 'standard', 6, releases[key][2])
    for command, (source, target) in (('upgrade', pair), ('rollback', pair[::-1])):
        with pytest.raises(ValueError, match='같은 판'):
            check(source, target, command)
    del releases[key]
    with pytest.raises(ValueError, match='R10.49.6'):
        check(old, new)


@pytest.fixture()
def reviewed_feedback(pair, monkeypatch):
    """Synthetic pins; the release rehearsal exercises the unmodified real pins."""
    previous, candidate = pair
    name = 'scripts/deploy/upgrade_compatibility.py'
    _put(previous, name, b'previous installer')
    _put(candidate, name, (ROOT / name).read_bytes())
    _put(candidate, 'scripts/deploy/upgrade_schema.py', b'check the database copy')
    _put(candidate, 'web/src/features/student/SubmissionGuidance.tsx', b'reviewed portal')
    for item in ('platform_state.py', 'submission_guidance_schema.py'):
        _put(candidate, 'src/autograde/' + item, (ROOT / 'src/autograde' / item).read_bytes())
    _pack(candidate)
    pins = {}
    for folder, schema in zip(pair, (27, 28)):
        files = {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in folder.rglob('*') if p.is_file()}
        _put(folder, '.autograde-source-manifest.json', json.dumps(files).encode())
        if schema == 28:
            files.pop(name)
        digest = module['_fingerprint'](module['_inspect'](folder))
        pins[digest] = ('standard', schema, module['_fingerprint'](files))
    monkeypatch.setitem(check.__globals__, '_GUIDANCE_RELEASES', pins)
    return previous, candidate, pins


def test_guidance_transition_only_allows_reviewed_forward_program_switch(reviewed_feedback):
    previous, candidate, _ = reviewed_feedback
    evidence = check(previous, candidate, 'upgrade-plan')
    assert evidence == check(previous, candidate, 'upgrade')
    assert evidence['source_platform_schema'] == 27 and evidence['platform_schema'] == 28
    assert evidence['migration_required'] and evidence['migration_time'] == 'first-start'
    assert evidence['rollback_supported'] is False and evidence['edition'] == 'standard'
    assert '사본' in evidence['migration_notice']
    assert not check(candidate, candidate, 'upgrade-plan')['migration_required']
    for command in ('upgrade-plan', 'upgrade', 'rollback-plan', 'rollback'):
        with pytest.raises(ValueError, match='복귀 불가'):
            check(candidate, previous, command)
    for command in ('rollback', 'rollback-plan'):
        with pytest.raises(ValueError, match='복귀 불가'):
            check(previous, candidate, command)


def test_guidance_edition_change_is_not_a_migration(reviewed_feedback):
    previous, candidate, pins = reviewed_feedback
    key = module['_fingerprint'](module['_inspect'](candidate))
    pins[key] = ('google', *pins[key][1:])
    with pytest.raises(ValueError, match='같은 판'):
        check(previous, candidate)


@pytest.mark.parametrize('name', [
    'web/src/features/student/SubmissionGuidance.tsx', 'scripts/deploy/upgrade_schema.py',
    'scripts/deploy/upgrade_compatibility.py', 'src/autograde/submission_guidance_schema.py',
])
@pytest.mark.parametrize('rewrite_manifest', [True, False])
def test_guidance_altered_source_cannot_authorize_a_switch(reviewed_feedback, name, rewrite_manifest):
    previous, candidate, _ = reviewed_feedback
    path = candidate / name
    path.write_bytes(path.read_bytes() + b'\n# not reviewed')
    if name.startswith('src/'):
        _pack(candidate)
    if rewrite_manifest:
        listing = candidate / '.autograde-source-manifest.json'
        files = json.loads(listing.read_bytes())
        files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        listing.write_text(json.dumps(files))
    with pytest.raises(ValueError, match='스키마 28'):
        check(previous, candidate)


_VERIFIER = 'scripts/deploy/upgrade_compatibility.py'
_MANIFEST = '.autograde-source-manifest.json'


def _dashboard_pin(source):
    files = {p.relative_to(source).as_posix(): module['_sha'](p.read_bytes())
             for p in source.rglob('*') if p.is_file() and p.name != _MANIFEST}
    _put(source, _MANIFEST, json.dumps(files).encode())
    files.pop(_VERIFIER)
    return module['_fingerprint'](module['_inspect'](source)), module['_fingerprint'](files)


@pytest.fixture
def dashboard_pair(reviewed_feedback, monkeypatch):
    earlier, previous, releases = reviewed_feedback
    current = shutil.copytree(previous, previous.parent / 'dashboard')
    verifier = b'original .12 verifier'
    _put(previous, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104912_VERIFIER', module['_sha'](verifier))
    old, old_pin = _dashboard_pin(previous)
    assert releases[old] == ('standard', 28, old_pin)
    _put(current, 'src/autograde/instructor_results_query.py', b'dashboard = True')
    _put(current, 'web/src/features/results/InstructorDashboard.tsx', b'reviewed dashboard')
    _put(current, 'scripts/deploy/upgrade_release.py', b'forward only')
    _pack(current)
    new, new_pin = _dashboard_pin(current)
    targets = {new: ('standard', new_pin)}
    monkeypatch.setitem(check.__globals__, '_DASHBOARD_RELEASES', targets)
    return earlier, previous, current, releases, targets


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_dashboard_same_edition_requires_staged_forward_update_only(dashboard_pair, edition):
    earlier, previous, current, releases, targets = dashboard_pair
    start = module['_fingerprint'](module['_inspect'](previous))
    end, = targets
    for key in releases:
        releases[key] = (edition, *releases[key][1:])
    targets[end] = (edition, targets[end][1])
    for command in ('upgrade-plan', 'upgrade'):
        proof = check(previous, current, command)
        assert proof == dict(module['_FORMATS'], source_platform_schema=28, platform_schema=28,
                             edition=edition, storage_sha256=start, target_sha256=end,
                             reviewed_transition='dashboard-r10.49.12-r10.49.13',
                             rollback_supported=False, migration_required=False)
        repeated = check(current, current, command)
        assert repeated['rollback_supported'] is repeated['migration_required'] is False
        assert repeated['storage_sha256'] == end and 'reviewed_transition' not in repeated
        with pytest.raises(ValueError, match='먼저.*R10.49.12'):
            check(earlier, current, command)
    for command in ('upgrade-plan', 'upgrade', 'rollback-plan', 'rollback'):
        for target in (earlier, previous):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(current, target, command)
    for command in ('rollback-plan', 'rollback'):
        for source in (previous, current):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(source, current, command)
    targets[end] = ('google' if edition == 'standard' else 'standard', targets[end][1])
    with pytest.raises(ValueError, match='같은 판'):
        check(previous, current)


@pytest.mark.parametrize('side,name', [
    ('previous', _VERIFIER), ('current', _VERIFIER),
    ('previous', 'web/src/features/student/SubmissionGuidance.tsx'),
    ('current', 'web/src/features/results/InstructorDashboard.tsx'),
    ('previous', 'scripts/deploy/upgrade_schema.py'), ('current', 'scripts/deploy/upgrade_release.py'),
    ('previous', 'src/autograde/platform_state.py'), ('current', 'src/autograde/instructor_results_query.py'),
    ('current', 'release/server-requirements.txt'),
])
def test_dashboard_refuses_substitutions_even_with_recomputed_manifest(dashboard_pair, side, name):
    _, previous, current, _, _ = dashboard_pair
    source = previous if side == 'previous' else current
    replacement = (current if side == 'previous' else previous) / _VERIFIER
    _put(source, name, replacement.read_bytes() if name == _VERIFIER else b'unreviewed content')
    if name.startswith('src/'):
        _pack(source)
    with pytest.raises(ValueError, match='스키마 28'):
        check(previous, current)
    _dashboard_pin(source)
    with pytest.raises(ValueError, match='스키마 28'):
        check(previous, current)


def test_dashboard_does_not_allow_arbitrary_pairs_even_for_matching_schema_and_edition(dashboard_pair):
    _, previous, current, _, targets = dashboard_pair
    other = shutil.copytree(current, current.parent / 'other-dashboard')
    _put(other, 'src/autograde/instructor_results_query.py', b'other = True')
    _pack(other)
    digest, pin = _dashboard_pin(other)
    with pytest.raises(ValueError, match='스키마 28'):
        check(previous, other)
    targets[digest] = ('standard', pin)
    for source, target in ((other, current), (current, other)):
        with pytest.raises(ValueError, match='복귀 불가'):
            check(source, target)
