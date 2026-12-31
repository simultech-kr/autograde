"""Synthetic receipt histories in the real SQLite store."""
from contextlib import contextmanager
from datetime import timedelta
from hashlib import sha256
import json

import pytest

from autograde import guidance_followup
from autograde.batch_guidance import publish_batch
from autograde.domain import utc_iso
from autograde.platform_state import PlatformNotFound
from autograde.submission_guidance import save_guidance
from test_bundle_platform_state import BundleFixture, COURSE, NOW
from test_instructor_case_insights import ASSIGNMENT, FULL, PARTIAL, SAME_SCORE, publish, state


def _at(minutes):
    return NOW + timedelta(minutes=minutes)


def _attempt(db, person, tag, minute, statuses=PARTIAL, *, visible=True):
    at = _at(minute)
    digest = sha256(tag.encode()).hexdigest()
    db.create_accepted_bundle_submission(
        submission_id=tag, receipt_id='receipt-' + tag, access_token_hash=person.token, course_key=COURSE,
        assignment_id=ASSIGNMENT, idempotency_key='key-' + tag, request_hash=digest,
        source_path='private/student.py', source_digest=digest, source_size_bytes=10, at=at)
    db.transition_bundle_submission(tag, 'queued', at=at)
    if not statuses:
        return
    db.transition_bundle_submission(tag, 'running', at=at)
    rubric = {f'case_{n}': dict(status=status, feedback='private grader comment', input='secret value')
              for n, status in enumerate(statuses, 1)}
    db.record_bundle_graded_result(tag, result_id='score-' + tag, score=statuses.count('passed')*20,
                                   max_score=100, rubric=rubric, at=at)
    if visible:
        db.publish_bundle_result(tag, at=at)


def _note(db, tag, *, revision=0, withdraw=False):
    return save_guidance(db, COURSE, tag, actor='private teacher', revision=revision,
                         message='' if withdraw else f'private instructions {revision}', withdraw=withdraw)


def _read(db):
    return guidance_followup.read_followup(db, COURSE, ASSIGNMENT)


def _one(db):
    row, = _read(db)['rows']
    return row


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(guidance_followup, 'utc_iso', lambda: utc_iso(_at(50)))
    monkeypatch.setattr('autograde.submission_guidance.utc_iso', lambda: utc_iso(_at(5)))
    monkeypatch.setattr('autograde.batch_guidance.utc_iso', lambda: utc_iso(_at(5)))


@pytest.fixture()
def learner(state):
    publish(state)
    person = BundleFixture(state)
    assert _read(state) == dict(title='Demo', rows=[])
    _attempt(state, person, 'first', 1)
    assert _read(state)['rows'] == []
    _note(state, 'first')
    return person


def test_latest_answer_compared_to_noted_version_not_intermediate_or_highest(state, learner):
    assert _one(state) == dict(student_key='s001', submission_id='first', version=1, score=60,
        max_score=100, updated_at=utc_iso(_at(5)), acknowledged_at=None, latest_id=None, latest_version=None,
        latest_received_at=None, latest_score=None, status='waiting', delta=None, resolved=[], repeated=[], regressed=[])
    _attempt(state, learner, 'z-second', 8, FULL)
    row = _one(state)
    assert (row['status'], row['delta'], row['resolved']) == ('improved', 40, [3, 4])
    _attempt(state, learner, 'a-third', 8, SAME_SCORE)
    with state._write() as db:
        db.execute("UPDATE submission_guidance SET acknowledged_at=?", (utc_iso(_at(10)),))
    row = _one(state)
    assert (row['status'], row['latest_id'], row['latest_version'], row['latest_score']) == ('same', 'a-third', 3, 60)
    assert (row['resolved'], row['repeated'], row['regressed']) == ([3], [4], [2])
    assert row['acknowledged_at'] == utc_iso(_at(10)) and row['latest_received_at'] == utc_iso(_at(8))
    assert not any(word in json.dumps(row) for word in ('secret', 'private', 'teacher', 'source', 'student_id'))
    _attempt(state, learner, 'fourth', 12, ['blocked'] * 5)
    row = _one(state)
    assert (row['status'], row['delta'], row['latest_score']) == ('declined', -60, 0)
    assert not row['resolved'] and not row['regressed'] and not row['repeated']


