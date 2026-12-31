import csv
import io
import json
from dataclasses import asdict
from datetime import timedelta

import pytest

from autograde.platform_state import PlatformConflict, PlatformNotFound, PlatformStateStore, utc_iso
from autograde.semester_results import (select_assignments, select_students, semester_csv, semester_report,
                                       semester_score_titles, student_snapshot)
from test_bundle_platform_state import BundleFixture, COURSE, NOW, SOURCE_DIGEST


@pytest.fixture
def offering(tmp_path):
    state = PlatformStateStore(tmp_path / 'state.sqlite3')
    with state._write() as db:
        db.execute('''INSERT INTO admin_courses(course_key,code,name,year,semester,section,status,created_at,updated_at)
                      VALUES(?,?,?,2026,'2','01','active',?,?)''', (COURSE, 'cse101', '과목', 'now', 'now'))
    first = BundleFixture(state, student_key='0001')
    second = BundleFixture(state, student_key='0002', token_character='a', suffix='2')
    original = first.assignment()
    return state, first, second, original


def release(state, original, **changes):
    fields = asdict(original)
    del fields['created_at'], fields['updated_at']
    fields.update(changes)
    return state.register_bundle_assignment_release(**fields, at=NOW + timedelta(seconds=5))


def submit(state, student, tag, assignment_id='bundle_asn_01', *, score=None, max_score=10, publish=True,
           at=NOW + timedelta(minutes=1)):
    item = state.create_accepted_bundle_submission(
        submission_id='sub-' + tag, receipt_id='receipt-' + tag, access_token_hash=student.token,
        course_key=COURSE, assignment_id=assignment_id, idempotency_key='key-' + tag, request_hash='a' * 64,
        source_path='samples/' + tag, source_digest=SOURCE_DIGEST, source_size_bytes=10,
        at=at)
    if score is not None:
        graded_at = at + timedelta(seconds=1)
        state.transition_bundle_submission(item.request.submission_id, 'queued', at=graded_at)
        state.transition_bundle_submission(item.request.submission_id, 'running', at=graded_at)
        state.record_bundle_graded_result(item.request.submission_id, result_id='grade-' + tag,
                                          score=score, max_score=max_score, at=graded_at)
        if publish:
            state.publish_bundle_result(item.request.submission_id, at=graded_at)
    return item.request.submission_id


def test_semester_latest_best_release_ties_and_roster(offering):
    state, first, _, original = offering
    old = submit(state, first, 'old', score=10)
    with state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET active=0,ready=0 WHERE assignment_id=?', (original.assignment_id,))
    new = release(state, original, assignment_id='release-two', release_id='v2', title='새 제목')
    new_id = submit(state, first, 'new', new.assignment_id, score=0)
    first.assignment(assignment_id='private', assignment_key='unpublished', ready=False)
    latest = semester_report(state, COURSE)
    assert [a['title'] for a in latest['assignments']] == ['새 제목']
    a, b = latest['students']
    assert (a['student_key'], a['total'], b['student_key'], b['total']) == ('0001', 0, '0002', None)
    assert a['cells'][0]['submission_id'] == new_id
    assert a['cells'][0]['version'] == 1 and a['cells'][0]['receipt_id'] == 'receipt-new'
    assert b['cells'][0]['state'] == 'unsubmitted' and not b['cells'][0]['has_receipt']
    assert semester_report(state, COURSE, policy='best')['students'][0]['cells'][0]['submission_id'] == old
    tie_id = submit(state, first, 'tie', new.assignment_id, score=10)
    best = semester_report(state, COURSE, policy='best')['students'][0]['cells'][0]
    assert (best['assignment_id'], best['submission_id'], best['version']) == (new.assignment_id, tie_id, 2)


def test_open_unpublished_grades_and_pending_never_replace_missing_with_zero(offering):
    state, first, _, _ = offering
    unpublished = submit(state, first, 'unpublished', score=3, publish=False)
    item = semester_report(state, COURSE)['students'][0]['cells'][0]
    assert (item['submission_id'], item['state'], item['score']) == (unpublished, 'graded', 3)
    best = semester_report(state, COURSE, policy='best')['students'][0]
    assert best['total'] is None and best['cells'][0]['state'] == 'no_published_score'
    state.publish_bundle_result(unpublished)
    pending = submit(state, first, 'pending')
    current = semester_report(state, COURSE)['students'][0]
    assert current['total'] is None and current['cells'][0]['submission_id'] == pending
    assert current['cells'][0]['has_receipt'] and current['cells'][0]['score'] is None
    assert semester_report(state, COURSE, policy='best')['students'][0]['total'] == 3


