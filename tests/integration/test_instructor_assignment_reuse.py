"""Round trip the actual teacher-only ZIP through real HTTP, including retries and failures."""
from hashlib import sha256
import json
from urllib.parse import urlencode, urlsplit

import pytest

from autograde.assignment_admin import MAX_ASSIGNMENT_ARCHIVE_BYTES
from test_instructor_download_http import zipped
from test_instructor_python import isolated, set_languages
from test_instructor_upload_http import download, http_setup, multipart, send
from test_instructor_web import BASE, Forms, setup


DESTINATION = '/courses/come3105/instructor'
IMPORT = DESTINATION + '/assignments/import'


def upload(server, browser, fields, **kw):
    mime, body = multipart(list(fields.items()))
    return send(server, IMPORT, body, mime, browser=browser, **kw)


def test_python_preview_without_saving_then_import_exact_zip(isolated):
    server, browser, admin = isolated

    def export(key):
        draft = admin.create_python_workshop('come2201', creation_key=key, preset='python-addition')
        address = BASE + '/drafts/' + draft['draft_id'] + '/downloads/all.zip'
        status, _, data = download(server, address, browser=browser)
        assert status == 200
        return data

    original = export('first-addition-01')
    changed = export('other-addition-02')
    form = next(f for f in Forms(browser.get(IMPORT).body).forms if f['action'] == IMPORT)
    review = dict(csrf=form['fields']['csrf'], file=original, preview='yes')
    status, headers, raw = upload(server, browser, review)
    assert status == 200 and headers['Cache-Control'] == 'no-store', raw[:120]
    digest = sha256(original).hexdigest()
    assert json.loads(raw) == {'preview': dict(
        title='부호가 있는 두 정수의 합', language_label='Python 3.12', test_count=2,
        practice_count=1, public_count=1, max_score=100, negative_score=60,
        requires_deadline=False, sha256=digest, policy_label='채점 즉시 점수와 피드백 공개')}
    assert not admin.list_drafts('come3105')
    save = dict(form['fields'], no_deadline='yes', review_sha256=digest, file=changed)
    status, _, body = upload(server, browser, save)
    assert status == 400 and '확인한 파일과 다릅니다' in body.decode()
    assert not admin.list_drafts('come3105')
    save['file'] = original
    status, headers, _ = upload(server, browser, save)
    assert status == 303 and headers['Location'] == upload(server, browser, save)[1]['Location']
    draft, = admin.list_drafts('come3105')
    assert headers['Location'] == DESTINATION + '/drafts/' + draft['draft_id']
    assert draft['visibility'] == 'draft'


def test_preview_rejects_mixed_requests_and_unavailable_language(isolated):
    server, browser, admin = isolated
    draft = admin.create_python_workshop('come2201', creation_key='python-disabled-01', preset='python-addition')
    address = BASE + '/drafts/' + draft['draft_id'] + '/downloads/all.zip'
    _, _, archive = download(server, address, browser=browser)
    form = next(f for f in Forms(browser.get(IMPORT).body).forms if f['action'] == IMPORT)
    review = dict(csrf=form['fields']['csrf'], file=archive, preview='yes')
    assert upload(server, browser, review, authorization=None)[0] == 401
    assert upload(server, browser, review, origin=None)[0] == 403
    assert upload(server, browser, dict(review, csrf='invalid'))[0] == 403
    for addition in (dict(preview='no'), dict(no_deadline='yes', **form['fields']),
                     dict(file=b'private-untrusted-zip'), dict(review_sha256='a'*64)):
        status, _, body = upload(server, browser, review | addition)
        assert status == 400 and set(json.loads(body)) == {'message'}
        assert b'private-untrusted-zip' not in body
    set_languages(browser, ('c', 'cpp'))
    status, _, body = upload(server, browser, review)
    assert status == 400 and '출제가 허용된 언어' in json.loads(body)['message']
    assert not admin.list_drafts('come3105')


def test_other_course_private_import_round_trip(http_setup):
    server, browser, _, _, _, admin = http_setup
    draft = admin.create_draft('come2201', mode='direct', language='cpp', title='온도 변환',
                               tests=[dict(title='음수', input='-40', output='-40', weight=10)],
                               negative_score=0)
    for role in ('starter', 'solution', 'negative'):
        draft = admin.upload_zip('come2201', draft['draft_id'], draft['revision'], role,
                                 zipped({'main.cpp': ('// ' + role + '\n').encode()}))
    hub = BASE + '/drafts/' + draft['draft_id'] + '/downloads'
    assert '이전 과제 가져오기' in browser.get(hub).body
    status, headers, archive = download(server, hub + '/all.zip', browser=browser)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    for path in ('/assignments', '/assignments/new'):
        assert IMPORT in browser.get(DESTINATION + path).body
    filters = {'q': '온도', 'visibility': 'draft', 'page': '2'}
    status, headers, page = download(server, IMPORT + '?' + urlencode(filters), browser=browser)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    form = next(f for f in Forms(page.decode()).forms if f['action'] == IMPORT)
    assert form['enctype'] == 'multipart/form-data'
    fields = {**form['fields'], 'due_at': '2099-12-20T13:50', 'file': archive}
    assert all(fields[k] == v for k, v in filters.items())
    status, headers, raw = upload(server, browser, fields)
    assert status == 303, raw[:100]
    location = headers['Location']
    assert location.startswith(DESTINATION + '/drafts/') and location.endswith('?' + urlencode(filters))
    imported = admin.get_draft('come3105', urlsplit(location).path.rsplit('/', 1)[-1])
    assert imported['title'] == draft['title'] and imported['tests'] == draft['tests']
    assert imported['due_at'].startswith('2099-12-20T04:50')
    assert not imported['published_assignment_id'] and not imported['can_publish']
    assert len(imported['uploads']) == 3
    assert upload(server, browser, fields)[1]['Location'] == location


def test_import_credentials_size_validation_and_recovery(http_setup):
    server, browser, _, _, _, admin = http_setup
    assert download(server, IMPORT, browser=browser, authorization=None)[0] == 401
    form = next(f for f in Forms(browser.get(IMPORT).body).forms if f['action'] == IMPORT)
    fields = {**form['fields'], 'due_at': '2099-12-20T13:50', 'file': b'private-untrusted-zip'}
    assert upload(server, browser, fields, authorization=None)[0] == 401
    assert upload(server, browser, fields, origin=None)[0] == 403
    assert upload(server, browser, dict(fields, csrf='invalid'))[0] == 403
    assert upload(server, browser, fields, length=MAX_ASSIGNMENT_ARCHIVE_BYTES + 65537)[0] == 413
    assert upload(server, browser, dict(fields, trusted_code='yes'))[0] == 400
    status, _, body = upload(server, browser, fields)
    assert status == 400 and '등록 자료 전체' in body.decode()
    assert b'private-untrusted-zip' not in body and b'2099-12-20T13:50' in body
    assert IMPORT.encode() in body and b'type="file"' in body
    status, _, body = upload(server, browser, dict(fields, no_deadline='yes'))
    assert status == 400 and '하나만 선택' in body.decode()
    assert not admin.list_drafts('come3105')
