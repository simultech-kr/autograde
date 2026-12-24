"""An instructor compares two specific receipts, not the student's latest score."""
from dataclasses import asdict
import io
import re

import pytest

from autograde import platform_state
from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.instructor_web import InstructorWeb
from test_course_portal import SECRET, WEB, claim, connect, cookie, csrf, login, portal, request
from test_instructor_submission_review import AUTH, BASE
from test_review_feedback_access import ASSIGNMENT, COURSE, selected
from test_submission_timeline import scenario


PANEL = 'data-testid="submission-case-changes"'
BEFORE = ('failed', 'passed', 'failed', 'passed')
AFTER = ('passed', 'failed', 'failed', 'passed')


def assess(state, sid, outcomes, *, publish=True):
    rubric = {'compile': dict(status='passed', title='문법 검사')}
    for index, (status, weight) in enumerate(zip(outcomes, (2, 2, 3, 3)), 1):
        rubric[f'case_{index}'] = dict(
            title=f'경계값 <item-{index}> & 조건', status=status,
            score=weight if status == 'passed' else 0, max_score=weight,
            input='hidden-input', expected='hidden-answer', stderr='private-stderr')
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='bres_' + sid, max_score=10,
        score=sum(item.get('score', 0) for item in rubric.values()), rubric=rubric)
    if publish:
        state.publish_bundle_result(sid)


def compare(web, later, earlier, suffix=''):
    path = f'{BASE}/{later}/compare/{earlier}{suffix}'
    status, headers, raw = request(web, path, authorization=AUTH)
    assert status == 200 and 'no-store' in headers['Cache-Control']
    assert all(secret not in raw for secret in (b'hidden-input', b'hidden-answer', b'private-stderr'))
    return raw.decode()


@pytest.mark.parametrize('admin_enabled', [False, True])
def test_same_score_with_different_failed_cases_uses_selected_attempts(portal, tmp_path, admin_enabled):
    web, _, services, facade, _ = portal
    service, token, _, _, send, bundle = scenario(portal, tmp_path)
    state = service.state
    if admin_enabled:
        facade.instructor = InstructorWeb(
            CourseAdminService(state), EnrollmentAdminService(state, SECRET), None,
            authorize=service._authorize_instructor, secret=SECRET, web_url=WEB,
            submission_review=lambda key, auth, sid, index, **options:
                services[key].instructor_submission_page(auth, sid, index, fragment=True, **options))
    ids = []
    for n, outcomes in enumerate((BEFORE, AFTER, ('passed',) * 4), 1):
        source = bundle(f'python-{n}', {'main.py': f'print({n})\n'.encode()})
        sid = send(source, f'python-attempt-{n}')['submission']['submission_id']
        assess(state, sid, outcomes)
        ids.append(sid)
    first, second, newest = ids
    # Both targeted attempts score 5/10. The later perfect solution must not
    # supply the source or hide a regression in the second attempt.
    assert selected(state, first)['score'] == selected(state, second)['score'] == 5
    assert selected(state, newest)['score'] == 10
    for suffix in ('', '/files/0'):
        html = compare(web, second, first, suffix)
        assert html.count(PANEL) == 1 and '평가 항목 변화' in html
        assert f'href="{BASE}/{first}">이전 코드와 피드백</a>' in html
        assert f'href="{BASE}/{second}">현재 코드와 피드백</a>' in html
        section = html.split(PANEL, 1)[1].split('</section>', 1)[0]
        rows = re.findall(r'<tr\b[^>]*>(.*?)</tr>', section.split('<tbody', 1)[1], re.DOTALL)
        assert len(rows) == 4
        for index, (before, after, change) in enumerate((
            ('실패', '통과', '새로 통과'), ('통과', '실패', '다시 확인'),
            ('실패', '실패', '연속 실패'), ('통과', '통과', '계속 통과'),
        ), 1):
            title = f'경계값 &lt;item-{index}&gt; &amp; 조건'
            row, = [item for item in rows if title in item]
            old, new, label = re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.DOTALL)
            assert before in old and after in new and change in label
            assert f'{change} 1개' in section
        assert '<item-' not in html
        assert '-print(1)' in html and '+print(2)' in html and 'print(3)' not in html
    path = f'{BASE}/{second}/compare/{first}'
    assert request(web, path, token=token)[0] == 401
    assert request(web, path.replace(COURSE, 'come2201'), authorization=AUTH)[0] == 404
    assert request(web, f'{BASE}/{first}/compare/{second}', authorization=AUTH)[0] == 404