def test_later_pending_receipt_invalidates_best_snapshot_without_replacing_selected_source(offering):
    state, first, second, _ = offering
    best_id = submit(state, first, 'old-best', score=8)
    previous = semester_report(state, COURSE, policy='best')
    assert previous['review_count'] == 0
    latest_id = submit(state, first, 'new-pending')
    pending = semester_report(state, COURSE, policy='best')
    assert pending['snapshot_id'] != previous['snapshot_id']
    assert pending['review_count'] == pending['review_students'] == 1
    student, other = pending['students']
    assert student['review_count'] == 1 and student['total'] == 8
    assert other['review_count'] == 0 and other['total'] is None
    assert select_students(pending, ['0002'])['review_count'] == 0
    cell, = student['cells']
    assert cell['submission_id'] == best_id and cell['latest']['submission_id'] == latest_id
    assert cell['needs_review'] and cell['latest']['state'] == 'accepted'
    state.transition_bundle_submission(latest_id, 'queued')
    queued = semester_report(state, COURSE, policy='best')
    assert queued['snapshot_id'] != pending['snapshot_id']
    csv_row, _ = csv.DictReader(io.StringIO(semester_csv(queued).decode('utf-8-sig')))
    assert list(csv_row) == ['학번', '이름', cell['title'], '총점']
    assert float(csv_row[cell['title']]) == float(csv_row['총점']) == 8
    queued_cell = queued['students'][0]['cells'][0]
    assert queued_cell['latest']['status'] == '채점 대기' and queued['review_count'] == 1
    assert queued_cell['latest']['submission_id'] == latest_id and queued_cell['submission_id'] == best_id
    assert semester_csv(queued) == semester_csv(previous)
    state.transition_bundle_submission(latest_id, 'running')
    state.record_bundle_graded_result(latest_id, result_id='lower', score=6, max_score=10)
    graded = semester_report(state, COURSE, policy='best')
    assert graded['review_count'] == 1 and graded['students'][0]['total'] == 8
    state.publish_bundle_result(latest_id)
    final = semester_report(state, COURSE, policy='best')
    assert final['review_count'] == 0 and final['snapshot_id'] != graded['snapshot_id']
    assert final['students'][0]['cells'][0]['submission_id'] == best_id


def test_remove_supplement_before_totals_and_before_student_subset(offering):
    state, first, second, original = offering
    for student, tag in [(first, 'first'), (second, 'second')]:
        submit(state, student, tag, score=10)
    extra = release(state, original, assignment_id='optional', assignment_key='bonus', title='보충 실습')
    submit(state, second, 'extra', extra.assignment_id)
    all_work = semester_report(state, COURSE)
    assert [s['total'] for s in all_work['students']] == [None, None]
    assert all_work['review_count'] == 1
    regular = select_assignments(all_work, ['lab01'])
    assert [s['total'] for s in regular['students']] == [10, 10]
    assert [s['total_max'] for s in regular['students']] == [10, 10]
    assert regular['review_count'] == 0 and regular['snapshot_id'] != all_work['snapshot_id']
    assert all_work['review_count'] == 1 and len(all_work['assignments']) == 2
    assert '보충 실습' not in semester_csv(regular).decode()
    assert select_students(regular, ['0002'])['snapshot_id'] == regular['snapshot_id']
    assert select_assignments(all_work, ['bonus','lab01'])['snapshot_id'] == all_work['snapshot_id']
    for unknown in ([], ['invalid'], ['lab01','lab01'], 'lab01'):
        with pytest.raises(ValueError):
            select_assignments(all_work, unknown)


@pytest.mark.parametrize('changes', [
    {'max_score': 100}, {'rubric_version': 'v2'}, {'assessment_digest': 'f' * 64},
    {'dataset_digest': 'f' * 64}, {'runner_image': 'school.local/grader@sha256:' + 'f' * 64},
])
def test_best_incompatible_grading_basis_requires_review(offering, changes):
    state, first, _, original = offering
    submit(state, first, 'old', score=9)
    revised = release(state, original, assignment_id='revised', release_id='v2', **changes)
    submit(state, first, 'revised', revised.assignment_id, score=7, max_score=revised.max_score)
    student = semester_report(state, COURSE, policy='best')['students'][0]
    assert student['total'] is None and student['cells'][0]['state'] == 'incomparable'
    assert not student['cells'][0]['has_receipt']
    encoded = json.dumps(student)
    assert all(name not in encoded for name in ('assessment_digest', 'dataset_digest', 'runner_image'))
    assert 'f' * 64 not in encoded
    assert semester_report(state, COURSE)['students'][0]['cells'][0]['score'] == 7


