"""Latest results and comparisons use adjacent, feedback-visible formal submissions."""
from datetime import timedelta
from hashlib import sha256
import json
import re

import pytest

from autograde import instructor_case_insights as insights
from autograde.instructor_results_query import CourseResultsQuery
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformStateStore, utc_iso
from autograde.python_workshop import build_workshop
from test_bundle_platform_state import BundleFixture, COURSE, NOW, RUNNER_IMAGE


ASSIGNMENT = 'bundle_asn_01'
DEADLINE = NOW + timedelta(hours=1)
FULL = ['passed'] * 5
PARTIAL = ['passed', 'passed', 'failed', 'failed', 'passed']
SAME_SCORE = ['passed', 'failed', 'passed', 'failed', 'passed']
CHANGES = ('compared', 'resolved', 'repeated', 'regressed')


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(insights, 'utc_iso', lambda: utc_iso(DEADLINE + timedelta(hours=1)))
    monkeypatch.setattr('autograde.instructor_results_query.utc_iso', lambda: insights.utc_iso())
    store = PlatformStateStore(tmp_path / 'state.sqlite3')
    with store._write() as db:
        db.execute("""INSERT INTO admin_courses(course_key,code,status,created_at,updated_at)
                      VALUES(?,'demo','active','now','now')""", (COURSE,))
    return store


def publish(state, *, language='python', policy='immediate', version='fixed-stdio-oci-v1',
            assignment=ASSIGNMENT, mode='direct'):
    state.register_bundle_assignment_release(
        assignment_id=assignment, course_key=COURSE, assignment_key='lab01', release_id=assignment, title='Demo',
        starter_path='starter', starter_digest='a' * 64, starter_size_bytes=32, assessment_path='assessment',
        assessment_digest='b' * 64, runner_image=RUNNER_IMAGE, rubric_version=version, max_score=100,
        result_policy=policy, opens_at=NOW, due_at=DEADLINE, ready=True, at=NOW)
    document = build_workshop()['document']
    document.update(language=language, mode=mode, result_policy=policy)
    document['tests'][0]['evaluation'] = '<script>unsafe</script> & "quoted"'
    document['tests'][1].pop('evaluation')
    with state._write() as db:
        db.execute("""INSERT INTO instructor_assignment_drafts
                      (draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at)
                      VALUES(?,?,1,?,?,'now','now')""", ('draft-' + assignment, COURSE, json.dumps(document), assignment))


def submit(state, student, tag, statuses, *, assignment=ASSIGNMENT, published=DEADLINE, precheck=None):
    # Identical timestamps deliberately exercise the receipt rowid tiebreaker.
    digest = sha256(tag.encode()).hexdigest()
    state.create_accepted_bundle_submission(
        submission_id=tag, receipt_id='receipt-' + tag, access_token_hash=student.token,
        course_key=COURSE, assignment_id=assignment, idempotency_key='key-' + tag, request_hash=digest,
        source_path='private/source.py', source_digest=digest, source_size_bytes=10, at=NOW + timedelta(minutes=1))
    if statuses is None:
        return
    # Use the receipt's clock throughout. A wall-clock grade can otherwise
    # predate acceptance or postdate the fixture's fixed publication time.
    state.transition_bundle_submission(tag, 'queued', at=NOW + timedelta(minutes=2))
    state.transition_bundle_submission(tag, 'running', at=NOW + timedelta(minutes=3))
    rubric = {f'case_{i}': dict(status=status, title='secret title', feedback='secret feedback')
              for i, status in enumerate(statuses, 1)}
    if precheck:
        rubric['compile'] = {'status': precheck, 'feedback': 'private compiler text'}
    state.record_bundle_graded_result(tag, result_id='grade-' + tag, score=20 * statuses.count('passed'),
                                      max_score=100, rubric=rubric, at=NOW + timedelta(minutes=4))
    if published:
        state.publish_bundle_result(tag, at=published)


def render(state):
    return insights.render_case_insights(state, COURSE, ASSIGNMENT)


def test_lesson_shortcut_and_table_share_one_eligible_snapshot(state, monkeypatch):
    publish(state)
    student = BundleFixture(state, student_key='private-student')
    submit(state, student, 'test-answer', PARTIAL)
    _feedback_for_case(state, 'test-answer', '정상 실행되었지만 출력이 요구사항과 다릅니다.\nprivate-detail')
    original = insights.read_case_insights
    calls = []

    def track(*args):
        calls.append(args[1:])
        return original(*args)

    monkeypatch.setattr(insights, 'read_case_insights', track)
    def panels():
        return insights.assignment_insight_panels(state, COURSE, ASSIGNMENT, results_path='/submissions')

    summary, table = panels()
    assert calls == [(COURSE, ASSIGNMENT)]
    assert '테스트 3에서 1명 실패' in summary and '출력 불일치 1명' in summary
    assert 'href="#case-insights"' in summary and 'id="case-insights"' in table
    for html in (summary, table):
        assert f'/submissions?assignment_id={ASSIGNMENT}&amp;case_filter=failed%3A3' in html
        assert f'/assignments/{ASSIGNMENT}/teach/3' in html
        assert all(secret not in html for secret in ('test-answer', 'private-', 'secret feedback'))
    submit(state, student, 'revised', FULL)
    corrected, _ = panels()
    assert '모든 테스트를 통과' in corrected and '직전 제출의 오류를 고쳤습니다' in corrected
    assert 'case_filter=resolved%3A3' in corrected and '실패한 학생 보기' not in corrected
    submit(state, student, 'unpublished', None)
    assert panels() == ('', '')


