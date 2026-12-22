"""Real HTTP multipart/form limits; synthetic credentials and private examples."""
import http.client
import io
import json
import zipfile
from urllib.parse import urlencode

import pytest

from autograde.instructor_upload import parse_instructor_upload
from autograde.platform_portal import CoursePortal
from test_course_portal import serving
from test_instructor_web import setup, AUTH, WEB, BASE


def multipart(fields, *, ending=True):
    boundary = 'autograde-synthetic-boundary'
    content = bytearray()
    for name, value in fields:
        content.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'.encode())
        if isinstance(value, bytes):
            content.extend(b'; filename="untrusted-name"')
        content.extend(b'\r\n\r\n')
        content.extend(value if isinstance(value, bytes) else value.encode())
        content.extend(b'\r\n')
    if ending:
        content.extend(f'--{boundary}--\r\n'.encode())
    return f'multipart/form-data; boundary={boundary}', bytes(content)


def send(server, path, body, content_type, *, browser, authorization=AUTH, origin=WEB, length=None):
    headers = {'Content-Type': content_type,
               'Cookie': '; '.join(f'{key}={value}' for key, value in browser.cookies.items())}
    if authorization is not None:
        headers['Authorization'] = authorization
    if origin is not None:
        headers['Origin'] = origin
    if length is not None:
        headers['Content-Length'] = str(length)
    connection = http.client.HTTPConnection(*server.server_address[:2], timeout=5)
    try:
        connection.request('POST', path, body, headers)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def download(server, path, *, browser, authorization=AUTH):
    headers = {'Cookie': '; '.join(f'{key}={value}' for key, value in browser.cookies.items())}
    if authorization is not None:
        headers['Authorization'] = authorization
    connection = http.client.HTTPConnection(*server.server_address[:2], timeout=5)
    try:
        connection.request('GET', path, headers=headers)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


@pytest.fixture
def http_setup(setup):
    browser, *rest = setup
    portal = CoursePortal({}, b'w' * 32, WEB, 'https://grade.example.edu:20000', instructor=browser.web)
    with serving(portal, WEB) as server:
        yield server, browser, *rest


def test_actual_csv_multipart_preview_then_apply(http_setup):
    server, browser, state, courses, students, assignments = http_setup
    mime, body = multipart([('csrf', browser.csrf), ('auto_generate', 'yes'),
                            ('file', b'student_key,active,password\n001,true,\n')])
    status, headers, html = send(server, BASE + '/students/import/preview', body, mime, browser=browser)
    assert status == 200, html
    assert b'/students/import/apply' in html
    assert headers['Referrer-Policy'] == 'same-origin'
    assert headers['Cache-Control'] == 'no-store'
    assert not students.list_students('come2201')


def test_actual_direct_starter_upload_and_multiline_metadata(http_setup):
    server, browser, state, courses, students, assignments = http_setup
    draft = assignments.create_draft('come2201', mode='direct', language='c', negative_score=0)
    url = BASE + '/drafts/' + draft['draft_id']
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr('main.c', 'int main(void){return 0;}\n')
    mime, body = multipart([('csrf', browser.csrf), ('revision', '1'), ('starter_confirm', 'yes'), ('file', stream.getvalue())])
    status, _, html = send(server, url + '/uploads/starter', body, mime, browser=browser)
    assert status == 303, html
    assert assignments.get_draft('come2201', draft['draft_id'])['revision'] == 2
    # Normal HTML textareas submit CRLF; the old transport rejected all newlines.
    form = {'csrf': browser.csrf, 'name': 'Course', 'description': 'First line\r\nSecond line',
            'revision': '1'}
    status, _, html = send(server, BASE + '/update', urlencode(form).encode(),
                           'application/x-www-form-urlencoded', browser=browser)
    assert status == 303, html
    assert courses.get_course('come2201')['description'] == 'First line\nSecond line'