def test_revision_waits_for_strictly_later_request_and_withdrawal_reverts_to_prior_note(state, learner, monkeypatch):
    monkeypatch.setattr('autograde.submission_guidance.utc_iso', lambda: utc_iso(_at(7)))
    _note(state, 'first', revision=1)
    _attempt(state, learner, 'at-note', 7, FULL)
    assert _one(state)['status'] == 'waiting'
    _attempt(state, learner, 'after-note', 9, FULL)
    monkeypatch.setattr('autograde.submission_guidance.utc_iso', lambda: utc_iso(_at(10)))
    _note(state, 'after-note')
    assert _one(state)['submission_id'] == 'after-note' and _one(state)['status'] == 'waiting'
    _note(state, 'after-note', revision=1, withdraw=True)
    assert _one(state)['submission_id'] == 'first' and _one(state)['status'] == 'improved'
    _note(state, 'first', revision=2, withdraw=True)
    assert not _read(state)['rows']


@pytest.mark.parametrize('kind', ['queued', 'graded', 'failed', 'wrong_time', 'future', 'digest', 'missing',
                                  'other_student', 'over_max', 'future_request'])
def test_newest_request_hides_previous_improvement_without_releasing_a_provisional_score(state, learner, kind):
    _attempt(state, learner, 'intermediate', 9, FULL)
    _attempt(state, learner, 'last', 55 if kind == 'future_request' else 12,
             None if kind in ('queued', 'failed', 'missing') else FULL, visible=kind != 'graded')
    if kind == 'failed':
        state.transition_bundle_submission('last', 'infra_failed', failure_code='failed', failure_message='error', at=_at(12))
    if kind == 'other_student':
        other = BundleFixture(state, student_key='other', token_character='a', suffix='2')
    with state._write() as db:
        if kind == 'digest':
            db.execute("UPDATE bundle_submission_requests SET source_digest=? WHERE submission_id='last'", ('d'*64,))
        if kind == 'future':
            for table, field in [('results','published_at'), ('requests','updated_at')]:
                db.execute(f"UPDATE bundle_submission_{table} SET {field}=? WHERE submission_id='last'", (utc_iso(_at(55)),))
        if kind == 'wrong_time':
            db.execute("UPDATE bundle_submission_results SET created_at='future' WHERE submission_id='last'")
        if kind == 'missing':
            db.execute("DELETE FROM bundle_submission_receipts WHERE submission_id='last'")
        if kind == 'over_max':
            db.execute("UPDATE bundle_submission_results SET score=101 WHERE submission_id='last'")
        if kind == 'other_student':
            db.execute("UPDATE bundle_submission_results SET student_id=? WHERE submission_id='last'", (other.student.id,))
    row = _one(state)
    assert row['latest_id'] == (None if kind in ('missing', 'digest', 'future_request') else 'last')
    assert row['status'] == ('pending' if kind in ('queued', 'graded') else 'attention')
    assert row['latest_score'] is None and row['delta'] is None
    assert row['resolved'] == row['repeated'] == row['regressed'] == []


@pytest.mark.parametrize('invalid', ['bad', '{}', '{"case_1":{"status":"passed"}}', '[]'])
def test_malformed_rubric_cannot_invent_test_changes(state, learner, invalid):
    _attempt(state, learner, 'next', 8, FULL)
    with state._write() as db:
        db.execute("UPDATE bundle_submission_results SET rubric_json=? WHERE submission_id='next'", (invalid,))
    row = _one(state)
    assert row['status'] == 'improved' and row['resolved'] == row['repeated'] == row['regressed'] == []


@pytest.mark.parametrize('change', ['assignment', 'course', 'hidden', 'archived', 'deleted', 'disabled',
                                    'inactive', 'unpublished', 'future_note'])