@pytest.mark.parametrize('precheck,language,expected,projection', [
    ('failed', 'python', 'precheck', True), ('failed', 'cpp', 'precheck', False),
    ('passed', 'python', 'blocked%3A1', False),
])
def test_lesson_shortcut_separates_no_execution_from_precheck(state, precheck, language, expected, projection):
    publish(state, language=language)
    submit(state, BundleFixture(state), 'blocked', ['blocked'] * 5, precheck=precheck)
    overview, _ = insights.assignment_insight_panels(state, COURSE, ASSIGNMENT, results_path='/submissions')
    assert f'case_filter={expected}' in overview and '모든 테스트를 통과' not in overview
    assert ('/teach/' in overview) == projection
    assert 'private compiler text' not in overview and 'secret feedback' not in overview


def test_lesson_shortcut_no_students_needed_or_unavailable_result_routes(state):
    publish(state)
    student = BundleFixture(state)
    submit(state, student, 'success', FULL)
    overview, _ = insights.assignment_insight_panels(state, COURSE, ASSIGNMENT, results_path='/submissions')
    assert '모든 테스트를 통과' in overview and 'case_filter=' not in overview and '/teach/' not in overview
    submit(state, student, 'retry', PARTIAL)
    overview, _ = insights.assignment_insight_panels(state, COURSE, ASSIGNMENT)
    assert '테스트 3에서 1명 실패' in overview and 'href="#case-insights"' in overview
    assert 'case_filter=' not in overview and '/teach/' not in overview


@pytest.mark.parametrize('language,version', [
    ('python', 'fixed-stdio-oci-v1'), ('c', 'fixed-stdio-v1'), ('cpp', 'fixed-stdio-oci-v1'),
])
def test_latest_improvement_failure_ranking_and_private_data(state, language, version):
    publish(state, language=language, version=version)
    first = BundleFixture(state, student_key='private-student-01')
    second = BundleFixture(state, student_key='private-student-02', token_character='a', suffix='2')
    third = BundleFixture(state, student_key='private-student-03', token_character='b', suffix='3')
    assert render(state) == ''
    submit(state, first, 'attempt-z', PARTIAL)
    submit(state, first, 'attempt-a', FULL)
    submit(state, second, 'attempt-b', PARTIAL)
    html = render(state)
    assert '<dt>집계 대상</dt><dd>2명</dd>' in html
    assert '<dt>최신 제출 만점</dt><dd>1명</dd>' in html
    assert '<dt>재제출로 만점 달성</dt><dd>1명</dd>' in html
    assert re.findall(r'테스트 (\d+)', html) == ['3', '4', '1', '2', '5']
    assert '&lt;script&gt;unsafe&lt;/script&gt; &amp; &quot;quoted&quot;' in html
    for private in ('<script>', 'private-student', 'attempt-', 'secret title', 'secret feedback', 'private/source'):
        assert private not in html
    for case in build_workshop()['document']['tests']:
        assert case['title'] not in html and case['hint'] not in html
        if not case['public']:
            assert case['evaluation'] in html
            assert case['input'].strip() not in html and case['output'].strip() not in html

    submit(state, third, 'attempt-blocked', ['blocked'] * 5)
    html = render(state)
    assert '<dt>집계 대상</dt><dd>3명</dd>' in html
    rows = re.findall(r'<tr role="row">(.*?)</tr>', html)[1:]
    assert len(rows) == 5
    # The comparison has its own counts, distinct from the current census.
    census = [[re.search(fr'>{label}</span>.*?>(\d+)명<', row)[1]
               for label in ('실패', '통과', '미검사')] for row in rows]
    assert census == [['1', '1', '1']] * 2 + [['0', '2', '1']] * 3


@pytest.mark.parametrize('statuses,published', [(None, None), (PARTIAL, None), (FULL[:4], DEADLINE),
                                               (['unknown'] * 5, DEADLINE)])
def test_incomplete_or_unpublished_latest_never_falls_back(state, statuses, published):
    publish(state)
    student = BundleFixture(state)
    submit(state, student, 'older', PARTIAL)
    assert render(state)
    submit(state, student, 'latest', statuses, published=published)
    assert render(state) == ''
    filtered = _results(state, case_filter='failed:3')
    assert 'case_insights' not in filtered and filtered['rows'] == [] and filtered['total'] == 0