@pytest.mark.parametrize('dependency_failure', ['missing', 'old_constructor'])
def test_upload_dependency_failure_is_actionable_503_without_mutation(http_setup, monkeypatch, capsys, dependency_failure):
    import builtins
    import python_multipart
    server, browser, _, _, _, assignments = http_setup
    draft = assignments.create_draft('come2201', mode='direct', language='c', negative_score=0)
    path = BASE + '/drafts/' + draft['draft_id']
    if dependency_failure == 'missing':
        importer = builtins.__import__
        def missing_import(name, *args, **kwargs):
            if name == 'python_multipart':
                raise ModuleNotFoundError('synthetic-private-environment-path')
            return importer(name, *args, **kwargs)
        monkeypatch.setattr(builtins, '__import__', missing_import)
    else:
        def old_parser(boundary, callbacks, max_size):
            raise AssertionError('Never retry parsing without header limits')
        monkeypatch.setattr(python_multipart, 'MultipartParser', old_parser)
    mime, body = multipart([('csrf', browser.csrf), ('revision', '1'), ('starter_confirm', 'yes'), ('file', b'synthetic-private-code')])
    status, _, response = send(server, path + '/uploads/starter', body, mime, browser=browser)
    assert status == 503
    error = json.loads(response)['error']
    assert error['code'] == 'upload_unavailable'
    assert '동일 가상환경' in error['message'] and '재시작' in error['message']
    assert b'synthetic-private' not in response and browser.csrf.encode() not in response
    unchanged = assignments.get_draft('come2201', draft['draft_id'])
    assert unchanged['revision'] == 1 and unchanged['uploads'] == []
    # Upload initialization failure does not break read-only authoring or expose
    # dependency details to a caller who has not authenticated as instructor.
    assert download(server, path, browser=browser)[0] == 200
    assert send(server, path + '/uploads/starter', body, mime, browser=browser, authorization=None)[0] == 401
    events = capsys.readouterr().err
    assert 'instructor_upload_unavailable' in events
    assert ('ModuleNotFoundError' if dependency_failure == 'missing' else 'TypeError') in events
    assert 'synthetic-private' not in events and browser.csrf not in events


def test_authenticated_default_and_draft_template_downloads(http_setup):
    server, browser, _, _, _, assignments = http_setup
    status, headers, content = download(server, BASE + '/assignment-templates/cpp/windows.zip', browser=browser)
    assert status == 200
    assert headers['Content-Type'] == 'application/zip'
    assert headers['Content-Disposition'] == 'attachment; filename="autograde-starter-cpp-windows.zip"'
    assert headers['Cache-Control'] == 'no-store'
    assert headers['X-Autograde-SHA256']
    with zipfile.ZipFile(io.BytesIO(content)) as generated:
        assert set(generated.namelist()) == {'main.cpp', 'README.md', 'CMakeLists.txt'}

    draft = assignments.create_draft('come2201', mode='direct', language='c', description='초안 전용 설명', negative_score=0)
    status, headers, content = download(server, BASE + '/drafts/' + draft['draft_id'] + '/starter-template.zip', browser=browser)
    assert status == 200
    with zipfile.ZipFile(io.BytesIO(content)) as generated:
        assert generated.read('README.md').decode() == '초안 전용 설명\n'

    status, _, _ = download(server, BASE + '/assignment-templates/c/linux.zip', browser=browser, authorization=None)
    assert status == 401


def test_authenticated_grading_template_download_and_upload(http_setup):
    server, browser, _, _, _, assignments = http_setup
    status, headers, content = download(server, BASE + '/grading-templates/c/linux.zip', browser=browser)
    assert status == 200
    assert headers['Content-Disposition'] == 'attachment; filename="autograde-grading-c-linux.zip"'
    with zipfile.ZipFile(io.BytesIO(content)) as generated:
        assert {'solution/main.c', 'negative/main.c', 'tests.json'} <= set(generated.namelist())

    draft = assignments.create_draft('come2201', mode='direct', language='c', negative_score=0)
    path = BASE + '/drafts/' + draft['draft_id']
    mime, body = multipart([('csrf', browser.csrf), ('revision', '1'), ('grading_confirm', 'yes'), ('file', content)])
    status, headers, html = send(server, path + '/grading-template', body, mime, browser=browser)
    assert status == 303, html
    assert headers['Location'] == path
    current = assignments.get_draft('come2201', draft['draft_id'])
    assert current['revision'] == 2
    assert {item['role'] for item in current['uploads']} == {'solution', 'negative'}
    assert len(current['tests']) == 1


@pytest.mark.parametrize('authorization,origin,expected', [(None, WEB, 401), ('Bearer student', WEB, 401),
                                                         (AUTH, None, 403), (AUTH, 'null', 403)])
def test_reject_auth_before_reading_oversized_upload(http_setup, authorization, origin, expected):
    server, browser, *_ = http_setup
    status, _, _ = send(server, BASE + '/students/import/preview', b'', 'multipart/form-data; boundary=x',
                         browser=browser, authorization=authorization, origin=origin, length=9 * 1024 * 1024)
    assert status == expected


def test_limits_and_truncated_upload_leave_no_enrollment(http_setup):
    server, browser, state, courses, students, _ = http_setup
    status, _, _ = send(server, BASE + '/students/import/preview', b'', 'multipart/form-data; boundary=x',
                         browser=browser, length=2 * 1024 * 1024)
    assert status == 413
    mime, body = multipart([('csrf', browser.csrf), ('file', b'private-invalid-csv')], ending=False)
    status, _, html = send(server, BASE + '/students/import/preview', body, mime, browser=browser)
    assert status == 400 and b'private-invalid-csv' not in html
    assert not students.list_students('come2201')


