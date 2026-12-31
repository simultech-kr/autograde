"""Read a full term without enlarging the default dashboard projection."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re

import pytest

from autograde.assignment_admin import initialize_assignment_admin
from autograde.course_admin import initialize_course_admin
from autograde.grading_recovery import retry_interrupted
from autograde.platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from autograde.student_portal_data import submission_overview
from autograde.student_records import confirm_records, read_records
from test_course_portal import claim, connect, portal, register_member
from test_legacy_student_portal_api import COURSE, KEY, OTHER
from test_student_portal_home import submit
from test_student_submission_guidance import send


TARGET = 'asn_' + COURSE


def owner(state, student=KEY, course=COURSE):
    return state.get_student_password_credential(student_key=student, course_key=course)


def register(state, key, *, due=None, opens=None):
    template = state.get_bundle_assignment(TARGET)
    fields = ('course_key', 'starter_path', 'starter_digest', 'starter_size_bytes', 'assessment_path',
              'assessment_digest', 'runner_image', 'rubric_version', 'max_score')
    state.register_bundle_assignment_release(assignment_id=key, assignment_key=key, release_id='v1',
        title='반복 학습', ready=True, result_policy='immediate', opens_at=opens, due_at=due,
        **{k: getattr(template, k) for k in fields})


def admit_batch(service, token, targets):
    # Real immutable receipt snapshots with identical timestamps. Set class
    # limits explicitly so a full term can be represented in one second.
    now = utc_iso()
    limit = max(300, len(targets))
    ids = []
    for i, target in enumerate(targets, 1):
        sid = f'bsub_record_{i}'
        pin = sha256(sid.encode()).hexdigest()
        service.state.create_accepted_bundle_submission(submission_id=sid, receipt_id='receipt_' + sid,
            access_token_hash=service._access_verifier(token), course_key=COURSE, assignment_id=target,
            idempotency_key='page-' + sid, request_hash=pin, source_path='PRIVATE_PATH', source_digest=pin,
            source_size_bytes=1, max_daily_per_student=limit, max_outstanding_per_student=limit, at=now)
        ids.append(sid)
    return ids


def pages(state, who, **selection):
    page = read_records(state, who, selection)
    version = page['version']
    assert re.fullmatch('[a-f0-9]{64}', version)
    for number in range(1, max(2, (page['total'] + 19) // 20 + 1)):
        if number != 1:
            page = read_records(state, who, dict(selection, version=version, page=str(number)))
        assert page['page'] == number and page['page_size'] == 20 and page['version'] == version
        assert all(len(page[key]) <= 20 for key in ('latest', 'assignments', 'history'))
        assert 'PRIVATE' not in json.dumps(page)
        yield page


def test_all_attempts_are_reachable_even_when_best_and_feedback_fall_outside_the_dashboard(portal, tmp_path):
    web, api, services, _, _ = portal
    service = services[COURSE]
    state, who = service.state, owner(service.state)
    token = connect(api, claim(web, COURSE))[1]['access_token']
    first = submit(portal, tmp_path, number=1, token=token, score=9, published=True)
    send(state, first)
    hidden = submit(portal, tmp_path, number=2, token=token, score=10)
    with state.request_connections():
        ids = admit_batch(service, token, [TARGET] * 102)
    legacy = submission_overview(state, who)
    assert legacy['history_truncated'] and len(legacy['history']) == 100
    visible = read_records(state, who, {'kind': 'assignments'})
    assert visible['latest'] == legacy['latest']
    latest, = visible['latest']
    assert latest['submission_id'] == ids[-1] and latest['score'] is None
    assert latest['previous_best_score'] == 9 and latest['previous_best_id'] == first
    assert latest['previous_guidance_pending']['submission_id'] == first
    scoped = {'kind': 'history', 'assignment': TARGET}
    results = list(pages(state, who, **scoped))
    assert len(results) == 6 and all(row['total'] == 104 and row['assignment_id'] == TARGET for row in results)
    assert all(not row['latest'] and not row['assignments'] for row in results)
    rows = [item for result in results for item in result['history']]
    assert [row['submission_id'] for row in rows] == ids[::-1] + [hidden, first]
    assert [row['version'] for row in rows] == list(range(104, 0, -1))
    assert rows[:100] == legacy['history'] and rows[-2]['score'] is None
    assert rows[-1]['instructor_guidance']['revision'] == 1 and 'private-note' not in json.dumps(rows)
    pinned = dict(scoped, page='2', version=results[0]['version'])
    register(state, 'unrelated')
    assert read_records(state, who, pinned) == results[1]
    state.publish_bundle_result(hidden)
    with pytest.raises(PlatformConflict):
        read_records(state, who, pinned)
    assert read_records(state, who, {'kind': 'assignments'})['latest'][0]['previous_best_score'] == 10


@pytest.mark.parametrize('portal', ['registry.school.local/python@sha256:' + 'a' * 64], indirect=True)
def test_interrupted_receipt_recovery_refreshes_the_same_attempt_and_previous_best(portal, tmp_path):
    web, api, services, _, _ = portal
    state = services[COURSE].state
    initialize_course_admin(state)
    initialize_assignment_admin(state)
    who = owner(state)
    token = connect(api, claim(web, COURSE))[1]['access_token']
    first = submit(portal, tmp_path, number=1, token=token, score=9, published=True)
    sid = submit(portal, tmp_path, number=2, token=token)
    state.transition_bundle_submission(sid, 'running')
    state.transition_bundle_submission(sid, 'infra_failed', failure_code='worker_interrupted',
                                       failure_message='PRIVATE diagnostic')
    query = {'kind': 'history', 'assignment': TARGET}
    interrupted = read_records(state, who, query)
    original = interrupted['history'][0]
    assert original['grading_interrupted'] and original['score'] is None
    assert 'PRIVATE' not in json.dumps(interrupted)
    # Only the interruption flag changes here. Neither raw failure codes
    # nor diagnostics should be needed to invalidate a previously read page.
    with state._write() as db:
        db.execute("UPDATE bundle_submission_requests SET failure_code='unavailable' WHERE submission_id=?", (sid,))
    with pytest.raises(PlatformConflict):
        confirm_records(state, who, interrupted)
    with state._write() as db:
        db.execute("UPDATE bundle_submission_requests SET failure_code='worker_interrupted' WHERE submission_id=?", (sid,))
        failure_at = db.execute('SELECT updated_at FROM bundle_submission_requests WHERE submission_id=?', (sid,)).fetchone()[0]
    retry_interrupted(state, course_key=COURSE, submission_id=sid, failure_at=failure_at, actor_id='teacher')
    with pytest.raises(PlatformConflict):
        read_records(state, who, dict(query, version=interrupted['version']))
    queued = read_records(state, who, query)
    assert queued['history'][0]['state'] == 'queued'
    assert queued['history'][0]['score'] is None
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='retried', score=7, max_score=10)
    state.publish_bundle_result(sid)
    with pytest.raises(PlatformConflict):
        confirm_records(state, who, queued)
    published = read_records(state, who, query)
    for page in (queued, published):
        row, previous = page['history']
        assert 'grading_interrupted' not in row
        assert previous['submission_id'] == first
        assert row['submission_id'] == sid and row['version'] == 2
        assert row['received_at'] == original['received_at'] and row['code_version'] == original['code_version']
    latest, = read_records(state, who, {'kind': 'assignments'})['latest']
    assert latest['submission_id'] == sid and latest['score'] == 7
    assert latest['previous_best_id'] == first and latest['previous_best_score'] == 9


def test_thousand_versions_keep_receipt_order_and_recheck_a_withdrawn_previous_best(portal):
    web, api, services, _, _ = portal
    service = services[COURSE]
    state, who = service.state, owner(service.state)
    token = connect(api, claim(web, COURSE))[1]['access_token']
    with state.request_connections():
        ids = admit_batch(service, token, [TARGET] * 1000)
        for sid, score in ((ids[0], 10), (ids[1], 10), (ids[-1], 0)):
            state.transition_bundle_submission(sid, 'queued')
            state.transition_bundle_submission(sid, 'running')
            state.record_bundle_graded_result(sid, result_id='result-' + sid, score=score, max_score=10)
            state.publish_bundle_result(sid)
        overview = read_records(state, who, {'kind': 'assignments'})
        latest, = overview['latest']
        assert latest['version'] == 1000 and latest['score'] == 0
        assert latest['previous_best_id'] == ids[1] and latest['previous_best_score'] == 10
        scoped = {'kind': 'history', 'assignment': TARGET}
        first = read_records(state, who, scoped)
        pinned = dict(scoped, version=first['version'], page='50')
        last = read_records(state, who, pinned)
        assert [r['version'] for r in last['history']] == list(range(20, 0, -1))
        assert [r['submission_id'] for r in last['history']] == ids[:20][::-1]
        for page in (overview, first, last):
            confirm_records(state, who, page)

        # Simulate a withdrawn publication while rendering. Keep request
        # order, counts and states unchanged so a max/count guard would miss it.
        with state._write() as db:
            db.execute('UPDATE bundle_submission_results SET published_at=NULL WHERE submission_id=?', (ids[1],))
        for page in (overview, first, last):
            with pytest.raises(PlatformConflict):
                confirm_records(state, who, page)
        with pytest.raises(PlatformConflict):
            read_records(state, who, pinned)
        fresh = read_records(state, who, {'kind': 'assignments'})
        assert fresh['latest'][0]['previous_best_id'] == ids[0]
        confirm_records(state, who, fresh)


def test_confirm_checks_the_current_grant_visibility_and_owner_even_without_receipts(portal):
    state = portal[2][COURSE].state
    who = owner(state)
    register_member(state, '20261234', [COURSE])
    with state.request_connections():
        catalog = read_records(state, who, {'kind': 'assignments'})
        history = read_records(state, who, {'kind': 'history', 'assignment': TARGET})
        with pytest.raises(PlatformConflict):
            confirm_records(state, owner(state, '20261234'), history)
        state.set_bundle_assignment_availability(TARGET, course_key=COURSE, ready=False)
        with pytest.raises(PlatformNotFound):
            confirm_records(state, who, history)
        with pytest.raises(PlatformConflict):
            confirm_records(state, who, catalog)
        state.upsert_enrollment(student_id=who.student_id, course_key=COURSE, active=False)
        with pytest.raises(PlatformAccessDenied):
            confirm_records(state, who, history)


def test_assignments_pair_with_their_own_receipts_outside_both_windows(portal):
    web, api, services, _, _ = portal
    service = services[COURSE]
    state, who = service.state, owner(service.state)
    token = connect(api, claim(web, COURSE))[1]['access_token']
    keys = [f'lab{i:03d}' for i in range(103)]
    with state.request_connections():
        for key in keys:
            register(state, key)
        register(state, 'closed', due=datetime.now(timezone.utc) - timedelta(days=4))
        register(state, 'upcoming', opens=datetime.now(timezone.utc) + timedelta(days=4))
        issued = admit_batch(service, token, keys)
    first = read_records(state, who, {'kind': 'assignments'})
    assert first['total'] == 105 and first['assignments'][0]['assignment_id'] == TARGET
    assert first['latest'][-1]['submission_id'] == issued[0]
    assert issued[0] not in {row['submission_id'] for row in submission_overview(state, who)['latest']}
    seen = []
    for page in pages(state, who, kind='assignments'):
        assert not page['history']
        paired = {r['assignment_id']: r for r in page['latest']}
        assert paired.keys() == {a['assignment_id'] for a in page['assignments'] if a['has_submission']}
        for item in page['assignments']:
            key = item['assignment_id']
            seen.append(key)
            if key in paired:
                assert item['title_context'] == paired[key]['title_context']
                assert item['title_context'].startswith(f'과제 {keys.index(key) + 2:02d} · ')
                assert key not in item['title_context']
                assert paired[key]['submission_id'] == issued[keys.index(key)]
    assert seen == [TARGET, *keys, 'closed']
    history = [item for page in pages(state, who, kind='history') for item in page['history']]
    assert [item['submission_id'] for item in history] == issued[::-1]
    assert read_records(state, who, {'kind': 'history', 'assignment': 'closed'})['total'] == 0
    with pytest.raises(PlatformNotFound):
        read_records(state, who, {'kind': 'history', 'assignment': 'upcoming'})
    with state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET active=0, ready=0 WHERE assignment_id=?', (keys[0],))
    with pytest.raises(PlatformConflict):
        read_records(state, who, {'kind': 'assignments', 'page': '2', 'version': first['version']})
    assert read_records(state, who, {'kind': 'history'})['total'] == 102


def test_cursor_is_scoped_and_rechecks_visibility_and_credentials(portal, tmp_path):
    web, api, services, _, _ = portal
    state = services[COURSE].state
    who = owner(state)
    token = connect(api, claim(web, COURSE))[1]['access_token']
    history = {'kind': 'history'}
    cursor = read_records(state, who, history)['version']
    assert read_records(state, who, dict(history, page='1', version=cursor))['total'] == 0
    with pytest.raises(ValueError):
        read_records(state, who, dict(history, page='2', version=cursor))
    register_member(state, '20261234', [COURSE])
    stranger = owner(state, '20261234')
    for credential, selection in ((stranger, history), (owner(state, course=OTHER), history),
                                  (who, {'kind': 'assignments'}), (who, dict(history, assignment=TARGET))):
        with pytest.raises(PlatformConflict):
            read_records(state, credential, dict(selection, version=cursor))
    sid = submit(portal, tmp_path, number=1, token=token, score=7, published=True)
    with pytest.raises(PlatformConflict):
        read_records(state, who, dict(history, version=cursor))
    assert sid not in json.dumps(read_records(state, stranger, history))
    initialize_assignment_admin(state)
    with state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET active=0, ready=0 WHERE assignment_id=?', (TARGET,))
        db.execute('INSERT INTO instructor_assignment_deletions VALUES (?,?,?)', (TARGET, COURSE, utc_iso()))
    assert read_records(state, who, history)['history'] == []
    for hidden in (TARGET, 'asn_' + OTHER, 'missing'):
        with pytest.raises(PlatformNotFound):
            read_records(state, who, dict(history, assignment=hidden))
    state.upsert_enrollment(student_id=who.student_id, course_key=COURSE, active=False)
    with pytest.raises(PlatformAccessDenied):
        read_records(state, who, history)


@pytest.mark.parametrize('form', [
    {}, None, {'kind': 'latest'}, {'kind': 'history', 'student': 'other'},
    {'kind': 'assignments', 'assignment': TARGET}, {'kind': 'history', 'page': 1},
    {'kind': 'history', 'page': '0'}, {'kind': 'history', 'page': '2'},
    {'kind': 'history', 'page': '01'}, {'kind': 'history', 'version': 'A' * 64},
    {'kind': 'history', 'assignment': 'a/b'}, {'kind': 'history', 'assignment': ''},
])
def test_invalid_queries_fail_before_a_database_read(form):
    with pytest.raises(ValueError):
        read_records(None, None, form)