@pytest.mark.parametrize('issue', ['pending', 'missing', 'invalid', 'inactive'])
def test_comparison_keeps_code_but_never_borrows_one_sided_feedback(portal, tmp_path, issue):
    service, _, _, _, send, bundle = scenario(portal, tmp_path)
    state = service.state
    first = send(bundle('old', {'main.py': b'print(1)\n'}), 'old')['submission']['submission_id']
    assess(state, first, BEFORE)
    second = send(bundle('new', {'main.py': b'print(2)\n'}), 'new')['submission']['submission_id']
    assess(state, second, AFTER, publish=issue != 'pending')
    if issue in ('missing', 'invalid'):
        raw = '{}' if issue == 'missing' else '{"case_1":{"score":11,"max_score":10,"title":"private-invalid"}}'
        with state._write() as db:
            db.execute('UPDATE bundle_submission_results SET rubric_json=? WHERE submission_id=?', (raw, first))
        assert selected(state, first)['feedback_state'] == 'unavailable'
        assert selected(state, second)['feedback_state'] == 'available'
    elif issue == 'inactive':
        state.upsert_enrollment(student_id=state.get_bundle_submission(first).student_id, course_key=COURSE, active=False)
    else:
        assert selected(state, second)['feedback_state'] == 'pending'
    html = compare(portal[0], second, first)
    assert PANEL not in html and '공개된 평가 항목' in html
    assert '경계값' not in html and 'private-invalid' not in html
    assert '-print(1)' in html and '+print(2)' in html


def test_score_only_and_comparison_across_assignments(portal, tmp_path):
    web, api = portal[:2]
    service, _, _, _, send, bundle = scenario(portal, tmp_path)
    state = service.state
    source = bundle('answer', {'main.py': b'print(1)\n'})
    other = send(source, 'different-assignment')['submission']['submission_id']
    assess(state, other, BEFORE)
    release = asdict(state.get_bundle_assignment(ASSIGNMENT))
    del release['created_at'], release['updated_at']
    release.update(assignment_id='asn_score_only', assignment_key='lab02', result_policy='score_only')
    state.register_bundle_assignment_release(**release)
    status, headers, page = login(web, COURSE)
    assert status == 200
    status, _, body = request(web, f'/courses/{COURSE}/claims', method='POST', cookie=cookie(headers),
                              origin=WEB, data={'csrf': csrf(page), 'assignment_id': 'asn_score_only'})
    assert status == 200
    _, session = connect(api, re.search(rb'<code>(AK1-[A-Z0-9-]+)</code>', body)[1].decode())
    ids = []
    for index in (1, 2):
        receipt = service.submit_bundle(session['access_token'], f'score-only-{index}', 'asn_score_only',
                                        io.BytesIO(source.path.read_bytes()), source.compressed_bytes)
        sid = receipt['submission']['submission_id']
        assess(state, sid, BEFORE)
        assert selected(state, sid)['feedback_state'] == 'score_only'
        ids.append(sid)
    html = compare(web, ids[1], ids[0])
    assert '동일한 소스' in html and '코드 변경 비교' not in html
    assert PANEL not in html and '경계값' not in html and '공개된 평가 항목' in html
    assert request(web, f'{BASE}/{ids[1]}/compare/{other}', authorization=AUTH)[0] == 404


def test_comparison_reads_both_feedback_documents_in_one_snapshot(portal, tmp_path, monkeypatch):
    service, _, source, _, send, _ = scenario(portal, tmp_path)
    state = service.state
    first = send(source, 'first')['submission']['submission_id']
    assess(state, first, BEFORE)
    second = send(source, 'second')['submission']['submission_id']
    assess(state, second, AFTER)
    review = platform_state._review_feedback
    calls = []

    def change_enrollment(connection, key, row):
        projected = review(connection, key, row)
        if not calls:
            state.upsert_enrollment(student_id=row['student_id'], course_key=COURSE, active=False)
        calls.append(row['submission_id'])
        return projected

    with monkeypatch.context() as patch:
        patch.setattr(platform_state, '_review_feedback', change_enrollment)
        pair = state.get_instructor_submission_comparison(course_key=COURSE, submission_id=second, previous_id=first)
    assert calls == [first, second]
    assert [row['feedback_state'] for row in pair] == ['available', 'available']
    assert [row['public_feedback']['rubric']['case_1']['status'] for row in pair] == ['failed', 'passed']
    refreshed = state.get_instructor_submission_comparison(course_key=COURSE, submission_id=second, previous_id=first)
    assert all(row['feedback_state'] == 'unavailable' and row['public_feedback'] is None for row in refreshed)


def test_cross_student_comparison_is_rejected_before_feedback_or_source_read(portal, tmp_path, monkeypatch):
    web, api = portal[:2]
    service, _, source, _, send, _ = scenario(portal, tmp_path)
    state = service.state
    first = send(source, 'first')['submission']['submission_id']
    assess(state, first, BEFORE)
    other = state.upsert_local_student(student_key='other', auth_subject='local:other')
    state.upsert_enrollment(student_id=other.id, course_key=COURSE)
    service.set_student_password(student_key='other', password='123456')
    _, session = connect(api, claim(web, COURSE, '123456', 'other'))
    receipt = service.submit_bundle(session['access_token'], 'other-submit', ASSIGNMENT,
                                    io.BytesIO(source.path.read_bytes()), source.compressed_bytes)
    second = receipt['submission']['submission_id']
    assess(state, second, AFTER)
    calls = []
    monkeypatch.setattr(platform_state, '_review_feedback', lambda *_: calls.append('feedback'))
    monkeypatch.setattr(portal[4], 'get', lambda *_: calls.append('source'))
    assert request(web, f'{BASE}/{second}/compare/{first}', authorization=AUTH)[0] == 404
    assert not calls
