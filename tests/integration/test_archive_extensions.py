"""Prevent an otherwise valid archive from silently ending a personal extension."""
from datetime import timedelta
import time
from urllib.parse import urlencode

import pytest

from autograde.domain import utc_iso
from autograde.platform_state import PlatformConflict
from test_instructor_assignment_bulk import APPLY, PREVIEW, selections, ticket
from test_instructor_student_deadlines import AID, DETAIL, KEY, PATH, fields, later, prepare
from test_instructor_upload_http import download, http_setup, send
from test_instructor_ux import release
from test_instructor_web import AUTH, BASE, Browser, Forms, setup

ARCHIVE = DETAIL + '/archive'


def reviewed(body):
    form, = [item for item in Forms(body).forms if item['action'] == ARCHIVE]
    return form['fields']


def extend(browser, days, key='00123'):
    due = later(days)
    result = browser.post(PATH, **fields(student_key=key, due_at=due.strftime('%Y-%m-%dT%H:%M')))
    assert result.status == 303
    return due


@pytest.mark.parametrize('origin', ['web', 'cli'])
def test_http_single_archive_requires_review_of_open_extension(http_setup, origin):
    server, browser, state, _, _, admin = http_setup
    _, draft = prepare(http_setup[1:], origin)
    old = reviewed(browser.get(DETAIL).body)
    assert 'extension_review' not in old
    extend(browser, 3)
    due = extend(browser, 4)
    # A stale form from before any extension, and direct service calls.
    assert browser.post(ARCHIVE, confirm='yes').status == 409
    with pytest.raises(PlatformConflict, match='개인 마감'):
        admin.archive_release(KEY, AID)
    assert browser.post(DETAIL+'/hide', confirm='yes').status == 409
    for path in [DETAIL] + ([BASE+'/drafts/'+draft['draft_id']] if draft else []):
        status, headers, data = download(server, path, browser=browser)
        assert status == 200 and headers['Cache-Control'] == 'no-store'
        html = data.decode()
        assert '개인 마감 남음 · 1명' in html and due.strftime('%Y-%m-%d %H:%M') in html
        assert 'name="confirm_extensions"' in html and 'extension_review' in reviewed(html)
        assert '00123' not in html and '장비 &lt;점검&gt;' not in html
    post = dict(reviewed(html), confirm='yes')
    def submit():
        return send(server, ARCHIVE, urlencode(post).encode(), 'application/x-www-form-urlencoded', browser=browser)
    assert submit()[0] == 400 and state.get_bundle_assignment(AID).active
    post['confirm_extensions'] = 'yes'
    assert submit()[0] == 303 and not state.get_bundle_assignment(AID).active
    assert admin.archive_impact(KEY, AID) is None


@pytest.mark.parametrize('action', ['single', 'batch'])
def test_new_grant_invalidates_even_unchanged_latest_and_count(setup, action):
    browser, state, _, _, admin = setup
    prepare(setup)
    release(state, assignment_id='unaffected')
    extend(browser, 9)
    extend(browser, 4, '00456')
    impact = admin.archive_impact(KEY, AID)
    if action == 'single':
        target = ARCHIVE
        form = dict(extension_review=reviewed(browser.get(DETAIL).body)['extension_review'])
    else:
        target = APPLY
        form = dict(ticket=ticket(browser.post(PREVIEW, action='archive', **selections(AID,'unaffected'))))
    extend(browser, 6, '00456')
    current = admin.archive_impact(KEY, AID)
    assert current['count'] == impact['count'] == 2 and current['latest'] == impact['latest']
    assert current['revision'] != impact['revision']
    assert browser.post(target, **form, confirm='yes', confirm_extensions='yes').status == 409
    assert all(state.get_bundle_assignment(item).active for item in (AID,'unaffected'))


