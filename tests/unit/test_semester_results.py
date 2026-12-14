import csv
import io
import json
from dataclasses import asdict
from datetime import timedelta

import pytest

from autograde.platform_state import PlatformConflict, PlatformNotFound, PlatformStateStore
from autograde.semester_results import select_students, semester_csv, semester_report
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


def submit(state, student, tag, assignment_id='bundle_asn_01', *, score=None, max_score=10, publish=True):
    item = state.create_accepted_bundle_submission(
        submission_id='sub-' + tag, receipt_id='receipt-' + tag, access_token_hash=student.token,
        course_key=COURSE, assignment_id=assignment_id, idempotency_key='key-' + tag, request_hash='a' * 64,
        source_path='samples/' + tag, source_digest=SOURCE_DIGEST, source_size_bytes=10,
        at=NOW + timedelta(minutes=1))
    if score is not None:
        state.transition_bundle_submission(item.request.submission_id, 'queued')
        state.transition_bundle_submission(item.request.submission_id, 'running')
        state.record_bundle_graded_result(item.request.submission_id, result_id='grade-' + tag, score=score, max_score=max_score)
        if publish:
            state.publish_bundle_result(item.request.submission_id)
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
    assert student_row[4:6] == ['0001', '\'  =HYPERLINK("fake")']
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
    assert len({key for key in rows[0] if key.endswith(' 점수')}) == 10
    assert rows[0][original.title + ' [lab01] 점수'] == '0.0'
    assert all(row['총점'] == '' for row in rows)
    assert sum(cell['has_receipt'] for student in report['students'] for cell in student['cells']) == 1