@pytest.mark.parametrize('policy', ['latest', 'best'])
def test_chosen_grade_compares_with_open_release_only_and_keeps_private_values_local(offering, monkeypatch, policy):
    state, first, second, original = offering
    old = submit(state, first, 'old', score=9, at=NOW + timedelta(seconds=10))
    opens = NOW + timedelta(seconds=30)
    clock = opens - timedelta(microseconds=1)
    monkeypatch.setattr('autograde.semester_results.utc_iso', lambda: utc_iso(clock))
    revised = release(state, original, assignment_id='new', release_id='v2', opens_at=opens,
                      assessment_digest='e' * 64, dataset_digest='f' * 64, rubric_version='v2',
                      runner_image='school.local/changed@sha256:' + 'd' * 64)
    before = semester_report(state, COURSE, policy=policy)
    assert 'basis_changes' not in json.dumps(before)
    clock = opens
    opened = semester_report(state, COURSE, policy=policy)
    cell = opened['students'][0]['cells'][0]
    assert cell['submission_id'] == old and cell['score'] == 9 and not cell['needs_review']
    assert cell['basis_changes'] == ('rubric', 'assessment', 'data', 'runtime')
    assert 'basis_changes' not in opened['students'][1]['cells'][0]
    assert opened['snapshot_id'] != before['snapshot_id']
    submit(state, second, 'current', revised.assignment_id, score=10)
    submit(state, first, 'pending', revised.assignment_id)
    mixed = semester_report(state, COURSE, policy=policy)
    selected = mixed['students'][0]['cells'][0]
    assert selected['needs_review']
    if policy == 'best':
        assert selected['basis_changes'] == cell['basis_changes'] and selected['submission_id'] == old
    else:
        assert 'basis_changes' not in selected and selected['score'] is None
    assert 'basis_changes' not in mixed['students'][1]['cells'][0]
    for private in ('assessment_digest', 'dataset_digest', 'runner_image', 'school.local', 'e' * 64, 'f' * 64):
        assert private not in json.dumps(mixed)


def test_former_students_archived_releases_and_course_separation(offering):
    state, first, second, original = offering
    submit(state, first, 'past', score=6)
    with state._write() as db:
        db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=?', (COURSE,))
        db.execute('UPDATE bundle_assignment_releases SET active=0,ready=0 WHERE assignment_id=?', (original.assignment_id,))
    assert second.student.id != first.student.id
    single, = semester_report(state, COURSE)['students']
    assert not single['active'] and single['total'] == 6 and single['student_id'] == first.student.id
    assert semester_report(state, 'come2201')['students'] == []
    with pytest.raises(PlatformNotFound):
        semester_report(state, 'does-not-exist')
    with state._write() as db:
        db.execute("UPDATE admin_courses SET status='archived' WHERE course_key=?", (COURSE,))
    with pytest.raises(PlatformConflict):
        semester_report(state, COURSE)


def test_subset_snapshot_csv_safety_and_limits(offering, monkeypatch):
    state, first, _, original = offering
    with state._write() as db:
        db.execute('INSERT INTO admin_student_profiles(student_id,name,updated_at) VALUES(?,?,?)',
                   (first.student.id, '  =HYPERLINK("fake")', 'now'))
    full = semester_report(state, COURSE)
    subset = select_students(full, ['0001'])
    assert subset['snapshot_id'] == semester_report(state, COURSE, student_keys=['0001'])['snapshot_id']
    assert full['snapshot_id'] == subset['snapshot_id'] and len(subset['students']) == 1
    assert full['snapshot_id'] != semester_report(state, COURSE, policy='best')['snapshot_id']
    data = semester_csv(subset)
    assert data.startswith(b'\xef\xbb\xbf')
    header, student_row = list(csv.reader(io.StringIO(data.decode('utf-8-sig'))))
    assert header == ['학번', '이름', original.title, '총점']
    assert student_row[:2] == ['0001', '\'  =HYPERLINK("fake")']
    assert student_row[header.index('총점')] == ''
    submit(state, first, 'new', score=0)
    changed = semester_report(state, COURSE)
    assert changed['snapshot_id'] != full['snapshot_id']
    rows = list(csv.DictReader(io.StringIO(semester_csv(changed).decode('utf-8-sig'))))
    assert rows[0]['총점'] == '0.0' and rows[1]['총점'] == ''
    for keys in ([], ['unknown'], ['0001', '0001']):
        with pytest.raises(ValueError):
            select_students(full, keys)
    with pytest.raises(ValueError):
        semester_report(state, COURSE, policy='other')
    monkeypatch.setattr('autograde.semester_results.MAX_CELLS', 1)
    with pytest.raises(ValueError, match='한도'):
        semester_report(state, COURSE)


