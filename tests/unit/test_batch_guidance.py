"""Real SQLite checks using only synthetic classroom receipts."""
from contextlib import contextmanager
from datetime import timedelta
import json

import pytest

from autograde.batch_guidance import MAX_BATCH, audience, normalize_message, publish_batch
from autograde.platform_state import PlatformConflict, PlatformNotFound, utc_iso
from autograde.submission_guidance import instructor_guidance, save_guidance
from test_bundle_platform_state import BundleFixture, COURSE, NOW
from test_instructor_case_insights import ASSIGNMENT, DEADLINE, FULL, PARTIAL, publish, state, submit


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    # Keep grading inside the mock acceptance/publication interval on any host.
    monkeypatch.setattr('autograde.platform_state.utc_iso',
                        lambda value=None: utc_iso(value or NOW + timedelta(minutes=5)))
    for module in ('batch_guidance', 'submission_guidance'):
        monkeypatch.setattr(f'autograde.{module}.utc_iso', lambda: utc_iso(DEADLINE + timedelta(minutes=5)))


def _send(state, ids, kind='failed:3', **kwargs):
    return publish_batch(state, COURSE, ASSIGNMENT, kind, submission_ids=ids,
                         **dict({'actor': 'teacher', 'message': '  다시\r\n확인해요. '}, **kwargs))


def _view(state, kind='failed:3'):
    return audience(state, COURSE, ASSIGNMENT, kind)


@pytest.fixture
def group(state):
    publish(state)
    first = BundleFixture(state)
    second = BundleFixture(state, student_key='s002', token_character='a', suffix='2')
    submit(state, first, 'older', PARTIAL)
    submit(state, first, 'alpha', PARTIAL)
    submit(state, second, 'earlier', FULL)
    submit(state, second, 'beta', PARTIAL)
    return first, second


def test_audience_is_a_bounded_projection_of_latest_formal_attempts(state, group):
    view = _view(state)
    assert {**view, 'evaluation': None} == dict(
        title='Demo', matched=2, excluded=0, evaluation=None,
        recipients=[dict(submission_id=sid, student_key=key, version=2,
                         received_at=utc_iso(NOW + timedelta(minutes=1)))
                    for sid, key in [('alpha', 's001'), ('beta', 's002')]])
    assert view['evaluation']
    assert _view(state, 'repeated:3')['recipients'] == view['recipients'][:1]
    assert _view(state, 'regressed:3')['recipients'] == view['recipients'][1:]
    assert _send(state, ['alpha'], 'repeated:3') == 1
    note = instructor_guidance(state, COURSE, 'alpha')
    assert note['version'] == 2 and note['revision'] == 1 and note['message'] == '다시\n확인해요.'
    assert note['can_write'] and note['acknowledged_at'] is None
    assert instructor_guidance(state, COURSE, 'beta')['revision'] == 0
    assert _view(state) == dict(view, excluded=1, recipients=view['recipients'][1:])


def test_explicit_precheck_not_timeout_and_no_private_content(state):
    publish(state)
    submit(state, BundleFixture(state), 'syntax', ['blocked'] * 5, precheck='failed')
    submit(state, BundleFixture(state, student_key='s002', token_character='a', suffix='2'),
           'timeout', ['blocked'] * 5, precheck='blocked')
    view = _view(state, 'precheck')
    assert 'main.py' in view['evaluation'] and view['matched'] == 1
    assert _view(state, 'blocked:1')['matched'] == 2
    assert all(value not in json.dumps(view) for value in ('timeout', 'secret', 'private', 'rowid', 'student_id'))
    with pytest.raises(PlatformConflict):
        _send(state, ['syntax', 'timeout'], 'precheck')
    assert _send(state, ['syntax'], 'precheck') == 1


def test_publish_once_without_overwriting_or_clearing_student_acknowledgment(state, group):
    assert _send(state, ['beta', 'alpha']) == 2
    with state._write() as db:
        db.execute("UPDATE submission_guidance SET acknowledged_at='seen' WHERE submission_id='beta'")
    with pytest.raises(PlatformConflict):
        _send(state, ['alpha', 'beta'])
    assert instructor_guidance(state, COURSE, 'beta')['acknowledged_at'] == 'seen'
    save_guidance(state, COURSE, 'alpha', revision=1, withdraw=True, message='', actor='teacher')
    with pytest.raises(PlatformConflict):
        _send(state, ['alpha'], actor='other')
    view = _view(state)
    assert view['matched'] == view['excluded'] == 2 and view['recipients'] == []
    assert instructor_guidance(state, COURSE, 'alpha')['revision'] == 2
    with state._connection() as db:
        assert [tuple(row) for row in db.execute('''SELECT submission_id,actor,revision,message,acknowledged_at
            FROM submission_guidance ORDER BY submission_id''')] == [
                ('alpha', 'teacher', 2, '', None), ('beta', 'teacher', 1, '다시\n확인해요.', 'seen')]


