"""The admin control, OAuth boundary and student portal use the same live selection."""
import json
from urllib.parse import urlsplit

from autograde.google_auth_web import LOGIN
from autograde.institution_plugins import InstitutionPlugins
from autograde.platform_portal import CoursePortal
from test_course_portal import WEB, API, request, cookie, serving
from test_google_login import Provider, callback, start
from test_instructor_web import AUTH, Forms, setup


ADMIN = '/instructor/admin/plugins'
HUB = '/instructor/google'


def apply(ask, **choices):
    def fields(body):
        return next(form['fields'] for form in Forms(body.decode()).forms if form['action'] == ADMIN)
    status, _, body = ask(ADMIN)
    assert status == 200
    data = fields(body)
    for name in ('classroom', 'google_login'):
        data.pop(name, None)
    status, _, body = ask(ADMIN, {**data, **choices})
    assert status == 200, body
    status, headers, body = ask(ADMIN, {**fields(body), 'confirm':'yes'})
    assert status == 303 and headers['Location'] == ADMIN, body


def test_live_transitions_on_both_portals_and_oauth_across_settings_changes(setup):
    browser, state, courses, *_ = setup
    provider = Provider()
    policy = InstitutionPlugins(state, institution_id='school-a', configured=True)
    portal = CoursePortal({}, b'w'*32, WEB, API, courses=courses, instructor=browser.web,
                          google_provider=provider, plugins=policy)
    instructor = '; '.join(f'{k}={v}' for k, v in browser.cookies.items())
    with serving(portal, WEB) as web:
        def ask(path, data=None):
            return request(web, path, method='GET' if data is None else 'POST', cookie=instructor,
                           data=data, origin=WEB, authorization=AUTH)

        def check(login, classroom):
            assert (HUB.encode() in ask('/instructor/admin')[2]) == classroom
            assert (HUB.encode() in ask('/instructor')[2]) == classroom
            assert ask(HUB)[0] == (200 if classroom else 403)
            guest = json.loads(request(web, '/student/api/bootstrap')[2])['result']
            assert bool(guest.get('google_login_enabled')) == login
            assert bool(guest.get('google_classroom_enabled')) == (login and classroom)
            assert (LOGIN.encode() in request(web, '/student/login')[2]) == login
            assert request(web, LOGIN)[0] == (303 if login else 403)

        check(False, False)
        assert ask(HUB+'/connect', {'csrf':browser.csrf})[0] == 403
        apply(ask, google_login='yes')
        check(True, False)
        flow, state_id = start(web)
        apply(ask, classroom='yes')
        check(False, True)
        # The student flow must remain invalid after turning login back on.
        apply(ask, google_login='yes', classroom='yes')
        check(True, True)
        assert request(web, callback(state_id,code='valid/temporary'), cookie=flow)[0] == 403
        assert not provider.exchanges
        status, headers, _ = ask(HUB+'/connect', {'csrf':browser.csrf})
        assert status == 303 and urlsplit(headers['Location']).hostname == 'accounts.google.com'
        teacher_callback = callback(provider.params['state'], code='valid/temporary')
        assert request(web, teacher_callback, cookie=cookie(headers))[0] == 200
        assert '컴퓨터공학'.encode() in ask(HUB)[2]
        apply(ask, classroom='yes')
        assert '컴퓨터공학'.encode() in ask(HUB)[2]
        apply(ask)
        apply(ask, classroom='yes')
        assert '컴퓨터공학'.encode() not in ask(HUB)[2]
        # Re-enabling a plugin cannot restore a previous grant or pending flow.
        status, headers, _ = ask(HUB+'/connect', {'csrf':browser.csrf})
        assert status == 303
        pending = callback(provider.params['state'], code='valid/temporary')
        apply(ask)
        assert request(web, pending, cookie=cookie(headers))[0] == 403
        assert provider.exchanges == ['valid/temporary']
        check(False, False)


def test_pilot_process_retains_admin_choices_after_restart(tmp_path):
    """Use the real launcher with an offline synthetic Web client, never follow external redirects."""
    import base64
    from contextlib import closing
    import http.client
    from pathlib import Path
    import socket
    import subprocess
    import sys
    import time
    from urllib.parse import urlencode
    import pytest
    pytest.importorskip('google.auth.transport.requests')

    config = tmp_path / 'portal.csv'
    client = tmp_path / 'google-oauth.local.json'
    for boot in (1, 2):
        with socket.socket() as api, socket.socket() as web:
            for sock in (api, web):
                sock.bind(('127.0.0.1', 0))
            api_port, port = api.getsockname()[1], web.getsockname()[1]
        origin = f'http://127.0.0.1:{port}'
        config.write_text('key,value\ninstitution_id,synthetic-school\ncourse_key,come2201\n'
            'data_root,state\nlisten,127.0.0.1\ninstructor_assignment_web_enabled,true\n'
            'google_client_enabled,true\nseed_pilot_courses,true\n'
            f'public_base_url,http://127.0.0.1:{api_port}\nport,{api_port}\n'
            f'web_public_base_url,{origin}\nweb_port,{port}\n')
        client.write_text(json.dumps({'web': {'client_id':'offline', 'client_secret':'synthetic-sentinel',
                                             'redirect_uris':[origin+'/auth/google/callback']}}))
        client.chmod(0o600)
        process = subprocess.Popen([sys.executable,'-m','autograde.pilot_portal_cli','--config',str(config)],
            cwd=Path(__file__).resolve().parents[2], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 12
            while True:
                assert process.poll() is None, process.communicate()
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=.2):
                        break
                except OSError:
                    assert time.monotonic() < deadline
                    time.sleep(.05)
            token = (tmp_path / 'state/platform-instructor-token').read_text().strip()
            authorization = 'Basic ' + base64.b64encode(('instructor:'+token).encode()).decode()
            session_cookie = ''

            def ask(path, data=None):
                nonlocal session_cookie
                headers = {}
                if path.startswith('/instructor'):
                    headers.update(Authorization=authorization, Cookie=session_cookie)
                if data is not None:
                    headers.update({'Content-Type':'application/x-www-form-urlencoded', 'Origin':origin})
                with closing(http.client.HTTPConnection('127.0.0.1',port,timeout=5)) as connection:
                    connection.request('GET' if data is None else 'POST', path,
                                       None if data is None else urlencode(data), headers)
                    res = connection.getresponse()
                    body = res.read()
                    if res.getheader('Set-Cookie') and path.startswith('/instructor'):
                        session_cookie = res.getheader('Set-Cookie').partition(';')[0]
                    return res.status,dict(res.getheaders()),body

            assert b'synthetic-school' in ask(ADMIN)[2]
            if boot == 1:
                assert ask(LOGIN)[0] == 403
                apply(ask,google_login='yes')
            assert json.loads(ask('/student/api/bootstrap')[2])['result']['google_login_enabled']
            assert ask(HUB)[0] == 403
            status, headers, body = ask(LOGIN)
            assert status == 303 and urlsplit(headers['Location']).hostname == 'accounts.google.com'
            assert 'synthetic-sentinel' not in str(headers) and b'synthetic-sentinel' not in body
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                output, errors = process.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise
            assert b'synthetic-sentinel' not in output + errors
