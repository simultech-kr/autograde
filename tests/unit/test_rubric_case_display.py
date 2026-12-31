"""Teacher-only presentation of a bound automatic case in a private rubric."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from autograde.instructor_rubric_assessment import _case_summary, render_form, result_view
from autograde.management_ses import load_json
from autograde.rubric_engine import content_hash, evaluate


EXAMPLES = Path(__file__).resolve().parents[2] / 'examples/rubric'
TEACHER = SimpleNamespace(read_only=False, user_id='synthetic_instructor', display_name='모의 교수자')
TIME = '2026-09-20T12:00:00+00:00'


@pytest.fixture
def automatic():
    document = load_json(EXAMPLES / 'observer.rubric.json')
    evidence = load_json(EXAMPLES / 'synthetic.evidence.json')
    criterion = document['criteria'][0]
    document['criteria'] = [criterion]
    document['scoring']['maximum_points'] = criterion['maximum_points']
    criterion['evidence']['case_ids'] = ['case_1', 'case_2']
    evidence.update(rubric_digest=content_hash(document), reviews=[], tests=[
        dict(case_id='case_2', status='failed'), dict(case_id='case_1', status='passed')])
    return document, evidence


def form(document, evidence, status):
    ui = SimpleNamespace(principal=TEACHER, _base=lambda course: '/instructor',
                         catalog=SimpleNamespace(release_choices=lambda course, ids: []),
                         _form=lambda action, session, fields: fields)
    submission = dict(student_key='20260001', version=2, submission_id=evidence['submission_id'],
                      received_at=TIME, latest=True)
    row = dict(document=document, rubric_id=document['rubric_id'], version=1)
    snapshot = dict(evidence=evidence, submission=submission, omitted_files=0, test_evidence_status=status)
    return render_form(ui, dict(course_key=document['course_key'], status='active'), row, snapshot, 'ticket', {})


def saved(document, evidence, status):
    result = evaluate(document, evidence)
    result.update(assessed_by=TEACHER.user_id, created_at=TIME, test_evidence_status=status)
    if status != 'not_connected':
        result['decisions'][0]['tests'] = evidence['tests']
    return result_view(result, TEACHER)


def test_automatic_only_displays_the_engine_decision_and_no_manual_fields(automatic):
    document, evidence = automatic
    before = form(document, evidence, 'verified')
    assert '루브릭 예상 점수 20 / 40점' in before
    assert '평가 기록 저장' in before and '근거 파일 번호' not in before and 'review_0_' not in before
    after = saved(document, evidence, 'verified')
    assert '20.00 / 40점' in after
    for view in (before, after):
        assert '테스트 1 · 통과' in view and '테스트 2 · 실패' in view
        assert '통과 1개 · 실패 1개' in view
        assert '총점 미확정' not in view and '미평가' not in view


@pytest.mark.parametrize('status,message', [
    ('verified', '검사 번호를 확인'),
    ('score_only', '점수만 공개'),
    ('pending', '아직 공개되지'),
    ('unavailable', '확인할 수 없습니다'),
    ('infrastructure_error', '검사가 끝나지 않았습니다'),
])
def test_unverified_cases_do_not_look_like_zero_before_or_after_save(automatic, status, message):
    document, evidence = automatic
    for test in evidence['tests']:
        test['status'] = 'infrastructure_error' if status == 'infrastructure_error' else 'pending'
    for view in (form(document, evidence, status), saved(document, evidence, status)):
        assert message in view and '총점 미확정' in view
        assert '0 / 0점' not in view and '실패' not in view and '점수 0 / 40' not in view


def test_failed_cases_really_can_earn_zero(automatic):
    document, evidence = automatic
    for test in evidence['tests']:
        test['status'] = 'failed'
    assert '루브릭 예상 점수 0 / 40점' in form(document, evidence, 'verified')
    assert '0.00 / 40점' in saved(document, evidence, 'verified')


@pytest.mark.parametrize('status, other', [('verified', 'passed'), ('partially_verified', 'pending')])
def test_published_blocked_step_is_not_a_job_outage(automatic, status, other):
    document, evidence = automatic
    evidence['tests'][0]['status'] = 'infrastructure_error'
    evidence['tests'][1]['status'] = other
    for view in (form(document, evidence, status), saved(document, evidence, status)):
        assert '테스트 2 · 미실행' in view and '미실행 1개' in view
        assert '총점 미확정' in view and '시간 제한' in view
        assert '검사가 끝나지 않았습니다' not in view and '채점 작업 상태' not in view
        assert ('과제에 없는 검사' in view) == (other == 'pending')
    assert evidence['tests'][0]['status'] == 'infrastructure_error'


def test_old_assessments_remain_unconnected(automatic):
    document, evidence = automatic
    evidence['tests'] = []
    body = saved(document, evidence, 'not_connected')
    assert '이전 평가에는 검사별 결과가 기록되지 않았습니다.' in body
    assert '총점 미확정' in body and '통과' not in body


def test_only_labels_and_statuses_are_rendered():
    tests = [dict(case_id=key, status='passed', diagnostics='DO_NOT_DISPLAY') for key in (
        'compile', 'execution', 'output', 'case_50', 'custom<script>')]
    body = _case_summary(tests, 'verified')
    assert all(name in body for name in ('컴파일', '정상 실행', '출력 비교', '테스트 50', 'custom&lt;script&gt;'))
    assert '<script>' not in body and 'DO_NOT_DISPLAY' not in body and '<details>' in body
