"""The local teaching desk must reflect actual access and published results only."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from autograde import python_lab_sharing, python_web_policy
from autograde.platform_state import BundleSubmissionState


TARGET = 'python-02'
ASSIGNMENT = 'copied-release'


@pytest.fixture
def rehearsal(monkeypatch):
    scripts = Path(__file__).resolve().parents[2] / 'scripts'
    monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location('local_desk', scripts / 'section_rehearsal.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_corrupt_server_archive_does_not_silently_select_another_runtime(rehearsal, tmp_path, monkeypatch):
    bad = tmp_path / 'standard.tar.gz'
    bad.write_bytes(b'not the reviewed server')
    monkeypatch.setattr(rehearsal, 'RELEASE', bad)
    with pytest.raises(rehearsal.TrialError, match='--lab'):
        rehearsal._lab_template(None)
    with pytest.raises(rehearsal.TrialError, match='--lab'):
        rehearsal._lab_template(tmp_path / 'missing.zip')


def test_missing_archive_allows_only_the_checked_local_pack_or_explicit_lab(rehearsal, tmp_path, monkeypatch):
    from autograde import python_lab_browser
    monkeypatch.setattr(rehearsal, 'RELEASE', tmp_path / 'absent')
    local = tmp_path / 'class.zip'
    monkeypatch.setattr(rehearsal, 'LAB', local)
    read = Mock(return_value=b'reviewed')
    monkeypatch.setattr(python_lab_browser, 'read_template', read)
    assert rehearsal._lab_template(None) == b'reviewed'
    read.assert_called_once_with(local, packaged=True)
    other = tmp_path / 'explicit.zip'
    assert rehearsal._lab_template(other) == b'reviewed'
    read.assert_called_with(other, packaged=True)


@pytest.fixture
def room(rehearsal, monkeypatch):
    draft = dict(title=rehearsal.TITLE, published_assignment_id=ASSIGNMENT, visibility='open',
                 result_policy='immediate', revision=2, latest_check=None)
    row = SimpleNamespace(student_key=rehearsal.STUDENT, assignment_id=ASSIGNMENT,
                          submission_count=0, latest_submission_id=None, latest_state=None,
                          latest_published_at=None, latest_score=None)
    admin = Mock()
    admin.list_drafts.return_value = [draft]
    admin.state.list_bundle_dashboard_rows.return_value = [row]
    submit = Mock(return_value=('1', True, True))
    practice = Mock(return_value={ASSIGNMENT})
    monkeypatch.setattr(python_web_policy, 'status', submit)
    monkeypatch.setattr(python_lab_sharing, 'shared_release_ids', practice)
    return SimpleNamespace(draft=draft, row=row, admin=admin, submit=submit, practice=practice,
                           read=lambda: rehearsal.room_status(admin, TARGET))


def test_copy_requires_one_matching_draft(room):
    for drafts, phase in [([], 'copy'), ([dict(title='another lesson')], 'choose'),
                          ([room.draft, room.draft], 'choose')]:
        room.admin.list_drafts.return_value = drafts
        assert room.read() == ({'phase': phase}, None)
    room.submit.assert_not_called()
    room.admin.state.list_bundle_dashboard_rows.assert_not_called()


@pytest.mark.parametrize('policy, check, phase', [
    ('manual', None, 'policy'),
    ('immediate', None, 'validate'),
    ('immediate', dict(revision=1, status='succeeded'), 'validate'),
    ('immediate', dict(revision=2, status='queued'), 'checking'),
    ('immediate', dict(revision=2, status='running'), 'checking'),
    ('immediate', dict(revision=2, status='failed'), 'failed'),
    ('immediate', dict(revision=2, status='succeeded'), 'publish'),
])
def test_validation_only_counts_for_current_revision(room, policy, check, phase):
    room.draft.update(published_assignment_id=None, result_policy=policy, latest_check=check)
    assert room.read() == ({'phase': phase}, None)
    room.submit.assert_not_called()


@pytest.mark.parametrize('change, phase', [
    (dict(visibility='hidden'), 'closed'),
    (dict(result_policy='manual'), 'delayed'),
])
def test_closed_or_delayed_release_does_not_offer_student_navigation(room, change, phase):
    room.draft.update(change)
    assert room.read() == ({'phase': phase}, None)
    room.admin.state.list_bundle_dashboard_rows.assert_not_called()


@pytest.mark.parametrize('granted, eligible, shared', [
    (False, True, {ASSIGNMENT}),
    (True, False, {ASSIGNMENT}),
    (True, True, set()),
    (True, True, {'other-release'}),
])
def test_practice_and_official_submission_require_independent_access(room, granted, eligible, shared):
    room.submit.return_value = ('2', granted, eligible)
    room.practice.return_value = shared
    assert room.read() == ({'phase': 'web'}, None)
    room.admin.state.list_bundle_dashboard_rows.assert_not_called()


def test_new_learner_checks_use_only_second_section_and_current_release(room):
    assert room.read() == ({'phase': 'solve', 'count': 0}, ASSIGNMENT)
    room.admin.list_drafts.assert_called_once_with(TARGET)
    room.submit.assert_called_once_with(room.admin, TARGET, ASSIGNMENT)
    admin, target, items = room.practice.call_args.args
    assert admin is room.admin and target == TARGET
    assert [(item['assignment_id'], item['environment_package']) for item in items] == [(ASSIGNMENT, 'python-3.12')]
    room.admin.state.list_bundle_dashboard_rows.assert_called_once_with(course_key=TARGET, assignment_id=ASSIGNMENT)
    room.admin.state.get_bundle_previous_best.assert_not_called()


def test_unexpected_roster_or_release_cannot_leak_another_score(room):
    room.row.submission_count = 1
    room.row.latest_score = 87
    room.row.latest_published_at = '2026-09-01'
    for rows in ([], [room.row, room.row], [SimpleNamespace(student_key='other')],
                 [SimpleNamespace(student_key=room.row.student_key, assignment_id='other')]):
        room.admin.state.list_bundle_dashboard_rows.return_value = rows
        assert room.read() == ({'phase': 'roster'}, None)
    room.admin.state.get_bundle_previous_best.assert_not_called()


@pytest.mark.parametrize('state, phase', [
    (BundleSubmissionState.QUEUED, 'waiting'),
    (BundleSubmissionState.RUNNING, 'waiting'),
    (BundleSubmissionState.GRADED, 'waiting'),
    (BundleSubmissionState.REJECTED, 'grading_issue'),
    (BundleSubmissionState.INFRA_FAILED, 'grading_issue'),
    (BundleSubmissionState.ASSESSMENT_FAILED, 'grading_issue'),
])
def test_pending_and_terminal_submissions_never_display_provisional_or_old_scores(room, state, phase):
    room.row.submission_count = 2
    room.row.latest_state = state
    room.row.latest_score = 88 if state == BundleSubmissionState.GRADED else None
    room.row.latest_submission_id = 'latest'
    info, link = room.read()
    expected = dict(phase=phase, count=2)
    if phase == 'grading_issue':
        expected['reason'] = state.value
    assert info == expected and link == ASSIGNMENT
    room.admin.state.get_bundle_previous_best.assert_not_called()


@pytest.mark.parametrize('score, previous, phase', [
    (0, None, 'retry'), (60, 100, 'retry'), (100, 0, 'results'), (100, 60, 'results'),
])
def test_latest_publication_and_previous_best_are_distinct(room, score, previous, phase):
    room.row.submission_count = count = 1 if previous is None else 2
    room.row.latest_state = BundleSubmissionState.PUBLISHED
    room.row.latest_published_at = '2026-09-02'
    room.row.latest_score = score
    room.row.latest_submission_id = 'latest'
    best = room.admin.state.get_bundle_previous_best
    best.return_value = None if previous is None else dict(score=previous, submission_id='private-id')
    assert room.read() == (dict(phase=phase, count=count, score=score, previous=previous), ASSIGNMENT)
    best.assert_called_once_with('latest')


@pytest.fixture
def session(rehearsal, monkeypatch, room):
    clock = SimpleNamespace(elapsed=0, wall=6000)
    monkeypatch.setattr(rehearsal, 'time', SimpleNamespace(monotonic=lambda: clock.elapsed, time=lambda: clock.wall))
    browser = Mock()
    browser.is_connected.return_value = True
    web = SimpleNamespace(public_base_url='https://127.0.0.1:18080')
    desk = rehearsal.SessionDesk(browser, web, room.admin, TARGET, Mock(), Mock(), check=True)
    desk.control.is_closed.return_value = False
    desk.control.url = desk.url
    desk.open_role = Mock()
    source = dict(page=desk.control, frame=desk.control.main_frame)
    return SimpleNamespace(desk=desk, source=source, clock=clock)


@pytest.mark.parametrize('origin', [
    'http://127.0.0.1:18080', 'https://example.invalid:18080', 'https://127.0.0.1:18080@example.invalid',
])
def test_desk_rejects_nonlocal_or_cleartext_origins_before_opening_browser(rehearsal, origin):
    browser = Mock()
    with pytest.raises(rehearsal.TrialError, match='로컬 주소'):
        rehearsal.SessionDesk(browser, SimpleNamespace(public_base_url=origin), Mock(), TARGET,
                              Mock(), Mock(), check=True)
    browser.new_context.assert_not_called()


@pytest.mark.parametrize('cause', ['wall', 'elapsed', 'browser', 'tab'])
def test_either_clock_or_closed_browser_expires_the_session(session, cause):
    desk = session.desk
    assert desk.active() and desk.remaining() == 1800
    if cause in ('wall', 'elapsed'):
        setattr(session.clock, cause, getattr(session.clock, cause) + 1799.5)
        assert desk.active() and desk.remaining() == 1
        setattr(session.clock, cause, getattr(session.clock, cause) + 1)
        assert desk.remaining() == 0
    elif cause == 'browser':
        desk.browser.is_connected.return_value = False
    else:
        desk.control.is_closed.return_value = True
    assert not desk.active()
    assert desk.action(session.source, 'teacher') == {'ok': False}
    desk.open_role.assert_not_called()


def test_binding_only_accepts_the_control_main_frame_at_the_original_location(session):
    desk, source = session.desk, session.source
    for other in ({}, dict(source, page=Mock()), dict(source, frame=Mock())):
        assert desk.action(other, 'end') == {'ok': False}
    for command in ('unsupported', ['teacher'], None):
        assert desk.action(source, command) == {'ok': False}
    desk.control.url += '?changed'
    assert desk.action(source, 'teacher') == {'ok': False}
    assert desk.active()
    desk.open_role.assert_not_called()


def test_unready_navigation_status_and_permanent_end(session, room):
    desk, source = session.desk, session.source
    room.admin.list_drafts.return_value = []
    for command in ('learner', 'results'):
        assert desk.action(source, command) == {'ok': False}
    desk.open_role.assert_not_called()
    room.admin.list_drafts.return_value = [room.draft]
    assert desk.action(source, 'status') == dict(ok=True, phase='solve', count=0, seconds=1800)
    assert desk.action(source, 'learner') == {'ok': True}
    desk.open_role.assert_called_once_with('learner', ASSIGNMENT)
    assert desk.action(source, 'end') == {'ok': True}
    assert not desk.active()
    assert desk.action(source, 'status') == {'ok': False}