@pytest.mark.parametrize('options', [
    {'policy': 'score_only'}, {'version': 'unrelated'}, {'mode': 'template'}, {'language': 'java'},
])
def test_no_case_projection_for_restricted_or_unrelated_grading(state, options):
    publish(state, **options)
    student = BundleFixture(state)
    submit(state, student, 'prior', SAME_SCORE)
    submit(state, student, 'published', PARTIAL)
    assert render(state) == ''
    for key in ('failed:3', 'repeated:4', 'resolved:2', 'regressed:3'):
        filtered = _results(state, case_filter=key)
        assert 'case_insights' not in filtered and filtered['rows'] == [] and filtered['total'] == 0


def test_after_deadline_requires_publication_and_current_deadline(state, monkeypatch):
    publish(state, policy='after_deadline')
    submit(state, BundleFixture(state), 'embargo', PARTIAL, published=None)
    assert render(state) == ''
    extended = DEADLINE + timedelta(days=2)
    state.extend_bundle_deadline(ASSIGNMENT, course_key=COURSE, due_at=extended, reason='extra time',
                                 actor='teacher', at=NOW)
    state.publish_bundle_result('embargo', at=extended)
    assert render(state) == ''
    assert _results(state, case_filter='failed:3')['total'] == 0
    monkeypatch.setattr(insights, 'utc_iso', lambda: utc_iso(extended))
    assert render(state)
    assert _results(state, case_filter='failed:3')['total'] == 1


@pytest.mark.parametrize('change', [
    'UPDATE platform_enrollments SET active=0',
    'UPDATE platform_students SET active=0',
    'UPDATE bundle_assignment_releases SET ready=0',
    'UPDATE bundle_assignment_releases SET active=0,ready=0',
    "UPDATE admin_courses SET status='archived'",
    "UPDATE instructor_assignment_drafts SET deleted_at='now'",
    "UPDATE bundle_submission_results SET rubric_json='invalid'",
])
def test_only_current_active_course_and_release(state, change):
    publish(state)
    submit(state, BundleFixture(state), 'accepted', FULL)
    assert render(state)
    assert insights.render_case_insights(state, 'other-course', ASSIGNMENT) == ''
    with state._write() as db:
        db.execute(change)
    assert render(state) == ''


def test_deleted_assignment_has_no_insights(state):
    publish(state)
    submit(state, BundleFixture(state), 'published', FULL)
    state.set_bundle_assignment_availability(ASSIGNMENT, course_key=COURSE, active=False, ready=False)
    with state._write() as db:
        db.execute('INSERT INTO instructor_assignment_deletions VALUES (?,?,?)', (ASSIGNMENT, COURSE, utc_iso()))
    assert render(state) == ''


def test_other_revision_and_unpublished_scores_do_not_count_as_improvement(state):
    publish(state)
    student = BundleFixture(state)
    submit(state, student, 'not-shared', PARTIAL, published=None)
    submit(state, student, 'shared', FULL)
    with state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET active=0,ready=0 WHERE assignment_id=?', (ASSIGNMENT,))
    publish(state, assignment='other-version')
    submit(state, student, 'other', PARTIAL, assignment='other-version')
    with state._write() as db:
        db.execute("UPDATE bundle_assignment_releases SET active=0,ready=0 WHERE assignment_id='other-version'")
        db.execute('UPDATE bundle_assignment_releases SET active=1,ready=1 WHERE assignment_id=?', (ASSIGNMENT,))
    html = render(state)
    assert '<dt>최신 제출 만점</dt><dd>1명</dd>' in html
    assert '<dt>재제출로 만점 달성</dt><dd>0명</dd>' in html


def test_oversized_group_never_displays_a_partial_cohort(state, monkeypatch):
    monkeypatch.setattr(insights, 'MAX_STUDENTS', 1)
    publish(state)
    submit(state, BundleFixture(state), 'first', FULL)
    assert render(state)
    submit(state, BundleFixture(state, student_key='other', token_character='a', suffix='2'), 'second', PARTIAL)
    assert render(state) == ''
    result = _results(state, case_filter='failed:3')
    assert result['rows'] == [] and result['total'] == 0 and 'case_insights' not in result


def _results(state, **query):
    return CourseResultsQuery(state).read(COURSE, {'assignment_id': ASSIGNMENT, **query})


def test_case_filter_and_grade_share_the_snapshot_publication_boundary(state, monkeypatch):
    publish(state)
    submit(state, BundleFixture(state), 'later', PARTIAL)
    moment = DEADLINE - timedelta(microseconds=1)
    # The standalone insights clock is already past the deadline. Embedded
    # analysis must use the exact same instant as the surrounding result table.
    monkeypatch.setattr('autograde.instructor_results_query.utc_iso', lambda: utc_iso(moment))
    before = _results(state, case_filter='failed:3')
    assert before['total'] == 0 and before['rows'] == []
    assert _results(state, status='published')['total'] == 0
    moment = DEADLINE
    after = _results(state, case_filter='failed:3')
    assert after['total'] == 1 and after['rows'][0]['submission_id'] == 'later'
    assert after['version'] != before['version']
    assert _results(state, status='published')['total'] == 1