def test_first_extension_after_batch_preview_stops_all_until_reconfirmed(http_setup):
    server, browser, state, _, _, admin = http_setup
    prepare(http_setup[1:])
    release(state, assignment_id='unaffected')
    ids = [AID, 'unaffected']
    old = ticket(browser.post(PREVIEW, action='archive', **selections(*ids)))
    extend(browser, 5)
    assert browser.post(APPLY, ticket=old, confirm='yes', confirm_extensions='yes').status == 409
    preview = browser.post(PREVIEW, action='archive', **selections(*ids))
    assert '개인 마감 남음 · 1명' in preview.body and '개인 마감이 남아 있습니다' in preview.body
    assert '장비 &lt;점검&gt;' not in preview.body and '00123' not in preview.body
    current = ticket(preview)
    assert browser.post(APPLY, ticket=current, confirm='yes').status == 409
    proof = admin.preview_release_batch(KEY, 'archive', ids)
    with pytest.raises(PlatformConflict):
        admin.apply_release_batch(KEY, 'archive', ids, proof['fingerprint'], confirm_extensions='yes')
    assert all(state.get_bundle_assignment(item).active for item in ids)
    form = dict(ticket=current, csrf=browser.csrf, confirm='yes', confirm_extensions='yes')
    status, _, _ = send(server, APPLY, urlencode(form).encode(), 'application/x-www-form-urlencoded', browser=browser)
    assert status == 200
    assert all(not state.get_bundle_assignment(item).active for item in ids)


def test_review_session_assignment_and_expiry(setup, monkeypatch):
    browser, state, *_ = setup
    prepare(setup)
    release(state, assignment_id='unaffected')
    extend(browser, 4)
    token = reviewed(browser.get(DETAIL).body)['extension_review']
    post = dict(confirm_extensions='yes', extension_review=token, confirm='yes')
    other = Browser(browser.web)
    other.get(DETAIL)
    assert other.post(ARCHIVE, **post).status == 400
    assert browser.post(ARCHIVE.replace(AID, 'unaffected'), **post).status == 400
    for invalid in ('', 'x'+token, 'a.한', 'x'*5000):
        assert browser.post(ARCHIVE, **dict(post, extension_review=invalid)).status == 400
    expired = time.time() + 601
    monkeypatch.setattr('autograde.platform_auth.time.time', lambda: expired)
    assert browser.post(ARCHIVE, **post).status == 400
    assert all(state.get_bundle_assignment(item).active for item in (AID,'unaffected'))


def test_catalog_after_group_deadline_and_at_personal_cutoff(setup, monkeypatch):
    browser, state, _, _, admin = setup
    prepare(setup)
    due = extend(browser, 4)
    now = utc_iso(due - timedelta(microseconds=1))
    monkeypatch.setattr('autograde.instructor_assignment_catalog.utc_iso', lambda: now)
    monkeypatch.setattr('autograde.assignment_admin.utc_iso', lambda: now)
    listing = browser.web.request('GET', BASE+'/assignments', {'visibility':'closed'}, browser.cookies, authorization=AUTH)
    assert '공개 · 분반 마감' in listing.body and '개인 마감 남음 · 1명' in listing.body and PATH in listing.body
    assert '공개 · 분반 마감' in browser.get(DETAIL).body
    assert '00123' not in listing.body and '장비 &lt;점검&gt;' not in listing.body
    assert admin.archive_impact(KEY, AID)['count'] == 1
    assert 'extensions' not in browser.web.catalog.get_release(KEY, AID)
    board = browser.web.request('GET', BASE, {'view':'board'}, browser.cookies, authorization=AUTH)
    assert board.status == 200 and 'data-course-board' in board.body
    assert '개인 마감 남음' not in board.body and due.strftime('%Y-%m-%d %H:%M') not in board.body
    now = utc_iso(due)
    assert admin.archive_impact(KEY, AID) is None
    assert '개인 마감 남음' not in browser.get(BASE+'/assignments').body
    assert browser.post(ARCHIVE, confirm='yes').status == 303


def test_archived_course_keeps_cli_detail_readable_without_an_archive_offer(setup):
    browser, _, courses, _, _ = setup
    prepare(setup, 'cli')
    extend(browser, 4)
    courses.set_status(KEY, 'archived')
    page = browser.get(DETAIL)
    assert page.status == 200 and '보관된 수업' in page.body
    assert '개인 마감 남음' not in page.body and 'extension_review' not in page.body


def test_inactive_enrollment_and_later_class_deadline_supersede_grant(setup):
    browser, state, _, students, admin = setup
    prepare(setup)
    extend(browser, 4)
    extend(browser, 5, '00456')
    assert admin.archive_impact(KEY, AID)['count'] == 2
    students.set_active(KEY, '00456', False, reason='학적 변경')
    assert admin.archive_impact(KEY, AID)['count'] == 1
    change = fields(due_at=later(6).strftime('%Y-%m-%dT%H:%M'))
    del change['student_key']
    assert browser.post(DETAIL+'/extend', **change).status == 303
    assert admin.archive_impact(KEY, AID) is None
    assert browser.post(ARCHIVE, confirm='yes').status == 303
