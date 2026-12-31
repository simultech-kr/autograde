"""The two navigation areas have stable destinations across real instructor pages."""
import json
from html.parser import HTMLParser
from urllib.parse import urlencode

import pytest

from test_course_portal import cookie, request
from test_instructor_browser_auth import browser_http, login
from test_instructor_upload_http import http_setup
from test_instructor_web import AUTH, BASE, Forms, setup


class Menus(HTMLParser):
    """Inspect only links in the navigation regions, excluding shortcuts in page content."""

    def __init__(self, html):
        super().__init__()
        self.stack = []
        self.primary, self.utility, self.tasks, self.choices = [], [], [], []
        self.rails, self.groups, self.labels = [], [], {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get('class', '').split()
        if tag == 'nav' and 'portal-navigation' in classes:
            self.rails.append(attrs.get('aria-label'))
        if 'portal-nav-group' in classes:
            assert attrs.get('role') == 'group'
            self.groups.append(attrs['aria-labelledby'])
        if tag == 'a':
            tags = {name for name, _ in self.stack}
            classes = {value for _, entry in self.stack for value in entry.get('class', '').split()}
            if 'header' in tags and 'ag-primary' in classes:
                self.primary.append(attrs['href'])
            if 'header' in tags and 'ag-utility' in classes:
                self.utility.append(attrs['href'])
            if 'nav' in tags and 'portal-navigation' in classes:
                self.tasks.append(attrs)
            if 'main' in tags and any('data-course-choices' in entry for _, entry in self.stack):
                self.choices.append(attrs['href'])
        if tag not in {'input', 'br', 'hr', 'img', 'meta', 'link', 'wbr'}:
            self.stack.append((tag, attrs))

    def handle_data(self, data):
        if self.stack and self.stack[-1][0] == 'h2':
            attrs = self.stack[-1][1]
            if 'portal-nav-label' in attrs.get('class', '').split():
                self.labels[attrs['id']] = data

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    @property
    def ids(self):
        return [link['data-task'] for link in self.tasks]


def test_primary_and_course_task_positions_do_not_depend_on_current_page(setup):
    browser, *_ = setup
    browser.web.operations = object()
    expected = ['home', 'classroom', 'assignments', 'reports', 'results', 'semester-results',
                'gradebook', 'students', 'registrations', 'environments', 'settings']
    for path, active in (('/instructor', None), ('/instructor/admin', None), (BASE, 'home'),
                         (BASE + '/assignments', 'assignments'), (BASE + '/submissions', 'results')):
        response = browser.get(path)
        assert response.status == 200
        menus = Menus(response.body)
        assert menus.primary == ['/instructor', '/instructor/admin', '/instructor/operations'], path
        assert set(menus.utility) == {'/', '/app/student'}
        assert menus.ids == expected, path
        assert menus.rails == ['수업 메뉴'], path
        assert [menus.labels[key] for key in menus.groups] == ['수업', '과제·평가', '수강생', '설정'], path
        selected = [link['data-task'] for link in menus.tasks if link.get('aria-current') == 'page']
        assert selected == ([active] if active else []), path
        switch, = [form for form in Forms(response.body).forms if form['action'] == '/instructor/switch']
        assert switch['method'] == 'get' and switch['fields'].get('task') == active
        targets = {link['data-task']: link['href'] for link in menus.tasks}
        if active:
            assert targets['assignments'] == BASE + '/assignments'
            assert targets['results'] == BASE + '/submissions'
        else:
            assert targets['assignments'] == '/instructor?task=assignments'


def test_task_chooser_and_switch_use_the_real_http_query_allowlist(http_setup):
    server, browser, *_ = http_setup
    browser.web.next_ui_policy = lambda: {'come2201'}
    status, headers, html = request(server, '/instructor?task=assignments', authorization=AUTH)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert sorted(Menus(html.decode()).choices) == [
        BASE + '/assignments', '/courses/come3105/instructor/assignments']
    for query, expected in (
        ('course_key=come2201', BASE),
        ('course_key=come2201&task=assignments', BASE + '/assignments'),
        ('course_key=come2201&task=results', '/app?course_key=come2201'),
        ('course_key=come3105&task=results', '/courses/come3105/instructor/submissions'),
    ):
        status, headers, _ = request(server, '/instructor/switch?' + query, authorization=AUTH)
        assert status == 303 and headers['Location'] == expected
    assert request(server, '/instructor?task=assignments')[0] == 401
    assert request(server, '/instructor?task=assignments&unexpected=x', authorization=AUTH)[0] == 400


def _settings_context(html):
    menus = Menus(html)
    assert [item['data-task'] for item in menus.tasks if item.get('aria-current') == 'page'] == ['settings']
    assert '<strong>수업 설정</strong></summary>' in html
    assert f'data-parent-link href="{BASE}/settings"' in html
    assert f'<a href="{BASE}/settings">수업 설정</a>' in html
    switch, = [form for form in Forms(html).forms if form['action'] == '/instructor/switch']
    assert switch['method'] == 'get' and switch['fields'] == {'task': 'settings'}
    return switch


@pytest.mark.parametrize('route', ['privacy-archive', 'delete'])
def test_settings_review_switch_opens_target_settings_without_repeating_the_action(http_setup, route):
    server, browser, _, courses, students, *_ = http_setup
    path = BASE + '/' + route
    settings = browser.get(BASE + '/settings')
    assert f'href="{path}"' in settings.body
    review = browser.get(path)
    assert review.status == 200 and Menus(review.body).ids == Menus(settings.body).ids
    switch = _settings_context(review.body)
    query = urlencode({**switch['fields'], 'course_key': 'come3105'})
    status, headers, _ = request(server, switch['action'] + '?' + query, authorization=AUTH)
    assert status == 303 and headers['Location'] == '/courses/come3105/instructor/settings'
    confirmation = {'expected_state': next(f['fields']['expected_state'] for f in Forms(review.body).forms
                                           if f['action'] == path)}
    if route == 'privacy-archive':
        confirmation['confirm'] = 'yes'
    wrong = browser.post(path, confirm_course='come3105', **confirmation)
    assert wrong.status == 400
    _settings_context(wrong.body)
    students.add_student('come2201', student_key='synthetic-001', password='123456')
    stale = browser.post(path, confirm_course='come2201', **confirmation)
    assert stale.status == 409
    _settings_context(stale.body)
    assert courses.is_active('come2201') and courses.is_active('come3105')


def test_settings_form_errors_and_closure_keep_context_until_the_course_is_deleted(setup):
    browser, *_ = setup
    for action in ('update', 'status'):
        error = browser.post(BASE + '/' + action)
        assert error.status == 400
        _settings_context(error.body)

    def confirm(path, **fields):
        form, = [f for f in Forms(browser.get(path).body).forms if f['action'] == path]
        return browser.post(path, confirm_course='come2201', expected_state=form['fields']['expected_state'], **fields)

    archive = BASE + '/privacy-archive'
    assert confirm(archive, confirm='yes').status == 303
    _settings_context(browser.get(archive).body)
    deleted = confirm(BASE + '/delete')
    assert deleted.status == 200 and BASE not in deleted.body
    assert not any('aria-current' in link for link in Menus(deleted.body).tasks)
    assert 'href="/instructor/admin" aria-current=page' in deleted.body


def test_chooser_and_switch_share_course_grants_and_role_limits(browser_http):
    server, web, _ = browser_http
    web.operations = object()
    session = cookie(login(server, 'reader')[1])

    def get(path, **query):
        return request(server, path + ('?' + urlencode(query) if query else ''), cookie=session)

    status, _, page = get('/instructor', task='results')
    assert status == 200 and b'come3105' not in page
    menus = Menus(page.decode())
    assert menus.primary == ['/instructor']
    assert set(menus.utility) == {'/instructor/account', '/', '/app/student'}
    assert menus.choices == ['/app?course_key=come2201']
    assert 'results' in menus.ids
    assert menus.ids == Menus(get(BASE)[2].decode()).ids
    status, _, account = get('/instructor/account')
    assert status == 200
    assert Menus(account.decode()).ids == menus.ids
    assert b'readonly-view"' not in account and b'action="/instructor/logout"' in account
    for screen in ('bootstrap', 'classroom/bootstrap'):
        status, _, body = get('/instructor/api/v1/' + screen)
        assert status == 200 and b'come3105' not in body
        tasks = [link for group in json.loads(body)['task_navigation'] for link in group['items']]
        assert [link['id'] for link in tasks] == menus.ids
        assert all(link['href'] == '/instructor?task=' + link['id'] for link in tasks)
    assert get('/instructor/switch', course_key='come3105', task='results')[0] == 404
    assert get(BASE + '/delete')[0] == 403
    status, _, missing = get('/courses/come3105/instructor/delete')
    assert status == 404 and b'come3105' not in missing
    assert not any('aria-current' in link for link in Menus(missing.decode()).tasks)
    for task in ('delete', 'privacy-archive', 'status', 'update'):
        assert get('/instructor/switch', course_key='come2201', task=task)[0] == 404
    for task in ('gradebook', 'semester-results', 'reports'):
        assert task not in menus.ids
        assert get('/instructor', task=task)[0] == 404
        assert get('/instructor/switch', course_key='come2201', task=task)[0] == 404


def test_preparation_course_preserves_the_reports_position_but_only_offers_eligible_courses(http_setup):
    server, browser, _, courses, *_ = http_setup
    key = courses.create_course(code='py101', name='Python 실습', year=2026, semester='2')['course_key']
    active = Menus(browser.get(BASE).body)
    preparing = Menus(browser.get(f'/courses/{key}/instructor').body)
    assert preparing.ids == active.ids
    reports = active.ids.index('reports')
    assert active.tasks[reports]['href'] == BASE + '/reports'
    assert preparing.tasks[reports]['href'] == '/instructor?task=reports'
    status, _, html = request(server, preparing.tasks[reports]['href'], authorization=AUTH)
    assert status == 200
    assert sorted(Menus(html.decode()).choices) == [BASE + '/reports', '/courses/come3105/instructor/reports']
    switch, = [form for form in Forms(html.decode()).forms if form['action'] == '/instructor/switch']
    assert switch['fields']['task'] == 'reports'
    query = urlencode({**switch['fields'], 'course_key': key})
    status, headers, _ = request(server, switch['action'] + '?' + query, authorization=AUTH)
    assert status == 404 and 'Location' not in headers


def test_optional_tasks_cannot_redirect_to_a_disabled_module_or_arbitrary_url(setup):
    browser, *_ = setup
    web = browser.web
    web.assignments = web.catalog = None
    assert 'assignments' not in Menus(browser.get('/instructor').body).ids
    for task in ('assignments', 'materials', 'unknown', '//example.invalid', '../settings', ['results']):
        for path, query in (('/instructor', {}), ('/instructor/switch', {'course_key': 'come2201'})):
            response = web.request('GET', path, dict(query, task=task), {}, authorization=AUTH)
            assert response.status == 404 and 'Location' not in response.headers
    web.student_materials = object()
    for path in ('/instructor', BASE):
        assert 'materials' in Menus(browser.get(path).body).ids
    switched = web.request('GET', '/instructor/switch', {'course_key': 'come2201', 'task': 'materials'},
                           {}, authorization=AUTH)
    assert switched.status == 303 and switched.headers['Location'] == BASE + '/materials'