@pytest.mark.parametrize('fields', [
    [('file', b'a'), ('file', b'b')], [('csrf', 'a'), ('csrf', 'b'), ('file', b'c')],
    [('evil', 'a'), ('file', b'b')], [('file', 'not-a-file')], [('file', b'a' * 1025)],
])
def test_parser_rejects_duplicate_unknown_and_oversized_parts(fields):
    mime, body = multipart(fields)
    with pytest.raises(ValueError):
        parse_instructor_upload(mime, body, file_limit=1024)


def test_plaintext_student_form_limits_unchanged(http_setup):
    server, browser, *_ = http_setup
    status, _, _ = send(server, '/courses/come2201/login', urlencode({'password': 'bad\nvalue'}).encode(),
                         'application/x-www-form-urlencoded', browser=browser)
    assert status == 400


def test_term_import_multipart_has_its_own_bounded_fields():
    fields = dict(csrf='s', file=b'zip', preview='yes', selection=','.join(map(str, range(100))),
                  schedule=','.join(f'{i}@2099-01-01T09:00/2099-01-01T11:00' for i in range(100)),
                  review_sha256='e' * 64, due_at='2099-12-20T13:50', confirmed='yes', creation_key='key')
    mime, body = multipart(fields.items())
    # Even an accidental capture flag must not add an untrusted file name.
    assert parse_instructor_upload(mime, body, file_limit=3, capture_filename=True,
                                   allow_term_import=True) == fields
    with pytest.raises(ValueError):
        parse_instructor_upload(mime, body, file_limit=3, allow_assignment_import=True)
    with pytest.raises(ValueError):
        parse_instructor_upload(mime, body, file_limit=2, allow_term_import=True)
    mime, body = multipart([('file', b'zip'), ('schedule', '0@2099-01-01T09:00/2099-01-01T11:00')])
    with pytest.raises(ValueError):
        parse_instructor_upload(mime, body, file_limit=3, allow_assignment_import=True)
    for extra in ([('redirect', 'value')], [('no_deadline', 'yes')], [('revision', '1')], [('file', b'two')],
                  [('schedule', 'a' * 3800)], [('schedule', 'a'), ('schedule', 'b')], [('schedule', b'a')],
                  [('csrf', 'a' * 1025)],
                  [('selection', '0'), ('selection', '1')], [('selection', b'0')],
                  [('selection', '1, 2')], [('selection', '-1')], [('selection', '01')], [('selection', '２')],
                  [('selection', '0,')], [('selection', '0,' * 149 + '10')]):
        mime, body = multipart([('file', b'zip'), *extra])
        with pytest.raises(ValueError):
            parse_instructor_upload(mime, body, file_limit=3, allow_term_import=True)


def test_term_import_checks_authority_and_exact_size_before_reading(http_setup):
    from autograde.python_term_archive import MAX_TERM_BYTES

    server, browser, *_ = http_setup
    path = BASE + '/assignments/import-term'
    assert MAX_TERM_BYTES == 64 * 1024 * 1024
    oversized = MAX_TERM_BYTES + 64 * 1024 + 1
    for options, status in (({'authorization': None}, 401), ({'origin': None}, 403), ({}, 413)):
        assert send(server, path, b'', 'multipart/form-data; boundary=x',
                    browser=browser, length=oversized, **options)[0] == status
    assert send(server, path, b'', 'application/x-www-form-urlencoded', browser=browser)[0] == 415
    assert download(server, path + '?redirect=unexpected', browser=browser)[0] == 400
    mime, body = multipart([('file', b'private'), ('redirect', 'unexpected')])
    status, _, raw = send(server, path, body, mime, browser=browser)
    assert status == 400 and json.loads(raw)['error']['code'] == 'invalid_upload'
    assert b'private' not in raw


def test_term_import_keeps_upload_slot_until_controller_returns(http_setup, monkeypatch):
    server, browser, *_ = http_setup
    path = BASE + '/assignments/import-term'
    portal = server.facade
    slots = portal.admin_upload_slots
    calls = []

    def controller(method, url, form, *_):
        calls.append((method, url, form, slots.acquire(blocking=False)))
        return {'ok': True}

    monkeypatch.setattr(portal, 'portal_request', controller)
    fields = dict(csrf=browser.csrf, preview='yes', file=b'instructor-private')
    mime, body = multipart(fields.items())
    with slots:
        with slots:
            assert send(server, path, body, mime, browser=browser)[0] == 503
        assert send(server, path, body, mime, browser=browser)[0] == 200
        assert calls == [('POST', path, fields, False)]
        assert slots.acquire(blocking=False)
        slots.release()
