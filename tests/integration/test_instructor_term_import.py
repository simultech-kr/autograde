"""Institutional transfer through the instructor's actual multipart HTTP surface."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import urlencode, urlsplit

import pytest

from test_instructor_python import isolated, set_languages
from test_instructor_upload_http import download, http_setup, multipart, send
from test_instructor_ux import release
from test_instructor_web import BASE, Forms, setup

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_first_class as cafe
finally:
    sys.path.pop(0)


DEST = '/courses/come3105/instructor'
IMPORT = DEST + '/assignments/import-term'


def upload(server, browser, fields, **options):
    mime, body = multipart(list(fields.items()))
    return send(server, IMPORT, body, mime, browser=browser, **options)


@pytest.fixture
def transfer(isolated):
    server, browser, service = isolated
    assert not service.list_drafts('come3105')
    status, headers, page = download(server, IMPORT, browser=browser)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert b'<script data-instructor-term-import>' in page
    post = next(f for f in Forms(page.decode()).forms if f['action'] == IMPORT)
    originals = [cafe.material(key)[:2] for key in cafe.TOPICS]
    content = cafe.collection(originals)
    review = dict(file=content, preview='yes', csrf=post['fields']['csrf'])
    save = dict(file=content, csrf=review['csrf'], selection='0,2', confirmed='yes',
                review_sha256=sha256(content).hexdigest(), creation_key=post['fields']['creation_key'])
    return server, browser, service, review, save, originals


def test_term_preview_selection_receipt_and_partial_retry(transfer):
    server, browser, service, review, save, originals = transfer
    for page in ('/assignments', '/assignments/new', '/assignments/import'):
        assert IMPORT in browser.get(DEST + page).body
    status, headers, body = upload(server, browser, review)
    assert status == 200 and headers['Cache-Control'] == 'no-store', body[:160]
    data = json.loads(body)['preview']
    assert data['available'] == 100 and data['sha256'] == save['review_sha256']
    assert [row['title'] for row in data['items']] == [doc['title'] for doc, _ in originals]
    for index, item in enumerate(data['items']):
        assert item == dict(index=index, title=originals[index][0]['title'], test_count=5, max_score=100,
                            complete=True, template=False, scheduled=False, requires_deadline=False, lesson=None, blocked='')
    assert not service.list_drafts('come3105')
    status, headers, body = upload(server, browser, save)
    assert status == 303, body[:120]
    result = headers['Location']
    assert result.startswith(IMPORT + '/receipts/')
    assert download(server, result.replace(DEST, BASE), browser=browser)[0] == 404
    assert upload(server, browser, save)[1]['Location'] == result
    status, headers, body = download(server, result, browser=browser)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert body.count('초안 열기'.encode()) == 2
    assert body.count('수령 시작 미지정 · 제출 마감 미지정'.encode()) == 2
    assert originals[1][0]['title'].encode() not in body
    drafts = service.list_drafts('come3105')
    assert len(drafts) == 2
    assert all(d['visibility'] == 'draft' and not d['latest_check'] for d in drafts)
    for draft in drafts:
        assert (DEST + '/drafts/' + draft['draft_id']).encode() in body
    preview = json.loads(upload(server, browser, review)[2])['preview']
    assert [bool(x['blocked']) for x in preview['items']] == [True, False, True]
    assert preview['available'] == 98
    assert upload(server, browser, dict(save, selection='1'))[0] == 409
    second = dict(save, creation_key='different-request-001')
    assert upload(server, browser, dict(second, selection='0,1'))[0] == 409
    assert len(service.list_drafts('come3105')) == 2
    assert upload(server, browser, dict(second, selection='1'))[0] == 303
    assert len(service.list_drafts('come3105')) == 3


def test_term_import_preserves_list_context_on_return_and_draft_links(transfer):
    server, browser, _, _, save, _ = transfer
    filters = dict(q='카페', visibility='draft', page='2')
    suffix = '?' + urlencode(filters)
    status, _, page = download(server, IMPORT + suffix, browser=browser)
    assert status == 200
    post = next(f for f in Forms(page.decode()).forms if f['action'] == IMPORT)
    assert all(post['fields'][k] == v for k, v in filters.items())
    status, headers, _ = upload(server, browser, save | filters)
    assert status == 303 and headers['Location'].endswith(suffix)
    status, _, result = download(server, headers['Location'], browser=browser)
    assert status == 200
    assert (DEST + '/assignments' + suffix.replace('&', '&amp;')).encode() in result
    assert (IMPORT + suffix.replace('&', '&amp;')).encode() in result


def test_preview_and_save_require_instructor_origin_and_intact_confirmation(transfer):
    server, browser, service, review, save, originals = transfer
    assert download(server, IMPORT, browser=browser, authorization=None)[0] == 401
    for fields in (review, save):
        assert upload(server, browser, fields, authorization=None)[0] == 401
        assert upload(server, browser, fields, origin=None)[0] == 403
        assert upload(server, browser, dict(fields, csrf='bad'))[0] == 403
    for broken in (dict(review, selection='0'), dict(review, file=b'synthetic-private-data'),
                   dict(save, file=cafe.collection(originals[:1])), dict(save, selection='0,0'),
                   dict(save, confirmed='no'), dict(save, selection='3'), dict(save, review_sha256='')):
        status, _, body = upload(server, browser, broken)
        assert status == 400, body[:100]
        assert b'synthetic-private-data' not in body
    set_languages(browser, ('c', 'cpp'))
    assert download(server, IMPORT, browser=browser)[0] == 404
    assert upload(server, browser, review)[0] == 404
    assert upload(server, browser, save)[0] == 404
    assert not service.list_drafts('come3105')


def test_delayed_release_requires_replacement_deadline_and_escapes_title(transfer):
    server, browser, service, _, save, originals = transfer
    doc, uploads = originals[0]
    doc = dict(doc, title='검증 <i>테스트</i>', result_policy='after_deadline', due_at='2022-01-01T00:00:00.000000Z')
    content = cafe.collection([(doc, uploads), originals[1]])
    fields = dict(save, file=content, selection='0,1', review_sha256=sha256(content).hexdigest())
    for due in ('', '2021-01-01T17:00', '2100-01-01Z'):
        assert upload(server, browser, dict(fields, due_at=due))[0] == 400
    assert not service.list_drafts('come3105')
    status, headers, body = upload(server, browser, dict(fields, due_at='2099-04-09T13:50'))
    assert status == 303, body[:140]
    response = browser.get(urlsplit(headers['Location']).path)
    assert '&lt;i&gt;' in response.body and '<i>테스트' not in response.body
    by_title = {d['title']: d for d in service.list_drafts('come3105')}
    assert by_title[doc['title']]['due_at'].startswith('2099-04-09T04:50')
    assert by_title[originals[1][0]['title']]['due_at'] is None


def test_transfer_weekly_uses_selected_indices_and_explicit_kst_windows_for_both_policies(transfer):
    server, browser, service, review, save, originals = transfer
    doc, uploads = originals[2]
    delayed = dict(doc, result_policy='after_deadline', due_at='2022-01-01T00:00:00.000000Z')
    content = cafe.collection([*originals[:2], (delayed, uploads)])
    plan = '0@2099-04-09T08:15/2099-04-09T13:50,2@2099-04-23T08:15/2099-04-24T14:15'
    fields = dict(save, file=content, schedule=plan, review_sha256=sha256(content).hexdigest())
    assert upload(server, browser, dict(review, schedule=plan))[0] == 400
    for bad in ('', plan[:plan.index(',')], plan.replace('2@', '1@'), plan.replace('23T', '25T')):
        assert upload(server, browser, dict(fields, schedule=bad))[0] == 400
    for due in ('', '2099-04-24T14:15'):
        assert upload(server, browser, dict(fields, due_at=due))[0] == 400
    assert not service.list_drafts('come3105')
    status, headers, _ = upload(server, browser, fields)
    assert status == 303
    assert upload(server, browser, fields)[1]['Location'] == headers['Location']
    assert upload(server, browser, dict(fields, schedule=plan.replace('14:15', '14:16')))[0] == 409
    by_title = {d['title']: d for d in service.list_drafts('come3105')}
    assert set(by_title) == {originals[0][0]['title'], delayed['title']}
    assert all(d['visibility'] == 'draft' and not d['latest_check'] for d in by_title.values())
    assert by_title[delayed['title']]['result_policy'] == 'after_deadline'
    assert by_title[delayed['title']]['due_at'] == '2099-04-24T05:15:00.000000Z'
    assert by_title[originals[0][0]['title']]['opens_at'] == '2099-04-08T23:15:00.000000Z'
    result = browser.get(urlsplit(headers['Location']).path).body
    assert '수령 시작 2099-04-09 08:15 · 제출 마감 2099-04-09 13:50' in result
    assert '수령 시작 2099-04-23 08:15 · 제출 마감 2099-04-24 14:15' in result


def test_transfer_receipt_tracks_registration_and_deadline_changes_without_reset_on_retry(transfer):
    server, browser, service, _, save, _ = transfer
    fields = dict(save, selection='0', schedule='0@2099-04-09T08:15/2099-04-09T13:50')
    status, headers, _ = upload(server, browser, fields)
    assert status == 303
    draft, = service.list_drafts('come3105')
    # Link an existing release to the draft without running the grader.
    published = release(service.state, 'come3105', assignment_id=draft['draft_id'],
                        opens_at='2099-04-11T00:30:00Z', due_at='2099-04-12T03:40:00Z')
    with service.state._write() as db:
        db.execute('UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?',
                   (published.assignment_id, draft['draft_id']))
    service.extend_deadline('come3105', published.assignment_id, '2099-04-13T07:00:00Z', '제출 기한 연장')
    assert upload(server, browser, fields)[1]['Location'] == headers['Location']
    result = browser.get(urlsplit(headers['Location']).path).body
    assert '등록 과제 열기' in result
    assert '수령 시작 2099-04-11 09:30 · 제출 마감 2099-04-13 16:00' in result
    assert '2099-04-09' not in result
