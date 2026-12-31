"""Student projections and web work share one authenticated, per-release deadline."""
from datetime import datetime
import json

import pytest

from autograde import platform_portal, platform_state, python_lab_sharing, python_web_policy
from autograde import student_deadlines, student_portal_data, student_records
from autograde.assignment_choice import due_label
from autograde.platform_state import PlatformConflict, PlatformPublicationPending, utc_iso
from autograde.student_portal_view import deadline
from test_lab_reports import call as report, configure, result, save
from test_python_practice_draft_unit import call as draft
from test_python_web_submission import (COURSE, COURSE_PATH, DETAIL, KEY, RELEASE, SOURCE, WEB,
    classroom, enabled, practice, publish,  # noqa: F401
    deny_restore, encode, form, grade, login, read, restore_form, submit)


COMMON = utc_iso('2099-01-01T00:00:00Z')
INDIVIDUAL = utc_iso('2099-02-01T14:30:00Z')
OTHER = '990002'
REASON = 'Private accommodation note'


def extend(room, due=INDIVIDUAL):
    return student_deadlines.extend(room.admin.state, course_key=COURSE, assignment_id=RELEASE,
                                    student_key=KEY, due_at=due, reason=REASON, actor='test-instructor')


def at(room, patch, instant):
    # Keep account sessions on their actual clock. Exercise both the portal
    # projection and the final transaction with the same effective instant.
    for module in (platform_portal, platform_state, student_portal_data, python_lab_sharing, python_web_policy):
        patch.setattr(module, 'utc_iso', lambda value=None: utc_iso(value or instant))
    patch.setattr(room.service, '_now', lambda: datetime.fromisoformat(instant))


def credential(room):
    return room.portal._session(COURSE, room.cookies)[1].credential


def test_assignment_card_portal_claim_and_paging_show_only_my_deadline(enabled):
    room, state = enabled, enabled.admin.state
    me = credential(room)
    mine = room.cookies
    before = student_records.read_records(state, me, {'kind': 'assignments'})
    history = student_records.read_records(state, me, {'kind': 'history', 'assignment': RELEASE})
    extend(room)
    for page in (before, history):
        with pytest.raises(PlatformConflict):
            student_records.confirm_records(state, me, page)
    for path in (COURSE_PATH, DETAIL):
        page = read(room, path)
        assert page['overview']['assignments'][0]['due_at'] == INDIVIDUAL
        assert REASON not in json.dumps(page) and 'test-instructor' not in json.dumps(page)
    assert state.get_bundle_assignment(RELEASE).due_at == COMMON
    room.cookies = login(room.portal, key=OTHER)
    assert read(room)['overview']['assignments'][0]['due_at'] == COMMON
    assert student_portal_data.claim_choices(state, credential(room), COMMON) == []
    room.cookies = mine
    assert student_portal_data.claim_choices(state, me, COMMON)[0]['due_at'] == INDIVIDUAL
    assert not student_portal_data.claim_choices(state, me, INDIVIDUAL)
    base = '/courses/' + COURSE
    for page in (base, base + '/portal'):
        html = room.portal.portal_request('GET', page, {}, mine)
        assert html.status == 200 and deadline(INDIVIDUAL) in html.body
        assert deadline(COMMON) not in html.body and REASON not in html.body
    session = room.portal._session(COURSE, mine)[1]
    claim = room.portal.portal_request('POST', base + '/claims',
        {'csrf': session.claim_csrf, 'assignment_id': RELEASE}, mine, WEB)
    assert claim.status == 200 and due_label(INDIVIDUAL) in claim.body
    assert due_label(COMMON) not in claim.body and REASON not in claim.body


def test_personal_sorting_and_same_title_context_in_limited_lists(enabled, monkeypatch):
    room, state = enabled, enabled.admin.state
    original = state.get_bundle_assignment(RELEASE)
    fields = ('title', 'starter_path', 'starter_digest', 'starter_size_bytes', 'assessment_path',
              'assessment_digest', 'runner_image', 'environment_package', 'rubric_version', 'max_score', 'result_policy')
    state.register_bundle_assignment_release(course_key=COURSE, assignment_id='sibling', assignment_key='other',
        release_id='v2', due_at='2099-01-15T00:00:00Z', ready=True, **{k: getattr(original, k) for k in fields})
    assert read(room, COURSE_PATH)['overview']['assignments'][0]['assignment_id'] == RELEASE
    extend(room)
    assert read(room, COURSE_PATH)['overview']['assignments'][0]['assignment_id'] == 'sibling'
    sid = submit(room, form(room)).body['result']['submission_id']
    at(room, monkeypatch, COMMON)
    total, rows = student_portal_data.upcoming_claims(state, credential(room), COMMON)
    assert total == 2 and [x['assignment_id'] for x in rows] == ['sibling', RELEASE]
    overview = student_portal_data.submission_overview(state, credential(room), limit=1)
    assert overview['assignments'][0]['assignment_id'] == 'sibling'
    assert overview['latest'][0]['submission_id'] == sid
    assert due_label(INDIVIDUAL) in overview['latest'][0]['title_context']
    assert due_label(INDIVIDUAL) in read(room)['overview']['assignments'][0]['title_context']
    history = student_records.read_records(state, credential(room), {'kind': 'history'})
    assert due_label(INDIVIDUAL) in history['history'][0]['title_context']
    extend(room, due='2099-03-01T00:00:00Z')
    with pytest.raises(PlatformConflict):
        student_records.confirm_records(state, credential(room), history)


