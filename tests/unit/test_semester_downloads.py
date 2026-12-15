"""Semester ZIP contents must match the students and attempts chosen in the report."""
from copy import deepcopy
import json

import pytest

from autograde.instructor_submission_downloads import InstructorDownloadLimitError, InstructorDownloadUnavailable
from autograde.platform_state import PlatformNotFound
from autograde.semester_results import select_students, semester_csv, semester_report
from test_bundle_platform_state import BundleFixture, COURSE, NOW
from test_instructor_submission_downloads import downloads, read_zip


@pytest.fixture
def semester(downloads):
    service, submit, first = downloads
    with service.state._write() as db:
        db.execute('''INSERT INTO admin_courses(course_key,code,status,created_at,updated_at)
                      VALUES(?,?,'active',?,?)''', (COURSE, 'cse101', NOW.isoformat(), NOW.isoformat()))
    old, _ = submit({'main.cpp': b'previous code'})
    service.state.transition_bundle_submission(old, 'queued')
    service.state.transition_bundle_submission(old, 'running')
    service.state.record_bundle_graded_result(old, result_id='graded-old', score=8, max_score=10)
    service.state.publish_bundle_result(old)
    latest, artifact = submit({'main.cpp': b'latest code', 'picture.bin': bytes(range(256))})
    second = BundleFixture(service.state, student_key='s002', token_character='a', suffix='2')
    return service, first.student, second.student, old, latest, artifact


@pytest.mark.parametrize('policy,expected', [('latest', b'latest code'), ('best', b'previous code')])
def test_zip_tracks_selected_attempt_and_preserves_unsubmitted_students(semester, policy, expected):
    service, first, second, old, latest, _ = semester
    report = semester_report(service.state, COURSE, policy=policy)
    files = read_zip(service.semester(COURSE, report))
    manifest = json.loads(files['manifest.json'])
    assert files['grades.csv'] == semester_csv(report)
    assert files['grades.csv'].startswith(b'\xef\xbb\xbf')
    assert manifest['snapshot_id'] == report['snapshot_id']
    students = {student['student_key']: student for student in manifest['students']}
    submitted, empty = students[first.student_key], students[second.student_key]
    cell, = submitted['cells']
    assert manifest['review_count'] == manifest['review_students'] == submitted['review_count'] == 1
    assert cell['needs_review'] and cell['latest']['submission_id'] == latest
    assert empty['review_count'] == 0 and empty['cells'][0]['latest'] is None
    assert cell['submission_id'] == (latest if policy == 'latest' else old)
    assert cell['directory'].startswith(submitted['directory'] + '/')
    assert files[cell['directory'] + '/main.cpp'] == expected
    assert files[empty['directory'] + '/'] == b''
    assert empty['cells'][0]['directory'] is None
    assert not any('assessment_path' in str(row) for row in manifest['students'])
    one = select_students(report, [second.student_key])
    subset = read_zip(service.semester(COURSE, one))
    assert subset['grades.csv'] == semester_csv(one)
    assert set(subset) == {'manifest.json', 'grades.csv', empty['directory'] + '/'}


@pytest.mark.parametrize('changed', ['course', 'student', 'assignment_id', 'source_digest', 'receipt_id', 'missing_receipt'])
def test_zip_rejects_receipt_mismatch_before_reading_source(semester, changed, monkeypatch):
    service, first, second, _, _, _ = semester
    report = semester_report(service.state, COURSE)
    students = {student['student_key']: student for student in report['students']}
    attempted = students[first.student_key]['cells'][0]
    if changed == 'course':
        report['course_key'] = 'another'
    elif changed == 'student':
        students[second.student_key]['cells'] = [deepcopy(attempted)]
        students[first.student_key]['cells'] = []
    elif changed == 'missing_receipt':
        attempted.update(state='missing_receipt', has_receipt=False)
    else:
        attempted[changed] = 'unrelated'
    monkeypatch.setattr(service.store, 'get', lambda digest: pytest.fail('unexpected bundle lookup'))
    with pytest.raises(PlatformNotFound if changed == 'course' else InstructorDownloadUnavailable):
        service.semester(COURSE, report)
    assert not service.cache_root.exists()


def test_corrupt_selected_source_never_returns_previous_attempt_or_cached_zip(semester):
    service, _, _, _, _, latest = semester
    report = semester_report(service.state, COURSE)
    cached = service.semester(COURSE, report)['path']
    latest.path.chmod(0o600)
    latest.path.write_bytes(b'corrupt')
    with pytest.raises(InstructorDownloadUnavailable):
        service.semester(COURSE, report)
    assert list(service.cache_root.glob('*.zip')) == [cached]
    assert not list(service.cache_root.glob('.building-*'))


@pytest.mark.parametrize('bound', ['MAX_BATCH_SUBMISSIONS', 'MAX_EXPANDED_BYTES', 'MAX_COMPRESSED_BYTES',
                                   'MAX_FILES', 'MAX_DOWNLOAD_BYTES'])
def test_zip_enforces_bounds_atomically(semester, monkeypatch, bound):
    service, *_ = semester
    report = semester_report(service.state, COURSE)
    monkeypatch.setattr(service, bound, 0)
    with pytest.raises(InstructorDownloadLimitError):
        service.semester(COURSE, report)
    assert not list(service.cache_root.glob('*.zip'))
    assert not list(service.cache_root.glob('.building-*'))