def test_previously_published_with_no_submissions_counts_but_validation_draft_does_not(offering):
    state, first, _, original = offering
    first.assignment(assignment_id='draft-preview', assignment_key='draft', ready=False)
    with state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET active=0,ready=0 WHERE assignment_id=?', (original.assignment_id,))
        db.execute('''INSERT INTO instructor_assignment_events(course_key,action,created_at,assignment_id)
                      VALUES(?,'published',?,?)''', (COURSE, 'now', original.assignment_id))
        db.execute('''INSERT INTO instructor_assignment_events(course_key,action,created_at,assignment_id)
                      VALUES(?,'validation_passed',?,'draft-preview')''', (COURSE, 'now'))
    report = semester_report(state, COURSE)
    assert [col['assignment_id'] for col in report['assignments']] == [original.assignment_id]
    assert all(s['cells'][0]['state'] == 'unsubmitted' for s in report['students'])


@pytest.mark.parametrize('policy', ['latest', 'best'])
def test_scheduled_publication_counts_only_from_opening_inclusive(offering, monkeypatch, policy):
    state, first, _, original = offering
    submit(state, first, 'previous', score=8)
    opens = NOW + timedelta(hours=2, microseconds=123)
    clock = opens - timedelta(microseconds=1)
    monkeypatch.setattr('autograde.semester_results.utc_iso', lambda: utc_iso(clock))
    before = semester_report(state, COURSE, policy=policy)
    scheduled = release(state, original, assignment_id='later', assignment_key='lab02', title='예정 실습',
                        opens_at=opens)
    with state._write() as db:
        db.execute('''INSERT INTO instructor_assignment_events(course_key,action,created_at,assignment_id)
                      VALUES(?,'published',?,?)''', (COURSE, utc_iso(NOW), scheduled.assignment_id))
    pending = semester_report(state, COURSE, policy=policy)
    assert pending == before
    assert pending['students'][0]['total'] == 8
    assert all(s['total_max'] == 10 and len(s['cells']) == 1 for s in pending['students'])
    assert '예정 실습' not in semester_csv(pending).decode('utf-8-sig')
    clock = opens
    opened = semester_report(state, COURSE, policy=policy)
    assert opened['as_of'] == utc_iso(opens) and opened['snapshot_id'] != before['snapshot_id']
    assert [a['assignment_key'] for a in opened['assignments']] == ['lab01', 'lab02']
    assert all(s['cells'][1]['state'] == 'unsubmitted' and s['total'] is None and s['total_max'] == 20
               for s in opened['students'])
    header = next(csv.reader(io.StringIO(semester_csv(opened).decode('utf-8-sig'))))
    assert header == ['학번', '이름', original.title, '예정 실습', '총점']
    clock += timedelta(microseconds=1)
    assert semester_report(state, COURSE, policy=policy)['snapshot_id'] == opened['snapshot_id']


@pytest.mark.parametrize('policy', ['latest', 'best'])
def test_future_revision_does_not_displace_archived_receipt(offering, monkeypatch, policy):
    state, first, _, original = offering
    sid = submit(state, first, 'previous', score=9)
    with state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET active=0,ready=0 WHERE assignment_id=?',
                   (original.assignment_id,))
    opens = NOW + timedelta(days=1)
    clock = opens - timedelta(microseconds=1)
    monkeypatch.setattr('autograde.semester_results.utc_iso', lambda: utc_iso(clock))
    before = semester_report(state, COURSE, policy=policy)
    revision = release(state, original, assignment_id='later', release_id='v2', opens_at=opens,
                       title='새 버전', max_score=20)
    assert semester_report(state, COURSE, policy=policy) == before
    clock = opens
    opened = semester_report(state, COURSE, policy=policy)
    assert opened['snapshot_id'] != before['snapshot_id']
    assert [a['assignment_id'] for a in opened['assignments']] == [revision.assignment_id]
    old, missing = opened['students']
    assert (old['total'], old['total_max'], old['cells'][0]['submission_id']) == (9, 10, sid)
    assert missing['total_max'] == 20 and missing['cells'][0]['state'] == 'unsubmitted'
    # An accepted receipt is still official history if the report clock moves backward.
    clock = NOW - timedelta(microseconds=1)
    earlier = semester_report(state, COURSE, policy=policy)
    assert earlier['assignments'] == before['assignments']
    assert earlier['students'][0]['cells'][0]['latest']['submission_id'] == sid
    assert earlier['students'][0]['total'] is None and earlier['review_count'] == 1
    assert earlier['snapshot_id'] != before['snapshot_id']


