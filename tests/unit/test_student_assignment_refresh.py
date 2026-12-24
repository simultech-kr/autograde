"""Refresh a standalone student page without submitting the login or the claim again."""
from html import unescape
import re
from urllib.parse import parse_qsl, urlsplit

import pytest

from test_python_lab_export import COURSE, RELEASE, publish  # noqa: F401
from test_python_lab_sharing import logged_in, permission, published  # noqa: F401


@pytest.mark.parametrize('linked', [True, False])
@pytest.mark.parametrize('browser', [True, False])
def test_student_refresh_follows_published_practice_without_replaying_post(published, logged_in, linked, browser):
    portal, _ = logged_in
    portal.instructor.request = lambda *args: None
    course = f'/courses/{COURSE}'
    link = f'/app/student?course_key={COURSE}&assignment={RELEASE}' if linked else course
    cookie = f'autograde_portal_{COURSE}'
    cookies = {}

    def get(url):
        parts = urlsplit(url)
        return portal.portal_request('GET', parts.path, dict(parse_qsl(parts.query)), cookies)

    entry = get(link)
    cookies[cookie] = entry.headers['Set-Cookie'].split(';')[0].split('=', 1)[1]
    form = dict(csrf=re.search(r'name="csrf" value="([^"]+)"', entry.body)[1],
                student_key='990001', password='student-pass-2026')
    if browser:
        assert '<button name="open_assignments" value="yes">' in entry.body
        form['open_assignments'] = 'yes'
        for invalid in ({'open_assignments': '//example.invalid'}, {'assignment': RELEASE}, {'csrf': 'invalid'}):
            rejected = portal.portal_request('POST', course + '/login', form | invalid, cookies, origin=portal.web_url)
            assert rejected.status >= 400 and 'Location' not in rejected.headers
    initial = portal.portal_request('POST', course + '/login', form, cookies, origin=portal.web_url)
    cookies.clear()
    name, value = initial.headers['Set-Cookie'][-1].split(';')[0].split('=', 1)
    assert name == 'autograde_member'
    cookies[name] = value
    if browser:
        assert initial.status == 303 and initial.headers['Location'] == link
        initial = get(initial.headers['Location'])
    assert initial.status == 200 and 'practice.zip' not in initial.body
    href, = re.findall(r'<a [^>]*data-testid="assignment-refresh" href="([^"]+)"', initial.body)
    refresh = unescape(href)
    assert refresh == link
    permission(published)
    updated = get(refresh)
    assert updated.status == 200 and 'Set-Cookie' not in updated.headers
    assert f'action="{course}/assignments/{RELEASE}/practice.zip"' in updated.body
    assert 'name="password"' not in updated.body and '<code>AK1-' not in updated.body
    assert ('<form data-assignment-picker' in updated.body) is not linked
    claim_csrf = r'action="[^"]+/claims"><input type="hidden" name="csrf" value="([^"]+)"'
    assert re.search(claim_csrf, initial.body)[1] == re.search(claim_csrf, updated.body)[1]
    permission(published, False)
    assert 'practice.zip' not in get(refresh).body
    portal.members.sessions.clear()
    expired = get(refresh)
    assert 'name="password"' in expired.body and 'practice.zip' not in expired.body
