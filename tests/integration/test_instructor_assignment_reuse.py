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


def python_archive(isolated, key):
    server, browser, admin = isolated
    draft = admin.create_python_workshop('come2201', creation_key=key, preset='python-addition')
    address = BASE + '/drafts/' + draft['draft_id'] + '/downloads/all.zip'
    status, _, data = download(server, address, browser=browser)
    assert status == 200
    return data


def test_python_preview_without_saving_then_import_exact_zip(isolated):
    server, browser, admin = isolated
    original = python_archive(isolated, 'first-addition-01')
    changed = python_archive(isolated, 'other-addition-02')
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
    archive = python_archive(isolated, 'python-disabled-01')
    form = next(f for f in Forms(browser.get(IMPORT).body).forms if f['action'] == IMPORT)
    review = dict(csrf=form['fields']['csrf'], file=archive, preview='yes')
    assert upload(server, browser, review, authorization=None)[0] == 401
    assert upload(server, browser, review, origin=None)[0] == 403
    assert upload(server, browser, dict(review, csrf='invalid'))[0] == 403
    for addition in (dict(preview='no'), dict(no_deadline='yes', **form['fields']), dict(inline_import='yes'),
                     dict(file=b'private-untrusted-zip'), dict(review_sha256='a'*64)):
        status, _, body = upload(server, browser, review | addition)
        assert status == 400 and set(json.loads(body)) == {'message'}
        assert b'private-untrusted-zip' not in body
    set_languages(browser, ('c', 'cpp'))
    status, _, body = upload(server, browser, review)
    assert status == 400 and '출제가 허용된 언어' in json.loads(body)['message']
    assert not admin.list_drafts('come3105')


def test_single_import_gives_role_specific_recovery_without_echoing_zip_members(isolated):
    server, browser, admin = isolated
    form = next(f for f in Forms(browser.get(IMPORT).body).forms if f['action'] == IMPORT)
    for member, hint in [
        ('Feedback.html', 'professor/Autograde-Instructor-Python.zip'),
        ('Autograde-Verify.pyz', '배포 파일 확인 도구'),
        ('inventory.json', '구성 요소 안내 자료'),
        ('START.html', 'instructor-only'),
        ('00-START-HERE.txt', 'MAKE-LESSON.html'),
        ('Autograde-Python-Lab.html', '학생용 연습 ZIP'),
        ('0/problem.json', '학기 ZIP 가져오기'),
        ('main.py', '일부 파일'),
        ('secret-sentinel.py', '등록 자료 전체'),
    ]:
        content = zipped({member: b'secret-sentinel'})
        for fields in (dict(preview='yes', csrf=form['fields']['csrf']),
                       dict(form['fields'], no_deadline='yes')):
            status, _, body = upload(server, browser, dict(fields, file=content))
            assert status == 400 and hint in body.decode()
            assert b'secret-sentinel' not in body
    assert not admin.list_drafts('come3105')


def test_inline_import_must_bind_review_to_current_zip(isolated):
    server, browser, admin = isolated
    data = python_archive(isolated, 'require-preview-01')
    form = next(f for f in Forms(browser.get(IMPORT).body).forms if f['action'] == IMPORT)
    for extra in ({}, {'review_sha256': 'not-a-digest'}, {'review_sha256': 'a' * 64}):
        fields = dict(form['fields'], no_deadline='yes', inline_import='yes', file=data, **extra)
        status, _, body = upload(server, browser, fields)
        assert status == 400 and json.loads(body)['error']['code'] == 'draft_input'
        assert '저장 전 확인' in json.loads(body)['error']['message']
    assert not admin.list_drafts('come3105')


def test_conflicting_legacy_zip_can_be_imported_for_repair_but_not_checked(isolated):
    server, browser, admin = isolated
    draft = admin.create_python_workshop('come2201', creation_key='archive-scope-001', preset='python-addition')
    tests = [dict(case, input='41\n', output='expected value\n') for case in draft['tests']]
    admin.update_draft('come2201', draft['draft_id'], draft['revision'], tests=tests)
    address = BASE + '/drafts/' + draft['draft_id'] + '/downloads/all.zip'
    status, _, original = download(server, address, browser=browser)
    assert status == 200
    form = next(f for f in Forms(browser.get(IMPORT).body).forms if f['action'] == IMPORT)
    review = dict(csrf=form['fields']['csrf'], file=original, preview='yes')
    status, _, body = upload(server, browser, review)
    assert status == 200
    preview = json.loads(body)['preview']
    assert '1번과 2번' in preview['review_blocker'] and '공개와 비공개' in preview['review_blocker']
    assert 'expected value' not in body.decode() and '41' not in preview['review_blocker']
    assert not admin.list_drafts('come3105')
    save = dict(form['fields'], no_deadline='yes', review_sha256=preview['sha256'], file=original)
    status, headers, _ = upload(server, browser, save)
    assert status == 303
    imported, = admin.list_drafts('come3105')
    page = browser.get(headers['Location']).body
    assert preview['review_blocker'] in page
    assert 'disabled aria-describedby="case-review-blocker"' in page
    with pytest.raises(ValueError, match="공개와 비공개"):
        admin.queue_check('come3105', imported['draft_id'], 1, True)


def test_inline_import_receipt_recovers_lost_response_without_new_or_changed_draft(isolated):
    server, browser, admin = isolated
    original = python_archive(isolated, 'inline-import-01')
    changed = python_archive(isolated, 'inline-import-02')
    form = next(f for f in Forms(browser.get(IMPORT).body).forms if f['action'] == IMPORT)
    key = form['fields']['creation_key']
    query = '/drafts/creation-status?' + urlencode({'creation_key': key})
    save = dict(form['fields'], no_deadline='yes', inline_import='yes',
                review_sha256=sha256(original).hexdigest(), file=original)

    def lookup(course=DESTINATION):
        status, headers, body = download(server, course + query, browser=browser)
        assert status == 200 and headers['Cache-Control'] == 'no-store'
        return json.loads(body)

    empty = dict(ok=True, course_key='come3105', creation_key=key, draft_id=None)
    assert lookup() == empty
    assert download(server, DESTINATION + query, browser=browser, authorization=None)[0] == 401
    assert upload(server, browser, save, authorization=None)[0] == 401
    assert upload(server, browser, dict(save, csrf='invalid'))[0] == 403
    assert upload(server, browser, dict(save, inline_import='invalid'))[0] == 400
    status, _, body = upload(server, browser, dict(save, file=changed))
    assert status == 400 and json.loads(body)['error']['code'] == 'draft_input'
    assert lookup() == empty
    # Discard the first response. A read-only lookup must suffice to resume.
    upload(server, browser, save)
    receipt = lookup()
    draft, = admin.list_drafts('come3105')
    assert receipt == dict(empty, draft_id=draft['draft_id'])
    assert lookup(BASE) == dict(empty, course_key='come2201')
    status, headers, body = upload(server, browser, save)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert json.loads(body) == receipt
    rescheduled = dict(save, due_at='2099-12-20T13:50')
    del rescheduled['no_deadline']
    for replacement in (rescheduled, dict(save, file=changed, review_sha256=sha256(changed).hexdigest())):
        status, _, body = upload(server, browser, replacement)
        assert status == 409 and json.loads(body)['error']['code'] == 'draft_conflict'
    assert lookup() == receipt
    assert admin.list_drafts('come3105') == [draft] and draft['visibility'] == 'draft'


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
