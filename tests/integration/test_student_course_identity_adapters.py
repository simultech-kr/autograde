"""Personal account login preserves score and optional-consent boundaries."""
from dataclasses import replace
import json

import pytest

from autograde.platform_state import PlatformAccessDenied
from autograde.student_privacy import POLICY_VERSION
from test_course_portal import portal
from test_student_browser_sessions import CookieBrowser
from test_student_gradebook_http import prepare as prepare_gradebook


COURSE = 'come3105'
KEY = '20260001'


def json_response(browser, path, *, data=None):
    status, headers, body = browser.request(path, data=data)
    assert headers['Content-Type'].startswith('application/json'), body
    assert headers['Cache-Control'] == 'no-store'
    return status, json.loads(body)


def course_browser(portal):
    browser = CookieBrowser(portal[0])
    status, boot = json_response(browser, '/student/api/bootstrap')
    assert status == 200
    status, logged = json_response(browser, '/student/api/login', data={
        'csrf': boot['result']['csrf'], 'student_key': KEY, 'password': 'student-pass-2026'})
    assert status == 200, logged
    assert logged['result']['student'] == {'student_key': KEY, 'verified': True}
    return browser


def verifier(portal):
    return KEY, portal[3].members.store.account(KEY)['password_hash']


def proof(portal):
    return portal[2][COURSE].state.get_student_password_credential(student_key=KEY, course_key=COURSE)


def private_counts(portal):
    with portal[2][COURSE].state._connection() as db:
        return tuple(db.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0]
                     for name in ('student_accounts', 'student_privacy_consents', 'student_privacy_events'))


def test_member_overview_filters_allowed_courses_without_creating_consent(portal):
    privacy = portal[3].privacy
    result = privacy.overview(verifier(portal), allowed_courses={COURSE})
    assert [row['course_key'] for row in result['consents']] == [COURSE]
    assert result['student_key'] == KEY
    assert result['consents'][0]['decision'] == 'unanswered'
    assert result['consents'][0]['course_name']
    assert 'password' not in json.dumps(result)
    assert privacy.overview(verifier(portal), allowed_courses=set())['consents'] == []
    assert private_counts(portal) == (1, 0, 0)


@pytest.mark.parametrize('change', ['password', 'enrollment', 'student', 'course', 'lock'])
def test_course_privacy_projection_rechecks_proof_inside_its_snapshot(portal, change):
    old = proof(portal)
    identity = verifier(portal)
    state = portal[2][COURSE].state
    with state._write() as db:
        if change == 'password':
            db.execute("UPDATE platform_student_passwords SET password_hash='replaced' WHERE enrollment_id=?", (old.enrollment_id,))
        elif change == 'enrollment':
            db.execute('UPDATE platform_enrollments SET active=0 WHERE id=?', (old.enrollment_id,))
        elif change == 'student':
            db.execute('UPDATE platform_students SET active=0 WHERE id=?', (old.student_id,))
        elif change == 'course':
            db.execute("UPDATE admin_courses SET status='preparation' WHERE course_key=?", (COURSE,))
        else:
            db.execute("UPDATE platform_student_passwords SET locked_until='2099-01-01T00:00:00Z' WHERE enrollment_id=?", (old.enrollment_id,))
    with pytest.raises(PlatformAccessDenied):
        portal[3].privacy.snapshot(old, member_verifier=identity)
    assert private_counts(portal) == (1, 0, 0)


def test_course_privacy_snapshot_rejects_mismatched_verifier_or_student(portal):
    credential = proof(portal)
    identity = verifier(portal)
    privacy = portal[3].privacy
    with pytest.raises(PlatformAccessDenied):
        privacy.snapshot(replace(credential, student_key='20260002'), member_verifier=identity)
    for forged in (('20260002', identity[1]), (KEY, 'stale')):
        with pytest.raises(PlatformAccessDenied):
            privacy.snapshot(credential, member_verifier=forged)
        with pytest.raises(PlatformAccessDenied):
            privacy.overview(forged, allowed_courses={COURSE})
    assert private_counts(portal) == (1, 0, 0)


def test_member_reads_only_own_gradebook_and_manages_per_course_privacy(portal):
    prepare_gradebook(portal)
    browser = course_browser(portal)
    status, data = json_response(browser, f'/student/api/course/{COURSE}')
    assert status == 200
    assert [item['value'] for item in data['result']['gradebook']['items']] == [0, None, 9.5, '<img src=x onerror=alert(1)>']
    assert '20260002' not in json.dumps(data) and 'ONLY-OTHER-STUDENT' not in json.dumps(data)
    status, _, page = browser.request(f'/courses/{COURSE}/results')
    assert status == 200 and b'&lt;img src=x' in page and b'ONLY-OTHER-STUDENT' not in page
    status, overview = json_response(browser, '/student/api/privacy')
    assert status == 200
    assert {row['course_key'] for row in overview['result']['consents']} == {COURSE, 'come2201'}
    assert private_counts(portal) == (1, 0, 0)
    # Dismissing a reminder does not record a choice.
    assert json_response(browser, '/student/api/privacy/dismiss', data={
        'csrf': overview['result']['csrf'], 'policy_version': POLICY_VERSION})[0] == 200
    assert private_counts(portal) == (1, 0, 0)
    status, own = json_response(browser, f'/student/api/course/{COURSE}/privacy')
    assert status == 200 and own['result']['prompt_dismissed']
    status, choice = json_response(browser, f'/student/api/course/{COURSE}/privacy', data={
        'csrf': overview['result']['csrf'], 'policy_version': POLICY_VERSION,
        'decision': 'declined', 'revision': str(own['result']['revision'])})
    assert status == 200 and choice['result']['decision'] == 'declined'
    status, other = json_response(browser, '/student/api/course/come2201/privacy')
    assert status == 200 and other['result']['decision'] == 'unanswered'
    assert private_counts(portal) == (1, 1, 1)


def test_course_gradebook_revocation_during_projection_is_rechecked(portal, monkeypatch):
    prepare_gradebook(portal)
    browser = course_browser(portal)
    gradebook = portal[3].gradebook
    original = gradebook.student_view

    def revoke(*args, **kwargs):
        with portal[2][COURSE].state._write() as db:
            db.execute('UPDATE student_accounts SET active=0 WHERE student_key=?', (KEY,))
        return original(*args, **kwargs)

    monkeypatch.setattr(gradebook, 'student_view', revoke)
    status, payload = json_response(browser, f'/student/api/course/{COURSE}')
    assert status in {401, 403}
    assert 'gradebook' not in json.dumps(payload) and '9.5' not in json.dumps(payload)


def test_course_privacy_revocation_between_session_and_overview_returns_no_choices(portal, monkeypatch):
    browser = course_browser(portal)
    original = portal[3].privacy.overview

    def revoke(*args, **kwargs):
        with portal[2][COURSE].state._write() as db:
            db.execute('UPDATE student_accounts SET active=0 WHERE student_key=?', (KEY,))
        return original(*args, **kwargs)

    monkeypatch.setattr(portal[3].privacy, 'overview', revoke)
    status, payload = json_response(browser, '/student/api/privacy')
    assert status == 401 and 'consents' not in json.dumps(payload)
    assert private_counts(portal) == (1, 0, 0)