@pytest.mark.parametrize(('language', 'filename'), [('python', 'main.py'), ('c', 'main.c'), ('cpp', 'main.cpp')])
def test_precheck_failure_counted_once_with_no_compiler_text_or_case_topic(state, language, filename):
    from autograde.instructor_results import case_review_page
    publish(state, language=language)
    student = BundleFixture(state)
    submit(state, student, 'syntax', ['blocked'] * 5, precheck='failed')
    submit(state, BundleFixture(state, student_key='budget', token_character='a', suffix='2'),
           'budget', ['blocked'] * 5, precheck='blocked')
    submit(state, BundleFixture(state, student_key='legacy', token_character='b', suffix='3'),
           'legacy', ['blocked'] * 5)
    report = _results(state, case_filter='precheck')
    data = report['case_insights']
    assert data['precheck_failed'] == 1 and data['precheck_language'] == language
    assert [r['submission_id'] for r in report['rows']] == ['syntax']
    assert all(case['blocked'] == 3 for case in data['cases'])
    assert _results(state, case_filter='blocked:1')['total'] == 3
    assert 'private compiler text' not in json.dumps(report)
    base = f'/courses/{COURSE}/instructor'
    html = insights.render_case_insights(state, COURSE, ASSIGNMENT, results_path=base + '/submissions')
    assert '실행 전 점검 실패 1명 보기' in html and 'case_filter=precheck' in html and filename in html
    assert '실행된 테스트가 없어' in html and 'case-teach' not in html and 'private compiler text' not in html
    title, detail = case_review_page(state, COURSE, base, {'case_filter': 'precheck', 'assignment_id': ASSIGNMENT},
                                     insights.parse_case_filter('precheck'))
    assert title == '실행 전 점검 실패 학생' and filename in detail and '코드·이력 보기' in detail
    assert '테스트 None' not in detail and 'case-teach' not in detail
    for document in (html, detail):
        assert ('data-testid="precheck-teach"' in document) == (language == 'python')
        assert ('/teach/precheck' in document) == (language == 'python')
    submit(state, student, 'newer', None)
    pending = _results(state, case_filter='precheck')
    assert pending['total'] == 0 and 'precheck_failed' not in pending['case_insights']
    assert not insights.precheck_available(state, COURSE, ASSIGNMENT)


def test_precheck_visibility_and_membership_invalidate_snapshot(state):
    publish(state)
    submit(state, BundleFixture(state), 'first', ['blocked'] * 5, precheck='failed')
    submit(state, BundleFixture(state, student_key='other', token_character='a', suffix='2'),
           'second', ['blocked'] * 5, precheck='passed')
    first = _results(state, case_filter='precheck')
    with state._write() as db:
        db.execute("""UPDATE bundle_submission_results SET rubric_json=json_set(rubric_json,
                      '$.compile.status',CASE WHEN submission_id='first' THEN 'passed' ELSE 'failed' END)""")
    second = _results(state, case_filter='precheck')
    assert first['case_insights'] == second['case_insights'] and first['version'] != second['version']
    assert [r['submission_id'] for r in second['rows']] == ['second']


def test_score_only_never_exposes_who_failed_precheck(state):
    publish(state, policy='score_only')
    submit(state, BundleFixture(state), 'hidden', ['blocked'] * 5, precheck='failed')
    assert _results(state, case_filter='precheck')['total'] == 0
    assert 'case_insights' not in _results(state)


def test_public_case_census_is_filtered_before_paging_and_independent_of_search(state):
    publish(state)
    first = BundleFixture(state, student_key='private-first')
    second = BundleFixture(state, student_key='private-second', token_character='a', suffix='2')
    third = BundleFixture(state, student_key='private-third', token_character='b', suffix='3')
    submit(state, first, 'first-older', PARTIAL)
    submit(state, first, 'first-latest', FULL)
    submit(state, second, 'second-latest', PARTIAL)
    submit(state, third, 'third-latest', PARTIAL)
    assert 'case_insights' not in CourseResultsQuery(state).read(COURSE, {})
    all_students = _results(state)
    result = all_students['case_insights']
    assert (result['total'], result['perfect'], result['improved']) == (3, 1, 1)
    assert [case['index'] for case in result['cases']] == [3, 4, 1, 2, 5]
    assert result['cases'][3]['evaluation'] == ''
    assert all(c['passed'] + c['failed'] + c['blocked'] == 3 for c in result['cases'])
    assert result['cases'][0]['failed'] == 2
    assert set(result) == {'total', 'perfect', 'improved', 'cases'}
    for c in result['cases']:
        expected = {'index', 'evaluation', 'passed', 'failed', 'blocked', *CHANGES}
        if c['failed']:
            expected.add('failure_reasons')
            assert c['failure_reasons'] == dict(mismatch=0, runtime=0, timeout=0, overflow=0, unknown=c['failed'])
        assert set(c) == expected
    serialized = json.dumps(result, ensure_ascii=False)
    for text in ('private-', 'secret', 'latest', 'source', 'older'):
        assert text not in serialized
    for case in build_workshop()['document']['tests']:
        assert case['title'] not in serialized and case['hint'] not in serialized

    query = dict(case_filter='failed:3', status='published', page_size='1',
                 sort='student', version=all_students['version'])
    for page, student in ((1, 'second'), (2, 'third')):
        matched = _results(state, page=str(page), **query)
        assert matched['summary'] == all_students['summary'] and matched['case_insights'] == result
        assert matched['total'] == 2
        assert [r['submission_id'] for r in matched['rows']] == [student + '-latest']
    assert _results(state, student='THIRD', **query)['total'] == 1
    assert _results(state, student='first', **query)['rows'] == []
    assert _results(state, case_filter='failed:3', status='pending')['rows'] == []
    assert _results(state, case_filter='failed:50')['rows'] == []

    submit(state, second, 'second-retry', ['blocked'] * 5)
    submit(state, third, 'third-retry', None)
    assert not _results(state, case_filter='failed:3')['rows']
    blocked = _results(state, case_filter='blocked:3')
    assert blocked['case_insights']['total'] == 2 and blocked['summary']['pending'] == 1
    assert [r['submission_id'] for r in blocked['rows']] == ['second-retry']