def test_course_release_and_note_scope(state, learner, change):
    course, assignment = COURSE, ASSIGNMENT
    with state._write() as db:
        if change == 'assignment':
            assignment = 'different'
        elif change == 'course':
            course = 'different'
        elif change == 'hidden':
            db.execute("UPDATE bundle_assignment_releases SET ready=0")
        elif change == 'archived':
            db.execute("UPDATE admin_courses SET status='archived'")
        elif change == 'deleted':
            db.execute("UPDATE instructor_assignment_drafts SET deleted_at='now'")
        elif change == 'disabled':
            db.execute("UPDATE platform_students SET active=0")
        elif change == 'inactive':
            db.execute("UPDATE platform_enrollments SET active=0")
        elif change == 'unpublished':
            db.execute("UPDATE bundle_submission_results SET published_at=NULL")
        elif change == 'future_note':
            db.execute("UPDATE submission_guidance SET updated_at=?", (utc_iso(_at(55)),))
    if change in ('assignment', 'course', 'hidden', 'archived', 'deleted'):
        with pytest.raises(PlatformNotFound):
            guidance_followup.read_followup(state, course, assignment)
    else:
        assert _read(state)['rows'] == []


@pytest.mark.parametrize('policy', ['score_only', 'after_deadline'])
def test_restricted_assignment_results(state, policy):
    publish(state, policy=policy)
    with pytest.raises(PlatformNotFound):
        _read(state)


def test_batch_and_individual_notes_do_not_add_per_student_queries(state, learner, monkeypatch):
    queries = []
    connection = state._connection

    @contextmanager
    def traced():
        with connection() as db:
            db.set_trace_callback(lambda sql: queries.append(sql.split()[0]))
            yield db

    monkeypatch.setattr(state, '_connection', traced)
    assert _one(state)['student_key'] == 's001'
    single = queries.copy()
    second = BundleFixture(state, student_key='aaa', token_character='a', suffix='2')
    _attempt(state, second, 'second', 2)
    publish_batch(state, COURSE, ASSIGNMENT, 'failed:3', submission_ids=['second'],
                  actor='teacher', message='batch feedback')
    _attempt(state, second, 'new', 6, FULL)
    queries.clear()
    assert [(r['student_key'], r['status']) for r in _read(state)['rows']] == [('aaa', 'improved'), ('s001', 'waiting')]
    assert single == queries and len(queries) < 10


def test_invalid_intermediate_grade_does_not_change_formal_receipt_version(state, learner):
    _attempt(state, learner, 'intermediate', 7, FULL)
    _attempt(state, learner, 'final', 9, FULL)
    with state._write() as db:
        db.execute("UPDATE bundle_submission_requests SET source_digest=? WHERE submission_id='intermediate'", ('d'*64,))
        db.execute("UPDATE submission_guidance SET acknowledged_at=?", (utc_iso(_at(51)),))
    row = _one(state)
    assert (row['latest_version'], row['status'], row['acknowledged_at']) == (3, 'improved', None)


def test_receipt_for_another_student_cannot_be_exposed(state, learner):
    other = BundleFixture(state, student_key='other', token_character='a', suffix='2')
    _attempt(state, other, 'new', 9, FULL)
    with state._write() as db:
        db.execute("UPDATE bundle_submission_requests SET student_id=? WHERE submission_id='new'", (learner.student.id,))
    row = _one(state)
    assert row['status'] == 'attention'
    assert row['latest_id'] is row['latest_version'] is row['latest_received_at'] is row['latest_score'] is None


def _send_group(state, *ids, case='failed:3', actor='teacher'):
    publish_batch(state, COURSE, ASSIGNMENT, case, submission_ids=list(ids), actor=actor, message='private hint')
    # Build the expected digest independently of the read model.
    return dict(at=utc_iso(_at(5)), actor=actor, case_filter=case, count=len(ids),
                proof=sha256(json.dumps(sorted(ids), separators=(',', ':')).encode()).hexdigest())


def _scoped(state, receipt):
    return guidance_followup.read_followup(state, COURSE, ASSIGNMENT, batch=receipt)


def _history(state, actor='teacher', **kwargs):
    return guidance_followup.recent_batches(state, COURSE, ASSIGNMENT, actor, **kwargs)


