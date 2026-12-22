"""Semester ZIP contents must match the students and attempts chosen in the report."""
from contextlib import contextmanager
from copy import deepcopy
import csv
from hashlib import sha256
import io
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
    records = list(csv.DictReader(io.StringIO(files['grades.csv'].decode('utf-8-sig'))))
    title = report['assignments'][0]['title']
    assert list(records[0]) == ['학번', '이름', title, '총점']
    assert {r['학번'] for r in records} == {first.student_key, second.student_key}
    for row in records:
        if row['학번'] == first.student_key and policy == 'best':
            assert float(row[title]) == float(row['총점']) == 8
        else:
            assert row[title] == row['총점'] == ''
    assert old.encode() not in files['grades.csv'] and latest.encode() not in files['grades.csv']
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
    assert manifest['schema'] == 'autograde.semester-submissions.v1'
    assert manifest['file_inventory'] == {
        'schema': 'autograde.semester-files.v1',
        'files': [{'path': path, 'size': len(data), 'sha256': 'sha256:' + sha256(data).hexdigest()}
                  for path, data in files.items() if path.startswith('students/') and not path.endswith('/')],
    }
    assert files[empty['directory'] + '/'] == b''
    assert empty['cells'][0]['directory'] is None
    assert not any('assessment_path' in str(row) for row in manifest['students'])
    one = select_students(report, [second.student_key])
    subset = read_zip(service.semester(COURSE, one))
    assert subset['grades.csv'] == semester_csv(one)
    assert json.loads(subset['manifest.json'])['file_inventory']['files'] == []
    assert set(subset) == {'manifest.json', 'grades.csv', empty['directory'] + '/'}


@pytest.mark.parametrize('changed', ['course', 'student', 'assignment_id', 'assignment_key',
                                     'source_digest', 'receipt_id', 'missing_receipt'])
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


@pytest.mark.parametrize('bound', ['MAX_BATCH_SUBMISSIONS', 'MAX_SEMESTER_SUBMISSIONS',
                                   'MAX_EXPANDED_BYTES', 'MAX_COMPRESSED_BYTES',
                                   'MAX_FILES', 'MAX_DOWNLOAD_BYTES'])
def test_zip_enforces_bounds_atomically(semester, monkeypatch, bound):
    service, *_ = semester
    report = semester_report(service.state, COURSE)
    monkeypatch.setattr(service, bound, 0)
    with pytest.raises(InstructorDownloadLimitError):
        service.semester(COURSE, report)
    assert not list(service.cache_root.glob('*.zip'))
    assert not list(service.cache_root.glob('.building-*'))


def test_size_limit_includes_file_inventory_and_preserves_boundaries(downloads, semester, monkeypatch):
    service, submit, _ = downloads
    submit({'src/main.py': b'print(1)\n', 'tests/blank.txt': b'', 'data.bin': bytes(range(256))})
    report = semester_report(service.state, COURSE)
    artifact = service.semester(COURSE, report)
    entries = read_zip(artifact)
    manifest = json.loads(entries['manifest.json'])
    prefix = manifest['students'][0]['cells'][0]['directory'] + '/'
    files = manifest['file_inventory']['files']
    assert len(files) == 3
    assert {f['path'] for f in files} == {prefix + name for name in ('src/main.py', 'tests/blank.txt', 'data.bin')}
    for f in files:
        assert f['size'] == len(entries[f['path']])
        assert f['sha256'] == 'sha256:' + sha256(entries[f['path']]).hexdigest()
    expanded = sum(len(raw) for raw in entries.values())
    monkeypatch.setattr(service, 'MAX_EXPANDED_BYTES', expanded)
    monkeypatch.setattr(service, 'MAX_FILES', len(entries))
    assert service.semester(COURSE, report)['sha256'] == artifact['sha256']
    monkeypatch.setattr(service, 'MAX_EXPANDED_BYTES', expanded - 1)
    with pytest.raises(InstructorDownloadLimitError):
        service.semester(COURSE, report)
    monkeypatch.setattr(service, 'MAX_EXPANDED_BYTES', expanded)
    monkeypatch.setattr(service, 'MAX_FILES', len(entries) - 1)
    with pytest.raises(InstructorDownloadLimitError):
        service.semester(COURSE, report)
    assert not list(service.cache_root.glob('.building-*'))


def test_semester_batches_share_roster_snapshot_and_validate_all_receipts_first(downloads, semester, monkeypatch):
    service, submit, _ = downloads
    third = BundleFixture(service.state, student_key='s003', token_character='e', suffix='3')
    submit({'main.py': b'print(3)'}, student=third)
    report = semester_report(service.state, COURSE)
    monkeypatch.setattr('autograde.instructor_submission_downloads._RECEIPT_QUERY_BATCH', 1)
    statements = []
    connection = service.state._connection

    @contextmanager
    def traced_connection():
        with connection() as db:
            db.set_trace_callback(statements.append)
            yield db

    monkeypatch.setattr(service.state, '_connection', traced_connection)
    called = []
    get = service.store.get

    def counted_get(digest):
        called.append(digest)
        return get(digest)

    monkeypatch.setattr(service.store, 'get', counted_get)
    # No source access for the valid first batch if the second receipt is wrong.
    wrong = deepcopy(report)
    wrong['students'][-1]['cells'][0]['receipt_id'] = 'different'
    with pytest.raises(InstructorDownloadUnavailable):
        service.semester(COURSE, wrong)
    assert not called and not service.cache_root.exists()
    assert sum(sql == 'BEGIN' for sql in statements) == 1
    assert sum('FROM bundle_submission_receipts' in sql for sql in statements) == 2
    entries = read_zip(service.semester(COURSE, report))
    assert b'latest code' in entries.values() and b'print(3)' in entries.values()
    assert len(called) == 2
    monkeypatch.setattr(service, 'MAX_BATCH_SUBMISSIONS', 1)
    with pytest.raises(InstructorDownloadLimitError):
        service.semester(COURSE, report)
    assert len(called) == 2