@pytest.mark.parametrize('query', [
    {'case_filter': 'failed:1', 'assignment_id': ''},
    {'case_filter': 'resolved:1', 'assignment_id': ''},
    {'case_filter': 'precheck', 'assignment_id': ''},
    *[{'case_filter': value} for value in (
        'failed:0', 'failed:01', 'failed:51', 'blocked:１', 'blocked:1\n', 'passed:4', 'failed:3,4',
        'compared:1', 'resolved:0', 'resolved:１', 'repeated:51', 'regressed:03', 'resolved:3\n',
        'all', '', 'failed:1 OR 1=1', 3, None, ['blocked:1'], 'precheck:1', 'precheck:0', 'precheck\n',
    )],
])
def test_invalid_case_filter_never_broadens_selection(state, query):
    with pytest.raises(PlatformAPIError) as error:
        _results(state, **query)
    assert (error.value.status, error.value.code) == (400, 'invalid_query')


@pytest.mark.parametrize('change', [
    "UPDATE bundle_submission_results SET rubric_json='invalid'",
    "UPDATE bundle_submission_results SET rubric_json=json_remove(rubric_json,'$.case_4')",
    "UPDATE bundle_submission_results SET published_at='2077-01-01T00:00:00Z'",
    "UPDATE bundle_submission_results SET created_at='2077-01-01T00:00:00.000000Z'",
    "UPDATE bundle_submission_results SET created_at='2000-01-01T00:00:00.000000Z'",
    "UPDATE bundle_submission_requests SET updated_at='2077-01-01T00:00:00.000000Z'",
    "UPDATE bundle_submission_requests SET source_size_bytes=999",
    "UPDATE admin_courses SET status='archived'",
    "UPDATE instructor_assignment_drafts SET deleted_at='now'",
    "UPDATE platform_enrollments SET active=0",
])
def test_restricted_grade_cannot_be_inferred_from_case_filter(state, change):
    publish(state)
    submit(state, BundleFixture(state), 'attempt', PARTIAL)
    assert _results(state, case_filter='failed:3')['total'] == 1
    with state._write() as db:
        db.execute(change)
    filtered = _results(state, case_filter='failed:3')
    assert 'case_insights' not in filtered and filtered['rows'] == [] and filtered['total'] == 0


def test_unverifiable_resubmission_never_falls_back_to_an_earlier_case_failure(state):
    publish(state)
    student = BundleFixture(state)
    submit(state, student, 'first', PARTIAL)
    submit(state, student, 'second', PARTIAL)
    before = _results(state, case_filter='failed:3')
    assert [row['submission_id'] for row in before['rows']] == ['second']
    with state._write() as db:
        db.execute("""UPDATE bundle_submission_results SET created_at='2000-01-01T00:00:00.000000Z'
                      WHERE submission_id='second'""")
    assert not _results(state, status='published')['total']
    filtered = _results(state, case_filter='failed:3')
    assert filtered['version'] != before['version']
    assert not filtered['rows'] and not filtered.get('case_insights') and not render(state)


def test_case_version_tracks_filter_membership_even_when_totals_and_scores_match(state):
    publish(state)
    submit(state, BundleFixture(state), 'left', PARTIAL)
    submit(state, BundleFixture(state, student_key='other', token_character='a', suffix='2'), 'right',
           ['passed', 'failed', 'passed', 'failed', 'passed'])
    first = _results(state, case_filter='failed:3')
    assert [row['submission_id'] for row in first['rows']] == ['left']
    with state._write() as db:
        db.execute("""UPDATE bundle_submission_results SET rubric_json=json_set(rubric_json,
                      '$.case_3.status',json_extract(rubric_json,'$.case_2.status'),
                      '$.case_2.status',json_extract(rubric_json,'$.case_3.status'))""")
    second = _results(state, case_filter='failed:3')
    assert [row['submission_id'] for row in second['rows']] == ['right']
    assert first['summary'] == second['summary'] and first['case_insights'] == second['case_insights']
    with pytest.raises(PlatformAPIError) as error:
        _results(state, version=first['version'], case_filter='failed:3')
    assert error.value.code == 'result_set_changed'
    with state._write() as db:
        db.execute("""UPDATE instructor_assignment_drafts SET document_json=json_set(document_json,
                      '$.tests[0].evaluation','edited')""")
    assert _results(state)['version'] != second['version']