def test_personal_history_recovers_only_its_own_exact_cohorts_after_restart(state, learner, monkeypatch):
    first = BundleFixture(state, student_key='one', token_character='a', suffix='2')
    other = BundleFixture(state, student_key='two', token_character='b', suffix='3')
    _attempt(state, first, 'original', 1)
    _attempt(state, other, 'unrelated', 1)
    own = _send_group(state, 'original')
    theirs = _send_group(state, 'unrelated', actor='colleague')
    _attempt(state, first, 'retry', 8, PARTIAL)
    monkeypatch.setattr('autograde.batch_guidance.utc_iso', lambda: utc_iso(_at(10)))
    newer = dict(_send_group(state, 'retry', case='repeated:3'), at=utc_iso(_at(10)))
    _attempt(state, first, 'tomorrow', 15, FULL)
    state = type(state)(state.database)
    monkeypatch.setattr(guidance_followup, 'utc_iso', lambda: utc_iso(_at(1445)))
    assert _history(state) == dict(title='Demo', groups=[newer, own])
    assert _history(state, limit=1)['groups'] == [newer]
    assert _history(state, offset=1, limit=1)['groups'] == [own]
    assert _history(state, offset=2)['groups'] == []
    assert _history(state, actor='colleague')['groups'] == [theirs]
    assert _history(state, actor='another')['groups'] == []
    for receipt in (own, newer):
        row, = _scoped(state, receipt)['rows']
        assert row['submission_id'] == ('original' if receipt is own else 'retry')
        assert row['latest_id'] == 'tomorrow' and row['focus'] == 'passed'
    with pytest.raises(PlatformNotFound):
        guidance_followup.recent_batches(state, 'another', ASSIGNMENT, 'teacher')
    with pytest.raises(PlatformNotFound):
        guidance_followup.recent_batches(state, COURSE, 'another', 'teacher')
    with state._connection() as db:
        rows = db.execute('SELECT * FROM instructor_guidance_groups').fetchall()
        assert len(rows) == 3
        assert set(rows[0].keys()) == {'group_id', 'course_key', 'assignment_id',
                                       'actor', 'case_filter', 'at', 'proof', 'count'}
        assert all(r['group_id'].startswith('group_') for r in rows)
    with state._write() as db:
        db.execute("UPDATE admin_courses SET status='archived' WHERE course_key=?", (COURSE,))
    with pytest.raises(PlatformNotFound):
        _history(state)


def test_separate_assignment_and_shared_instructor_do_not_receive_personal_history(state, learner):
    person = BundleFixture(state, student_key='two', token_character='a', suffix='2')
    _attempt(state, person, 'mine', 1)
    _send_group(state, 'mine')
    publish(state, assignment='other')
    assert guidance_followup.recent_batches(state, COURSE, 'other', 'teacher')['groups'] == []
    _attempt(state, person, 'shared', 3)
    shared = _send_group(state, 'shared', actor='shared-instructor')
    assert _history(state, 'shared-instructor')['groups'] == []
    assert _scoped(state, shared)['rows'][0]['submission_id'] == 'shared'
    with state._connection() as db:
        assert db.execute('SELECT count(*) FROM instructor_guidance_groups').fetchone()[0] == 1


def test_history_initialization_is_idempotent_and_old_database_reads_do_not_install_it(state, learner):
    from autograde.course_admin import CourseAdminService
    original_version = state.schema_version()
    with state._write() as db:
        db.execute('DROP TABLE instructor_guidance_groups')
    assert _history(state) == dict(title='Demo', groups=[])
    with state._connection() as db:
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='instructor_guidance_groups'").fetchone() is None
    CourseAdminService(state)
    CourseAdminService(state)
    with state._connection() as db:
        assert state.schema_version() == original_version
        guards = db.execute("""SELECT name FROM sqlite_master WHERE type='trigger'
                               AND tbl_name='instructor_guidance_groups'""")
        assert {row[0] for row in guards} >= {
            f'{prefix}_{op}_instructor_guidance_groups'
            for prefix in ('privacy_closed', 'course_deleted') for op in ('insert', 'update')}
    assert _history(state)['groups'] == []  # No inferred historical groups.