def test_no_available_assignments_until_start_or_when_no_schedule(offering, monkeypatch):
    state, first, _, _ = offering
    monkeypatch.setattr('autograde.semester_results.utc_iso', lambda: utc_iso(NOW - timedelta(microseconds=1)))
    report = semester_report(state, COURSE)
    assert report['assignments'] == []
    assert all(s['cells'] == [] and s['total'] is None and s['total_max'] == 0 for s in report['students'])
    assert list(csv.reader(io.StringIO(semester_csv(report).decode('utf-8-sig')))) == [
        ['학번', '이름', '총점'], ['0001', '', ''], ['0002', '', '']]
    first.assignment(assignment_id='open', assignment_key='lab02', opens_at=None, due_at=None)
    assert [a['assignment_key'] for a in semester_report(state, COURSE)['assignments']] == ['lab02']


def test_forty_students_ten_assignments_have_distinct_columns_and_csv_rows(offering):
    state, first, _, original = offering
    for index in range(3, 41):
        key = f'{index:04d}'
        student = state.upsert_local_student(student_key=key, auth_subject='school:' + key, at=NOW)
        state.upsert_enrollment(student_id=student.id, course_key=COURSE, at=NOW)
    for index in range(2, 11):
        key = f'lab{index:02d}'
        release(state, original, assignment_id='release-' + key, assignment_key=key, release_id='v1',
                title=original.title)
    submit(state, first, 'only', score=0)
    report = semester_report(state, COURSE)
    rows = list(csv.DictReader(io.StringIO(semester_csv(report).decode('utf-8-sig'))))
    assert len(report['assignments']) == 10
    assert [row['학번'] for row in rows] == [f'{i:04d}' for i in range(1, 41)]
    labels = [original.title] + [f'{original.title} ({i})' for i in range(2, 11)]
    assert list(rows[0]) == ['학번', '이름', *labels, '총점']
    assert rows[0][original.title] == '0.0'
    assert all(row[label] == '' for row in rows for label in labels[1:])
    assert all(row['총점'] == '' for row in rows)
    assert sum(cell['has_receipt'] for student in report['students'] for cell in student['cells']) == 1


def test_score_titles_are_unique_after_formula_escape_and_name_collisions():
    titles = ['학번', '이름', '총점', '총점', 'a', 'a', 'a (2)', 'a', 'A', '=x', "'=x", '  +x', '\ttext']
    assert semester_score_titles([dict(title=title) for title in titles]) == [
        '학번 (2)', '이름 (2)', '총점 (2)', '총점 (3)', 'a', 'a (2)', 'a (2) (2)', 'a (3)', 'A',
        "'=x", "'=x (2)", "'  +x", "'\ttext"]


def test_compact_gradebook_uses_only_display_titles_and_selected_scores(offering):
    state, first, second, original = offering
    title = 'Week06 Command, Adaptor, Facade'
    lab = release(state, original, assignment_id='week06', assignment_key='draft_0wxyg4_kVND-Wk6uLnlOUbta',
                  title=title)
    submit(state, first, 'week06', lab.assignment_id, score=9)
    submit(state, first, 'prior', score=7)
    submit(state, first, 'resubmit', score=0)
    submit(state, second, 'waiting')
    for policy, selected in [('latest', 0), ('best', 7)]:
        raw = semester_csv(semester_report(state, COURSE, policy=policy))
        assert b'draft_' not in raw and b'sub-' not in raw
        header, scored, missing = csv.reader(io.StringIO(raw.decode('utf-8-sig')))
        assert header == ['학번', '이름', title, original.title, '총점']
        assert scored[:2] == ['0001', '']
        assert list(map(float, scored[2:])) == [9, selected, 9 + selected]
        assert missing == ['0002', '', '', '', '']


