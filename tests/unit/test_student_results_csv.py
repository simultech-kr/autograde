"""Per-student result downloads share the semester selection and receipt rules."""
import csv
import io

import pytest

from autograde import semester_results
from autograde.platform_state import PlatformNotFound
from autograde.semester_results import (
    select_assignments, select_students, semester_report, semester_student_ids, student_results_csv, student_snapshot,
)
from test_semester_results import COURSE, offering, release, submit


def _rows(report):
    data = student_results_csv(report)
    assert data.startswith(b'\xef\xbb\xbf')
    return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'), newline='')))


def test_one_row_per_assignment_including_zero_pending_and_missing(offering):
    state, first, second, original = offering
    pending = release(state, original, assignment_id='second', assignment_key='lab02', title='두 번째')
    release(state, original, assignment_id='third', assignment_key='lab03', title='세 번째')
    submit(state, first, 'zero', score=0)
    submit(state, first, 'pending', pending.assignment_id)
    submit(state, second, 'other', score=9)
    report = semester_report(state, COURSE)
    scoped = select_students(report, ['0001'])
    zero, waiting, missing = _rows(scoped)
    assert [row['학번'] for row in (zero, waiting, missing)] == ['0001'] * 3
    assert zero['상태'] == '결과 공개' and float(zero['점수']) == float(zero['최신 점수']) == 0
    assert zero['반영 제출 시각 (KST)'] == zero['최신 제출 시각 (KST)'] == '2026-09-02 12:01:00'
    assert waiting['상태'] == '제출 접수' and waiting['점수'] == '' and waiting['점검 필요'] == '예'
    assert missing['상태'] == '미제출' and missing['제출 횟수'] == '0' and float(missing['배점']) == 10
    assert missing['점수'] == missing['반영 회차'] == missing['반영 제출 시각 (KST)'] == ''
    assert missing['최신 점수'] == missing['최신 제출 시각 (KST)'] == ''
    assert _rows(select_assignments(scoped, ['lab02'])) == [waiting]
    assert 'sub-other' not in student_results_csv(scoped).decode('utf-8-sig')
    for invalid in (report, {**report, 'students': []}):
        with pytest.raises(ValueError):
            student_results_csv(invalid)


def test_resubmissions_across_releases_keep_best_and_latest_distinct(offering):
    state, first, _, original = offering
    submit(state, first, 'high', score=10)
    revision = release(state, original, assignment_id='revised', release_id='v2')
    submit(state, first, 'lower', revision.assignment_id, score=3)
    best, = _rows(semester_report(state, COURSE, policy='best', student_id=first.student.id))
    assert best['반영 기준'] == '공개 최고점' and best['제출 횟수'] == '2'
    assert best['반영 회차'] == '1' and float(best['점수']) == 10 and float(best['최신 점수']) == 3
    current, = _rows(semester_report(state, COURSE, student_id=first.student.id))
    assert current['반영 기준'] == '최신 제출' and current['반영 회차'] == current['제출 횟수'] == '2'
    assert float(current['점수']) == 3
    submit(state, first, 'pending', revision.assignment_id)
    updated, = _rows(semester_report(state, COURSE, policy='best', student_id=first.student.id))
    assert updated['제출 횟수'] == '3' and updated['최신 점수'] == ''
    assert updated['최신 접수 상태'] == '제출 접수' and updated['점검 필요'] == '예'
    assert updated['상태'] == '결과 공개' and float(updated['점수']) == 10


def test_unpublished_is_not_a_best_score_and_names_are_spreadsheet_safe(offering):
    state, first, second, original = offering
    revised = release(state, original, assignment_id='revised', release_id='v2', title='@x,"문제"')
    with state._write() as db:
        db.executemany('INSERT INTO admin_student_profiles(student_id,name,updated_at) VALUES(?,?,?)',
                       [(first.student.id, '  =1+1', 'now'), (second.student.id, '다른 학생', 'now')])
    submit(state, first, 'pending-publish', revised.assignment_id, score=3, publish=False)
    report = semester_report(state, COURSE, policy='best', student_id=first.student.id)
    row, = _rows(report)
    assert row['이름'] == "'  =1+1" and row['과제명'] == "'@x,\"문제\""
    assert row['점수'] == row['반영 회차'] == row['반영 제출 시각 (KST)'] == ''
    assert row['최신 접수 상태'] == '채점 완료 · 공개 대기' and row['점검 필요'] == '예'
    data = student_results_csv(report).decode('utf-8-sig')
    assert all(value not in data for value in ('다른 학생', 'sub-pending-publish', 'source_digest', 'receipt_id'))


@pytest.mark.parametrize('policy', ['latest', 'best'])
def test_direct_snapshot_matches_roster_and_only_changes_for_selected_results(offering, policy):
    state, first, second, original = offering
    release(state, original, assignment_id='other', assignment_key='lab02')
    submit(state, first, 'selected', score=7)
    full = semester_report(state, COURSE, policy=policy)
    selected = student_snapshot(full, full['students'][0])
    direct = semester_report(state, COURSE, policy=policy, student_id=first.student.id)
    assert selected['snapshot_id'] == direct['snapshot_id'] != full['snapshot_id']
    assert selected['students'] == direct['students'] and selected['assignments'] == full['assignments']
    subset = select_assignments(full, ['lab01'])
    assert (student_snapshot(subset, subset['students'][0])['snapshot_id']
            == select_assignments(direct, ['lab01'])['snapshot_id'])
    submit(state, second, 'classmate', score=9)
    assert semester_report(state, COURSE, policy=policy, student_id=first.student.id)['snapshot_id'] == direct['snapshot_id']
    submit(state, first, 'again', score=4)
    assert semester_report(state, COURSE, policy=policy, student_id=first.student.id)['snapshot_id'] != direct['snapshot_id']


def test_direct_filter_applies_to_roster_and_attempts_before_cell_selection(offering, monkeypatch):
    state, first, second, _ = offering
    submit(state, second, 'unrelated', score=8)
    monkeypatch.setattr(semester_results, 'MAX_CELLS', 1)
    monkeypatch.setattr(semester_results, '_attempt_cell', lambda row: pytest.fail('read another student'))
    report = semester_report(state, COURSE, student_id=first.student.id)
    assert len(report['students']) == 1 and _rows(report)[0]['상태'] == '미제출'
    with pytest.raises(PlatformNotFound):
        student_snapshot(report, {'student_id': second.student.id})
    with pytest.raises(PlatformNotFound):
        semester_report(state, 'come2201', student_id=first.student.id)
    for invalid in (True, 0, -1, '1', 2**63, second.student.id + 1):
        with pytest.raises(PlatformNotFound):
            semester_report(state, COURSE, student_id=invalid)


def test_roster_page_includes_inactive_students_only_with_course_work(offering):
    state, first, second, _ = offering
    submit(state, first, 'past', score=6)
    ids = [first.student.id, second.student.id, None]
    assert semester_student_ids(state, COURSE, [second.student.id]) == {second.student.id}
    assert not semester_student_ids(state, 'come2201', ids)
    assert not semester_student_ids(state, COURSE, [])
    with state._write() as db:
        db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=?', (COURSE,))
    assert semester_student_ids(state, COURSE, iter(ids)) == {first.student.id}
    with pytest.raises(PlatformNotFound):
        semester_report(state, COURSE, student_id=second.student.id)
    with state._write() as db:
        db.execute("UPDATE admin_courses SET status='archived' WHERE course_key=?", (COURSE,))
    assert not semester_student_ids(state, COURSE, ids)