@pytest.mark.parametrize('change', ['resubmission', 'pending', 'personal', 'withdrawn', 'inactive',
                                    'filter', 'old_attempt', 'invalid_grade', 'hidden'])
def test_one_changed_or_tampered_recipient_rolls_back_everyone(state, group, change):
    ids = [item['submission_id'] for item in _view(state)['recipients']]
    if change in ('resubmission', 'pending'):
        submit(state, group[1], 'newer', PARTIAL if change == 'resubmission' else None)
    elif change in ('personal', 'withdrawn'):
        save_guidance(state, COURSE, 'beta', revision=0, message='개별 의견', actor='second')
        if change == 'withdrawn':
            save_guidance(state, COURSE, 'beta', revision=1, message='', actor='second', withdraw=True)
    elif change == 'old_attempt':
        ids[1] = 'earlier'
    elif change == 'inactive':
        with state._write() as db:
            db.execute('UPDATE platform_enrollments SET active=0 WHERE student_id=?', (group[1].student.id,))
    elif change == 'invalid_grade':
        with state._write() as db:
            db.execute("UPDATE bundle_submission_results SET created_at='future' WHERE submission_id='beta'")
        # An invalid grade cannot match a failed case. "Excluded" counts only
        # valid case matches which cannot receive another personal message.
        view = _view(state)
        assert view['matched'] == 1 and view['excluded'] == 0
        assert [row['submission_id'] for row in view['recipients']] == ['alpha']
        assert instructor_guidance(state, COURSE, 'beta') is None
    elif change == 'hidden':
        with state._write() as db:
            db.execute('UPDATE bundle_assignment_releases SET ready=0')
    with pytest.raises(PlatformConflict):
        _send(state, ids, 'repeated:3' if change == 'filter' else 'failed:3')
    with state._connection() as db:
        assert not db.execute("SELECT 1 FROM submission_guidance WHERE submission_id='alpha'").fetchall()


def test_invalid_filter_scope_or_no_matches(state, group):
    for kind in ('resolved:3', 'passed:1', 'failed:01', 'failed:50', 'failed:1', 'mismatch:3',
                 'unknown:3', 'runtime:3', 'timeout:3', 'overflow:3', '', None):
        with pytest.raises(PlatformNotFound):
            _view(state, kind)
    for course, assignment in (('other', ASSIGNMENT), (COURSE, 'unrelated')):
        with pytest.raises(PlatformNotFound):
            audience(state, course, assignment, 'failed:3')
        with pytest.raises(PlatformConflict):
            publish_batch(state, course, assignment, 'failed:3', submission_ids=['alpha'],
                          message='test', actor='teacher')


def test_no_early_or_restricted_disclosure(state, monkeypatch):
    publish(state, policy='after_deadline')
    submit(state, BundleFixture(state), 'alpha', PARTIAL)
    monkeypatch.setattr('autograde.batch_guidance.utc_iso', lambda: utc_iso(NOW))
    with pytest.raises(PlatformNotFound):
        _view(state)
    with pytest.raises(PlatformConflict):
        _send(state, ['alpha'])


def test_query_count_is_independent_of_group_size(state, monkeypatch):
    publish(state)
    submit(state, BundleFixture(state), 'alpha', PARTIAL)
    connect = state._connection
    queries = []

    @contextmanager
    def traced():
        with connect() as db:
            db.set_trace_callback(lambda sql: queries.append(sql.strip().split()[0]))
            yield db

    monkeypatch.setattr(state, '_connection', traced)
    assert len(_view(state)['recipients']) == 1
    first = queries.copy()
    assert len(first) < 10
    submit(state, BundleFixture(state, student_key='s002', token_character='a', suffix='2'), 'beta', PARTIAL)
    queries.clear()
    assert len(_view(state)['recipients']) == 2 and queries == first


def test_message_selection_and_actor_validation():
    assert MAX_BATCH == 100
    assert normalize_message('  A\rB\tC\r\n ') == 'A\nB\tC'
    assert normalize_message('한' * 1000) == '한' * 1000
    for value in (None, '', '   ', 'a\x00b', '한' * 1001):
        with pytest.raises(ValueError):
            normalize_message(value)
    for ids in (None, 'alpha', [], [' '], ['alpha', 'alpha'], [1], [str(i) for i in range(101)]):
        with pytest.raises(ValueError):
            _send(None, ids)
    for actor in (' ', None, 'a' * 129):
        with pytest.raises(ValueError):
            _send(None, ['alpha'], actor=actor)