@pytest.mark.parametrize('policy', ['latest', 'best'])
def test_deleting_unused_release_removes_only_its_empty_column_and_restoring_returns_it(offering, tmp_path, policy):
    from autograde.assignment_admin import AssignmentAdminService
    from autograde.settings import AppPaths

    state, first, _, original = offering
    admin = AssignmentAdminService(state, AppPaths.from_value(tmp_path / 'admin').ensure())
    proof = submit(state, first, 'real', score=8)
    extra = release(state, original, assignment_id='discarded', assignment_key='unused', title='폐기한 연습')
    with state._write() as db:
        db.executemany('''INSERT INTO instructor_assignment_events(course_key,action,created_at,assignment_id)
                          VALUES(?,'published',?,?)''',
                       [(COURSE, utc_iso(NOW), item.assignment_id) for item in (original, extra)])
    for item in (original, extra):
        admin.archive_release(COURSE, item.assignment_id)
    archived = semester_report(state, COURSE, policy=policy)
    assert len(archived['assignments']) == 2 and archived['students'][0]['total'] is None

    for item in (original, extra):
        admin.delete_release(COURSE, item.assignment_id)
    report = semester_report(state, COURSE, policy=policy)
    assert [col['assignment_id'] for col in report['assignments']] == [original.assignment_id]
    assert report['snapshot_id'] != archived['snapshot_id']
    assert report['students'][0]['total'] == 8
    assert report['students'][0]['cells'][0]['submission_id'] == proof
    assert report['students'][1]['total'] is None
    assert '폐기한 연습' not in semester_csv(report).decode('utf-8-sig')

    admin.restore_release(COURSE, extra.assignment_id)
    restored = semester_report(state, COURSE, policy=policy)
    assert restored['assignments'] == archived['assignments']
    assert restored['students'][0]['total'] is None
    assert '폐기한 연습' in semester_csv(restored).decode('utf-8-sig')


@pytest.mark.parametrize('policy', ['latest', 'best'])
def test_publication_cutoff_updates_total_and_snapshot_without_a_new_submission(offering, monkeypatch, policy):
    state, first, _, _ = offering
    old = submit(state, first, 'ordinary', score=6)
    pending = submit(state, first, 'review', score=9, publish=False)
    boundary = NOW + timedelta(hours=1)
    state.publish_bundle_result(pending, at=boundary)
    clock = boundary - timedelta(microseconds=1)
    monkeypatch.setattr('autograde.semester_results.utc_iso', lambda: utc_iso(clock))
    before = semester_report(state, COURSE, policy=policy)
    cell = before['students'][0]['cells'][0]
    assert cell['latest']['status'] == '공개 상태 확인 필요' and cell['latest']['submission_id'] == pending
    assert cell['needs_review'] and cell['latest_score'] is None
    assert cell['submission_id'] == (old if policy == 'best' else pending)
    assert before['students'][0]['total'] == (6 if policy == 'best' else None)
    clock = boundary
    visible = semester_report(state, COURSE, policy=policy)
    assert visible['snapshot_id'] != before['snapshot_id']
    assert visible['review_count'] == 0 and visible['students'][0]['total'] == 9
    assert visible['students'][0]['cells'][0]['submission_id'] == pending


