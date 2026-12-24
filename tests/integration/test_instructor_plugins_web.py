"""Real instructor CSRF, permission, signed previews and institution settings."""
from dataclasses import replace

import pytest

from autograde.institution_plugins import InstitutionPlugins
from autograde.platform_state import PlatformStateStore
from test_course_portal import request
from test_instructor_browser_auth import browser_http
from test_instructor_personal_auth import basic, get, personal, post, PASSWORD
from test_instructor_rubric import catalog_setup
from test_instructor_web import BASE, WEB, Browser, Forms, setup
from test_operations_browser import operations_http


PATH = '/instructor/admin/plugins'


def fields(body):
    return next(form['fields'] for form in Forms(body).forms if form['action'] == PATH)


def preview(browser, **choices):
    data = fields(browser.get(PATH).body)
    data.pop('csrf')
    return browser.post(PATH, **data, **choices)


def confirm(browser, page, **extra):
    data = fields(page.body)
    data.pop('csrf')
    return browser.post(PATH, **{**data, 'confirm': 'yes', **extra})


@pytest.fixture
def installation(setup):
    browser, state, *_ = setup
    browser.web.plugins = InstitutionPlugins(state, institution_id='campus-a', configured=True)
    return browser, browser.web.plugins


def test_admin_settings_navigation_and_independent_choices(installation):
    browser, store = installation
    assert PATH in browser.get('/instructor/admin').body
    page = browser.get(PATH)
    assert page.status == 200 and '기관 campus-a' in page.body and '최초 설치' in page.body
    assert 'href="/instructor/admin"' in page.body
    for control in ['google_login', 'classroom']:
        assert f'aria-labelledby="choice-{control}"' in page.body
        assert f'aria-describedby="help-{control}"' in page.body
    for rev, (login, classroom) in enumerate([(True, False), (True, True), (False, True), (False, False)]):
        choices = {k: 'yes' for k, enabled in [('google_login', login), ('classroom', classroom)] if enabled}
        check = preview(browser, **choices)
        assert check.status == 200 and '변경 후 사용 방식' in check.body
        if rev == 2:
            assert '대체 접속 방법' in check.body and '포털 계정으로 로그인합니다.' in check.body
        if rev == 3:
            assert '기존 분반 연결과 수강 기록은 유지됩니다.' in check.body
        assert store.snapshot().revision == rev
        saved = confirm(browser, check)
        assert saved.status == 303 and saved.headers['Location'] == PATH
        state = store.snapshot()
        assert (state.google_login, state.classroom) == (login, classroom)
        assert state.revision == rev + 1 and state.history[0]['actor'] == 'shared_operator'
        assert confirm(browser, check).status == 409
    assert '공유 운영자' in browser.get(PATH).body
    assert '변경된 항목이 없습니다.' in preview(browser).body
    assert store.snapshot().revision == 4


def test_preview_bound_to_session_institution_form_and_revision(installation, tmp_path):
    browser, store = installation
    check = preview(browser, google_login='yes')
    assert confirm(browser, check, google_login='yes').status == 400
    assert confirm(browser, check, confirm='no').status == 400
    assert confirm(browser, check, preview='한글').status == 400
    assert confirm(browser, check, preview=fields(check.body)['preview'] + 'x').status == 400
    assert preview(browser, google_login='true').status == 400
    assert preview(browser, institution_id='campus-b').status == 400
    second = Browser(browser.web)
    second.get(PATH)
    assert confirm(second, check).status == 403
    assert store.snapshot().revision == 0
    browser.web.plugins = other = InstitutionPlugins(PlatformStateStore(tmp_path / 'second.sqlite'),
                                                     institution_id='campus-b', configured=True)
    assert confirm(browser, check).status == 403
    assert other.snapshot().revision == 0
    browser.web.plugins = store
    assert confirm(second, preview(second, classroom='yes')).status == 303
    assert confirm(browser, check).status == 409
    assert browser.post(PATH, stage='preview', revision='0', google_login='yes').status == 409
    assert store.snapshot().classroom and not store.snapshot().google_login


def test_unconfigured_client_explains_setup_and_only_allows_turning_off(setup):
    browser, state, *_ = setup
    store = browser.web.plugins = InstitutionPlugins(state, configured=False, default_login=True)
    page = browser.get(PATH)
    assert 'google_client_enabled,true' in page.body and 'google-oauth.local.json' in page.body
    assert '설정 대기' in page.body and 'name="classroom" value="yes" disabled' in page.body
    assert preview(browser, classroom='yes').status == 400
    assert store.snapshot().google_login and not store.flags().google_login
    assert confirm(browser, preview(browser)).status == 303
    assert not store.snapshot().google_login
    assert '변경 내용 확인</button>' not in browser.get(PATH).body
    assert preview(browser, google_login='yes').status == 400


def test_only_site_admin_may_view_or_change_institution_plugins(personal):
    web, identities, _ = personal
    web.plugins = InstitutionPlugins(web.students.state, configured=True)
    identities.create('assistant', '읽기 전용', 'assistant', PASSWORD)
    identities.set_grant('assistant', 'come2201', allowed=True)
    for name in ['teacher', 'assistant']:
        auth = basic(name)
        assert PATH not in get(web, '/instructor/admin', auth=auth)[0].body
        assert get(web, PATH, auth=auth)[0].status == 403
    home, cookies = get(web, BASE + '/rubrics/new')
    assert post(web, PATH, home, cookies, stage='preview', revision='0', classroom='yes').status == 403
    assert web.plugins.snapshot().revision == 0


def test_personal_admin_authority_rechecked_before_commit(personal, monkeypatch):
    web, identities, _ = personal
    web.plugins = InstitutionPlugins(web.students.state, configured=True)
    owner = basic('owner')
    page, cookies = get(web, PATH, auth=owner)
    check = post(web, PATH, page, cookies, auth=owner, stage='preview', revision='0', google_login='yes')
    assert check.status == 200
    real = identities.authenticate

    def downgraded(authorization, *, touch_session=True):
        principal = real(authorization, touch_session=touch_session)
        return principal if touch_session else replace(principal, role='instructor')

    monkeypatch.setattr(identities, 'authenticate', downgraded)
    saved = web.request('POST', PATH, dict(fields(check.body), confirm='yes'), cookies, WEB, owner)
    assert saved.status == 403
    assert web.plugins.snapshot().revision == 0


def test_personal_mfa_admin_real_http_origin_csrf_history_and_operations_link(operations_http):
    server, web, _, session, _ = operations_http
    web.plugins = InstitutionPlugins(web.students.state, configured=True)
    assert request(server, PATH)[0] == 303
    assert PATH.encode() in request(server, '/instructor/operations', cookie=session)[2]
    status, headers, html = request(server, PATH, cookie=session)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    form = dict(fields(html.decode()), classroom='yes')

    def submit(data, origin=WEB):
        return request(server, PATH, method='POST', cookie=session, origin=origin, data=data)

    assert submit(form, origin='https://other.invalid')[0] == 403
    assert submit({**form, 'csrf': 'changed'})[0] == 403
    status, _, html = submit(form)
    assert status == 200 and not web.plugins.flags().classroom
    data = dict(fields(html.decode()), confirm='yes')
    assert submit(data)[0] == 303
    assert submit(data)[0] == 409
    assert web.plugins.flags().classroom and not web.plugins.flags().google_login
    assert web.plugins.snapshot().history[0]['actor'] == 'owner'
