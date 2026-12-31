"""Teachers can end only the temporary Classroom access they just reviewed."""
import pytest

from autograde.google_provider import GoogleProviderError
from test_classroom_reconnect import Teacher, teacher
from test_course_portal import request
from test_instructor_browser_auth import browser_http
from test_instructor_web import WEB, Forms, setup

HUB = '/instructor/google'
END = HUB + '/disconnect'


def _page(teacher):
    status, _, data = request(teacher.server, HUB, cookie=teacher.cookie)
    return status, data.decode()


def _form(html):
    form, = [item for item in Forms(html).forms if item['action'] == END]
    assert set(form['fields']) == {'csrf', 'connection'}
    return form['fields']


def _end(teacher, form, *, origin=WEB):
    return request(teacher.server, END, method='POST', cookie=teacher.cookie, origin=origin, data=form)


@pytest.mark.parametrize('listing', ['normal', 'empty', 'error'])
def test_end_local_connection_does_not_sign_out_or_contact_google(teacher, monkeypatch, listing):
    assert END not in _page(teacher)[1]
    assert teacher.begin('new')()[0] == 200
    if listing == 'empty':
        monkeypatch.setattr(teacher.provider, 'courses', lambda _: [])
    if listing == 'error':
        def error(_):
            raise GoogleProviderError('수업 목록을 읽을 수 없습니다.')
        monkeypatch.setattr(teacher.provider, 'courses', error)
    status, page = _page(teacher)
    assert status == (400 if listing == 'error' else 200)
    assert '한국 시간' in page and 'Classroom 조회 종료' in page
    values = _form(page)
    assert teacher.session['sid'] not in page and values['connection'] not in ('new', teacher.session['csrf'])
    monkeypatch.setattr(teacher.provider, 'courses', lambda _: pytest.fail('unneeded Google API call'))
    status, headers, body = _end(teacher, values)
    assert status == 200 and 'Classroom 조회를 종료했습니다' in body.decode()
    assert 'Set-Cookie' not in headers and teacher.auth.active_session_id(teacher.session['sid'])
    assert teacher.courses() is None
    assert END not in _page(teacher)[1]
    assert _end(teacher, values)[0] == 409


def test_stale_control_does_not_cancel_new_or_pending_connection(teacher):
    assert teacher.begin('old')()[0] == 200
    old = _form(_page(teacher)[1])
    other = teacher.begin('new')
    assert _end(teacher, old)[0] == 409
    assert other()[0] == 200
    assert _end(teacher, old)[0] == 409
    assert teacher.courses()[0]['name'] == 'second'
    assert _end(teacher, _form(_page(teacher)[1]))[0] == 200


def test_disconnect_requires_reviewed_grant_and_current_instructor(browser_http):
    first = Teacher(*browser_http)
    assert first.begin('old')()[0] == 200
    fields = _form(_page(first)[1])
    assert _end(first, fields, origin='https://other.example.test')[0] == 403
    assert _end(first, dict(fields, csrf='old'))[0] == 403
    assert _end(first, dict(fields, sid='ignored'))[0] in (400, 404)
    assert _end(first, dict(fields, connection='unknown'))[0] in (400, 409)
    assert request(first.server, END, cookie=first.cookie)[0] in (404, 405)
    assert first.courses()[0]['name'] == 'first'
    from test_instructor_browser_auth import login
    from test_course_portal import cookie
    status, headers, _ = login(first.server)
    assert status == 303
    second = cookie(headers)
    session = first.auth.session(second.split('=', 1)[1], touch=False)
    response = request(first.server, END, cookie=second, method='POST', origin=WEB,
                       data=dict(fields, csrf=session['csrf']))
    assert response[0] == 409
    assert first.courses()[0]['name'] == 'first'