@pytest.mark.parametrize('n', [1, 50])
def test_case_count_limits_and_non_text_evaluation_are_safe(state, n):
    publish(state)
    with state._write() as db:
        tests = [{'evaluation': {'private': 'nested data'}}] + [{'evaluation': 'X' * 4096}] * (n - 1)
        db.execute("""UPDATE instructor_assignment_drafts SET document_json=
                      json_set(document_json,'$.tests',json(?))""", (json.dumps(tests),))
    student = BundleFixture(state)
    submit(state, student, 'edge-case', ['blocked'] * n)
    filtered = _results(state, case_filter=f'blocked:{n}')
    assert filtered['total'] == 1
    cases = filtered['case_insights']['cases']
    assert len(cases) == n and cases[0]['evaluation'] == ''
    assert all(len(c['evaluation']) <= 2048 and c['blocked'] == 1 for c in cases)
    assert 'nested data' not in json.dumps(filtered)
    submit(state, student, 'edge-first-run', ['failed'] * n)
    submit(state, student, 'edge-retry', ['failed'] * (n - 1) + ['passed'])
    fixed = _results(state, case_filter=f'resolved:{n}')
    assert _changes(fixed)[n] == (1, 1, 0, 0)
    assert [r['submission_id'] for r in fixed['rows']] == ['edge-retry']


def _changes(data):
    cases = data['case_insights']['cases']
    assert all(type(c[key]) is int for c in cases for key in CHANGES)
    return {c['index']: tuple(c[key] for key in CHANGES) for c in cases}


def test_equal_total_can_hide_distinct_changes_and_repeated_mistakes(state):
    publish(state)
    left = BundleFixture(state, student_key='private-left')
    right = BundleFixture(state, student_key='private-right', token_character='a', suffix='2')
    newcomer = BundleFixture(state, student_key='private-new', token_character='b', suffix='3')
    # Both resubmissions stay at 60. Mix their receipt order and put a better
    # result further back so neither a score delta nor the best attempt suffices.
    submit(state, left, 'earliest-best', FULL)
    submit(state, left, 'previous-z', PARTIAL)
    submit(state, right, 'previous-x', SAME_SCORE)
    submit(state, newcomer, 'only-attempt', PARTIAL)
    submit(state, right, 'latest-b', PARTIAL)
    submit(state, left, 'latest-a', SAME_SCORE)
    all_rows = _results(state)
    assert all_rows['case_insights']['total'] == 3
    assert _changes(all_rows) == {
        1: (2, 0, 0, 0), 2: (2, 1, 0, 1), 3: (2, 1, 0, 1),
        4: (2, 0, 2, 0), 5: (2, 0, 0, 0),
    }
    for key, expected in (
        ('resolved:3', ['latest-a']), ('regressed:2', ['latest-a']),
        ('resolved:2', ['latest-b']), ('regressed:3', ['latest-b']),
        ('repeated:4', ['latest-a', 'latest-b']), ('repeated:3', []), ('resolved:50', []),
    ):
        result = _results(state, case_filter=key, sort='student', version=all_rows['version'])
        assert result['case_insights'] == all_rows['case_insights']
        assert result['total'] == len(expected)
        assert [row['submission_id'] for row in result['rows']] == expected
    filtered = _results(state, case_filter='repeated:4', page_size='1', page='2', sort='student')
    assert [row['submission_id'] for row in filtered['rows']] == ['latest-b']
    assert _results(state, case_filter='repeated:4', student='NEW')['total'] == 0
    assert _results(state, case_filter='regressed:2', status='pending')['total'] == 0
    serialized = json.dumps(all_rows['case_insights'], ensure_ascii=False)
    panel = insights.render_case_insights(state, COURSE, ASSIGNMENT, results_path='/results')
    assert '직전과 비교 2명' in panel and '연속 통과 2명' in panel
    for kind, index, text in [('resolved', 3, '실패 → 통과 1명'), ('repeated', 4, '연속 실패 2명'),
                              ('regressed', 2, '통과 → 실패 1명')]:
        assert f'href="/results?assignment_id={ASSIGNMENT}&amp;case_filter={kind}%3A{index}"' in panel
        assert f'aria-label="테스트 {index} {text} 보기"' in panel
    assert 'case_filter=resolved%3A1"' not in panel
    for private in ('private-', 'earliest-best', 'previous-', 'only-attempt', 'latest-', 'secret', 'source'):
        assert private not in serialized and private not in panel