def test_publication_and_cohort_proof_commit_or_roll_back_together(state):
    import sqlite3
    publish(state)
    person = BundleFixture(state)
    _attempt(state, person, 'original', 1)
    with state._write() as db:
        db.execute("""CREATE TRIGGER fail_publication BEFORE INSERT ON instructor_guidance_groups
                      BEGIN SELECT RAISE(ABORT, 'synthetic write failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        _send_group(state, 'original')
    with state._connection() as db:
        for table in ('submission_guidance', 'instructor_guidance_groups'):
            assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 0


@pytest.mark.parametrize('options', [dict(limit=0), dict(limit=101), dict(offset=-1), dict(limit=True), dict(offset=True)])
def test_recent_pagination_is_bounded(state, options):
    with pytest.raises(ValueError):
        _history(state, **options)


def test_batch_compares_the_original_group_despite_later_individual_note_and_unrelated_feedback(
        state, learner, monkeypatch):
    a = BundleFixture(state, student_key='aaa', token_character='a', suffix='2')
    b = BundleFixture(state, student_key='bbb', token_character='b', suffix='3')
    _attempt(state, a, 'a-original', 1)
    _attempt(state, b, 'b-original', 2)
    receipt = _send_group(state, 'b-original', 'a-original')
    assert receipt['proof'] == guidance_followup.batch_proof(['a-original', 'b-original'])
    data = _scoped(state, receipt)
    assert [(r['student_key'], r['focus']) for r in data['rows']] == [('aaa', None), ('bbb', None)]
    with state._connection() as db:
        draft, = db.execute('SELECT document_json FROM instructor_assignment_drafts').fetchone()
    assert data['evaluation'] == json.loads(draft)['tests'][2]['evaluation']

    _attempt(state, a, 'a-retry', 7, FULL)
    _attempt(state, b, 'b-retry', 8, SAME_SCORE)
    monkeypatch.setattr('autograde.submission_guidance.utc_iso', lambda: utc_iso(_at(10)))
    _note(state, 'a-retry')
    assert _read(state)['rows'][0]['submission_id'] == 'a-retry'
    _attempt(state, a, 'a-retry-2', 11, PARTIAL)
    a_result, b_result = _scoped(state, receipt)['rows']
    assert (a_result['submission_id'], a_result['latest_id'], a_result['latest_version'], a_result['focus']) == (
        'a-original', 'a-retry-2', 3, 'failed')
    assert b_result['status'] == 'same' and b_result['focus'] == 'passed'
    assert not any(s in json.dumps(_scoped(state, receipt)) for s in (
        's001', 'private', 'secret', 'teacher', 'source', 'student_id', receipt['proof']))


@pytest.mark.parametrize('change', [
    'edited', 'withdrawn', 'inactive', 'unpublished', 'collision', 'wrong_actor', 'wrong_time',
    'wrong_case', 'out_of_range', 'wrong_proof', 'wrong_count', 'empty', 'extra', 'invalid_count', 'resolved'])
def test_batch_rejects_the_whole_set_on_any_scope_change(state, change):
    publish(state)
    a = BundleFixture(state)
    b = BundleFixture(state, student_key='bbb', token_character='b', suffix='3')
    _attempt(state, a, 'first', 1)
    _attempt(state, b, 'second', 2)
    receipt = _send_group(state, 'first', 'second')
    if change in ('edited', 'withdrawn'):
        save_guidance(state, COURSE, 'first', actor='teacher', revision=1,
                      message='' if change == 'withdrawn' else 'edit', withdraw=change == 'withdrawn')
    elif change == 'inactive':
        with state._write() as db:
            db.execute('UPDATE platform_enrollments SET active=0 WHERE student_id=?', (a.student.id,))
    elif change == 'unpublished':
        with state._write() as db:
            db.execute("UPDATE bundle_submission_results SET published_at=NULL WHERE submission_id='first'")
    elif change == 'collision':
        c = BundleFixture(state, student_key='ccc', token_character='c', suffix='2')
        _attempt(state, c, 'other', 2)
        save_guidance(state, COURSE, 'other', actor='teacher', revision=0, message='other group')
    elif change == 'empty':
        receipt = {}
    else:
        receipt.update({'wrong_actor': dict(actor='other'), 'wrong_time': dict(at=utc_iso(_at(6))),
                        'wrong_case': dict(case_filter='failed:1'), 'out_of_range': dict(case_filter='failed:6'),
                        'wrong_proof': dict(proof='a'*64), 'wrong_count': dict(count=1),
                        'extra': dict(student='aaa'), 'invalid_count': dict(count=True),
                        'resolved': dict(case_filter='resolved:3')}[change])
    with pytest.raises(PlatformNotFound):
        _scoped(state, receipt)
    if change in ('edited', 'withdrawn', 'inactive', 'unpublished', 'collision'):
        assert _history(state)['groups'] == []


@pytest.mark.parametrize('case,prior,original,later,focus', [
    ('blocked:2', None, ['blocked'] * 5, PARTIAL, 'passed'),
    ('regressed:3', FULL, PARTIAL, FULL, 'passed'),
    ('repeated:4', PARTIAL, PARTIAL, SAME_SCORE, 'failed'),
    ('failed:3', None, PARTIAL, ['blocked'] * 5, 'blocked'),
    ('failed:3', None, PARTIAL, ['unknown'] * 5, 'unknown'),
])
def test_batch_focus_uses_selected_case_independently_from_total_score(state, case, prior, original, later, focus):
    publish(state)
    person = BundleFixture(state)
    if prior:
        _attempt(state, person, 'prior', 1, prior)
    _attempt(state, person, 'original', 2, original)
    receipt = _send_group(state, 'original', case=case)
    _attempt(state, person, 'retry', 7, later, visible=False)
    row, = _scoped(state, receipt)['rows']
    assert row['status'] == 'pending' and row['focus'] is row['delta'] is None
    state.publish_bundle_result('retry', at=_at(9))
    row, = _scoped(state, receipt)['rows']
    assert row['focus'] == focus
    _attempt(state, person, 'newest', 12, None)
    row, = _scoped(state, receipt)['rows']
    assert row['focus'] is row['delta'] is None


@pytest.mark.parametrize('status,focus', [('failed', 'failed'), ('passed', 'passed'), ('blocked', 'blocked'),
                                         ('unknown', 'unknown'), (None, 'unknown')])
def test_batch_precheck_reads_only_actual_compile_status_even_without_test_details(state, status, focus):
    publish(state)
    person = BundleFixture(state)
    _attempt(state, person, 'original', 1, ['blocked'] * 5)
    with state._write() as db:
        db.execute("UPDATE bundle_submission_results SET rubric_json=json_set(rubric_json,'$.compile.status','failed')")
    receipt = _send_group(state, 'original', case='precheck')
    _attempt(state, person, 'retry', 7, FULL)
    with state._write() as db:
        db.execute("UPDATE bundle_submission_results SET rubric_json=? WHERE submission_id='retry'",
                   (json.dumps({'compile': {'status': status, 'text': 'secret'}}),))
    data = _scoped(state, receipt)
    assert 'main.py' in data['evaluation'] and 'secret' not in json.dumps(data)
    assert data['rows'][0]['focus'] == focus


def test_maximum_group_exactly_one_hundred_students_and_a_separate_individual_note(state, learner, monkeypatch):
    import test_bundle_platform_state
    from autograde import instructor_guidance_followup as ui

    # BundleFixture's default repeated-character hex verifiers suit only three accounts.
    # Give every synthetic device a distinct valid verifier without bypassing the normal SQLite flow.
    monkeypatch.setattr(test_bundle_platform_state, 'verifier',
                        lambda value: sha256(value.encode()).hexdigest())
    people = {}
    for index in range(100):
        key = f'2026{index:04d}'
        person = BundleFixture(state, student_key=key, token_character='token-' + key, suffix=str(1000 + index))
        _attempt(state, person, 'first-' + key, 1)
        people[key] = person
    receipt = _send_group(state, *['first-' + key for key in people])
    for index, (key, person) in enumerate(people.items()):
        if index % 4 != 3:
            _attempt(state, person, 'next-' + key, 8, (FULL, PARTIAL, None)[index % 4])

    queries = []
    connection = state._connection

    @contextmanager
    def traced():
        with connection() as db:
            db.set_trace_callback(lambda sql: queries.append(sql.split()[0]))
            yield db

    monkeypatch.setattr(state, '_connection', traced)
    rows = _scoped(state, receipt)['rows']
    assert len(queries) < 12
    queries.clear()
    assert _history(state)['groups'] == [receipt]
    assert len(queries) < 12
    assert len(rows) == 100 and {r['student_key'] for r in rows} == set(people)
    assert len(_read(state)['rows']) == 101
    for group in ('passed', 'review', 'pending', 'waiting'):
        assert sum(group in ui._matches(row, scoped=True) for row in rows) == 25
    for page in range(1, 6):
        html = ui._list('/courses/c/instructor', ASSIGNMENT, rows, 'all', page, token='test', topic='테스트 3')
        assert html.count('data-testid="followup-row"') == 20
        assert 's001' not in html and 'private hint' not in html

