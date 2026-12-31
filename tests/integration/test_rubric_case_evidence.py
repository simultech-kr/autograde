"""Published, receipt-specific fixed-stdio outcomes in a private instructor review."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

import pytest

from autograde import assignment_admin_grader, platform_state, rubric_assessment
from autograde.assignment_admin import _document, _grading_configuration
from autograde.platform_grader import sanitize_grade_result
from autograde.platform_state import utc_iso
from autograde.workspace import WorkspaceBuilder
from test_connected_rubric_assessment import BASE, approve, assessment_form, connected, page, post
from test_course_portal import WEB, connect, cookie, csrf, login, portal, request as http
from test_rubric_write_lifecycle import records


COURSE = 'come3105'
ASSIGNMENT = 'case_review'
MARKER = 'omitted-by-rubric-'


@pytest.fixture
def lab(connected, tmp_path, request):
    """Synthetic draft, real HTTP claim and bundle. No student code is executed."""
    c = connected
    state = c['state']
    mode, policy, *languages = getattr(request, 'param', ('direct', 'immediate'))
    language = languages[0] if languages else 'cpp'
    source = tmp_path / 'source'
    if language == 'python':
        source = tmp_path / 'python-source'
        source.mkdir()
        (source / 'main.py').write_text('if True\n    print(1)\n', encoding='utf-8')
        c['artifact'] = c['catalog'].assessments.source.bundles.create_from_directory(source, kind='submission')
    due = datetime.now(timezone.utc) + timedelta(hours=1)
    document = _document(dict(
        title='검사별 근거', language=language, mode=mode, result_policy=policy, due_at=due,
        negative_score=0, tests=[
            dict(title=f'{MARKER}title{i}', input=f'{MARKER}input{i}', output=f'{MARKER}output{i}',
                 weight=weight, public=False, hint=MARKER + 'hint', evaluation=MARKER + 'feedback')
            for i, weight in enumerate((2, 3, 5), 1)]))
    config = _grading_configuration(document)
    assessment, dataset, work = (tmp_path / name for name in ('case-grader', 'case-data', 'case-work'))
    for folder in (assessment, dataset, work):
        folder.mkdir()
    (assessment / 'grade.py').write_bytes(Path(assignment_admin_grader.__file__).read_bytes())
    (dataset / 'tests.json').write_text(json.dumps(config), encoding='utf-8')
    builder = WorkspaceBuilder(tmp_path / 'digest')
    original = state.get_bundle_assignment('asn_' + COURSE)
    state.register_bundle_assignment_release(
        course_key=COURSE, assignment_id=ASSIGNMENT, assignment_key='lab02', release_id='v1',
        title=document['title'], ready=True, due_at=due, result_policy=policy, max_score=10,
        starter_path=original.starter_path, starter_digest=original.starter_digest,
        starter_size_bytes=original.starter_size_bytes, runner_image=original.runner_image,
        rubric_version='fixed-stdio-oci-v1' if language == 'python' else 'fixed-stdio-v1',
        environment_package='python-3.12' if language == 'python' else None,
        assessment_path=str(assessment), data_path=str(dataset),
        assessment_digest=builder.digest_instructor_tree(assessment).sha256,
        dataset_digest=builder.digest_instructor_tree(dataset, label='data').sha256)
    with state._write() as db:
        db.execute("""INSERT INTO instructor_assignment_drafts
                      (draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at)
                      VALUES('case-draft',?,1,?,?,?,?)""", (COURSE, json.dumps(document), ASSIGNMENT, utc_iso(), utc_iso()))
    status, headers, body = login(c['web'], COURSE)
    assert status == 200
    status, _, body = http(c['web'], f'/courses/{COURSE}/claims', method='POST', cookie=cookie(headers),
                           origin=WEB, data={'csrf': csrf(body), 'assignment_id': ASSIGNMENT})
    assert status == 200
    _, session = connect(c['api'], re.search(rb'<code>(AK1-[A-Z0-9-]+)</code>', body)[1].decode())

    def submit(key):
        status, _, raw = http(c['api'], f'/v1/assignments/{ASSIGNMENT}/submissions', method='POST',
                              token=session['access_token'], idempotency_key=key, raw=c['artifact'].path.read_bytes())
        assert status == 202
        return json.loads(raw)['submission']['submission_id']

    # Only case_1 and case_2 contribute to this 40-point criterion. case_3 is
    # worth half of the official grade but must never enter the private ledger.
    rubric = json.loads((Path(__file__).parents[2] / 'examples/rubric/observer.rubric.json').read_text())
    rubric.update(course_key=COURSE, assignment_id=ASSIGNMENT, rubric_id='case_review_test')
    rubric['criteria'] = rubric['criteria'][:2]
    rubric['criteria'][0]['evidence']['case_ids'] = (
        ['execution', 'output'] if mode == 'template' else ['case_1', 'case_2'])
    rubric['criteria'][1]['maximum_points'] = '60'
    row = c['catalog'].store.register(rubric, 'fixture')
    c.update(row=row, document=rubric, root=BASE + '/rubrics/versions/case_review_test/1',
             sid=submit('case-first-attempt'), token=session['access_token'], send=submit,
             config=config, due=due, source=source, work=work)
    approve(c)
    return c


def grade(c, *, passed=(1,), sid=None, publish=True, syntax_error=False):
    """Run production comparison and sanitization with a controlled process boundary."""
    state = c['state']
    sid = sid or c['sid']

    def runner(path, label, timeout, stdin=b''):
        if syntax_error and label != 'probe':
            assert label == 'compile' and path.name == 'main.py'
            return 1, b'', None
        if label in ('compile', 'probe'):
            return 0, b'', None
        if label == 'case':
            return (0, b'Hello, World!\n', None) if 1 in passed else (1, b'', None)
        index = int(label[4:])
        test = c['config']['tests'][index - 1]
        assert stdin == test['input'].encode()
        return 0, test['output'].encode() if index in passed else b'wrong', None

    result = assignment_admin_grader.evaluate(c['source'], c['config'], c['work'], runner=runner)
    public = sanitize_grade_result(result, assignment_max_score=10)
    if c['config']['mode'] == 'direct':
        assert MARKER in public.rubric['case_1']['feedback']
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='bres_' + sid, score=public.score, max_score=10,
        rubric=dict(public.rubric), diagnostics=[{'message': MARKER + 'diagnostic', 'severity': 'warning'}])
    if publish:
        state.publish_bundle_result(sid)


def review_form(c):
    path, headers, body, fields = assessment_form(c)
    assert MARKER.encode() not in body
    fields = {key: value for key, value in fields.items() if not key.startswith('review_')}
    fields.update(review_1_level='met', review_1_file='0', review_1_start='1', review_1_end='2',
                  review_1_reason='수동 근거 보존')
    return path, headers, body, fields


def save(c, **forged):
    path, headers, body, fields = review_form(c)
    status, saved, _ = post(c, path, headers, body, **fields, **forged)
    assert status == 303
    _, view = page(c, saved['Location'])
    _, history = page(c, BASE + '/rubrics/history/' + c['sid'])
    key, evidence_raw, result_raw = records(c)[-1]
    assert saved['Location'].endswith('/' + key)
    assert MARKER.encode() not in view + history
    assert MARKER not in evidence_raw + result_raw
    evidence, result = json.loads(evidence_raw), json.loads(result_raw)
    assert evidence['submission_id'] == result['submission_id'] == c['sid']
    assert evidence['grading_run_id'] == result['grading_run_id']
    assert 'published_score' not in evidence_raw + result_raw
    comparison = '이 제출의 자동채점 점수 · 학생 공개'.encode()
    assert (comparison in view) == (result['test_evidence_status'] in ('verified', 'partially_verified'))
    assert comparison not in history
    assert not result['publication_allowed'] and not result['gradebook_updated']
    assert result['decisions'][1]['earned'] == '60'
    assert result['decisions'][0]['tests'] == evidence['tests']
    assert all(set(item) == {'case_id', 'status'} for item in evidence['tests'])
    assert [item['case_id'] for item in evidence['tests']] == c['document']['criteria'][0]['evidence']['case_ids']
    if result['total'] is None:
        assert '총점 미확정'.encode() in view and result['decisions'][0]['earned'] is None
    else:
        assert (result['display_total'] + ' / 100').encode() in view
    return result


def test_exact_receipt_excludes_other_cases_and_browser_supplied_verdicts(lab):
    c = lab
    grade(c)
    second = c['send']('case-second-attempt')
    assert c['sid'] != second
    grade(c, passed=(1, 2), sid=second)
    first = save(c, case_2='passed', tests='[]', grading_run_id='forged', review_0_level='met', score='999')
    assert first['test_evidence_status'] == 'verified'
    assert first['decisions'][0]['tests'] == [
        {'case_id': 'case_1', 'status': 'passed'}, {'case_id': 'case_2', 'status': 'failed'}]
    assert first['decisions'][0]['level_id'] == 'partial' and first['total'] == '80'
    assert c['service'].get_result(c['token'], c['sid'])['result']['score'] == 2
    latest = save(dict(c, sid=second))
    assert latest['decisions'][0]['level_id'] == 'met' and latest['total'] == '100'
    assert first['grading_run_id'] != latest['grading_run_id']
    assert first['source_digest'] == latest['source_digest']
    assert c['service'].get_result(c['token'], second)['result']['score'] == 5
    for result, score in ((first, 2), (latest, 5)):
        _, view = page(c, BASE + '/rubrics/assessments/' + result['assessment_id'])
        assert f'학생 공개</dt><dd>{score} / 10점'.encode() in view
        assert f'/submissions/{result["submission_id"]}#review-heading'.encode() in view


def test_complete_failure_is_distinct_from_missing_or_blocked_results(lab):
    grade(lab, passed=(3,))
    result = save(lab)
    assert result['test_evidence_status'] == 'verified'
    assert result['decisions'][0]['earned'] == '0' and result['total'] == '60'


@pytest.mark.parametrize('lab', [('direct', 'immediate', 'python')], indirect=True)
def test_python_syntax_error_links_to_the_same_receipt_instead_of_retrying_grading(lab):
    grade(lab, syntax_error=True)
    result = save(lab)
    assert result['test_evidence_status'] == 'verified' and result['total'] is None
    assert result['decisions'][0]['status'] == 'blocked'
    _, _, preview, _ = review_form(lab)
    _, saved = page(lab, BASE + '/rubrics/assessments/' + result['assessment_id'])
    for view in (preview, saved):
        assert '미실행 2개'.encode() in view and '문법 검사·컴파일'.encode() in view
        assert '채점 작업 상태'.encode() not in view
    source = BASE + '/submissions/' + lab['sid']
    assert f'href="{source}#review-heading"'.encode() in saved
    _, review = page(lab, source)
    assert b'id="review-heading"' in review and 'Python 문법 오류'.encode() in review


@pytest.mark.parametrize('lab', [('template', 'immediate')], indirect=True)
@pytest.mark.parametrize('success', [True, False])
def test_template_checks_require_execution_before_output_comparison(lab, success):
    grade(lab, passed=(1,) if success else ())
    result = save(lab)
    assert result['test_evidence_status'] == 'verified'
    assert result['decisions'][0]['tests'] == [
        {'case_id': 'execution', 'status': 'passed' if success else 'failed'},
        {'case_id': 'output', 'status': 'passed' if success else 'infrastructure_error'}]
    assert result['total'] == ('100' if success else None)
    if not success:
        _, _, preview, _ = review_form(lab)
        _, saved = page(lab, BASE + '/rubrics/assessments/' + result['assessment_id'])
        for view in (preview, saved):
            assert '출력 비교 · 미실행'.encode() in view and '정상 실행 기준'.encode() in view
            assert '채점 작업 상태'.encode() not in view


@pytest.mark.parametrize('lab', [('direct', 'score_only')], indirect=True)
def test_score_only_cannot_be_reconstructed_from_storage(lab):
    grade(lab, passed=(1, 2, 3))
    result = save(lab)
    assert result['test_evidence_status'] == 'score_only' and result['total'] is None
    assert all(test['status'] == 'pending' for test in result['decisions'][0]['tests'])


@pytest.mark.parametrize('lab', [('direct', 'after_deadline')], indirect=True)
def test_extended_deadline_requires_an_eligible_publication(lab, monkeypatch):
    grade(lab, publish=False)
    state, due = lab['state'], lab['due']
    extended = due + timedelta(hours=1)
    state.extend_bundle_deadline(ASSIGNMENT, course_key=COURSE, due_at=extended, actor='teacher', reason='lab')
    state.publish_bundle_result(lab['sid'], at=extended)
    monkeypatch.setattr(platform_state, 'utc_iso', lambda at=None: utc_iso(at or due))
    assert save(lab)['total'] is None
    monkeypatch.setattr(platform_state, 'utc_iso', lambda at=None: utc_iso(at or extended))
    available = save(lab)
    assert available['total'] == '80'
    monkeypatch.setattr(platform_state, 'utc_iso', lambda at=None: utc_iso(at or due))
    _, restored = page(lab, BASE + '/rubrics/assessments/' + available['assessment_id'])
    assert b'80.00 / 100' in restored
    assert '학생 공개</dt>'.encode() not in restored and b'#review-heading' not in restored


def test_grade_pending_publication_and_stale_page_require_new_review(lab):
    grade(lab, publish=False)
    pending = save(lab)
    assert pending['test_evidence_status'] == 'pending' and pending['total'] is None
    path, headers, body, fields = review_form(lab)
    lab['state'].publish_bundle_result(lab['sid'])
    status, _, stale = post(lab, path, headers, body, **fields)
    assert status == 409 and '수동 근거 보존'.encode() in stale and b'name="ticket"' not in stale
    assert len(records(lab)) == 1
    assert save(lab)['total'] == '80'
    assert json.loads(records(lab)[0][2]) == pending
    _, earlier = page(lab, BASE + '/rubrics/assessments/' + pending['assessment_id'])
    assert '학생 공개</dt>'.encode() not in earlier and b'#review-heading' not in earlier


def test_infrastructure_failure_is_not_a_zero(lab):
    lab['state'].transition_bundle_submission(lab['sid'], 'queued')
    lab['state'].transition_bundle_submission(lab['sid'], 'infra_failed',
        failure_code='sandbox_execution_failed', failure_message=MARKER + 'failure')
    result = save(lab)
    assert result['test_evidence_status'] == 'infrastructure_error' and result['total'] is None
    assert result['decisions'][0]['status'] == 'blocked'
    _, saved = page(lab, BASE + '/rubrics/assessments/' + result['assessment_id'])
    assert '채점 작업 상태'.encode() in saved and '미실행'.encode() not in saved


def test_unexecuted_bound_case_cannot_be_counted_as_failure(lab):
    grade(lab)
    with lab['state']._write() as db:
        db.execute("""UPDATE bundle_submission_results
            SET rubric_json=json_set(rubric_json,'$.case_2.status','blocked') WHERE submission_id=?""", (lab['sid'],))
    result = save(lab)
    assert result['test_evidence_status'] == 'verified' and result['total'] is None
    assert result['decisions'][0]['status'] == 'blocked'
    assert result['decisions'][0]['tests'][1]['status'] == 'infrastructure_error'


@pytest.mark.parametrize('change', [
    "score=9",
    "source_digest='wrong-source'",
    "rubric_json=json_set(rubric_json,'$.case_2.status','passed')",
    "rubric_json=json_set(rubric_json,'$.case_2.status','partial')",
    "rubric_json=json_set(rubric_json,'$.case_2.max_score',4,'$.case_3.max_score',4)",
    "rubric_json=json_remove(rubric_json,'$.case_2')",
    "rubric_json=replace(rubric_json,'case_1','ｃase_1')",
    "rubric_json=replace(rubric_json,'case_2','case_1')",
    """rubric_json=json_set(rubric_json,'$." case_2"',json_extract(rubric_json,'$.case_2'))""",
    "rubric_json=json_set(rubric_json,'$.compile.status','failed')",
    "rubric_json='not-json'",
])
def test_tampered_result_keeps_manual_assessment_without_automatic_points(lab, change):
    grade(lab)
    with lab['state']._write() as db:
        db.execute(f'UPDATE bundle_submission_results SET {change} WHERE submission_id=?', (lab['sid'],))
    result = save(lab)
    assert result['test_evidence_status'] == 'unavailable' and result['total'] is None
    assert all(test['status'] == 'pending' for test in result['decisions'][0]['tests'])


@pytest.mark.parametrize('change', [
    "UPDATE platform_enrollments SET active=0 WHERE course_key='come3105'",
    "UPDATE bundle_assignment_releases SET ready=0 WHERE assignment_id='case_review'",
    "UPDATE instructor_assignment_drafts SET document_json=json_set(document_json,'$.mode','template')",
    "UPDATE instructor_assignment_drafts SET published_assignment_id=NULL",
])
def test_disclosure_requires_active_enrollment_assignment_and_linked_definition(lab, change):
    grade(lab)
    with lab['state']._write() as db:
        db.execute(change)
    result = save(lab)
    assert result['test_evidence_status'] == 'unavailable' and result['total'] is None


def test_imported_rule_with_unknown_case_does_not_confirm_total(lab):
    grade(lab, passed=(1, 2, 3))
    document = dict(lab['document'], version=2)
    document['criteria'][0]['evidence']['case_ids'] = ['case_1', 'case_99']
    lab['row'] = lab['catalog'].store.register(document, 'fixture')
    lab['root'] = lab['root'][:-1] + '2'
    _, detail = page(lab, lab['root'])
    assert '자동 검사 1개를 현재 과제에 연결할 수 없습니다'.encode() in detail
    approve(lab)
    result = save(lab)
    assert result['test_evidence_status'] == 'partially_verified' and result['total'] is None
    assert [t['status'] for t in result['decisions'][0]['tests']] == ['passed', 'pending']


def test_result_identity_rechecked_between_source_read_and_commit(lab, monkeypatch):
    grade(lab)
    path, headers, body, fields = review_form(lab)
    target = rubric_assessment.writable_target
    replaced = []

    @contextmanager
    def change_after_read(state, document):
        # Same student, assignment, source, statuses and points. Only the run changes.
        with state._write() as db:
            replaced.append(db.execute("""UPDATE bundle_submission_results SET result_id='bres_replaced'
                                         WHERE submission_id=?""", (lab['sid'],)).rowcount)
        with target(state, document) as db:
            yield db

    with monkeypatch.context() as patch:
        patch.setattr(rubric_assessment, 'writable_target', change_after_read)
        status, _, _ = post(lab, path, headers, body, **fields)
    assert replaced == [1] and status == 409
    assert not records(lab)
    assert save(lab)['total'] == '80'