def test_blocked_either_side_prevents_comparison_only_for_that_case(state):
    publish(state)
    student = BundleFixture(state)
    submit(state, student, 'before', ['passed', 'blocked', 'failed', 'failed', 'passed'])
    submit(state, student, 'after', ['blocked', 'passed', 'passed', 'failed', 'failed'])
    assert _changes(_results(state)) == {
        1: (0, 0, 0, 0), 2: (0, 0, 0, 0), 3: (1, 1, 0, 0),
        4: (1, 0, 1, 0), 5: (1, 0, 0, 1),
    }
    assert _results(state, case_filter='blocked:1')['total'] == 1
    panel = render(state)
    assert 'data-testid="case-comparison-1"' not in panel and 'data-testid="case-comparison-2"' not in panel
    assert 'data-testid="case-comparison-3"' in panel
    for key in ('regressed:1', 'repeated:1', 'resolved:2'):
        assert _results(state, case_filter=key)['rows'] == []


@pytest.mark.parametrize('middle,when,update', [
    (None, None, None),
    (PARTIAL, None, None),
    (PARTIAL, DEADLINE + timedelta(days=1), None),
    (PARTIAL[:-1], DEADLINE, None),
    (PARTIAL[:-1] + ['unknown'], DEADLINE, None),
    (PARTIAL, DEADLINE, "UPDATE bundle_submission_results SET rubric_json='invalid'"),
    (PARTIAL, DEADLINE, "UPDATE bundle_submission_results SET score=101"),
    (PARTIAL, DEADLINE, "UPDATE bundle_submission_results SET source_digest='mismatched'"),
])
def test_unusable_adjacent_result_never_bridges_to_older_feedback(state, middle, when, update):
    publish(state)
    student = BundleFixture(state)
    submit(state, student, 'older', PARTIAL)
    submit(state, student, 'adjacent', middle, published=when)
    submit(state, student, 'latest', SAME_SCORE)
    if update:
        with state._write() as db:
            db.execute(update + " WHERE submission_id='adjacent'")
    latest = _results(state, case_filter='failed:2')
    assert latest['total'] == 1 and latest['rows'][0]['submission_id'] == 'latest'
    assert _changes(latest) == {n: (0, 0, 0, 0) for n in range(1, 6)}
    for key in ('resolved:3', 'regressed:2', 'repeated:4'):
        assert _results(state, case_filter=key)['rows'] == []


def test_only_adjacent_pair_in_same_release_is_eligible(state):
    publish(state)
    student = BundleFixture(state)
    submit(state, student, 'old-release', PARTIAL)
    state.set_bundle_assignment_availability(ASSIGNMENT, course_key=COURSE, active=False, ready=False)
    publish(state, assignment='new-release')
    submit(state, student, 'initial', FULL, assignment='new-release')
    data = CourseResultsQuery(state).read(COURSE, {'assignment_id': 'new-release', 'case_filter': 'resolved:3'})
    assert _changes(data) == {n: (0, 0, 0, 0) for n in range(1, 6)}
    assert data['rows'] == []


def test_pending_resubmission_immediately_clears_existing_comparison_filters(state):
    publish(state)
    student = BundleFixture(state)
    submit(state, student, 'first', PARTIAL)
    submit(state, student, 'second', SAME_SCORE)
    previous = _results(state, case_filter='resolved:3')
    assert previous['total'] == 1
    submit(state, student, 'pending', None)
    for key in ('resolved:3', 'regressed:2', 'repeated:4'):
        latest = _results(state, case_filter=key)
        assert latest['summary']['pending'] == 1
        assert latest['rows'] == [] and latest['total'] == 0 and 'case_insights' not in latest
    with pytest.raises(PlatformAPIError) as error:
        _results(state, case_filter='resolved:3', version=previous['version'])
    assert error.value.code == 'result_set_changed'


def test_only_previous_rubric_membership_swap_invalidates_version(state):
    publish(state)
    left = BundleFixture(state)
    right = BundleFixture(state, student_key='other', token_character='a', suffix='2')
    submit(state, left, 'left-old', PARTIAL)
    submit(state, right, 'right-old', SAME_SCORE)
    submit(state, left, 'left-now', FULL)
    submit(state, right, 'right-now', FULL)
    before = _results(state, case_filter='resolved:3')
    assert [row['submission_id'] for row in before['rows']] == ['left-now']
    with state._write() as db:
        db.execute("""UPDATE bundle_submission_results SET rubric_json=json_set(rubric_json,
                      '$.case_3.status',json_extract(rubric_json,'$.case_2.status'),
                      '$.case_2.status',json_extract(rubric_json,'$.case_3.status'))
                      WHERE submission_id IN ('left-old','right-old')""")
    after = _results(state, case_filter='resolved:3')
    assert after['case_insights'] == before['case_insights'] and after['summary'] == before['summary']
    assert [row['submission_id'] for row in after['rows']] == ['right-now']
    with pytest.raises(PlatformAPIError) as error:
        _results(state, case_filter='resolved:3', version=before['version'])
    assert error.value.code == 'result_set_changed'