@pytest.mark.parametrize('failure', ['worker_interrupted', 'sandbox_execution_failed'])
def test_best_flags_earlier_interruption_until_recovery_is_published(offering, failure):
    from autograde.grading_recovery import retry_interrupted

    state, first, _, _ = offering
    earlier = submit(state, first, 'interrupted')
    for step in ('queued', 'running'):
        state.transition_bundle_submission(earlier, step)
    failed = state.transition_bundle_submission(earlier, 'infra_failed', failure_code=failure,
                                                failure_message='private reason')
    later = submit(state, first, 'complete', score=4)
    latest = semester_report(state, COURSE)
    best = semester_report(state, COURSE, policy='best')
    assert latest['prior_pending_count'] == latest['prior_pending_students'] == 0
    assert latest['students'][0]['cells'][0]['prior_pending'] is None
    assert semester_csv(best) == semester_csv(latest)
    assert best['review_count'] == 0 and best['prior_pending_count'] == best['prior_pending_students'] == 1
    row = best['students'][0]
    assert row['total'] == 4 and row['prior_pending_count'] == 1
    cell, = row['cells']
    assert not cell['needs_review'] and cell['submission_id'] == cell['latest']['submission_id'] == later
    assert cell['prior_pending_count'] == 1
    assert cell['prior_pending'] == dict(
        submission_id=earlier, received_at=utc_iso(NOW + timedelta(minutes=1)),
        state='infra_failed', status='서버 처리 오류', has_receipt=True, selected_attempt=1)
    assert failure not in json.dumps(best) and 'private reason' not in json.dumps(best)

    retry_interrupted(state, course_key=COURSE, submission_id=earlier, failure_at=failed.updated_at,
                      actor_id='ins_test')
    snapshots = [best['snapshot_id']]
    for phase in ('queued', 'running', 'graded'):
        if phase == 'running':
            state.transition_bundle_submission(earlier, 'running')
        if phase == 'graded':
            state.record_bundle_graded_result(earlier, result_id='recover', score=9.125, max_score=10)
        during = semester_report(state, COURSE, policy='best')
        snapshots.append(during['snapshot_id'])
        assert during['prior_pending_count'] == 1 and during['students'][0]['total'] == 4
        assert during['students'][0]['cells'][0]['prior_pending']['state'] == phase
        assert '9.125' not in json.dumps(during)
        assert semester_report(state, COURSE)['snapshot_id'] == latest['snapshot_id']
    state.publish_bundle_result(earlier)
    published = semester_report(state, COURSE, policy='best')
    assert published['prior_pending_count'] == published['prior_pending_students'] == 0
    assert published['students'][0]['total'] == 9.125
    assert published['students'][0]['cells'][0]['submission_id'] == earlier
    assert published['students'][0]['cells'][0]['latest']['submission_id'] == later
    assert len(set([*snapshots, published['snapshot_id']])) == 5


def test_prior_work_is_bounded_scoped_and_revalidated_even_when_representative_is_unchanged(offering):
    state, first, second, original = offering
    first.assignment(assignment_id='optional', assignment_key='lab02')
    one = submit(state, first, 'one')
    two = submit(state, first, 'two', score=8, publish=False)
    submit(state, first, 'three', score=6)
    submit(state, first, 'first-lab02', 'optional')
    submit(state, first, 'second-lab02', 'optional', score=4)
    submit(state, second, 'alone', 'optional')
    before = semester_report(state, COURSE, policy='best')
    a, b = before['students']
    assert before['prior_pending_count'] == a['prior_pending_count'] == 3
    assert before['prior_pending_students'] == 1 and b['prior_pending_count'] == 0
    assert before['review_count'] == b['review_count'] == 1
    assert b['cells'][0]['prior_pending'] is None and b['cells'][1]['prior_pending'] is None
    assert a['cells'][0]['prior_pending_count'] == 2
    assert a['cells'][0]['prior_pending']['submission_id'] == two
    assert a['cells'][0]['prior_pending']['selected_attempt'] == 2
    assert select_students(before, ['0002'])['prior_pending_count'] == 0
    assert select_students(before, ['0001'])['prior_pending_students'] == 1
    assert student_snapshot(before, b)['prior_pending_students'] == 0
    assert select_assignments(before, [original.assignment_key])['prior_pending_count'] == 2
    assert select_assignments(before, ['lab02'])['prior_pending_count'] == 1
    assert student_snapshot(before, a) == {**semester_report(state, COURSE, policy='best',
                                                           student_id=first.student.id),
                                          'as_of': before['as_of']}

    state.transition_bundle_submission(one, 'queued')
    after = semester_report(state, COURSE, policy='best')
    assert after['students'][0]['cells'][0]['prior_pending'] == a['cells'][0]['prior_pending']
    assert after['prior_pending_count'] == 3
    assert before['snapshot_id'] != after['snapshot_id']
    assert student_snapshot(before, a)['snapshot_id'] != student_snapshot(after, a)['snapshot_id']
    assert student_snapshot(before, b)['snapshot_id'] == student_snapshot(after, b)['snapshot_id']
    for key, changed in [('lab01', True), ('lab02', False)]:
        assert (select_assignments(before, [key])['snapshot_id'] !=
                select_assignments(after, [key])['snapshot_id']) is changed


