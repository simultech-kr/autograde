"""A historical source review never grants broader access to student feedback."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import io
import re

import pytest

from autograde import platform_grader, platform_state
from autograde.platform_state import PlatformNotFound, utc_iso
from test_course_portal import WEB, cookie, csrf, login, portal, connect, request
from test_instructor_submission_review import submit


COURSE = 'come3105'
ASSIGNMENT = 'asn_come3105'


def selected(state, sid):
    row, history = state.get_instructor_submission_review(course_key=COURSE, submission_id=sid, include_feedback=True)
    assert all(not {'public_feedback', 'feedback_state', 'rubric_json', 'diagnostics_json'} & item.keys()
               for item in history)
    assert not {'rubric_json', 'diagnostics_json'} & row.keys()
    return row


def grade(state, sid, message='콜론을 넣으세요'):
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='bres_' + sid, score=0, max_score=10,
        rubric={'compile': dict(status='failed', title='문법 검사', feedback=message, hint='첫 줄을 확인하세요',
                                path='main.py', line=1, column=8, stderr='private stderr', expected='secret case')},
        diagnostics=[dict(message='SyntaxError', path='main.py', line=1, column=8, severity='error',
                          raw='private trace'), dict(message='경로 확인', path='../grader/private')])


def test_only_selected_published_receipt_returns_sanitized_student_feedback(portal, tmp_path):
    service = portal[2][COURSE]
    state = service.state
    first, token, bundle = submit(portal, tmp_path, {'main.py': b'if True\n    print(1)\n'})
    assert selected(state, first)['feedback_state'] == 'pending'
    grade(state, first)
    row = selected(state, first)
    assert row['score'] == 0 and row['feedback_state'] == 'pending' and row['public_feedback'] is None
    state.publish_bundle_result(first)
    original, _ = state.get_instructor_submission_review(course_key=COURSE, submission_id=first)
    assert 'public_feedback' not in original and 'feedback_state' not in original
    second = service.submit_bundle(token, 'again', ASSIGNMENT, io.BytesIO(bundle.path.read_bytes()),
                                   bundle.compressed_bytes)['submission']['submission_id']
    grade(state, second, '두 번째 안내')
    assert selected(state, second)['public_feedback'] is None
    state.publish_bundle_result(second)
    row = selected(state, first)
    assert row['feedback_state'] == 'available'
    assert row['public_feedback'] == {
        'rubric': {'compile': dict(status='failed', title='문법 검사', feedback='콜론을 넣으세요',
                                  hint='첫 줄을 확인하세요', path='main.py', line=1, column=8)},
        'diagnostics': [dict(message='SyntaxError', path='main.py', line=1, column=8, severity='error'),
                        dict(message='경로 확인')]}
    assert selected(state, second)['public_feedback']['rubric']['compile']['feedback'] == '두 번째 안내'
    with pytest.raises(PlatformNotFound):
        state.get_instructor_submission_review(course_key='come2201', submission_id=first)


def test_history_and_feedback_share_the_same_snapshot_during_resubmission(portal, tmp_path, monkeypatch):
    service = portal[2][COURSE]
    state = service.state
    sid, token, bundle = submit(portal, tmp_path)
    grade(state, sid)
    state.publish_bundle_result(sid)
    sanitize = platform_grader.sanitize_grade_result

    def submit_while_reviewing(*args, **kwargs):
        service.submit_bundle(token, 'during-review', ASSIGNMENT, io.BytesIO(bundle.path.read_bytes()),
                              bundle.compressed_bytes)
        return sanitize(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(platform_grader, 'sanitize_grade_result', submit_while_reviewing)
        row, history = state.get_instructor_submission_review(course_key=COURSE, submission_id=sid, include_feedback=True)
    assert row['feedback_state'] == 'available' and [h['submission_id'] for h in history] == [sid]
    _, refreshed = state.get_instructor_submission_review(course_key=COURSE, submission_id=sid)
    assert len(refreshed) == 2 and refreshed[0]['submission_id'] != sid


@pytest.mark.parametrize('policy', ['after_deadline', 'score_only', 'manual'])
def test_original_and_extended_publication_window(portal, tmp_path, monkeypatch, policy):
    web, api, services, _, store = portal
    state = services[COURSE].state
    original = asdict(state.get_bundle_assignment(ASSIGNMENT))
    del original['created_at'], original['updated_at']
    due = datetime.now(timezone.utc) + timedelta(hours=1)
    original.update(assignment_id='asn_alternate', assignment_key='lab02', result_policy=policy, due_at=due)
    state.register_bundle_assignment_release(**original)
    status, headers, page = login(web, COURSE)
    assert status == 200
    status, _, body = request(web, f'/courses/{COURSE}/claims', method='POST', cookie=cookie(headers),
                              origin=WEB, data={'csrf': csrf(page), 'assignment_id': 'asn_alternate'})
    assert status == 200
    _, session = connect(api, re.search(rb'<code>(AK1-[A-Z0-9-]+)</code>', body)[1].decode())
    root = tmp_path / 'source'
    root.mkdir()
    (root / 'main.py').write_text('if True\n    print(1)\n')
    bundle = store.create_from_directory(root, kind='submission')
    sid = services[COURSE].submit_bundle(session['access_token'], 'alternate', 'asn_alternate',
        io.BytesIO(bundle.path.read_bytes()), bundle.compressed_bytes)['submission']['submission_id']
    grade(state, sid)
    if policy != 'after_deadline':
        state.publish_bundle_result(sid)
        row = selected(state, sid)
        assert row['feedback_state'] == ('score_only' if policy == 'score_only' else 'unavailable')
        assert row['public_feedback'] is None
        return
    extended = due + timedelta(hours=1)
    state.extend_bundle_deadline('asn_alternate', course_key=COURSE, due_at=extended, actor='teacher', reason='lab')
    state.publish_bundle_result(sid, at=extended)
    # Simulate two readers at the original and extended deadlines.
    monkeypatch.setattr(platform_state, 'utc_iso', lambda at=None: utc_iso(at or due))
    assert selected(state, sid)['public_feedback'] is None
    monkeypatch.setattr(platform_state, 'utc_iso', lambda at=None: utc_iso(at or extended))
    assert selected(state, sid)['feedback_state'] == 'available'
    # Neither a receipt's original deadline nor a premature publication stamp
    # overrides the extension. Keep the request and grade timestamps aligned.
    with state._write() as db:
        db.execute("UPDATE bundle_submission_requests SET updated_at=?", (utc_iso(due),))
        db.execute("UPDATE bundle_submission_results SET published_at=?", (utc_iso(due),))
    assert selected(state, sid)['public_feedback'] is None


@pytest.mark.parametrize('change', [
    'UPDATE platform_students SET active=0',
    "UPDATE platform_enrollments SET active=0 WHERE course_key='come3105'",
    "UPDATE admin_courses SET status='archived' WHERE course_key='come3105'",
    "UPDATE bundle_assignment_releases SET ready=0 WHERE assignment_id='asn_come3105'",
    "UPDATE bundle_assignment_releases SET active=0 WHERE assignment_id='asn_come3105'",
    "UPDATE bundle_submission_requests SET source_size_bytes=source_size_bytes+1",
    "UPDATE bundle_submission_requests SET received_at='2020-01-01T00:00:00.000000Z'",
    "UPDATE bundle_submission_results SET source_digest='other'",
    "UPDATE bundle_submission_results SET max_score=11",
    "UPDATE bundle_submission_results SET published_at=NULL",
    "UPDATE bundle_submission_results SET created_at='invalid'",
    "UPDATE bundle_submission_results SET rubric_json='not-json'",
    """UPDATE bundle_submission_results SET rubric_json='{"case":{},"case":{}}'""",
    """UPDATE bundle_submission_results SET rubric_json='{"case":{"score":99,"max_score":10}}'""",
    """UPDATE bundle_submission_results SET diagnostics_json='[{"message":"x","severity":[]}]'""",
    "UPDATE bundle_submission_results SET diagnostics_json='null'",
    "UPDATE bundle_submission_results SET diagnostics_json='[]',rubric_json='{}'",
])
def test_ineligible_or_broken_records_keep_history_without_feedback(portal, tmp_path, change):
    state = portal[2][COURSE].state
    sid, _, _ = submit(portal, tmp_path)
    grade(state, sid)
    state.publish_bundle_result(sid)
    assert selected(state, sid)['feedback_state'] == 'available'
    with state._write() as db:
        db.execute(change)
    row = selected(state, sid)
    assert row['feedback_state'] == 'unavailable' and row['public_feedback'] is None
    assert row['submission_id'] == sid and row['score'] == 0