def _feedback_for_case(state, submission, message, *, index=3):
    with state._write() as db:
        db.execute("""UPDATE bundle_submission_results
            SET rubric_json=json_set(rubric_json, ?, json(?)) WHERE submission_id=?""",
                   (f'$.case_{index}.feedback', json.dumps(message, ensure_ascii=False), submission))


@pytest.mark.parametrize('message,kind', [
    ('정상 실행되었지만 출력이 요구사항과 다릅니다.\n평가 요소: private-context', 'mismatch'),
    ('Python 프로그램이 비정상 종료되었습니다.', 'runtime'),
    ('공개 예시 일부가 생략될 수 있습니다.\nPython 프로그램이 비정상 종료되었습니다. (TypeError)\n비공개', 'runtime'),
    ('실행 시간 제한을 초과했습니다. (time_limit)\n평가 요소: 가', 'timeout'),
    ('출력량 제한을 초과했습니다. (output_limit)', 'overflow'),
    ('무관한 메시지\nPython 프로그램이 비정상 종료되었습니다.', 'unknown'),
    ('Python 프로그램이 비정상 종료되었습니다. (FakeError)', 'unknown'),
    ('정상 실행되었지만 출력이 요구사항과 다릅니다. 가짜', 'unknown'),
    ('공개 예시 일부가 생략될 수 있습니다.\n공개 예시 일부가 생략될 수 있습니다.\n'
     '실행 시간 제한을 초과했습니다. (time_limit)', 'unknown'),
    ('[REDACTED]', 'unknown'), (None, 'unknown'), (['첨부 내용'], 'unknown'),
])
def test_failure_reasons_only_use_known_public_grader_headlines(state, message, kind):
    publish(state)
    submit(state, BundleFixture(state), 'partial', PARTIAL)
    _feedback_for_case(state, 'partial', message)
    args = {'case_filter': kind + ':3'}
    data = _results(state, **args)
    assert [r['submission_id'] for r in data['rows']] == ['partial']
    causes = data['case_insights']['cases'][0]['failure_reasons']
    assert set(causes) == set(insights.REASON_LABELS) and sum(causes.values()) == causes[kind] == 1
    assert 'failure_reasons' not in data['case_insights']['cases'][-1]
    assert insights.parse_case_filter(kind + ':3') is None  # no change to supported feedback cohorts
    assert insights.parse_case_filter(kind + ':3', results=True) == (kind, 3)
    with state._connection() as db:
        row = next(insights._latest_results(db, dict(course=COURSE, assignment=ASSIGNMENT,
                           as_of=utc_iso(DEADLINE)), 5, python=True))
    assert json.loads(row['reasons']) == {'case_3': kind, 'case_4': 'unknown'}
    panel = insights.render_case_insights(state, COURSE, ASSIGNMENT, results_path='/submissions')
    assert f'case_filter={kind}%3A3' in panel and f'{insights.REASON_LABELS[kind]} 1명' in panel
    for word in ('private-context', 'FakeError', '무관한 메시지', '비공개', '첨부 내용', 'secret feedback'):
        assert word not in panel and word not in json.dumps(data, ensure_ascii=False)


def test_reason_filter_swaps_invalidate_pagination_even_when_scores_and_counts_unchanged(state):
    publish(state)
    student = BundleFixture(state)
    other = BundleFixture(state, student_key='other', token_character='a', suffix='2')
    submit(state, student, 'first', PARTIAL)
    submit(state, other, 'second', PARTIAL)
    overflow = '출력량 제한을 초과했습니다. (output_limit)'
    _feedback_for_case(state, 'first', overflow)
    before = _results(state, case_filter='overflow:3')
    assert [r['submission_id'] for r in before['rows']] == ['first']
    _feedback_for_case(state, 'first', '')
    _feedback_for_case(state, 'second', overflow)
    after = _results(state, case_filter='overflow:3')
    assert [r['submission_id'] for r in after['rows']] == ['second']
    assert before['case_insights'] == after['case_insights'] and before['version'] != after['version']
    with pytest.raises(PlatformAPIError) as exc:
        _results(state, case_filter='overflow:3', version=before['version'])
    assert exc.value.status == 409
    submit(state, other, 'pending', None)
    assert _results(state, case_filter='overflow:3')['total'] == 0
    assert _results(state, case_filter='unknown:3')['total'] == 1


@pytest.mark.parametrize('language', ['c', 'cpp'])
def test_non_python_and_unrun_cases_never_produce_python_reason_counts(state, language):
    publish(state, language=language)
    submit(state, BundleFixture(state), 'other', PARTIAL)
    _feedback_for_case(state, 'other', 'Python 프로그램이 비정상 종료되었습니다.')
    cases = _results(state)['case_insights']['cases']
    assert all('failure_reasons' not in c for c in cases)
    assert _results(state, case_filter='runtime:3')['rows'] == []
    assert _results(state, case_filter='unknown:3')['rows'] == []