def test_best_excludes_unrecoverable_requests_but_flags_invalid_earlier_publication(offering):
    state, first, _, _ = offering
    rejected = submit(state, first, 'rejected')
    with state._write() as db:
        db.execute('DELETE FROM bundle_submission_receipts WHERE submission_id=?', (rejected,))
        db.execute("UPDATE bundle_submission_requests SET state='rejected' WHERE submission_id=?", (rejected,))
    for terminal, code in [('assessment_failed', 'assessment_execution_failed'),
                           ('infra_failed', 'workspace_preparation_failed')]:
        sid = submit(state, first, code)
        for step in ('queued', 'running'):
            state.transition_bundle_submission(sid, step)
        state.transition_bundle_submission(sid, terminal, failure_code=code, failure_message='private')
    broken = submit(state, first, 'broken', score=9)
    submit(state, first, 'published', score=6)
    assert semester_report(state, COURSE, policy='best')['prior_pending_count'] == 0
    with state._write() as db:
        db.execute('DELETE FROM bundle_submission_results WHERE submission_id=?', (broken,))
    best = semester_report(state, COURSE, policy='best')
    assert best['prior_pending_count'] == 1
    assert best['students'][0]['total'] == 6
    pending = best['students'][0]['cells'][0]['prior_pending']
    assert pending['status'] == '채점 결과 확인 필요' and pending['submission_id'] == broken


def test_prior_publication_boundary_across_releases_keeps_latest_review_separate(offering, monkeypatch):
    state, first, _, original = offering
    submit(state, first, 'ordinary', score=5)
    hidden = submit(state, first, 'old', score=9, publish=False)
    boundary = NOW + timedelta(hours=1)
    state.publish_bundle_result(hidden, at=boundary)
    revised = release(state, original, assignment_id='next', release_id='v2')
    submit(state, first, 'lower', revised.assignment_id, score=4)
    pending = submit(state, first, 'last', revised.assignment_id)
    clock = boundary - timedelta(microseconds=1)
    monkeypatch.setattr('autograde.semester_results.utc_iso', lambda: utc_iso(clock))

    before = semester_report(state, COURSE, policy='best')
    cell = before['students'][0]['cells'][0]
    assert cell['score'] == 5 and cell['latest']['submission_id'] == pending
    assert cell['needs_review'] and cell['prior_pending_count'] == 1
    assert cell['prior_pending']['selected_attempt'] == 2
    assert cell['prior_pending']['submission_id'] == hidden
    assert cell['prior_pending']['status'] == '공개 상태 확인 필요'
    clock = boundary
    after = semester_report(state, COURSE, policy='best')
    assert after['snapshot_id'] != before['snapshot_id']
    assert after['prior_pending_count'] == 0 and after['review_count'] == 1
    assert after['students'][0]['total'] == 9


@pytest.mark.parametrize('damage', ['published_before_grading', 'request_stamp', 'before_acceptance', 'source_size'])
def test_inconsistent_publication_cannot_outrank_the_score_visible_to_the_student(offering, damage):
    from autograde.student_portal_data import _receipt_query

    state, first, _, assignment = offering
    valid = submit(state, first, 'ordinary', score=6)
    broken = submit(state, first, 'broken', score=9)
    before = semester_report(state, COURSE, policy='best')
    assert before['students'][0]['total'] == 9
    with state._write() as db:
        if damage == 'published_before_grading':
            db.execute('UPDATE bundle_submission_results SET created_at=? WHERE submission_id=?',
                       (utc_iso(NOW + timedelta(minutes=2)), broken))
        elif damage == 'before_acceptance':
            db.execute('UPDATE bundle_submission_results SET created_at=? WHERE submission_id=?',
                       (utc_iso(NOW), broken))
        elif damage == 'request_stamp':
            db.execute('UPDATE bundle_submission_requests SET updated_at=? WHERE submission_id=?',
                       (utc_iso(NOW), broken))
        else:
            db.execute('UPDATE bundle_submission_requests SET source_size_bytes=11 WHERE submission_id=?', (broken,))
        query, args, _ = _receipt_query(db, first.student.id, COURSE, utc_iso(), assignment.assignment_id)
        scores = dict(db.execute(query + 'SELECT submission_id,score FROM owned', args))
    assert scores == {valid: 6, broken: None}
    best = semester_report(state, COURSE, policy='best')
    latest = semester_report(state, COURSE)
    assert best['snapshot_id'] != before['snapshot_id']
    assert best['students'][0]['total'] == 6
    assert best['students'][0]['cells'][0]['submission_id'] == valid
    assert latest['students'][0]['total'] is None
    for report in (best, latest):
        cell = report['students'][0]['cells'][0]
        assert cell['latest']['submission_id'] == broken and cell['latest_score'] is None
        assert cell['latest']['status'] == '공개 상태 확인 필요' and cell['needs_review']
    submit(state, first, 'later', score=3)
    updated = semester_report(state, COURSE, policy='best')
    assert updated['students'][0]['total'] == 6 and updated['prior_pending_count'] == 1
    assert updated['students'][0]['cells'][0]['prior_pending']['submission_id'] == broken