def test_practice_draft_zip_report_and_form_close_at_personal_cutoff(practice, monkeypatch):
    room = practice
    configure(room)
    mine = room.cookies
    room.csrf = read(room)['csrf']
    old = form(room)
    token = result(draft(room, 'save', 'none'))['practice_draft']['version']
    extend(room)
    assert submit(room, old).status == 409
    at(room, monkeypatch, COMMON)
    fields = form(room)
    assert fields['revision'] != old['revision']
    assert result(draft(room, 'restore', token))['source'] == encode(SOURCE)
    assert submit(room, {'csrf': room.csrf}, path=DETAIL + '/practice.zip').status == 200
    loaded = result(report(room))
    assert loaded['editable']
    saved = result(save(room, loaded['blocks']))
    receipt = submit(room, fields)
    assert receipt.status == 202, receipt.body
    assert room.admin.state.get_bundle_receipt(receipt.body['result']['submission_id']).due_at == INDIVIDUAL
    # The same assignment remains closed for a classmate.
    room.cookies = login(room.portal, key=OTHER)
    page = read(room)
    assert 'practice_zip' not in page['overview']['assignments'][0]
    assert 'web_submission_revision' not in page['overview']['assignments'][0]
    assert submit(room, {'csrf': page['csrf']}, path=DETAIL + '/practice.zip').status == 404
    assert not result(report(room, csrf=page['csrf']))['editable']
    room.cookies = mine
    at(room, monkeypatch, INDIVIDUAL)
    assert not result(report(room))['editable']
    assert result(report(room))['head'] == saved['head']
    assert save(room, loaded['blocks'], saved['head']).status == 403
    assert submit(room, fields | {'request_id': 'b' * 32}).status == 409
    assert submit(room, {'csrf': room.csrf}, path=DETAIL + '/practice.zip').status == 404


def test_restoration_uses_receipt_deadline_and_current_personal_permission(practice):
    room = practice
    extend(room)
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid)
    stale = restore_form(room, sid)
    assert read(room)['overview']['assignments'][0]['web_restore_available']
    assert result(submit(room, stale))['source'] == encode(SOURCE)
    extend(room, due='2099-03-01T00:00:00Z')
    assert room.admin.state.get_bundle_receipt(sid).due_at == INDIVIDUAL
    deny_restore(room, stale)
    assert result(submit(room, restore_form(room, sid)))['source'] == encode(SOURCE)


@pytest.mark.parametrize('classroom', ['after_deadline'], indirect=True)
def test_results_and_report_evidence_wait_for_each_students_deadline(practice, monkeypatch):
    room, state = practice, practice.admin.state
    configure(room)
    room.csrf = read(room)['csrf']
    mine = room.cookies
    sid = submit(room, form(room)).body['result']['submission_id']
    grade(room, sid, publish=False)
    room.cookies = login(room.portal, key=OTHER)
    other = submit(room, form(room)).body['result']['submission_id']
    grade(room, other, publish=False)
    extend(room)
    at(room, monkeypatch, COMMON)
    state.publish_bundle_result(other, at=COMMON)
    assert read(room)['overview']['latest'][0]['score'] == 3
    room.cookies = mine
    with pytest.raises(PlatformPublicationPending):
        state.publish_bundle_result(sid, at=COMMON)
    waiting = read(room)['overview']['latest'][0]
    assert waiting['score'] is None and waiting['publication_wait'] == 'after_deadline'
    assert result(report(room))['submissions'][0]['score'] is None
    at(room, monkeypatch, INDIVIDUAL)
    state.publish_bundle_result(sid, at=INDIVIDUAL)
    assert read(room)['overview']['latest'][0]['score'] == 3
    assert result(report(room))['submissions'][0]['score'] == 3


def test_changed_deadline_during_result_refresh_drops_the_stale_card(enabled, monkeypatch):
    room = enabled
    original = room.portal._confirm_student_session

    def change(*args):
        original(*args)
        extend(room)

    with monkeypatch.context() as patch:
        patch.setattr(room.portal, '_confirm_student_session', change)
        response = room.portal.portal_request('GET', DETAIL, {}, room.cookies)
        assert response.status == 404 and 'result' not in response.body
    assert read(room)['overview']['assignments'][0]['due_at'] == INDIVIDUAL
